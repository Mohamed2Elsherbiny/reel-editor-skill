"""Build the deterministic spoken fixture with espeak-ng and FFmpeg.

Run from the repository root:
    python evals/build_fixture.py --fixture evals/fixtures/spoken_tips.json --out evals/.runs/fixture
"""

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def require_tools():
    missing = [tool for tool in ("ffmpeg", "ffprobe", "espeak-ng") if not shutil.which(tool)]
    if missing:
        raise RuntimeError(
            "Missing eval fixture tool(s): " + ", ".join(missing)
            + ". Install FFmpeg/FFprobe and espeak-ng (Linux: sudo apt-get install espeak-ng ffmpeg)."
        )


def run(cmd, cwd=None):
    proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(str(c) for c in cmd)}\n{proc.stderr[-2000:]}"
        )
    return proc


def probe_duration(path):
    proc = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    return float(proc.stdout.strip())


def load_fixture(path):
    path = Path(path).expanduser().resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Fixture definition must be a version 1 JSON object.")
    for key in ("id", "phrases", "reference", "video"):
        if key not in data:
            raise ValueError(f"Fixture definition is missing {key!r}.")
    if not isinstance(data["phrases"], list) or not data["phrases"]:
        raise ValueError("Fixture requires a non-empty phrases list.")
    ids = [phrase.get("id") for phrase in data["phrases"]]
    if len(set(ids)) != len(ids) or any(not isinstance(item, str) or not item for item in ids):
        raise ValueError("Fixture phrase ids must be unique non-empty strings.")
    return data


def _silence_wav(path, seconds, sample_rate):
    run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        f"anullsrc=r={sample_rate}:cl=mono", "-t", f"{max(0.001, seconds):.6f}",
        "-c:a", "pcm_s16le", str(path),
    ])


def build_fixture(fixture, out_dir):
    """Synthesize speech/video/transcript/face boxes into a fresh out_dir."""
    require_tools()
    out = Path(out_dir).expanduser().resolve()
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Fixture output directory must be empty or new: {out}")
    out.mkdir(parents=True, exist_ok=True)
    voice = fixture.get("voice", "en-us")
    speed = str(fixture.get("speed_wpm", 160))
    sample_rate = int(fixture.get("audio_sample_rate", 22050))
    leading = float(fixture.get("leading_silence", 0.25))
    gap = float(fixture.get("gap_seconds", 0.3))
    tail = float(fixture.get("tail_silence", 2.4))

    with tempfile.TemporaryDirectory(prefix="fixture-tts-") as temp:
        work = Path(temp)
        wavs = []
        silence_index = 0

        def add_silence(seconds):
            nonlocal silence_index
            silence_index += 1
            path = work / f"silence-{silence_index:02d}.wav"
            _silence_wav(path, seconds, sample_rate)
            wavs.append(path)

        add_silence(leading)
        phrase_entries = []
        cursor = leading
        for index, phrase in enumerate(fixture["phrases"]):
            path = work / f"phrase-{index:02d}.wav"
            run(["espeak-ng", "-v", voice, "-s", speed, "-w", str(path), phrase["text"]])
            duration = probe_duration(path)
            if not math.isfinite(duration) or duration <= 0:
                raise RuntimeError(f"espeak-ng produced an invalid duration for phrase {phrase['id']!r}.")
            wavs.append(path)
            start, end = cursor, cursor + duration
            phrase_entries.append({
                "id": phrase["id"], "text": phrase["text"],
                "start": round(start, 3), "end": round(end, 3),
                "duration": round(duration, 3),
            })
            cursor = end
            if index < len(fixture["phrases"]) - 1:
                add_silence(gap)
                cursor += gap
        add_silence(tail)
        cursor += tail

        concat_list = work / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{path.as_posix()}'" for path in wavs) + "\n",
            encoding="utf-8",
        )
        audio_wav = work / "audio.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(concat_list), "-c:a", "pcm_s16le", str(audio_wav)])
        audio_duration = probe_duration(audio_wav)
        # Keep metadata consistent with the assembled audio file.
        scale = audio_duration / cursor if cursor > 0 else 1.0
        if abs(scale - 1.0) > 1e-3:
            for entry in phrase_entries:
                entry["start"] = round(entry["start"] * scale, 3)
                entry["end"] = round(entry["end"] * scale, 3)
                entry["duration"] = round(entry["duration"] * scale, 3)

        video = fixture["video"]
        width, height, fps = int(video["width"]), int(video["height"]), int(video.get("fps", 30))
        box = video.get("subject_box")
        vf = f"drawbox=x={int(box['x'])}:y={int(box['y'])}:w={int(box['w'])}:h={int(box['h'])}:" \
             f"color={video.get('subject_color', '0x8aa0b5')}:t=fill" if box else "null"
        source = out / "source.mp4"
        run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c={video.get('background', '0x24364b')}:s={width}x{height}:r={fps}",
            "-i", str(audio_wav),
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
            "-movflags", "+faststart", str(source),
        ])
    duration = round(probe_duration(source), 3)
    if phrase_entries and phrase_entries[-1]["end"] > duration:
        # Rounding/normalization can shave a few milliseconds; clamp phrase ends.
        clamp = duration - 0.01
        for entry in phrase_entries:
            entry["start"] = round(min(entry["start"], max(0.0, clamp)), 3)
            entry["end"] = round(min(entry["end"], duration), 3)

    transcript_path = out / "transcript.txt"
    lines = ["start - end  text"]
    for entry in phrase_entries:
        lines.append(f"{entry['start']:.3f} - {entry['end']:.3f}  {entry['text']}")
    transcript_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    face_boxes_path = None
    if box:
        samples = []
        sample_count = max(1, int(math.ceil(duration / 0.5)) + 1)
        for index in range(sample_count):
            time = min(duration - 0.001, index * 0.5)
            if samples and time <= samples[-1]["time"] + 1e-6:
                break
            samples.append({
                "time": round(max(0.0, time), 3),
                "faces": [{
                    "x": round(box["x"] / width, 6),
                    "y": round(box["y"] / height, 6),
                    "w": round(box["w"] / width, 6),
                    "h": round(box["h"] / height, 6),
                    "confidence": 1.0,
                }],
            })
        face_boxes_path = out / "face_boxes.json"
        face_boxes_path.write_text(json.dumps({
            "version": 1,
            "coordinate_space": "normalized",
            "samples": samples,
        }, indent=2) + "\n", encoding="utf-8")

    metadata = {
        "fixture_id": fixture["id"],
        "source_mp4": str(source),
        "transcript_txt": str(transcript_path),
        "face_boxes_json": str(face_boxes_path) if face_boxes_path else None,
        "duration": duration,
        "phrases": phrase_entries,
        "video": {"width": width, "height": height, "fps": fps},
    }
    (out / "fixture.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the synthetic spoken eval fixture.")
    parser.add_argument("--fixture", default=str(ROOT / "evals/fixtures/spoken_tips.json"))
    parser.add_argument("--out", required=True, help="Fresh output directory for fixture files.")
    args = parser.parse_args(argv)
    try:
        fixture = load_fixture(args.fixture)
        metadata = build_fixture(fixture, args.out)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
