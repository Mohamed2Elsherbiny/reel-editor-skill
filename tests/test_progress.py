"""Progress must be live on stderr, quietable, and independent of JSON output."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / ".agents/skills/reel-editor/scripts/reel.py"
spec = importlib.util.spec_from_file_location("reel_progress_tests", HELPER)
reel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reel)


class HeartbeatStream(io.StringIO):
    def __init__(self):
        super().__init__()
        self.heartbeat = threading.Event()

    def write(self, text):
        written = super().write(text)
        if "still running" in text:
            self.heartbeat.set()
        return written


class ProgressTests(unittest.TestCase):
    def test_live_heartbeat_stays_on_stderr_and_stops_at_completion(self):
        stdout, stderr = io.StringIO(), HeartbeatStream()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with reel.ProgressReporter("Preparation", interval=0.02) as progress:
                progress.stage("Normalizing footage and audio")
                self.assertTrue(stderr.heartbeat.wait(5), "No progress while the operation was waiting")
            completed = stderr.getvalue()
            threading.Event().wait(0.06)
            self.assertEqual(stderr.getvalue(), completed, "Progress continued after completion")
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("Preparation started", completed)
        self.assertIn("Normalizing footage and audio; still running", completed)
        self.assertIn("Preparation complete", completed)
        self.assertIn("s elapsed)", completed)

    def test_quiet_suppresses_both_stage_and_heartbeat_updates(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with reel.ProgressReporter("Render", quiet=True, interval=0.01) as progress:
                progress.stage("Rendering video")
                threading.Event().wait(0.04)
        self.assertEqual(stderr.getvalue(), "")

    def test_failures_and_interruptions_do_not_report_success(self):
        for error, outcome in ((RuntimeError("backend failed"), "failed"), (KeyboardInterrupt(), "interrupted")):
            with self.subTest(outcome=outcome):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), self.assertRaises(type(error)):
                    with reel.ProgressReporter("Render", interval=0.02):
                        raise error
                self.assertIn("Render " + outcome, stderr.getvalue())
                self.assertNotIn("Render complete", stderr.getvalue())

    def test_render_reports_progress_before_the_backend_returns_and_keeps_json(self):
        with tempfile.TemporaryDirectory() as temp:
            work, output = Path(temp), Path(temp) / "result.mp4"
            stdout, stderr = io.StringIO(), HeartbeatStream()
            reporter = reel.ProgressReporter
            meta = {"width": 1080, "height": 1920, "r_frame_rate": "30/1", "duration": 12, "has_audio": False}

            def render_backend(args, **kwargs):
                self.assertTrue(stderr.heartbeat.wait(5), "No live update before backend completion")
                output.write_bytes(b"mock video")
                return SimpleNamespace(returncode=0, stdout="render finished", stderr="")

            with patch.object(reel, "ProgressReporter", side_effect=lambda label, quiet=False: reporter(label, quiet=quiet, interval=0.02)), \
                    patch.object(reel, "hf_command", return_value=["render-backend"]), \
                    patch.object(reel, "run_cmd", side_effect=render_backend), \
                    patch.object(reel, "probe_media", return_value=meta), \
                    contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                reel.cmd_render(str(work), str(output), compact=True)
            result = json.loads(stdout.getvalue())
            self.assertTrue(result["ok"])
            self.assertEqual(json.loads(Path(result["report_path"]).read_text())["width"], 1080)
            self.assertIn("Rendering video (including browser setup); still running", stderr.getvalue())
            self.assertIn("Checking rendered video", stderr.getvalue())
            self.assertIn("Render complete", stderr.getvalue())

    def test_quiet_cli_keeps_failure_status_and_error_without_touching_output(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "existing.mp4"
            output.write_bytes(b"user output")
            for quiet in (False, True):
                with self.subTest(quiet=quiet):
                    args = [sys.executable, "-B", str(HELPER), "render", temp, str(output), "--compact"]
                    if quiet:
                        args.append("--quiet")
                    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("Output exists", result.stderr)
                    self.assertEqual(output.read_bytes(), b"user output")
                    if quiet:
                        self.assertNotIn("[reel]", result.stderr)
                    else:
                        self.assertIn("Render failed", result.stderr)
                        self.assertNotIn("Render complete", result.stderr)


if __name__ == "__main__":
    unittest.main()