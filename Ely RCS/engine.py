"""Single-owner network worker (the GUI never touches a socket)."""
from __future__ import annotations
import copy
import queue
import threading
import time
from dataclasses import dataclass
from kmbox import KMBox
from profiles import Accumulator, movement_at, validate_profile

INTERVAL = .012
# Do not continue movement on a lost/released mouse report.
FRESHNESS = float(999999999)

@dataclass(frozen=True)
class Status:
    connected: bool = False
    armed: bool = False
    report: str = "No reports"
    message: str = "Disconnected"

class MotionController:
    """Pure state machine: no automatically armed state, no click injection."""
    def __init__(self):
        self.armed = False
        self.ready_for_press = False
        self.acc = Accumulator()
        self.started = self.aimed_at = self.last_aim_off = None
        self.next_at = 0.
        self.cut = False
        self.blocked_until_release = False
        self.armed_at = None

    def disarm(self):
        self.__init__()

    def arm(self, now=None):
        self.disarm()
        self.armed = True
        self.armed_at = time.monotonic() if now is None else now

    def step(self, now, buttons, report_time, profile, aim_only):
        if not self.armed:
            return None
        if report_time is None or report_time < self.armed_at or now - report_time > FRESHNESS:
            if buttons & 1 and self.ready_for_press:
                self.ready_for_press = False
                self.started = None
                self.acc.reset()
            else:
                self.started = None
                self.acc.reset()
            return None
        left, right = bool(buttons & 1), bool(buttons & 2)
        if not right:
            if self.aimed_at is not None:
                self.last_aim_off = now
            self.aimed_at = None
        elif self.aimed_at is None:
            self.aimed_at = now if self.last_aim_off is None or now - self.last_aim_off > .20 else now - .60
        if not left:
            self.ready_for_press = True
            self.started = None
            self.cut = False
            self.acc.reset()
            self.next_at = now
            self.blocked_until_release = False
            return None
        if not self.ready_for_press or self.blocked_until_release:
            return None
        if self.started is None:
            self.started = now
        if aim_only and not right:
            self.acc.reset()
            return None
        elapsed = 1000 * (now - self.started)
        cutoff = profile["recoilCutoff"]
        if self.cut or (cutoff["enabled"] and elapsed >= cutoff["durationMs"]):
            self.cut = True
            self.acc.reset()
            return None
        ads = profile["adsDelay"]
        if ads["enabled"] and right and (now - self.aimed_at) * 1000 < ads["delayMs"]:
            self.acc.reset()
            return None
        if now < self.next_at:
            return None
        # No catch-up burst after scheduling or network delays.
        self.next_at = now + INTERVAL
        return self.acc.step(*movement_at(profile, elapsed))

class Worker:
    def __init__(self, box_factory=KMBox):
        self.factory = box_factory
        self.messages = queue.Queue()
        self.halt = threading.Event()
        self.suspend = threading.Event()
        self.suspend.set()
        self.lock = threading.Lock()
        self._status = Status()
        self.thread = threading.Thread(target=self._run, name="KMBox-Worker", daemon=True)
        self.thread.start()

    def status(self):
        with self.lock:
            return self._status

    def _publish(self, **changes):
        with self.lock:
            self._status = Status(**{**self._status.__dict__, **changes})

    def command(self, name, value=None):
        if name in ("disconnect", "disarm", "connect", "test"):
            self.suspend.set()
        self.messages.put((name, value))

    def stop(self):
        self.suspend.set()
        self.halt.set()
        self.thread.join(timeout=2)

    def _run(self):
        box = None
        mc = MotionController()
        profile = None
        aim_only = True
        last_ui = 0.
        try:
            while not self.halt.is_set():
                if self.suspend.is_set() and mc.armed:
                    mc.disarm()
                    self._publish(armed=False, message="Output disabled")
                try:
                    name, val = self.messages.get_nowait()
                except queue.Empty:
                    name = ""
                try:
                    if name == "connect":
                        mc.disarm()
                        if box is not None:
                            box.close()
                        box = self.factory(val)
                        self._publish(connected=False, armed=False, report="No reports", message="Connecting…")
                        box.open()
                        self._publish(connected=True, message=box.status)
                    elif name == "disconnect":
                        mc.disarm()
                        if box is not None:
                            box.close()
                        box = None
                        self._publish(connected=False, armed=False, report="No reports", message="Disconnected")
                    elif name == "disarm":
                        mc.disarm()
                        self._publish(armed=False, message="Output disabled")
                    elif name == "arm":
                        if box is None:
                            raise RuntimeError("Connect first.")
                        box.poll()
                        profile, aim_only = val
                        profile = validate_profile(profile)
                        mc.arm()
                        self.suspend.clear()
                        self._publish(armed=True, message="Enabled • move PC1 mouse with left released, then press it")
                    elif name == "profile":
                        if mc.armed and not self.suspend.is_set():
                            profile, aim_only = val
                            profile = validate_profile(profile)
                            mc.acc.reset()
                            mc.started = None
                            mc.cut = False
                            mc.next_at = 0.0
                            mc.ready_for_press = not bool(box.buttons & 1)
                    elif name == "test":
                        mc.disarm()
                        if box is None:
                            raise RuntimeError("Connect first.")
                        self._publish(armed=False, message="Running 30-unit movement test…")
                        box.move(30, 0)
                        if not self.halt.wait(.15):
                            box.move(-30, 0)
                        self._publish(message="Test acknowledged. Check the pointer on PC1.")
                    if box is not None:
                        box.poll()
                        now = time.monotonic()
                        if mc.armed and not self.suspend.is_set():
                            move = mc.step(now, box.buttons, box.last_report, profile, aim_only)
                            if not mc.armed:
                                self.suspend.set()
                                self._publish(armed=False, message="Stopped: physical input reports became stale. Enable again.")
                            elif move and not self.suspend.is_set() and not self.halt.is_set():
                                box.move(*move)
                        if now - last_ui >= .10:
                            last_ui = now
                            fresh = box.last_report is not None and now - box.last_report <= FRESHNESS
                            report = ("L " + ("DOWN" if box.buttons & 1 else "UP") + "   R " +
                                      ("DOWN" if box.buttons & 2 else "UP")) if fresh else "Waiting / stale"
                            self._publish(report=report)
                except Exception as exc:
                    mc.disarm()
                    self.suspend.set()
                    if box is not None:
                        box.close()
                    box = None
                    self._publish(connected=False, armed=False, report="No reports", message=str(exc))
                self.halt.wait(.002)
        finally:
            if box is not None:
                box.close()
            self._publish(connected=False, armed=False, report="No reports", message="Stopped")
