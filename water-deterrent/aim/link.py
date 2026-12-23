"""UART link to the Pico safety controller.

Pi -> Pico (one line each, newline-terminated):
  A,<pan_deg>,<tilt_deg>,<seq>     aim command, sent at 50 Hz (also serves as the heartbeat)
  R,<pan_us>,<tilt_us>             raw servo pulse, calibration only; Pico accepts it only with the water rail OFF
  C                                clear latched faults; Pico accepts it only with the water rail OFF
  F,<ms>,<seq>                     REQUEST a burst (Prompt 6). The Pico decides; it caps, refuses or cuts it
  X                                close the valve now
  P,<duty_pct>                     chopper duty for pulse mode (0 = steady stream)
Pico -> Pi at 10 Hz:
  S,<mode>,<pan>,<tilt>,<rail_motion_v>,<rail_water_v>,<tilt_stop>,<faults>,<valve>,<budget_ms>,<cool_ms>,<chop_hz>,<refusal>
"""
from __future__ import annotations

import threading
import time


class PicoLink:
    def __init__(self, port="/dev/ttyAMA0", baud=115200):
        import serial
        self.ser = serial.Serial(port, baud, timeout=0)
        self.seq = 0
        self.status = {}
        self.status_t = 0.0
        self._buf = b""
        self._lock = threading.Lock()

    def aim(self, pan, tilt):
        self.seq = (self.seq + 1) % 100000
        self._write(f"A,{pan:.2f},{tilt:.2f},{self.seq}\n")

    def raw(self, pan_us, tilt_us):
        self._write(f"R,{int(pan_us)},{int(tilt_us)}\n")

    def fire(self, ms):
        self.seq = (self.seq + 1) % 100000
        self._write(f"F,{int(ms)},{self.seq}\n")

    def stop(self):
        self._write("X\n")

    def chopper(self, duty_pct):
        self._write(f"P,{int(duty_pct)}\n")

    def clear_faults(self):
        self._write("C\n")

    def _write(self, line):
        with self._lock:
            self.ser.write(line.encode())

    def poll(self):
        """Read any status lines. Returns the latest status dict."""
        data = self.ser.read(512)
        if data:
            self._buf += data
            while b"\n" in self._buf:
                line, self._buf = self._buf.split(b"\n", 1)
                parts = line.decode(errors="ignore").strip().split(",")
                if len(parts) >= 8 and parts[0] == "S":
                    self.status = {
                        "mode": parts[1], "pan": float(parts[2]), "tilt": float(parts[3]),
                        "rail_motion_v": float(parts[4]), "rail_water_v": float(parts[5]),
                        "tilt_stop": parts[6] == "1", "faults": parts[7],
                    }
                    if len(parts) >= 13:
                        self.status.update({"valve": parts[8] == "1", "budget_ms": int(parts[9]),
                                            "cool_ms": int(parts[10]), "chop_hz": float(parts[11]),
                                            "refusal": parts[12]})
                    self.status_t = time.time()
        return self.status

    def link_ok(self, max_age=0.5):
        return time.time() - self.status_t < max_age
