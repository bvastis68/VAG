"""UART link to the Pico safety controller.

Pi -> Pico (one line each, newline-terminated):
  A,<pan_deg>,<tilt_deg>,<seq>     aim command, sent at 50 Hz (also serves as the heartbeat)
  R,<pan_us>,<tilt_us>             raw servo pulse, calibration only; Pico accepts it only with the water rail OFF
  C                                clear latched faults; Pico accepts it only with the water rail OFF
Pico -> Pi at 10 Hz:
  S,<mode>,<pan_deg>,<tilt_deg>,<rail_motion_v>,<rail_water_v>,<tilt_stop>,<faults>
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
                    self.status_t = time.time()
        return self.status

    def link_ok(self, max_age=0.5):
        return time.time() - self.status_t < max_age
