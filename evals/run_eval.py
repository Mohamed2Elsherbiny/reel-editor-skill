"""Reproducible spoken-edit eval harness.

Builds the synthetic fixture, runs prep -> compile -> audit on a reference edit
plan (or a supplied candidate plan), and scores caption fidelity, caption
timing, motion/pacing, and quality gates. Writes eval-report.json and
eval-report.md. Uses FFmpeg, FFprobe, and espeak-ng; no network or paid APIs.

    python evals/run_eval.py --out evals/.runs/spoken-tips
    python evals/run_eval.py --out evals/.runs/candidate --candidate-plan path/to/edit-plan.json
"""

import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
import sys

EVALS_DIR = Path(__file__).resolve().parent
ROOT = EVALS_DIR.parent
SKILL_SCRIPTS = ROOT / ".agents/skills/reel-editor/scripts"
for path in (str(EVALS_DIR), str(SKILL_SCRIPTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import audit as audit_mod
import build_fixture
import compiler as compiler_mod
import framing
import plan_model
import reference_plan
import reel
import transcript as transcript_mod

TOL_TIMING = transcript_mod.TOL_TRANSCRIPT
PACING_LIMIT_S = 4.0


def _gate(ok, detail=""):
    return {"ok": bool(ok), "detail": str(detail)}


def _edit_distance(a, b):
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            cost = 0 if left == right else 1
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1]


def _words_from_captions(captions):
    words = []
    for beat in captions or []:
        if isinstance(beat, dict):
            words.extend(transcript_mod.normalize_tokens(beat.get("text", "")))
    return words


def _transcript_words(transcript):
    words = []
    if transcript["kind"] == "words":
        for entry in transcript["words"]:
            words.extend(transcript_mod.normalize_tokens(entry.get("text", "")))
    else:
        for entry in transcript["phrases"]:
            words.extend(transcript_mod.normalize_tokens(entry.get("text", "")))
    return words


def _motion_metrics(plan, duration):
    events = [0.0, float(duration)]
    reveal_count = 0
    chapters = plan.get("chapters") if isinstance(plan.get("chapters"), list) else []
    for chapter in chapters:
        if not isinstance(chapter, dict) or not plan_model.is_number(chapter.get("start")):
            continue
        start = float(chapter["start"])
        events.append(start)
        reveal_count += 1
        reveals = plan_model.plan_chapter_reveals(chapter)
        for reveal in reveals:
            if plan_model.is_number(reveal):
                events.append(start + float(reveal))
                if float(reveal) > 1e-6:
                    reveal_count += 1
    for beat in plan.get("captions") or []:
        if isinstance(beat, dict) and plan_model.is_number(beat.get("start")):
            events.append(float(beat["start"]))
    zooms = []
    for zoom in plan.get("zooms") or []:
        if isinstance(zoom, dict) and plan_model.is_number(zoom.get("start")):
            events.append(float(zoom["start"]))
            if plan_model.is_number(zoom.get("end")):
                events.append(float(zoom["end"]))
            zooms.append(zoom)
    clipped = sorted({round(min(max(value, 0.0), float(duration)), 3)
                      for value in events if plan_model.is_number(value)})
    gaps = [clipped[i + 1] - clipped[i] for i in range(len(clipped) - 1)] or [float(duration)]
    max_gap = max(gaps)
    if max_gap <= PACING_LIMIT_S + 1e-9:
        pacing = 1.0
    else:
        pacing = max(0.0, 1.0 - (max_gap - PACING_LIMIT_S) / PACING_LIMIT_S)
    motion_score = (0.5 * pacing
                    + 0.25 * min(1.0, reveal_count / 4.0)
                    + 0.25 * min(1.0, len(zooms) / 1.0))
    return {
        "motion_score": round(motion_score, 4),
        "motion_pacing": round(pacing, 4),
        "max_static_hold_s": round(max_gap, 3),
        "motion_reveal_count": reveal_count,
        "zoom_count": len(zooms),
    }


def _zoom_style_ok(plan, duration):
    for zoom in plan.get("zooms") or []:
        if not isinstance(zoom, dict):
            return False, "zoom entry is not an object"
        start, scale = zoom.get("start"), zoom.get("scale")
        if not (plan_model.is_number(start) and start >= 0):
            return False, "zoom start must be non-negative"
        if not (plan_model.is_number(scale) and 1.0 < float(scale) <= framing.STYLE_MAX_ZOOM + 1e-9):
            return False, f"zoom scale {scale!r} is outside (1.0, {framing.STYLE_MAX_ZOOM}]"
        if start + plan_model.RETURN_DURATION > duration + plan_model.TOL_EDGE:
            return False, "zoom does not leave room for its return transition"
        if "end" in zoom and zoom.get("end") is not None:
            end = zoom.get("end")
            if not plan_model.is_number(end) or end <= start:
                return False, "zoom end must be after start"
            if end > duration + plan_model.TOL_EDGE:
                return False, "zoom extends beyond the video"
            if end < duration - plan_model.TOL_EDGE and \
                    end + plan_model.RETURN_DURATION > duration + plan_model.TOL_EDGE:
                return False, "zoom return transition runs past the video"
    starts = sorted(float(zoom["start"]) for zoom in plan.get("zooms") or []
                    if isinstance(zoom, dict) and plan_model.is_number(zoom.get("start")))
    busy_until = None
    ordered = sorted((zoom for zoom in plan.get("zooms") or [] if isinstance(zoom, dict)),
                     key=lambda item: float(item.get("start", 0)))
    for zoom in ordered:
        if not plan_model.is_number(zoom.get("start")):
            continue
        start = float(zoom["start"])
        if busy_until is not None and start < busy_until - 1e-6:
            return False, "zooms overlap including return transitions"
        end = zoom.get("end")
        if plan_model.is_number(end) and float(end) < duration - plan_model.TOL_EDGE:
            busy_until = float(end) + plan_model.RETURN_DURATION
        else:
            busy_until = duration
    return True, ""


def _timeline_ok(plan, duration):
    chapters = plan.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        return False, "plan has no chapters"
    cursor = 0.0
    for index, chapter in enumerate(chapters):
        if not isinstance(chapter, dict):
            return False, f"chapter {index} is not an object"
        start, length = chapter.get("start"), chapter.get("duration")
        if not (plan_model.is_number(start) and plan_model.is_number(length) and length > 0):
            return False, f"chapter {index} has invalid timing"
        if abs(float(start) - cursor) > plan_model.TOL_EDGE:
            return False, f"chapter {chapter.get('id', index)!r} leaves a gap or overlap at {cursor}s"
        cursor = float(start) + float(length)
    if abs(cursor - float(duration)) > plan_model.TOL_EDGE:
        return False, f"chapters end at {cursor}s, not {duration}s"
    return True, ""


def evaluate_plan(candidate, reference, transcript, duration):
    """Pure metric computation used by both the runner and negative-control tests."""
    duration = float(duration)
    ref_words = _transcript_words(transcript)
    cand_words = _words_from_captions(candidate.get("captions"))
    distance = _edit_distance(cand_words, ref_words)
    word_error_rate = round(distance / max(1, len(ref_words)), 4)
    caption_fidelity = round(max(0.0, 1.0 - word_error_rate), 4)

    ref_beats = reference.get("captions") if isinstance(reference.get("captions"), list) else []
    cand_beats = candidate.get("captions") if isinstance(candidate.get("captions"), list) else []
    beat_count = max(len(ref_beats), len(cand_beats), 1)
    matches = 0
    timing_errors = []
    for index in range(min(len(ref_beats), len(cand_beats))):
        ref_beat, cand_beat = ref_beats[index], cand_beats[index]
        if not isinstance(ref_beat, dict) or not isinstance(cand_beat, dict):
            continue
        try:
            start = float(cand_beat["start"])
            end = float(cand_beat["end"])
            ref_start = float(ref_beat["start"])
            ref_end = float(ref_beat["end"])
        except (KeyError, TypeError, ValueError):
            continue
        start_error, end_error = abs(start - ref_start), abs(end - ref_end)
        timing_errors.append((start_error + end_error) / 2.0)
        text_same = transcript_mod.normalize_tokens(cand_beat.get("text", "")) == \
            transcript_mod.normalize_tokens(ref_beat.get("text", ""))
        if text_same and start_error <= TOL_TIMING + 1e-9 and end_error <= TOL_TIMING + 1e-9:
            matches += 1
    if timing_errors:
        timing_mae = sum(timing_errors) / len(timing_errors)
    else:
        timing_mae = duration if beat_count else 0.0
    timing_match = matches / beat_count
    timing_score = timing_match * max(0.0, 1.0 - max(0.0, timing_mae - TOL_TIMING) / TOL_TIMING)

    motion = _motion_metrics(candidate, duration)
    word_counts_ok = bool(cand_beats) and all(
        isinstance(beat, dict) and 1 <= len(str(beat.get("text", "")).split()) <= 4
        for beat in cand_beats
    )
    closing_hold = plan_model.plan_closing_hold(candidate)
    closing_hold_ok = (closing_hold is not None
                       and (duration < 2.0 - 1e-9 or closing_hold >= 2.0 - plan_model.TOL_EDGE))
    zoom_ok, zoom_detail = _zoom_style_ok(candidate, duration)
    timeline_ok, timeline_detail = _timeline_ok(candidate, duration)
    metrics = {
        "caption_fidelity": caption_fidelity,
        "word_error_rate": word_error_rate,
        "caption_timing_match": round(timing_match, 4),
        "caption_timing_mae_s": round(timing_mae, 4),
        "overall_score": round(0.4 * caption_fidelity + 0.3 * max(0.0, timing_score)
                               + 0.3 * motion["motion_score"], 4),
        **motion,
        "caption_count": len(cand_beats),
        "closing_hold_s": round(float(closing_hold), 3) if closing_hold is not None else None,
    }
    gates = {
        "captions_present": _gate(bool(cand_beats), f"{len(cand_beats)} caption beat(s)"),
        "caption_fidelity_ok": _gate(caption_fidelity >= 0.98,
                                     f"fidelity {caption_fidelity:.3f} (min 0.98)"),
        "caption_timing_ok": _gate(timing_match >= 0.98 and timing_mae <= TOL_TIMING,
                                   f"match {timing_match:.3f}, MAE {timing_mae:.3f}s "
                                   f"(tolerance {TOL_TIMING}s)"),
        "caption_length_ok": _gate(word_counts_ok, "1-4 words per beat"),
        "motion_cues_ok": _gate(motion["motion_score"] >= 0.85,
                                 f"motion score {motion['motion_score']:.3f} (min 0.85), "
                                 f"max hold {motion['max_static_hold_s']}s"),
        "closing_hold_ok": _gate(closing_hold_ok,
                                  f"closing hold {metrics['closing_hold_s']}s (min 2.0s when duration>=2s)"),
        "zoom_style_ok": _gate(zoom_ok, zoom_detail or "zoom limits and transitions valid"),
        "chapter_timeline_ok": _gate(timeline_ok, timeline_detail or "chapters cover the video"),
    }
    return metrics, gates


class _NullProgress:
    def stage(self, message):
        pass


def render_markdown(report):
    lines = [
        f"# Spoken edit eval: {report['fixture_id']}",
        "",
        f"- **OK:** {'yes' if report['ok'] else 'no'}",
        f"- **Candidate:** `{report['candidate']}`",
        f"- **Duration:** {report['duration']}s",
        f"- **Overall score:** {report['metrics']['overall_score']}",
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
    ]
    for key, value in report["metrics"].items():
        lines.append(f"| {key} | {value} |")
    lines.extend(["", "## Quality gates", "", "| Gate | OK | Detail |", "| --- | --- | --- |"])
    for name, gate in report["gates"].items():
        detail = str(gate.get("detail", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {name} | {'yes' if gate['ok'] else 'no'} | {detail} |")
    lines.extend(["", "## Findings"])
    if report.get("plan_errors"):
        for item in report["plan_errors"][:10]:
            lines.append(f"- plan error `{item.get('code')}`: {item.get('message')}")
    if report.get("pipeline_errors"):
        for item in report["pipeline_errors"]:
            lines.append(f"- pipeline: {item}")
    if not report.get("plan_errors") and not report.get("pipeline_errors"):
        lines.append("- none")
    lines.extend([
        "",
        "## Artifacts",
        "",
        f"- Work directory kept: {'yes' if report.get('work_dir') else 'no (temporary preview removed)'}",
        f"- Full structured report: `{report['report_paths']['json']}`",
        f"- Fixture files: `{report['artifacts']['fixture_dir']}`",
        "",
    ])
    return "\n".join(lines)


def run_eval(fixture_path=None, out_dir=None, candidate_plan_path=None, keep_work=False):
    fixture_path = Path(fixture_path or EVALS_DIR / "fixtures" / "spoken_tips.json").expanduser().resolve()
    out = Path(out_dir or (EVALS_DIR / ".runs" / "spoken-tips")).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    fixture_out = out / "fixture"
    work = out / "work"
    if work.exists() and any(work.iterdir()):
        raise FileExistsError(f"Eval work directory already exists and is not empty: {work}")
    fixture = build_fixture.load_fixture(fixture_path)
    metadata = build_fixture.build_fixture(fixture, fixture_out)

    with contextlib.redirect_stdout(io.StringIO()):
        reel._prepare(metadata["source_mp4"], str(work), False, _NullProgress(),
                      framing="center", face_boxes=metadata.get("face_boxes_json"))
    prep = json.loads((work / "prep.json").read_text(encoding="utf-8"))
    duration = round(float(prep["duration"]), 3)
    eval_metadata = dict(metadata)
    eval_metadata["duration"] = duration
    loaded_transcript, transcript_findings = transcript_mod.load_transcript(
        metadata["transcript_txt"], duration=duration
    )
    transcript_errors = [f for f in transcript_findings if f["severity"] == "error"]
    if loaded_transcript is None or transcript_errors:
        raise ValueError("Fixture transcript failed validation: "
                         + "; ".join(f["message"] for f in transcript_errors[:3]))
    reference = reference_plan.build_reference_plan(fixture, eval_metadata, transcript=loaded_transcript)

    pipeline_errors = []
    candidate_label = "reference"
    if candidate_plan_path:
        candidate_label = str(Path(candidate_plan_path).expanduser().resolve())
        try:
            candidate = json.loads(Path(candidate_plan_path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Candidate plan is unreadable: {exc}") from exc
    else:
        candidate = json.loads(json.dumps(reference))
    (work / "edit-plan.json").write_text(json.dumps(candidate, indent=2) + "\n", encoding="utf-8")

    safe_zoom_max = None
    faces_path = work / "faces.json"
    if faces_path.is_file():
        try:
            faces_doc = framing.load_faces_document(faces_path)
            if faces_doc.get("summary", {}).get("has_faces"):
                safe_zoom_max = faces_doc["summary"].get("safe_zoom_max")
        except ValueError as exc:
            pipeline_errors.append(f"faces.json invalid: {exc}")
    plan_findings = plan_model.validate_plan(
        candidate, prep_duration=duration, assets_dir=work / "hf_app" / "assets",
        safe_zoom_max=safe_zoom_max,
    )
    plan_errors = [item for item in plan_findings if item["severity"] == "error"]
    plan_warnings = [item for item in plan_findings if item["severity"] == "warning"]

    compile_ok = False
    compile_report = None
    try:
        compile_report, _ = compiler_mod.compile_project(work)
        compile_ok = bool(compile_report.get("ok"))
        if not compile_ok:
            pipeline_errors.append("compile report was not ok")
    except Exception as exc:
        pipeline_errors.append(f"compile failed: {exc}")

    audit_report = None
    audit_ok = False
    try:
        audit_report, _ = audit_mod.audit_project(work, transcript_path=metadata["transcript_txt"])
        audit_ok = bool(audit_report.get("ok"))
    except Exception as exc:
        pipeline_errors.append(f"audit failed: {exc}")
    geometry = (audit_report or {}).get("geometry") or {
        "checked": False, "errors": 0, "warnings": 0, "findings": []
    }

    metrics, gates = evaluate_plan(candidate, reference, loaded_transcript, duration)
    gates["plan_validation_ok"] = _gate(not plan_errors,
                                        f"{len(plan_errors)} plan error(s), {len(plan_warnings)} warning(s)")
    gates["compile_ok"] = _gate(compile_ok, "compile succeeded" if compile_ok else
                                "; ".join(pipeline_errors[-1:]) or "compile failed")
    gates["audit_ok"] = _gate(audit_ok, f"{audit_report['counts']['errors'] if audit_report else '?'} "
                                        f"audit error(s)")
    if fixture.get("video", {}).get("subject_box"):
        gates["geometry_ok"] = _gate(
            bool(geometry.get("checked")) and geometry.get("errors", 0) == 0,
            f"checked={bool(geometry.get('checked'))}, geometry errors={geometry.get('errors', 0)}, "
            f"warnings={geometry.get('warnings', 0)}",
        )
    # Pipeline failures always fail the report even if pure plan scores are high.
    ok = all(gate["ok"] for gate in gates.values())
    report = {
        "version": 1,
        "fixture_id": fixture["id"],
        "ok": ok,
        "candidate": candidate_label,
        "duration": duration,
        "metrics": metrics,
        "gates": gates,
        "plan_errors": plan_errors,
        "plan_warnings": plan_warnings,
        "pipeline_errors": pipeline_errors,
        "audit": {
            "ok": audit_ok,
            "counts": (audit_report or {}).get("counts"),
            "geometry": {
                "checked": geometry.get("checked", False),
                "source": geometry.get("source", "none"),
                "errors": geometry.get("errors", 0),
                "warnings": geometry.get("warnings", 0),
                "findings": geometry.get("findings", []),
            },
        },
        "artifacts": {
            "fixture_dir": str(fixture_out),
            "source_mp4": metadata["source_mp4"],
            "transcript": metadata["transcript_txt"],
            "face_boxes": metadata.get("face_boxes_json"),
        },
        "work_dir": str(work) if keep_work else None,
    }
    report_path = out / "eval-report.json"
    markdown_path = out / "eval-report.md"
    report["report_paths"] = {"json": str(report_path), "markdown": str(markdown_path)}
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    if not keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the reproducible spoken-edit eval.")
    parser.add_argument("--fixture", default=str(EVALS_DIR / "fixtures" / "spoken_tips.json"))
    parser.add_argument("--out", default=str(EVALS_DIR / ".runs" / "spoken-tips"),
                        help="Fresh output directory for fixture, reports, and optional work dir.")
    parser.add_argument("--candidate-plan", help="Optional candidate edit-plan.json to score.")
    parser.add_argument("--keep-work", action="store_true", help="Keep the prepared/compiled work dir.")
    args = parser.parse_args(argv)
    try:
        report = run_eval(args.fixture, args.out, args.candidate_plan, keep_work=args.keep_work)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "ok": report["ok"],
        "fixture": report["fixture_id"],
        "candidate": report["candidate"],
        "overall_score": report["metrics"]["overall_score"],
        "failed_gates": [name for name, gate in report["gates"].items() if not gate["ok"]],
        "report_json": report["report_paths"]["json"],
        "report_md": report["report_paths"]["markdown"],
    }, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
