import io
import subprocess
import unittest
from contextlib import nullcontext
from unittest.mock import patch

from scripts import run_auxiliary_tests


class AuxiliarySummaryTest(unittest.TestCase):
    def run_suite(self, tap: str, code: int = 0) -> tuple[int, str]:
        def run(command, **kwargs):
            if command[-1].endswith("test_check_render.mjs"):
                self.assertIn("--test-reporter=tap", command)
                return subprocess.CompletedProcess(command, code, stdout=tap)
            return subprocess.CompletedProcess(command, 0)

        with patch.object(run_auxiliary_tests, "isolated_test_environment", return_value=nullcontext({"PATH": ""})), \
                patch("shutil.which", return_value="node"), patch("subprocess.run", side_effect=run), \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            return run_auxiliary_tests.main(), output.getvalue()

    def test_render_skip_is_visible_at_end_and_nonfatal(self) -> None:
        code, output = self.run_suite("ok 1 - render acceptance fixtures # SKIP Chromium unavailable\n# skipped 1\n")
        self.assertEqual(code, 0)
        self.assertRegex(output.splitlines()[-1], "SKIPPED .*test_check_render.mjs.*Chromium unavailable")

    def test_render_success_and_failure_are_not_skips(self) -> None:
        for code, tap in [(0, "ok 1 - render acceptance fixtures\n# skipped 0\n"), (1, "not ok 1 - render\n")]:
            result, output = self.run_suite(tap, code)
            self.assertEqual(result, code)
            self.assertIn(tap, output)
            self.assertNotIn("SKIPPED", output)
