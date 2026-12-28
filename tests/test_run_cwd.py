"""``run --cwd``: a command in a folder, without a shell."""

from __future__ import annotations

import os
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase, mock

from agents_terminal.__main__ import main
from agents_terminal.manifest import help_json

SHOW = [sys.executable, "-c", "import os; print(os.path.basename(os.getcwd()))"]


class TestRunCwd(TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name).resolve() / "ws"
        (self.root / "pkg").mkdir(parents=True)
        (self.root / "file").write_text("x")
        (self.root.parent / "outside").mkdir()
        env = mock.patch.dict(os.environ, {"AGENTS_WORKDIR": str(self.root), "AGENTS_TERMINAL_DRIVER": "subprocess"})
        env.start()
        self.addCleanup(env.stop)

    def _run(self, *argv: str) -> tuple[int, str, str]:
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue().strip(), err.getvalue().strip()

    def test_the_command_runs_in_the_folder(self) -> None:
        for folder in ("pkg", str(self.root / "pkg")):
            self.assertEqual(self._run("run", "--cwd", folder, "--", *SHOW)[:2], (0, "pkg"))
        self.assertEqual(self._run("run", "--", *SHOW)[:2], (0, "ws"))

    def test_a_folder_outside_or_missing_runs_nothing(self) -> None:
        for folder in ("../outside", str(self.root.parent / "outside"), "nothing", "file"):
            code, out, err = self._run("run", "--cwd", folder, "--", *SHOW)
            self.assertNotEqual(code, 0)
            self.assertEqual(out, "")
            self.assertTrue(err)

    def test_the_option_of_the_command_itself_stays_with_the_command(self) -> None:
        code, out, _err = self._run("run", "--", sys.executable, "-c", "import sys; print(sys.argv[1:])", "--cwd", "x")
        self.assertEqual((code, out), (0, "['--cwd', 'x']"))

    def test_a_driver_that_would_ignore_the_folder_refuses(self) -> None:
        with mock.patch("agents_terminal.__main__._effective_driver", return_value="ssh"):
            self.assertEqual(self._run("run", "--cwd", "pkg", "--", *SHOW)[0], 2)

    def test_agents_are_offered_the_option(self) -> None:
        self.assertIn("cwd", str(help_json()))
