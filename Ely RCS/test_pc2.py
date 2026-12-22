import json
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from kmbox import Endpoint, KMBox, HEADER, MOUSE, CONNECT, MOVE, MONITOR, NetError
from profiles import NAMES, defaults, import_backup, save_atomic, Accumulator, movement_at, validate_profile, profile
from engine import MotionController, Worker

class FakeBox:
    def __init__(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))
        self.socket.settimeout(.05)
        self.address = self.socket.getsockname()
        self.moves = []
        self.commands = []
        self.monitor = None
        self.drop = False
        self.bad_ack = False
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True); self.thread.start()

    def run(self):
        while not self.stop_event.is_set():
            try:
                data, address = self.socket.recvfrom(2048)
            except (socket.timeout, OSError):
                continue
            mac, param, sequence, cmd = HEADER.unpack_from(data)
            self.commands.append((mac, param, sequence, cmd, len(data)))
            if cmd == MONITOR:
                self.monitor = (address[0],param & 65535) if param else None
            if cmd == MOVE:
                self.moves.append(MOUSE.unpack_from(data,16))
            if not self.drop:
                self.socket.sendto(HEADER.pack(mac,param,sequence + int(self.bad_ack),cmd), address)

    def report(self, buttons):
        if self.monitor:
            self.socket.sendto(struct.pack("<BBhhhBB10s",1,buttons,0,0,0,1,0,b"\x00"*10),self.monitor)

    def endpoint(self):
        # Pick a free local monitor port in the documented range.
        for port in range(32000, 32100):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.bind(("127.0.0.1", port))
                return Endpoint.parse("127.0.0.1",self.address[1],"1234ABCD",port)
            except OSError:
                pass
        raise RuntimeError("No free monitor port")

    def close(self):
        self.stop_event.set();self.thread.join(.3);self.socket.close()

def until(condition, timeout=1.0):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if condition(): return True
        time.sleep(.005)
    return condition()

class TransportTests(unittest.TestCase):
    def setUp(self): self.fake=FakeBox()
    def tearDown(self): self.fake.close()

    def test_connect_monitor_and_move(self):
        box=KMBox(self.fake.endpoint(),timeout=.10)
        try:
            box.open()
            self.assertEqual(self.fake.commands[0], (0x1234ABCD,self.fake.commands[0][1],0,CONNECT,16))
            self.assertEqual(self.fake.commands[1][1],0xAA550000|box.endpoint.monitor_port)
            self.fake.report(3)
            self.assertTrue(until(lambda: (box.poll() or box.buttons==3)))
            self.assertIsNotNone(box.last_report)
            box.move(-9,20)
            self.assertEqual(self.fake.moves[0],(0,-9,20,0,*([0]*10)))
            self.assertEqual(self.fake.commands[2][4],72)
        finally: box.close()
        self.assertEqual(self.fake.commands[-1][1],0)
        self.assertIsNone(self.fake.monitor)

    def test_mismatched_ack_is_not_success(self):
        box=KMBox(self.fake.endpoint(),timeout=.05)
        self.fake.bad_ack=True
        with self.assertRaises(NetError): box.open()
        self.assertIsNone(box.command)

    def test_timeout_is_not_success(self):
        box=KMBox(self.fake.endpoint(),timeout=.05)
        self.fake.drop=True
        with self.assertRaises(NetError): box.open()
        self.assertIsNone(box.command)

    def test_worker_release_stops_and_stale_disarms(self):
        worker=Worker(lambda endpoint: KMBox(endpoint,timeout=.06))
        p=profile(3,.5)
        try:
            worker.command("connect",self.fake.endpoint())
            self.assertTrue(until(lambda: worker.status().connected))
            worker.command("arm",(p,True))
            self.assertTrue(until(lambda: worker.status().armed))
            self.fake.report(3);time.sleep(.03)
            self.assertEqual(len(self.fake.moves),0)
            self.fake.report(0);time.sleep(.025)
            self.fake.report(3)
            self.assertTrue(until(lambda: len(self.fake.moves)>=2))
            self.fake.report(0); time.sleep(.06)
            n=len(self.fake.moves);time.sleep(.045)
            self.assertEqual(len(self.fake.moves),n)
            self.fake.report(3)
            self.assertTrue(until(lambda: len(self.fake.moves)>n))
            self.assertTrue(until(lambda: not worker.status().armed,1.0))
            n=len(self.fake.moves);time.sleep(.05);self.assertEqual(len(self.fake.moves),n)
        finally: worker.stop()

    def test_worker_send_failure_disconnects(self):
        worker=Worker(lambda endpoint: KMBox(endpoint,timeout=.06))
        try:
            worker.command("connect",self.fake.endpoint())
            self.assertTrue(until(lambda:worker.status().connected))
            self.fake.drop=True
            worker.command("test")
            self.assertTrue(until(lambda:not worker.status().connected))
            self.assertFalse(worker.status().armed)
        finally: worker.stop()

class ProfileTests(unittest.TestCase):
    def test_fractional_movement(self):
        a=Accumulator()
        vals=[a.step(-.4,2.5) for _ in range(10)]
        self.assertEqual(sum(y for x,y in vals),25)
        self.assertEqual(sum(x for x,y in vals),-4)

    def test_profile_import_legacy(self):
        self.assertEqual(len(NAMES),78)
        original=defaults();original["Denari"]["primary"]["vertical"]=42
        records=[dict(name=n,**original[n]) for n in NAMES[:71]]
        records[0]["primary"]["vertical"]=22
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"backup.json"
            save_atomic(p,{"application":"Azec","version":1,"operators":records})
            imported=import_backup(p,original)
            self.assertEqual(imported["Ace"]["primary"]["vertical"],22)
            self.assertEqual(imported["Denari"]["primary"]["vertical"],42)
            records[0]["primary"]["vertical"]=501
            save_atomic(p,{"application":"Azec","version":1,"operators":records})
            with self.assertRaises(ValueError): import_backup(p,original)

    def test_stages(self):
        p=profile(10,1);p["stages"]["enabled"]=p["stages"]["thirdEnabled"]=True
        p["stages"]["second"].update(vertical=20,horizontal=-1)
        p["stages"]["third"].update(vertical=30,horizontal=3)
        self.assertEqual(movement_at(p,699),(1,10))
        self.assertEqual(movement_at(p,700),(-1,20))
        self.assertEqual(movement_at(p,1199),(-1,20))
        self.assertEqual(movement_at(p,1200),(3,30))

    def test_validation(self):
        for port,uuid in ((0,"12345678"),(1234,"A234"),(1234,"XXXXXXXX")):
            with self.assertRaises(ValueError): Endpoint.parse("127.0.0.1",port,uuid,8888)
        p=profile();p["vertical"]=float("nan")
        with self.assertRaises(ValueError): validate_profile(p)

    def test_explicit_arm_fresh_release_and_cutoff(self):
        m=MotionController();p=profile(2,0);p["recoilCutoff"]={"enabled":True,"durationMs":100}
        self.assertIsNone(m.step(0,3,0,p,True))
        m.arm(1.)
        self.assertIsNone(m.step(1.01,3,1.01,p,True))
        self.assertIsNone(m.step(1.02,0,1.02,p,True))
        self.assertEqual(m.step(1.03,3,1.03,p,True),(0,2))
        self.assertIsNone(m.step(1.14,3,1.14,p,True))
        self.assertIsNone(m.step(1.15,0,1.15,p,True))
        self.assertEqual(m.step(1.16,3,1.16,p,True),(0,2))

if __name__=="__main__": unittest.main()
