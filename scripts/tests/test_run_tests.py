from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[2]


class RunTestsTest(unittest.TestCase):
    def test_clean_and_polluted_environment_run_the_same_subset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "test_environment.py"
            fixture.write_text(textwrap.dedent('''\
                import os
                from pathlib import Path
                import subprocess
                import sys
                import tempfile
                import unittest

                class EnvironmentTest(unittest.TestCase):
                    def test_environment(self):
                        env = os.environ
                        self.assertEqual(Path(env['PATH'].split(os.pathsep)[0]), Path(sys.executable).parent)
                        self.assertEqual(Path(env['HOME']), Path(env['USERPROFILE']))
                        self.assertNotEqual(Path(env['HOME']), Path(__file__).parent)
                        self.assertEqual(env['GIT_CONFIG_NOSYSTEM'], '1')
                        self.assertEqual(Path(env['GIT_CONFIG_GLOBAL']).read_bytes(), b'')
                        self.assertEqual(
                            {name for name in env if name.startswith(('GIT_', 'RUMO_'))},
                            {'GIT_CONFIG_NOSYSTEM', 'GIT_CONFIG_GLOBAL'},
                        )
                        with tempfile.TemporaryDirectory() as temporary:
                            self.assertNotIn(Path(__file__).parent, Path(temporary).parents)
                            self.assertTrue(Path(env['HOME']).is_dir())
                            git = subprocess.run(['git', '-C', temporary, 'rev-parse', '--git-dir'],
                                                 capture_output=True, text=True)
                            self.assertIn('not a git repository', git.stderr)
                            self.assertNotEqual(git.returncode, 0)
                '''), encoding="utf-8")
            inside_git = root / "repository"
            inside_git.mkdir()
            subprocess.run(["git", "-C", str(inside_git), "init", "--quiet"], check=True)
            temporary = inside_git / "temp"
            temporary.mkdir()
            fake_bin = root / "stub"
            fake_bin.mkdir()
            if os.name == "nt":
                shutil.copy2(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", fake_bin / "python.exe")
            else:
                stub = fake_bin / "python"
                stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
                stub.chmod(0o755)

            clean = os.environ.copy()
            polluted = {
                **clean,
                "PATH": str(fake_bin) + os.pathsep + clean["PATH"],
                "TEMP": str(temporary), "TMP": str(temporary), "TMPDIR": str(temporary),
                "HOME": str(root), "USERPROFILE": str(root),
                "GIT_DIR": str(inside_git / ".git"), "GIT_WORK_TREE": str(inside_git),
                "RUMO_FORBIDDEN_TERMS_FILE": str(root / "missing-terms"),
            }
            command = [sys.executable, "-B", str(ROOT / "scripts" / "run_tests.py"),
                       "discover", "-s", str(root), "-p", fixture.name, "-v"]
            outputs = []
            for environment in (clean, polluted):
                result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Ran 1 test", result.stderr)
                outputs.append(re.sub(r"in [\d.]+s", "", result.stderr))
            self.assertEqual(*outputs)
