"""Camera + Hailo AI HAT+ detector with day/night handling.

Runs only on a Raspberry Pi 5 with the AI HAT+ and `hailo-all` installed.
"""
from __future__ import annotations

import numpy as np

COCO80 = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
    "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
]


def load_labels(spec):
    if spec == "coco80":
        return COCO80
    with open(spec) as f:
        return [line.strip() for line in f if line.strip()]


def parse_nms(results, labels, threshold):
    """Parse a Hailo NMS-on-chip output: one list per class of [y0, x0, y1, x1, score] rows.

    Returns [(raw_class, (x0, y0, x1, y1), score)] in normalized coordinates.
    """
    if isinstance(results, dict):            # some HEFs return {output_name: data}
        results = next(iter(results.values()))
    if isinstance(results, list) and len(results) == 1 and len(labels) > 1 and \
            isinstance(results[0], list) and len(results[0]) == len(labels):
        results = results[0]                 # unwrap batch dimension
    out = []
    for class_id, dets in enumerate(results):
        if class_id >= len(labels):
            break
        for d in dets:
            score = float(d[4])
            if score >= threshold:
                y0, x0, y1, x1 = (float(v) for v in d[:4])
                out.append((labels[class_id], (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1)), score))
    return out


def to_model_input(rgb: np.ndarray, night: bool) -> np.ndarray:
    """At night the NoIR image under 850 nm light is near-monochrome; feed a clean grey image."""
    if not night:
        return np.ascontiguousarray(rgb)
    grey = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).astype(np.uint8)
    return np.ascontiguousarray(np.stack([grey, grey, grey], axis=-1))


class Detector:
    def __init__(self, cfg: dict):
        from picamera2 import Picamera2
        from picamera2.devices import Hailo

        self.cfg = cfg
        self.labels = load_labels(cfg["model"]["labels"])
        self.threshold = cfg["model"]["score_threshold"]
        self.hailo = Hailo(cfg["model"]["hef"])
        mh, mw, _ = self.hailo.get_input_shape()
        cam = cfg["camera"]
        frame_us = int(1_000_000 / cam["fps"])
        self.picam2 = Picamera2()
        config = self.picam2.create_video_configuration(
            main={"size": tuple(cam["main_size"]), "format": "RGB888"},
            lores={"size": (mw, mh), "format": "RGB888"},
            # Fixed frame duration holds the frame rate at night: the camera raises gain instead of exposure.
            controls={"FrameDurationLimits": (frame_us, frame_us)},
        )
        self.picam2.configure(config)
        self.picam2.start()
        self.night = False

    def _update_day_night(self, metadata):
        lux = metadata.get("Lux")
        if lux is None:
            return
        cam = self.cfg["camera"]
        if not self.night and lux < cam["night_lux"]:
            self.night = True
        elif self.night and lux > cam["day_lux"]:
            self.night = False

    def read(self):
        """Capture one frame, run detection. Returns (detections, main_frame_bgr, metadata)."""
        request = self.picam2.capture_request()
        try:
            lores = request.make_array("lores")      # Picamera2 "RGB888" = B,G,R byte order
            main = request.make_array("main")
            md = request.get_metadata()
        finally:
            request.release()
        self._update_day_night(md)
        rgb = lores[..., ::-1]                         # BGR -> RGB for the model
        results = self.hailo.run(to_model_input(rgb, self.night))
        return parse_nms(results, self.labels, self.threshold), main, md

    def close(self):
        self.picam2.stop()
        self.hailo.close()
