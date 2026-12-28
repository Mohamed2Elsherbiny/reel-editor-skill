"""Eval harness metric, negative-control, and offline end-to-end tests."""

import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
SKILL_SCRIPTS = ROOT / ".agents/skills/reel-editor/scripts"
for path in (str(EVALS), str(SKILL_SCRIPTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import build_fixture
import reference_plan
import run_eval


def sample_transcript():
    phrases = [
        ("hook", "Three tips for better reels.", 0.25, 3.0),
        ("tip1", "Plan every beat before you record.", 3.3, 6.5),
        ("tip2", "Keep captions short and clear.", 6.8, 9.5),
        ("tip3", "Zoom in only when it helps.", 9.8, 12.5),
        ("close", "Save this checklist.", 12.8, 15.0),
    ]
    entries = []
    for phrase_id, text, start, end in phrases:
        entries.append({"id": phrase_id, "text": text, "start": start, "end": end,
                        "duration": round(end - start, 3)})
    transcript = {
        "kind": "phrases",
        "phrases": [{"start": item["start"], "end": item["end"], "text": item["text"]}
                    for item in entries],
    }
    fixture = {
        "id": "synthetic",
        "voice": "en-us",
        "video": {"width": 1080, "height": 1920, "fps": 30,
                  "subject_box": {"x": 400, "y": 500, "w": 280, "h": 320}},
        "reference": {
            "hook": {"id": "hook", "title": "Three tips\nfor reels", "accent": "reels"},
            "list": {"id": "tips", "heading": "Three tips", "accent": "tips",
                     "items": [
                         {"phrase": "tip1", "text": "Plan every beat", "highlight": "beat"},
                         {"phrase": "tip2", "text": "Keep captions short", "highlight": "short"},
                         {"phrase": "tip3", "text": "Zoom in when it helps"},
                     ]},
            "close": {"id": "close", "heading": "Save this checklist", "accent": "checklist",
                      "card": {"src": "sticker-star.svg", "left": 360, "top": 760,
                               "width": 360, "height": 360, "at": 0.0}},
            "zoom": {"phrase": "tip2", "scale": 1.04, "start_offset": 0.05, "end_margin": 0.05},
        },
    }
    metadata = {"duration": 17.5, "phrases": entries}
    return fixture, metadata, transcript


class FixtureDefinitionTests(unittest.TestCase):
    def test_bundled_fixture_is_valid(self):
        fixture = build_fixture.load_fixture(EVALS / "fixtures/spoken_tips.json")
        self.assertEqual(fixture["id"], "spoken-tips")
        self.assertEqual({p["id"] for p in fixture["phrases"]},
                         {"hook", "tip1", "tip2", "tip3", "close"})
        for key in ("hook", "list", "close", "zoom"):
            self.assertIn(key, fixture["reference"])

    def test_fixture_validation_rejects_malformed_definitions(self):
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "bad.json"
            bad.write_text(json.dumps({"version": 2}), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_fixture.load_fixture(bad)
            bad.write_text(json.dumps({"version": 1, "id": "x", "phrases": [
                {"id": "a", "text": "hi"}, {"id": "a", "text": "again"}],
                "reference": {}, "video": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_fixture.load_fixture(bad)
            bad.write_text(json.dumps({"version": 1, "id": "x", "phrases": [],
                                       "reference": {}, "video": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                build_fixture.load_fixture(bad)

    def test_missing_tools_are_reported_clearly(self):
        with patch.object(build_fixture.shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError) as failure:
                build_fixture.require_tools()
            self.assertIn("espeak-ng", str(failure.exception))
            self.assertIn("ffmpeg", str(failure.exception))

    def test_reference_plan_has_expected_shape_and_passes_validation(self):
        fixture, metadata, transcript = sample_transcript()
        plan = reference_plan.build_reference_plan(fixture, metadata, transcript=transcript)
        self.assertEqual([c["kind"] for c in plan["chapters"]], ["hook", "list", "card"])
        self.assertEqual(plan["chapters"][0]["start"], 0.0)
        self.assertAlmostEqual(sum(c["duration"] for c in plan["chapters"]), 17.5, places=3)
        self.assertEqual(len(plan["zooms"]), 1)
        self.assertGreaterEqual(len(plan["captions"]), 4)
        self.assertTrue(all(1 <= len(c["text"].split()) <= 4 for c in plan["captions"]))
        import plan_model
        errors = [f for f in plan_model.validate_plan(plan) if f["severity"] == "error"]
        self.assertEqual(errors, [])


class EvalScoringTests(unittest.TestCase):
    def setUp(self):
        fixture, metadata, transcript = sample_transcript()
        self.transcript = transcript
        self.reference = reference_plan.build_reference_plan(
            fixture, metadata, transcript=transcript)
        self.duration = 17.5

    def test_reference_plan_passes_all_pure_gates(self):
        metrics, gates = run_eval.evaluate_plan(
            self.reference, self.reference, self.transcript, self.duration)
        self.assertEqual(metrics["caption_fidelity"], 1.0)
        self.assertEqual(metrics["word_error_rate"], 0.0)
        self.assertEqual(metrics["caption_timing_match"], 1.0)
        self.assertEqual(metrics["caption_timing_mae_s"], 0.0)
        self.assertTrue(all(gate["ok"] for gate in gates.values()), gates)
        self.assertGreaterEqual(metrics["motion_score"], 0.85)
        self.assertGreaterEqual(metrics["overall_score"], 0.9)

    def test_negative_control_wrong_words_fails_fidelity_gate(self):
        candidate = copy.deepcopy(self.reference)
        for beat in candidate["captions"]:
            beat["text"] = "Wrong words here"
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertLess(metrics["caption_fidelity"], 0.98)
        self.assertFalse(gates["caption_fidelity_ok"]["ok"])
        self.assertGreater(metrics["word_error_rate"], 0.0)

    def test_negative_control_shifted_timings_fail_timing_gate(self):
        candidate = copy.deepcopy(self.reference)
        for beat in candidate["captions"]:
            beat["start"] = round(beat["start"] + 1.5, 3)
            beat["end"] = round(beat["end"] + 1.5, 3)
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertEqual(metrics["caption_fidelity"], 1.0)
        self.assertEqual(metrics["caption_timing_match"], 0.0)
        self.assertGreater(metrics["caption_timing_mae_s"], 0.35)
        self.assertFalse(gates["caption_timing_ok"]["ok"])

    def test_negative_control_long_captions_and_missing_captions(self):
        candidate = copy.deepcopy(self.reference)
        candidate["captions"][0]["text"] = "This caption has far too many words"
        _, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertFalse(gates["caption_length_ok"]["ok"])

        candidate = copy.deepcopy(self.reference)
        candidate["captions"] = []
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertFalse(gates["captions_present"]["ok"])
        self.assertFalse(gates["caption_fidelity_ok"]["ok"])
        self.assertEqual(metrics["caption_fidelity"], 0.0)
        self.assertFalse(gates["caption_timing_ok"]["ok"])

    def test_negative_control_short_closing_hold_and_chapter_gap(self):
        candidate = copy.deepcopy(self.reference)
        last = candidate["chapters"][-1]
        last["duration"] = round(last["duration"] - 3.0, 3)
        # Shortening the final chapter leaves the video uncovered and cuts the hold.
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertFalse(gates["chapter_timeline_ok"]["ok"])
        self.assertFalse(gates["closing_hold_ok"]["ok"])
        self.assertEqual(metrics["closing_hold_s"], 1.7)

        candidate = copy.deepcopy(self.reference)
        candidate["chapters"][-1]["duration"] = 0.5
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, self.duration)
        self.assertFalse(gates["chapter_timeline_ok"]["ok"])
        self.assertFalse(gates["closing_hold_ok"]["ok"])

    def test_negative_control_bad_zoom_style(self):
        bad_zoom_sets = [
            [{"start": 5.0, "end": 6.0, "scale": 1.2}],
            [{"start": 5.0, "end": 6.0, "scale": 1.0}],
            [{"start": 16.5, "end": 17.4, "scale": 1.04}],
            [{"start": -1.0, "end": 2.0, "scale": 1.03}],
            [{"start": 6.0, "end": 5.0, "scale": 1.03}],
            [{"start": 5.0, "end": 6.0, "scale": 1.03},
             {"start": 6.1, "end": 8.0, "scale": 1.03}],
        ]
        for zooms in bad_zoom_sets:
            candidate = copy.deepcopy(self.reference)
            candidate["zooms"] = zooms
            _, gates = run_eval.evaluate_plan(
                candidate, self.reference, self.transcript, self.duration)
            self.assertFalse(gates["zoom_style_ok"]["ok"], zooms)

    def test_negative_control_slow_pacing_fails_motion_gate(self):
        candidate = copy.deepcopy(self.reference)
        candidate["captions"] = candidate["captions"][:1]
        candidate["zooms"] = []
        for chapter in candidate["chapters"]:
            if chapter["kind"] == "list":
                chapter["items"] = [chapter["items"][0]]
                chapter["items"][0]["at"] = 0.0
            if chapter["kind"] == "card":
                chapter["card"]["at"] = 0.0
        candidate["chapters"][1]["start"] = 3.0
        candidate["chapters"][1]["duration"] = 12.0
        candidate["chapters"][2]["start"] = 15.0
        candidate["chapters"][2]["duration"] = 2.5
        metrics, gates = run_eval.evaluate_plan(
            candidate, self.reference, self.transcript, 17.5)
        self.assertGreater(metrics["max_static_hold_s"], 4.0)
        self.assertFalse(gates["motion_cues_ok"]["ok"])

    def test_markdown_report_renders_metrics_and_gates(self):
        metrics, gates = run_eval.evaluate_plan(
            self.reference, self.reference, self.transcript, self.duration)
        report = {
            "fixture_id": "synthetic", "ok": True, "candidate": "reference",
            "duration": self.duration, "metrics": metrics, "gates": gates,
            "plan_errors": [], "pipeline_errors": [], "work_dir": None,
            "report_paths": {"json": "/tmp/report.json", "markdown": "/tmp/report.md"},
            "artifacts": {"fixture_dir": "/tmp/fixture"},
        }
        markdown = run_eval.render_markdown(report)
        self.assertIn("# Spoken edit eval: synthetic", markdown)
        self.assertIn("| caption_fidelity | 1.0 |", markdown)
        self.assertIn("| motion_cues_ok |", markdown)
        self.assertIn("Work directory kept: no", markdown)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe")
                     and shutil.which("espeak-ng"),
                     "FFmpeg, FFprobe, and espeak-ng are required for the eval e2e test")
class EvalEndToEndTests(unittest.TestCase):
    def test_reference_eval_passes_and_corrupted_candidate_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            out = base / "reference"
            report = run_eval.run_eval(out_dir=out)
            self.assertTrue(report["ok"], report["gates"])
            self.assertEqual(report["fixture_id"], "spoken-tips")
            self.assertGreater(report["metrics"]["caption_fidelity"], 0.99)
            self.assertTrue((out / "eval-report.json").is_file())
            markdown = (out / "eval-report.md").read_text(encoding="utf-8")
            self.assertIn("# Spoken edit eval: spoken-tips", markdown)
            self.assertIn("| geometry_ok | yes |", markdown)
            self.assertFalse((out / "work").exists())

            candidate_plan = base / "candidate.json"
            bad = json.loads((out / "fixture" / "fixture.json").read_text())
            candidate = reference_plan.build_reference_plan(
                build_fixture.load_fixture(EVALS / "fixtures/spoken_tips.json"), bad)
            for beat in candidate["captions"]:
                beat["text"] = "Utterly wrong captions"
            candidate_plan.write_text(json.dumps(candidate), encoding="utf-8")
            bad_report = run_eval.run_eval(out_dir=base / "bad",
                                           candidate_plan_path=candidate_plan)
            self.assertFalse(bad_report["ok"])
            self.assertFalse(bad_report["gates"]["caption_fidelity_ok"]["ok"])
            saved = json.loads((base / "bad" / "eval-report.json").read_text())
            self.assertFalse(saved["ok"])
            self.assertIn("| caption_fidelity_ok | no |",
                          (base / "bad" / "eval-report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
