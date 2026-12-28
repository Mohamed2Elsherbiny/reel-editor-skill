"""Reference edit-plan generator for the spoken fixture.

Run from the repository root after build_fixture.py:
    python evals/reference_plan.py --fixture evals/fixtures/spoken_tips.json \\
        --metadata evals/.runs/fixture/fixture.json --out evals/.runs/reference-plan.json
"""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILL_SCRIPTS = ROOT / ".agents/skills/reel-editor/scripts"
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))

import plan_model
import transcript as transcript_mod

POP_DURATION = plan_model.POP_DURATION


def build_reference_plan(fixture, metadata, transcript=None):
    """Build the golden edit plan from fixture structure and synthesized timings."""
    duration = round(float(metadata["duration"]), 3)
    if transcript is None:
        transcript, findings = transcript_mod.load_transcript(
            metadata["transcript_txt"], duration=duration
        )
        errors = [item for item in findings if item["severity"] == "error"]
        if transcript is None or errors:
            details = "; ".join(item["message"] for item in errors[:3]) or "unreadable transcript"
            raise ValueError(f"Fixture transcript is invalid: {details}")
    phrase_by_id = {entry["id"]: entry for entry in metadata["phrases"]}
    ref = fixture["reference"]

    hook_phrase = phrase_by_id["hook"]
    tip_entries = [phrase_by_id[item["phrase"]] for item in ref["list"]["items"]]
    close_phrase = phrase_by_id["close"]
    # Chapters are contiguous and cover [0, duration].
    hook_duration = round(tip_entries[0]["start"], 3)
    list_start = round(tip_entries[0]["start"], 3)
    list_duration = round(close_phrase["start"] - list_start, 3)
    close_start = round(close_phrase["start"], 3)
    close_duration = round(duration - close_start, 3)
    if min(hook_duration, list_duration, close_duration) <= 0:
        raise ValueError("Fixture phrase timings do not leave positive chapter durations.")

    hook_cfg = ref["hook"]
    hook_chapter = {
        "id": hook_cfg["id"],
        "kind": "hook",
        "start": 0.0,
        "duration": hook_duration,
        "title": hook_cfg["title"],
    }
    if hook_cfg.get("accent"):
        hook_chapter["accent"] = hook_cfg["accent"]
    if hook_cfg.get("stickers"):
        hook_chapter["stickers"] = [dict(sticker) for sticker in hook_cfg["stickers"]]

    list_cfg = ref["list"]
    items = []
    for item_cfg, entry in zip(list_cfg["items"], tip_entries):
        item = {
            "text": item_cfg["text"],
            "at": round(max(0.0, entry["start"] - list_start + 0.05), 3),
        }
        if item_cfg.get("highlight"):
            item["highlight"] = item_cfg["highlight"]
        items.append(item)
    list_chapter = {
        "id": list_cfg["id"],
        "kind": "list",
        "start": list_start,
        "duration": list_duration,
        "heading": list_cfg["heading"],
        "heading_at": 0.0,
        "items": items,
    }
    if list_cfg.get("accent"):
        list_chapter["accent"] = list_cfg["accent"]

    close_cfg = ref["close"]
    close_chapter = {
        "id": close_cfg["id"],
        "kind": "card",
        "start": close_start,
        "duration": close_duration,
        "heading": close_cfg["heading"],
        "heading_at": 0.0,
        "card": dict(close_cfg["card"]),
    }
    if close_cfg.get("accent"):
        close_chapter["accent"] = close_cfg["accent"]

    captions = transcript_mod.build_captions_from_transcript(transcript)
    # Clamp caption ends to the measured duration for rounding safety.
    for caption in captions:
        caption["start"] = round(max(0.0, min(caption["start"], duration)), 3)
        caption["end"] = round(max(caption["start"] + 0.001, min(caption["end"], duration)), 3)

    zooms = []
    zoom_cfg = ref.get("zoom")
    if zoom_cfg:
        entry = phrase_by_id[zoom_cfg["phrase"]]
        start = round(max(0.0, entry["start"] + float(zoom_cfg.get("start_offset", 0.05))), 3)
        end = round(min(duration, entry["end"] - float(zoom_cfg.get("end_margin", 0.05))), 3)
        if end <= start + 0.05:
            end = round(min(duration, start + 0.2), 3)
        zooms.append({"start": start, "end": end, "scale": float(zoom_cfg.get("scale", 1.04))})

    plan = {
        "version": 1,
        "duration": duration,
        "chapters": [hook_chapter, list_chapter, close_chapter],
        "captions": captions,
        "zooms": zooms,
    }
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the reference plan for a built fixture.")
    parser.add_argument("--fixture", default=str(ROOT / "evals/fixtures/spoken_tips.json"))
    parser.add_argument("--metadata", required=True, help="fixture.json written by build_fixture.py")
    parser.add_argument("--out", required=True, help="Output edit-plan.json path.")
    args = parser.parse_args(argv)
    try:
        fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        metadata = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
        plan = build_reference_plan(fixture, metadata)
        errors = [f for f in plan_model.validate_plan(plan) if f["severity"] == "error"]
        if errors:
            raise ValueError("Reference plan failed validation: "
                             + "; ".join(item["message"] for item in errors[:3]))
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"plan_path": str(out), "chapters": len(plan["chapters"]),
                      "captions": len(plan["captions"]), "zooms": len(plan["zooms"])}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
