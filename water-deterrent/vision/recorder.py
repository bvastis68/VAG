"""Event video recorder with pre-roll, running inside the vision process (it owns the camera).

Always encodes the main stream into a 5-second ring buffer. On a `turret/record` request it writes the
buffer plus everything after it to <dir>/<event_id>.h264 until `hold_s` passes with no new request, then
wraps it into an .mp4 with ffmpeg (no re-encode). Status goes out on `turret/record/status` every second; the
fire controller refuses water unless this says the clip for the current event is recording.

Note: the Pi 5 has no hardware H.264 encoder, so this uses software encoding (about one CPU core at
1536x864/30 fps). Detection runs on the Hailo chip, so there is headroom.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("recorder")


class Recorder:
    def __init__(self, picam2, directory, fps=30, preroll_s=5, bitrate=4_000_000, max_s=300):
        from picamera2.encoders import H264Encoder
        from picamera2.outputs import CircularOutput

        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_s = max_s
        self.output = CircularOutput(buffersize=int(fps * preroll_s))
        self.encoder = H264Encoder(bitrate=bitrate, repeat=True, iperiod=fps)
        self.ok = False
        self.error = None
        self.event_id = None
        self.path = None
        self.until = 0.0
        self.started = 0.0
        self.fps = fps
        self._lock = threading.Lock()
        try:
            picam2.start_encoder(self.encoder, self.output, name="main")
            self.ok = True
        except Exception as e:                     # camera/encoder trouble = no water (fail safe)
            self.error = repr(e)
            log.error("encoder failed: %s", e)

    def request(self, event_id: str, hold_s: float):
        """Start or extend a clip. A new event id closes the old clip and opens a new one."""
        with self._lock:
            if not self.ok:
                return
            now = time.time()
            if self.event_id and event_id != self.event_id:
                self._close()
            if self.event_id is None:
                safe = "".join(ch for ch in event_id if ch.isalnum() or ch in "-_")
                self.path = self.dir / f"{safe}.h264"
                self.output.fileoutput = str(self.path)
                self.output.start()
                self.event_id, self.started = event_id, now
                log.info("recording %s", self.path)
            self.until = max(self.until, now + hold_s)

    def tick(self):
        with self._lock:
            now = time.time()
            if self.event_id and (now >= self.until or now - self.started >= self.max_s):
                self._close()

    def _close(self):
        try:
            self.output.stop()
        except Exception as e:
            self.error = repr(e)
        path, self.event_id = self.path, None
        threading.Thread(target=self._to_mp4, args=(path,), daemon=True).start()

    def _to_mp4(self, path):
        mp4 = path.with_suffix(".mp4")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(self.fps),
                            "-i", str(path), "-c", "copy", str(mp4)], check=False)
        if r.returncode == 0:
            path.unlink(missing_ok=True)

    def status(self):
        return {"t": time.time(), "ok": self.ok, "recording": self.event_id is not None,
                "event_id": self.event_id, "path": str(self.path) if self.event_id else None,
                "error": self.error}
