"""Compact reporting must preserve diagnostics, quality gates, and CLI behavior."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / ".agents/skills/reel-editor/scripts/reel.py"
spec = importlib.util.spec_from_file_location("reel_compact_tests", HELPER)
reel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reel)


class CompactReportTests(unittest.TestCase):
    def work_dir(self, base):
        work = Path(base)
        project = work / "hf_app"
        (project / "snapshots").mkdir(parents=True)
        (project / "index.html").write_text('<main data-duration="12"></main>', encoding="utf-8")
        (project / "snapshots/contact-sheet.jpg").write_bytes(b"mock preview")
        return work

    def check_report(self):
        return {
            "ok": True, "browserSkipped": False,
            "lint": {"errorCount": 0}, "runtime": {"errorCount": 0},
            "layout": {"errorCount": 0, "findings": []},
            "contrast": {"checked": 25, "passed": 25, "warningCount": 0},
            "craft": {"findings": []},
        }

    def verify(self, work, report, *, compact, returncode=0, times="0.2,2,4.5"):
        output = io.StringIO()
        processes = [
            SimpleNamespace(returncode=returncode, stdout="checking...\n" + json.dumps(report), stderr=""),
            SimpleNamespace(returncode=0, stdout="\n".join(f"snapshot detail {n}" for n in range(20)), stderr=""),
        ]
        with patch.object(reel, "hf_command", side_effect=lambda args, cwd: args), \
                patch.object(reel, "run_cmd", side_effect=processes) as engine, \
                contextlib.redirect_stdout(output):
            reel.cmd_verify(str(work), times, compact=compact)
        return output.getvalue(), engine

    def test_compact_verify_preserves_full_findings_and_runs_all_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            work = self.work_dir(temp)
            report = self.check_report()
            report["layout"]["findings"] = [{"code": "outside_safe_zone", "message": "Review the safe zone."}]
            report["craft"]["findings"] = [
                {"code": "dense_timeline", "message": f"Review cue {n}: " + "complete diagnostic " * 12}
                for n in range(80)
            ]
            detailed_text, detailed_engine = self.verify(work, report, compact=False)
            detailed = json.loads(detailed_text)
            brief_text, brief_engine = self.verify(work, report, compact=True)
            brief = json.loads(brief_text)
            self.assertLess(len(brief_text), len(detailed_text) / 3)
            self.assertTrue(brief["ok"])
            self.assertFalse(brief["browser_skipped"])
            self.assertTrue(brief["visual_review_required"])
            self.assertEqual(brief["finding_counts"], {"layout": 1, "craft": 80})
            self.assertEqual(brief["errors"], {"lint": 0, "runtime": 0, "layout": 0})
            self.assertNotIn("all_findings", brief)
            self.assertNotIn("snapshot_stdout", brief)
            self.assertEqual(json.loads(Path(brief["report_path"]).read_text()), detailed)
            self.assertEqual(json.loads((work / "check-report.json").read_text()), report)
            self.assertEqual(len(detailed["all_findings"]["craft"]), 80)
            self.assertEqual(brief["contact_sheets"], detailed["contact_sheets"])
            for engine in (detailed_engine, brief_engine):
                self.assertEqual([call.args[0][0] for call in engine.call_args_list], ["check", "snapshot"])
                self.assertEqual(engine.call_args_list[1].args[0][2], "0.2,2.0,4.5")
            self.assertEqual(set(detailed), {"check_ok", "errors", "contrast", "craft_findings",
                                           "non_safe_zone_layout_findings", "all_findings",
                                           "contact_sheets", "snapshot_stdout", "geometry"})
            self.assertEqual(set(detailed["geometry"]),
                             {"checked", "source", "errors", "warnings", "findings"})
            self.assertFalse(detailed["geometry"]["checked"])
            self.assertEqual(brief["geometry"], detailed["geometry"])

    def test_compact_verify_preserves_all_existing_failure_gates(self):
        cases = ("process", "browser", "report", "lint", "runtime", "layout")
        with tempfile.TemporaryDirectory() as temp:
            work = self.work_dir(temp)
            for case in cases:
                for compact in (False, True):
                    with self.subTest(case=case, compact=compact):
                        report = self.check_report()
                        if case == "browser": report["browserSkipped"] = True
                        elif case == "report": report["ok"] = False
                        elif case in ("lint", "runtime", "layout"): report[case]["errorCount"] = 1
                        output = io.StringIO()
                        processes = [
                            SimpleNamespace(returncode=int(case == "process"), stdout=json.dumps(report), stderr=""),
                            SimpleNamespace(returncode=0, stdout="snapshot finished", stderr=""),
                        ]
                        with patch.object(reel, "hf_command", side_effect=lambda args, cwd: args), \
                                patch.object(reel, "run_cmd", side_effect=processes), \
                                contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as failure:
                            reel.cmd_verify(str(work), compact=compact)
                        self.assertEqual(failure.exception.code, 1)
                        printed = json.loads(output.getvalue())
                        if compact: self.assertFalse(printed["ok"])
                        self.assertEqual(json.loads((work / "check-report.json").read_text()), report)
                        self.assertTrue((work / "verify-report.json").is_file())

    def test_compact_verify_still_rejects_invalid_times_before_running_tools(self):
        with tempfile.TemporaryDirectory() as temp:
            work = self.work_dir(temp)
            for times in ("-0.1", "12", "nan", "inf"):
                with self.subTest(times=times), patch.object(reel, "run_cmd") as engine:
                    with self.assertRaises(ValueError):
                        reel.cmd_verify(str(work), times, compact=True)
                    engine.assert_not_called()

    def test_snapshot_failure_is_not_hidden_by_compact_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            work = self.work_dir(temp)
            for compact in (False, True):
                processes = [SimpleNamespace(returncode=0, stdout=json.dumps(self.check_report()), stderr=""),
                             RuntimeError("snapshot failed")]
                with self.subTest(compact=compact), \
                        patch.object(reel, "hf_command", side_effect=lambda args, cwd: args), \
                        patch.object(reel, "run_cmd", side_effect=processes):
                    with self.assertRaisesRegex(RuntimeError, "snapshot failed"):
                        reel.cmd_verify(str(work), compact=compact)
                    self.assertTrue((work / "check-report.json").is_file())

    def render(self, work, output, meta, compact):
        def process(args, **kwargs):
            if args[0] == "hyperframes":
                Path(args[-1]).write_bytes(b"mock encoded output")
                return SimpleNamespace(returncode=0, stdout="rendered", stderr="")
            return SimpleNamespace(returncode=0, stdout="", stderr="I: -22.0 LUFS\n")
        with patch.object(reel, "hf_command", side_effect=lambda args, cwd: ["hyperframes"] + args), \
                patch.object(reel, "run_cmd", side_effect=process), \
                patch.object(reel, "probe_media", return_value=meta):
            reel.cmd_render(str(work), str(output), compact=compact, quiet=True)

    def test_compact_render_keeps_complete_report_and_default_shape(self):
        meta = {"width": 1080, "height": 1920, "r_frame_rate": "30/1", "duration": 12, "has_audio": False}
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            for compact in (False, True):
                output = work / f"render-{compact}.mp4"
                printed = io.StringIO()
                with contextlib.redirect_stdout(printed):
                    self.render(work, output, meta, compact)
                report = json.loads((work / "render-report.json").read_text())
                result = json.loads(printed.getvalue())
                self.assertEqual(report["width"], 1080)
                self.assertEqual(report["fps"], "30/1")
                if compact:
                    self.assertTrue(result["ok"])
                    self.assertTrue(Path(result["report_path"]).samefile(work / "render-report.json"))
                    self.assertEqual(result["output_mp4"], report["output_mp4"])
                else:
                    self.assertEqual(result, report)
                    self.assertEqual(set(result), {"output_mp4", "size_mb", "width", "height", "fps",
                                                   "duration", "measured_loudness", "loudness_within_1_lu"})

    def test_compact_render_preserves_dimension_and_loudness_failures(self):
        base_meta = {"width": 1080, "height": 1920, "r_frame_rate": "30/1", "duration": 12, "has_audio": False}
        changes = ({"width": 720}, {"height": 1280}, {"r_frame_rate": "24/1"}, {"has_audio": True})
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            for index, change in enumerate(changes):
                for compact in (False, True):
                    with self.subTest(change=change, compact=compact):
                        meta = dict(base_meta, **change)
                        printed = io.StringIO()
                        with contextlib.redirect_stdout(printed), self.assertRaises(RuntimeError):
                            self.render(work, work / f"invalid-{index}-{compact}.mp4", meta, compact)
                        result = json.loads(printed.getvalue())
                        if compact: self.assertFalse(result["ok"])
                        self.assertTrue((work / "render-report.json").is_file())

    def test_compact_render_preserves_an_existing_output(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "existing.mp4"
            output.write_bytes(b"user output")
            with patch.object(reel, "run_cmd") as engine, self.assertRaises(FileExistsError):
                reel.cmd_render(temp, str(output), compact=True, quiet=True)
            self.assertEqual(output.read_bytes(), b"user output")
            engine.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe not installed")
    def test_prep_cli_compact_and_detailed_reports_from_real_silent_media(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "input clip.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=navy:s=160x284:r=30",
                            "-t", "1", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)],
                           check=True, capture_output=True)
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
            for compact in (False, True):
                work = base / f"prepared {compact}"
                args = [sys.executable, "-B", str(HELPER), "prep", str(source), str(work)]
                if compact: args.extend(["--compact", "--quiet"])
                proc = subprocess.run(args, cwd=base, env=env, check=True, capture_output=True,
                                      text=True, encoding="utf-8")
                if compact:
                    self.assertEqual(proc.stderr, "")
                else:
                    self.assertIn("Normalizing footage and audio", proc.stderr)
                    self.assertIn("Preparation complete", proc.stderr)
                result = json.loads(proc.stdout)
                full = json.loads((work / "prep.json").read_text())
                self.assertEqual(full["raw_video"], str(source))
                self.assertFalse(full["has_audio"])
                self.assertAlmostEqual(full["duration"], 1, delta=0.1)
                for key in ("grid_png", "measure_grid_png"):
                    self.assertTrue(Path(result[key]).is_file())
                if compact:
                    self.assertNotIn("raw_video", result)
                    self.assertTrue(Path(result["report_path"]).samefile(work / "prep.json"))
                    self.assertEqual(result["duration"], full["duration"])
                else:
                    self.assertEqual(result, full)


if __name__ == "__main__":
    unittest.main()