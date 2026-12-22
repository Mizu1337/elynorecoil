"""KMBox Net user-mode UDP transport. No native libraries or Windows driver."""
from __future__ import annotations
import ipaddress
import re
import secrets
import socket
import struct
import time
from dataclasses import dataclass

HEADER = struct.Struct("<4I")
MOUSE = struct.Struct("<14i")
CONNECT = 0xAF3C2828
MOVE = 0xAEDE7345
MONITOR = 0x27388020

@dataclass(frozen=True)
class Endpoint:
    ip: str
    port: int
    uuid: str
    monitor_port: int = 8888

    @classmethod
    def parse(cls, ip, port, uuid, monitor_port):
        ip = str(ipaddress.IPv4Address(str(ip).strip()))
        port, monitor_port = int(port), int(monitor_port)
        uuid = str(uuid).strip().upper()
        if not 1 <= port <= 65535:
            raise ValueError("Device port must be 1–65535.")
        if not 1024 <= monitor_port <= 49151:
            raise ValueError("Monitor port must be 1024–49151.")
        if not re.fullmatch(r"[0-9A-F]{8}", uuid):
            raise ValueError("Enter the 8-character hexadecimal UUID/MAC displayed on the box.")
        return cls(ip, port, uuid, monitor_port)

class NetError(RuntimeError):
    pass

class KMBox:
    """Use from exactly one thread. Acknowledgment does not prove USB output."""
    def __init__(self, endpoint: Endpoint, timeout=.20):
        self.endpoint = endpoint
        self.timeout = timeout
        self.command = self.monitor = None
        self.index = 0
        self.monitor_enabled = False
        self.buttons = 0
        self.last_report = None
        self.status = "Disconnected"
        self.report_serial = 0

    def _exchange(self, cmd, payload=b"", param=None):
        if self.command is None:
            raise NetError("Not connected.")
        if param is None:
            param = secrets.randbits(31)
        seq = self.index
        self.index = (seq + 1) & 0xffffffff
        packet = HEADER.pack(int(self.endpoint.uuid, 16), param, seq, cmd) + payload
        try:
            self.command.send(packet)
            deadline = time.monotonic() + self.timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                self.command.settimeout(remaining)
                reply = self.command.recv(2048)
                if len(reply) >= HEADER.size:
                    _, _, received_seq, received_cmd = HEADER.unpack_from(reply)
                    if received_seq == seq and received_cmd == cmd:
                        return
        except (OSError, TimeoutError) as exc:
            raise NetError("No matching KMBox reply. Check IP, port, UUID, cable, and firewall.") from exc

    def open(self):
        self.close()
        self.index = 0
        self.buttons = 0
        self.last_report = None
        self.report_serial = 0
        try:
            self.command = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.command.connect((self.endpoint.ip, self.endpoint.port))
            self._exchange(CONNECT)
            # Bind before asking the box to stream physical HID reports.
            self.monitor = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.monitor.bind((self.command.getsockname()[0], self.endpoint.monitor_port))
            self.monitor.setblocking(False)
            self.monitor_enabled = True
            self._exchange(MONITOR, param=0xAA550000 | self.endpoint.monitor_port)
            self.status = "Connected; waiting for physical mouse reports"
        except Exception:
            self.close()
            raise

    def move(self, x, y):
        if not (-32767 <= x <= 32767 and -32767 <= y <= 32767):
            raise ValueError("Movement exceeds signed 16-bit range.")
        if x or y:
            self._exchange(MOVE, MOUSE.pack(0, int(x), int(y), 0, *([0] * 10)))

    def poll(self, limit=128):
        """Only accept complete physical-mouse report packets from the selected box."""
        if self.monitor is None:
            return
        for _ in range(limit):
            try:
                packet, source = self.monitor.recvfrom(2048)
            except BlockingIOError:
                break
            if source[0] != self.endpoint.ip or len(packet) not in (8, 20):
                continue
            self.buttons = packet[1]
            self.last_report = time.monotonic()
            self.report_serial += 1

    def close(self):
        if self.command is not None and self.monitor_enabled:
            try:
                self._exchange(MONITOR, param=0)
            except NetError:
                pass
        self.monitor_enabled = False
        for sock in (self.monitor, self.command):
            if sock is not None:
                sock.close()
        self.monitor = self.command = None
        self.buttons = 0
        self.last_report = None
        self.status = "Disconnected"
