"""Builds the sound files in sounds/. Run once at install (install.sh does it).

warning.wav : spoken message, via espeak-ng. Replace it with a recording of your own voice for a better
              result: same file name, 16-bit WAV.
chirp.wav   : a short rising tone before animal bursts (no words, no harsh noise).
"""
import math
import struct
import subprocess
import sys
import wave
from pathlib import Path

OUT = Path(__file__).resolve().parent / "sounds"
MESSAGE = "You are on camera. This property is monitored. Please leave now."
# Say "police have been called" only if a monitored alarm service really dispatches them (Prompt 10 v0.2).
FORCED = "Forced entry detected. You are being recorded and the owner has been alerted. Leave now."


def chirp(path, secs=0.4, f0=1200, f1=2400, rate=22050, vol=0.5):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(secs * rate)
        frames = bytearray()
        phase = 0.0
        for k in range(n):
            f = f0 + (f1 - f0) * k / n
            phase += 2 * math.pi * f / rate
            env = min(1.0, k / 400, (n - k) / 400)
            frames += struct.pack("<h", int(vol * env * 32767 * math.sin(phase)))
        w.writeframes(bytes(frames))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    chirp(OUT / "chirp.wav")
    try:
        for name, text in (("warning", MESSAGE), ("forced_entry", FORCED)):
            subprocess.run(["espeak-ng", "-s", "140", "-v", "en-us", "-w", str(OUT / f"{name}.wav"), text],
                           check=True)
    except (OSError, subprocess.CalledProcessError) as e:
        print("espeak-ng not available; record sounds/warning.wav yourself:", e, file=sys.stderr)
    print("sounds written to", OUT)
