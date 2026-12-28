"""Optional face-box handling, static 9:16 crop math, and geometry checks.

Standard library only. OpenCV is an optional lazy import used only when
automatic detection is explicitly requested.
"""

import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

CANVAS_W = 1080
CANVAS_H = 1920
ORIGIN_X = CANVAS_W * 0.5
ORIGIN_Y = round(CANVAS_H * 0.52, 6)
STYLE_MAX_ZOOM = 1.08
MIN_ZOOM = 1.0
MAX_FACE_FPS = 10.0
MAX_FACE_SAMPLES = 300
DEFAULT_HEURISTIC = {
    "top": 0.35,      # extra headroom above the face box, in face heights
    "sides": 0.25,    # expansion on each side, in face widths
    "bottom": 0.55,   # chin/neck/microphone headroom below the face box
}
HEURISTIC_NOTE = (
    "Protected boxes are a documented heuristic (head/chin/microphone headroom), "
    "not detected ground truth."
)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def cv2_available():
    """Report whether OpenCV is importable without importing it."""
    try:
        return importlib.util.find_spec("cv2") is not None
    except (ImportError, ValueError):
        return False


def _reject_unknown(data, allowed, where):
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ValueError(f"{where} has unknown field(s): {', '.join(unknown)}")


def validate_face_boxes_document(data, duration=None):
    """Validate a supplied face-boxes JSON document.

    Accepted `coordinate_space` values:
      * "normalized": x/y/w/h are fractions (0..1) of the analyzed image.
      * "source_pixels": x/y/w/h are pixels of the image described by
        `source: {width, height}`.

    Returns a new document with normalized coordinates:
    {"version": 1, "coordinate_space": ..., "source": {...}|None,
     "samples": [{"time": float, "faces": [{"x","y","w","h","confidence"?}]}]}
    """
    if not isinstance(data, dict):
        raise ValueError("Face boxes must be a JSON object.")
    _reject_unknown(data, ("version", "coordinate_space", "source", "samples"), "Face boxes")
    if "version" in data and (not isinstance(data["version"], int) or isinstance(data["version"], bool) or data["version"] != 1):
        raise ValueError("Face boxes version must be 1.")
    space = data.get("coordinate_space")
    if space not in ("normalized", "source_pixels"):
        raise ValueError('Face boxes coordinate_space must be "normalized" or "source_pixels".')
    source = data.get("source")
    if space == "source_pixels":
        if not isinstance(source, dict):
            raise ValueError("source_pixels face boxes require source: {width, height}.")
        _reject_unknown(source, ("width", "height"), "Face boxes source")
        width, height = source.get("width"), source.get("height")
        if not (is_number(width) and is_number(height) and width > 0 and height > 0):
            raise ValueError("Face boxes source width/height must be finite positive numbers.")
    else:
        width = height = None
        if source is not None:
            if not isinstance(source, dict):
                raise ValueError("Face boxes source must be an object.")
            _reject_unknown(source, ("width", "height"), "Face boxes source")
            width, height = source.get("width"), source.get("height")
            if width is not None and not (is_number(width) and is_number(height) and width > 0 and height > 0):
                raise ValueError("Face boxes source width/height must be finite positive numbers.")

    samples = data.get("samples")
    if not isinstance(samples, list) or not samples:
        raise ValueError("Face boxes require a non-empty samples list.")
    if len(samples) > 5000:
        raise ValueError("Face boxes contain too many samples (limit 5000).")
    clean_samples = []
    previous_time = None
    for index, sample in enumerate(samples):
        where = f"Face boxes sample[{index}]"
        if not isinstance(sample, dict):
            raise ValueError(f"{where} must be an object.")
        _reject_unknown(sample, ("time", "faces"), where)
        time = sample.get("time")
        if not is_number(time) or time < 0:
            raise ValueError(f"{where}.time must be a finite non-negative number.")
        if duration is not None and time > duration + 0.05:
            raise ValueError(f"{where}.time ({time}) is beyond the media duration ({duration}).")
        if previous_time is not None and time < previous_time - 1e-9:
            raise ValueError("Face boxes samples must be ordered by non-decreasing time.")
        previous_time = time
        faces = sample.get("faces")
        if not isinstance(faces, list):
            raise ValueError(f"{where}.faces must be a list.")
        clean_faces = []
        for face_index, face in enumerate(faces):
            fwhere = f"{where}.faces[{face_index}]"
            if not isinstance(face, dict):
                raise ValueError(f"{fwhere} must be an object.")
            _reject_unknown(face, ("x", "y", "w", "h", "confidence"), fwhere)
            values = []
            for key in ("x", "y", "w", "h"):
                value = face.get(key)
                if not is_number(value):
                    raise ValueError(f"{fwhere}.{key} must be a finite number.")
                if key in ("w", "h") and value <= 0:
                    raise ValueError(f"{fwhere}.{key} must be positive.")
                if key in ("x", "y") and value < -1e-6:
                    raise ValueError(f"{fwhere}.{key} must not be negative.")
                values.append(float(value))
            x, y, w, h = values
            if space == "normalized":
                if x + w > 1.0 + 1e-6 or y + h > 1.0 + 1e-6:
                    raise ValueError(f"{fwhere} extends outside the normalized image (x+w and y+h must be <= 1).")
                nx, ny, nw, nh = x, y, w, h
            else:
                if x + w > float(width) + 1e-6 or y + h > float(height) + 1e-6:
                    raise ValueError(f"{fwhere} extends outside source {width}x{height}.")
                nx, ny, nw, nh = x / float(width), y / float(height), w / float(width), h / float(height)
            entry = {"x": nx, "y": ny, "w": nw, "h": nh}
            if "confidence" in face:
                confidence = face["confidence"]
                if not is_number(confidence) or confidence < 0 or confidence > 1:
                    raise ValueError(f"{fwhere}.confidence must be a finite number in [0, 1].")
                entry["confidence"] = float(confidence)
            clean_faces.append(entry)
        clean_samples.append({"time": float(time), "faces": clean_faces})
    return {
        "version": 1,
        "coordinate_space": space,
        "source": {"width": float(width), "height": float(height)} if width is not None else None,
        "samples": clean_samples,
    }


def load_face_boxes(path, duration=None):
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Face boxes file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"Face boxes file is not valid JSON: {path}: {exc}") from exc
    return validate_face_boxes_document(data, duration=duration)


def normalized_to_source(sample, width, height):
    """Convert normalized samples (from validate_face_boxes_document) to source pixels."""
    out = []
    for entry in sample["samples"]:
        faces = []
        for face in entry["faces"]:
            item = {
                "x": face["x"] * width,
                "y": face["y"] * height,
                "w": face["w"] * width,
                "h": face["h"] * height,
            }
            if "confidence" in face:
                item["confidence"] = face["confidence"]
            faces.append(item)
        out.append({"time": entry["time"], "faces": faces})
    return out


def source_to_canvas(samples_source, width, height, crop=None):
    """Map source-pixel boxes to 1080x1920 canvas coordinates through a crop window.

    `crop` is {"x","y","w","h"} in source pixels; None means the full image maps
    directly to the canvas (used for already-normalized 1080x1920 sources).
    Boxes are not clipped: geometry checks need to know when a face exits frame.
    """
    if crop is None:
        crop = {"x": 0.0, "y": 0.0, "w": float(width), "h": float(height)}
    left, top, cw, ch = float(crop["x"]), float(crop["y"]), float(crop["w"]), float(crop["h"])
    if cw <= 0 or ch <= 0:
        raise ValueError("Crop window width and height must be positive.")
    out = []
    for entry in samples_source:
        faces = []
        for face in entry["faces"]:
            mapped = {
                "x": (float(face["x"]) - left) / cw * CANVAS_W,
                "y": (float(face["y"]) - top) / ch * CANVAS_H,
                "w": float(face["w"]) / cw * CANVAS_W,
                "h": float(face["h"]) / ch * CANVAS_H,
            }
            if "confidence" in face:
                mapped["confidence"] = float(face["confidence"])
            faces.append(mapped)
        out.append({"time": entry["time"], "faces": faces})
    return out


def normalize_samples_source(samples, width, height):
    """Normalize source-pixel samples to fractions of the source frame."""
    out = []
    for entry in samples:
        faces = []
        for face in entry["faces"]:
            item = {
                "x": face["x"] / width,
                "y": face["y"] / height,
                "w": face["w"] / width,
                "h": face["h"] / height,
            }
            if "confidence" in face:
                item["confidence"] = face["confidence"]
            faces.append(item)
        out.append({"time": entry["time"], "faces": faces})
    return out


def expand_protected(face, width=CANVAS_W, height=CANVAS_H, heuristic=None):
    """Derive the heuristic protected head/chin/mic box, clipped for collisions."""
    hcfg = dict(DEFAULT_HEURISTIC)
    if heuristic:
        hcfg.update(heuristic)
    x, y, w, h = float(face["x"]), float(face["y"]), float(face["w"]), float(face["h"])
    raw = {
        "x": x - hcfg["sides"] * w,
        "y": y - hcfg["top"] * h,
        "w": w + 2.0 * hcfg["sides"] * w,
        "h": h + (hcfg["top"] + hcfg["bottom"]) * h,
    }
    left = max(0.0, raw["x"])
    top = max(0.0, raw["y"])
    right = min(float(width), raw["x"] + raw["w"])
    bottom = min(float(height), raw["y"] + raw["h"])
    clipped = left > 0.0 or top > 0.0 or right < float(width) - 1e-9 or bottom < float(height) - 1e-9
    return {
        "x": round(left, 3),
        "y": round(top, 3),
        "w": round(max(0.0, right - left), 3),
        "h": round(max(0.0, bottom - top), 3),
        "heuristic": True,
        "clipped": bool(raw["x"] < 0 or raw["y"] < 0 or raw["x"] + raw["w"] > width or raw["y"] + raw["h"] > height),
    }


def _zoom_constraints(box, origin_x=ORIGIN_X, origin_y=ORIGIN_Y,
                      width=CANVAS_W, height=CANVAS_H):
    """Largest scale keeping `box` inside the canvas under scale about origin."""
    x, y, w, h = float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"])
    right, bottom = x + w, y + h
    limits = []
    if x < origin_x:
        limits.append(origin_x / (origin_x - x))
    if right > origin_x:
        limits.append((width - origin_x) / (right - origin_x))
    if y < origin_y:
        limits.append(origin_y / (origin_y - y))
    if bottom > origin_y:
        limits.append((height - origin_y) / (bottom - origin_y))
    return min(limits) if limits else float("inf")


def safe_zoom_limit(core_boxes, origin_x=ORIGIN_X, origin_y=ORIGIN_Y,
                    style_max=STYLE_MAX_ZOOM):
    """Largest style-bounded zoom scale that keeps every sampled core box inside."""
    raw = style_max
    for box in core_boxes:
        raw = min(raw, _zoom_constraints(box, origin_x, origin_y))
    rounded = math.floor(min(style_max, raw) * 100.0 + 1e-9) / 100.0
    return {
        "safe_zoom_max": round(max(1.0, rounded), 2),
        "safe_zoom_unrounded": round(raw, 4),
        "subject_outside_frame_at_rest": raw < 1.0 - 1e-9,
    }


def transform_box(box, scale, origin_x=ORIGIN_X, origin_y=ORIGIN_Y):
    x, y, w, h = float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"])
    return {
        "x": origin_x + (x - origin_x) * scale,
        "y": origin_y + (y - origin_y) * scale,
        "w": w * scale,
        "h": h * scale,
    }


def box_inside_canvas(box, width=CANVAS_W, height=CANVAS_H, eps=1e-4):
    x, y, w, h = float(box["x"]), float(box["y"]), float(box["w"]), float(box["h"])
    return (x >= -eps and y >= -eps and x + w <= width + eps and y + h <= height + eps)


def boxes_intersect(a, b, eps=0.1):
    ax, ay, aw, ah = float(a["x"]), float(a["y"]), float(a["w"]), float(a["h"])
    bx, by, bw, bh = float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"])
    overlap_x = min(ax + aw, bx + bw) - max(ax, bx)
    overlap_y = min(ay + ah, by + bh) - max(ay, by)
    return overlap_x > eps and overlap_y > eps


def _round_box(box, digits=3):
    out = {key: round(float(box[key]), digits) for key in ("x", "y", "w", "h")}
    if "confidence" in box:
        out["confidence"] = round(float(box["confidence"]), 4)
    return out


def build_faces_document(samples_canvas, detector="supplied", fallback=False,
                         duration=None, warnings=None, heuristic=None):
    """Build the faces.json document in 1080x1920 canvas coordinates."""
    hcfg = dict(DEFAULT_HEURISTIC)
    if heuristic:
        hcfg.update(heuristic)
    clean_samples = []
    core_boxes = []
    min_top = None
    max_bottom = None
    frames_with_faces = 0
    face_count = 0
    for entry in samples_canvas:
        faces = []
        for face in entry["faces"]:
            core = _round_box(face)
            protected = expand_protected(core, heuristic=hcfg)
            item = dict(core)
            item["protected"] = protected
            faces.append(item)
            core_boxes.append(core)
            face_count += 1
            min_top = core["y"] if min_top is None else min(min_top, core["y"])
            bottom = protected["y"] + protected["h"]
            max_bottom = bottom if max_bottom is None else max(max_bottom, bottom)
        if faces:
            frames_with_faces += 1
        sample = {"time": round(float(entry["time"]), 3), "faces": faces}
        clean_samples.append(sample)
    has_faces = bool(core_boxes)
    zoom = safe_zoom_limit(core_boxes) if has_faces else {
        "safe_zoom_max": STYLE_MAX_ZOOM,
        "safe_zoom_unrounded": STYLE_MAX_ZOOM,
        "subject_outside_frame_at_rest": False,
    }
    summary = {
        "has_faces": has_faces,
        "sample_count": len(clean_samples),
        "frames_with_faces": frames_with_faces,
        "face_count": face_count,
        "min_head_top": round(min_top, 3) if min_top is not None else None,
        "max_protected_bottom": round(max_bottom, 3) if max_bottom is not None else None,
        "safe_zoom_max": zoom["safe_zoom_max"],
        "safe_zoom_unrounded": zoom["safe_zoom_unrounded"],
        "subject_outside_frame_at_rest": zoom["subject_outside_frame_at_rest"],
        "detector": detector,
        "fallback": bool(fallback),
    }
    doc = {
        "version": 1,
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "heuristics": {
            "protected_expansion": hcfg,
            "note": HEURISTIC_NOTE,
            "transform_origin": {"x": ORIGIN_X, "y": ORIGIN_Y},
            "style_max_zoom": STYLE_MAX_ZOOM,
        },
        "samples": clean_samples,
        "summary": summary,
        "warnings": list(warnings or []),
    }
    if duration is not None:
        doc["duration"] = round(float(duration), 6)
    return doc


def validate_faces_document(data):
    """Best-effort validation for a generated faces.json file."""
    if not isinstance(data, dict):
        raise ValueError("faces.json must be a JSON object.")
    samples = data.get("samples")
    summary = data.get("summary")
    if not isinstance(samples, list) or not isinstance(summary, dict):
        raise ValueError("faces.json is missing samples or summary.")
    if "summary" in data and "has_faces" not in summary:
        raise ValueError("faces.json summary is missing has_faces.")
    return data


def load_faces_document(path):
    path = Path(path).expanduser()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"faces.json is not valid JSON: {path}: {exc}") from exc
    return validate_faces_document(data)


def face_samples(data):
    """Return flattened (time, face) pairs from faces.json."""
    pairs = []
    for sample in data.get("samples", []):
        if not isinstance(sample, dict):
            continue
        time = sample.get("time")
        if not is_number(time):
            continue
        for face in sample.get("faces", []):
            if isinstance(face, dict) and all(is_number(face.get(k)) for k in ("x", "y", "w", "h")):
                pairs.append((float(time), face))
    return pairs


def face_core(face):
    """Return the detected face rectangle (without heuristic expansion)."""
    return {key: float(face[key]) for key in ("x", "y", "w", "h")}


def face_protected(face):
    """Return the heuristic protected rectangle used for overlay collisions."""
    nested = face.get("protected")
    if isinstance(nested, dict) and all(is_number(nested.get(k)) for k in ("x", "y", "w", "h")):
        return {key: float(nested[key]) for key in ("x", "y", "w", "h")}
    return face_core(face)


def _even_window(x, y, w, h, width, height):
    """Clamp a crop window to the source and snap dimensions/offsets to even pixels."""
    max_w = int(math.floor(width / 2.0) * 2)
    max_h = int(math.floor(height / 2.0) * 2)
    iw = min(max_w, max(2, int(round(w / 2.0)) * 2))
    ih = min(max_h, max(2, int(round(h / 2.0)) * 2))
    ix = int(math.floor(x / 2.0) * 2)
    iy = int(math.floor(y / 2.0) * 2)
    ix = max(0, min(ix, max_w - iw))
    iy = max(0, min(iy, max_h - ih))
    return {"x": ix, "y": iy, "w": iw, "h": ih}


def center_crop_window(width, height):
    """The existing cover-and-center 9:16 crop window in source pixels."""
    width, height = float(width), float(height)
    if width * 16.0 > height * 9.0:
        ch = height
        cw = height * 9.0 / 16.0
        cx = (width - cw) / 2.0
        cy = 0.0
    else:
        cw = width
        ch = width * 16.0 / 9.0
        cx = 0.0
        cy = (height - ch) / 2.0
    return {"x": cx, "y": cy, "w": cw, "h": ch}


def subject_envelope(samples_source, width, height, heuristic=None):
    """Union of heuristic protected boxes for the primary (largest) face per sample."""
    hcfg = dict(DEFAULT_HEURISTIC)
    if heuristic:
        hcfg.update(heuristic)
    boxes = []
    for entry in samples_source:
        faces = entry.get("faces", [])
        if not faces:
            continue
        primary = max(faces, key=lambda f: (float(f["w"]) * float(f["h"]), -float(f["x"]), -float(f["y"])))
        x, y, w, h = (float(primary[k]) for k in ("x", "y", "w", "h"))
        left = max(0.0, x - hcfg["sides"] * w)
        top = max(0.0, y - hcfg["top"] * h)
        right = min(float(width), x + w + hcfg["sides"] * w)
        bottom = min(float(height), y + h + hcfg["bottom"] * h)
        boxes.append({"x": left, "y": top, "w": max(0.0, right - left), "h": max(0.0, bottom - top)})
    if not boxes:
        return None
    left = min(b["x"] for b in boxes)
    top = min(b["y"] for b in boxes)
    right = max(b["x"] + b["w"] for b in boxes)
    bottom = max(b["y"] + b["h"] for b in boxes)
    return {"x": left, "y": top, "w": right - left, "h": bottom - top}


def compute_auto_crop(width, height, samples_source, heuristic=None):
    """Compute a static 9:16 crop window that protects the primary subject.

    Returns {"crop": {x,y,w,h}, "used_fallback": bool, "warnings": [...]}.
    Horizontal slack is used to center on the subject; vertical slack (tall
    portrait sources) places the protected box with a little extra headroom.
    """
    width, height = int(width), int(height)
    base = center_crop_window(width, height)
    env = subject_envelope(samples_source, width, height, heuristic=heuristic)
    warnings = []
    if env is None:
        return {
            "crop": _even_window(base["x"], base["y"], base["w"], base["h"], width, height),
            "used_fallback": True,
            "warnings": ["No subject boxes found; used center crop."],
            "envelope": None,
        }
    cw, ch = base["w"], base["h"]
    left, top = env["x"], env["y"]
    right, bottom = env["x"] + env["w"], env["y"] + env["h"]
    env_w, env_h = env["w"], env["h"]

    if cw < width - 1e-6:
        if env_w > cw + 1e-6:
            warnings.append("Protected subject box is wider than the crop; centered on the subject.")
        x = (left + right) / 2.0 - cw / 2.0
        x = min(max(x, 0.0), width - cw)
    else:
        x = 0.0
        if env_w > cw + 1e-6:
            warnings.append("Protected subject box is wider than the crop.")

    if ch < height - 1e-6:
        low = max(0.0, bottom - ch)
        high = min(height - ch, top)
        if low <= high + 1e-6:
            extra_headroom = min(0.08 * ch, max(0.0, ch - env_h))
            y = top - extra_headroom
            y = min(max(y, low), high)
        else:
            warnings.append("Protected subject box is taller than the crop; centered on the subject.")
            y = (top + bottom) / 2.0 - ch / 2.0
            y = min(max(y, 0.0), height - ch)
    else:
        y = 0.0
        if top < -1e-6 or bottom > height + 1e-6:
            warnings.append("Source has no vertical slack and the protected box reaches the frame edge.")

    crop = _even_window(x, y, cw, ch, width, height)
    if not (crop["x"] <= left + 1e-6 and crop["x"] + crop["w"] >= right - 1e-6 and
            crop["y"] <= top + 1e-6 and crop["y"] + crop["h"] >= bottom - 1e-6):
        warnings.append("Protected subject box does not fit fully inside the static crop window.")
    return {"crop": crop, "used_fallback": False, "warnings": warnings, "envelope": env}


def detection_times(duration, fps):
    """Deterministic frame sample times capped to avoid slow preparation."""
    if not is_number(fps) or fps <= 0 or fps > MAX_FACE_FPS:
        raise ValueError(f"Face sampling fps must be a finite number in (0, {MAX_FACE_FPS}].")
    duration = float(duration)
    if duration <= 0:
        return [], fps
    effective = float(fps)
    warnings = []
    if duration * effective > MAX_FACE_SAMPLES:
        effective = MAX_FACE_SAMPLES / duration
        warnings.append(
            f"Face sampling capped at {MAX_FACE_SAMPLES} frames (~{effective:.2f} fps)."
        )
    count = max(1, min(MAX_FACE_SAMPLES, int(math.ceil(duration * effective))))
    times = []
    for index in range(count):
        time = min(index / effective, max(0.0, duration - 1e-3))
        if not times or time > times[-1] + 1e-6:
            times.append(round(time, 4))
    return times, effective, warnings


def _opencv_detect_frames(video_path, fps, duration, work_parent=None):
    """Extract frames with FFmpeg and run optional OpenCV Haar detection."""
    times, effective, warnings = detection_times(duration, fps)
    try:
        import cv2  # optional dependency, lazy import
    except Exception as exc:
        raise RuntimeError("OpenCV (cv2) is not available for automatic face detection.") from exc
    cascade_path = os.path.join(getattr(cv2, "data", None).haarcascades if getattr(cv2, "data", None) else "", "haarcascade_frontalface_default.xml")
    if not cascade_path or not os.path.isfile(cascade_path):
        raise RuntimeError("OpenCV Haar face classifier data is not available.")
    classifier = cv2.CascadeClassifier(cascade_path)
    if classifier.empty():
        raise RuntimeError("OpenCV could not load the Haar face classifier.")
    temp_dir = tempfile.mkdtemp(prefix="reel-faces-", dir=work_parent)
    try:
        pattern = os.path.join(temp_dir, "frame_%06d.jpg")
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video_path,
             "-vf", f"fps={effective:.6f}", "-q:v", "2", pattern],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg frame sampling failed for face detection:\n{proc.stderr}")
        files = sorted(Path(temp_dir).glob("frame_*.jpg"))
        samples = []
        for index, frame_path in enumerate(files):
            time = times[index] if index < len(times) else min(index / effective, max(0.0, duration - 1e-3))
            image = cv2.imread(str(frame_path))
            if image is None:
                continue
            frame_h, frame_w = image.shape[:2]
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            min_side = max(24, min(frame_w, frame_h) // 20)
            boxes = classifier.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side)
            )
            faces = []
            for (x, y, w, h) in (boxes if len(boxes) else []):
                faces.append({
                    "x": float(x) / frame_w,
                    "y": float(y) / frame_h,
                    "w": float(w) / frame_w,
                    "h": float(h) / frame_h,
                })
            samples.append({"time": round(time, 4), "faces": faces, "frame_size": (frame_w, frame_h)})
        return samples, "opencv", warnings
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def detect_faces_in_video(video_path, fps=1.0, duration=None, work_parent=None):
    """Detect faces in a source video (optional OpenCV). Returns normalized samples."""
    if duration is None:
        raise ValueError("duration is required for face detection.")
    raw, detector, warnings = _opencv_detect_frames(video_path, fps, duration, work_parent=work_parent)
    clean = [{"time": item["time"], "faces": item["faces"]} for item in raw]
    return clean, detector, warnings


def write_json_atomic(path, data):
    """Write JSON atomically (temp file in the same directory then os.replace)."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), prefix=".tmp-", suffix=".json", delete=False
    )
    temp_name = handle.name
    try:
        with handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
