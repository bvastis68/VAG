"""Pi-side outputs: strobe (GPIO23), voice/chirp through the I2S amp, PIR input (GPIO17).

The strobe flashes at 2 Hz. Keep it at 3 flashes per second or fewer: faster flashing can trigger seizures
in people with photosensitive epilepsy.
"""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger("outputs")


class Strobe:
    def __init__(self, pin=23, on_s=0.05, off_s=0.45):
        from gpiozero import LED
        self.led = LED(pin)
        self.on_s, self.off_s = on_s, off_s
        self.active = False

    def set(self, on: bool):
        if on and not self.active:
            self.led.blink(on_time=self.on_s, off_time=self.off_s, background=True)
        elif not on and self.active:
            self.led.off()
        self.active = on


class Voice:
    """Plays WAV files with aplay. Never blocks; skips if the previous clip is still playing."""

    def __init__(self, sound_dir, volume_pct=80, device=None):
        self.dir = Path(sound_dir)
        self.proc = None
        self.device = device
        try:
            subprocess.run(["amixer", "-q", "sset", "PCM", f"{volume_pct}%"], timeout=2, check=False)
        except (OSError, subprocess.SubprocessError):
            pass

    def play(self, name):
        if self.proc and self.proc.poll() is None:
            return
        path = self.dir / f"{name}.wav"
        if not path.exists():
            log.warning("missing sound %s", path)
            return
        cmd = ["aplay", "-q"] + (["-D", self.device] if self.device else []) + [str(path)]
        self.proc = subprocess.Popen(cmd)


class Pir:
    def __init__(self, pin=17, on_motion=None):
        from gpiozero import MotionSensor
        self.sensor = MotionSensor(pin, queue_len=1)
        self.last = -1e9
        self.sensor.when_motion = self._hit
        self.cb = on_motion

    def _hit(self):
        self.last = time.time()
        if self.cb:
            self.cb(self.last)
