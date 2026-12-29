"""Commands on a Windows host, and folders outside when no lock is set."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, mock, skipUnless

from agents_terminal.__main__ import main
from agents_terminal.driver import run_argv
from agents_terminal.policy import Policy
from agents_terminal.winargv import WinArgError, windows_command

from tests.test_run_cwd import SHOW, TestRunCwd as _Base


def _which(name, path=None):
    return {"npm": r"C:\Program Files\nodejs\npm.CMD", "git": r"C:\git\git.exe"}.get(name)


class TestWindowsCommand(TestCase):
    def test_programs_batch_files_and_shell_words(self) -> None:
        self.assertEqual(windows_command(["git", "a b"], which=_which), [r"C:\git\git.exe", "a b"])
        self.assertEqual(
            windows_command(["npm", "i", "x@^1.2"], which=_which),
            r'cmd.exe /d /v:off /s /c ""C:\Program Files\nodejs\npm.CMD" i "x@^1.2""',
        )
        self.assertEqual(
            windows_command(["Get-ChildItem", "-Recurse", "C:\\a b"], which=_which)[-1],
            r"& 'Get-ChildItem' -Recurse 'C:\a b'",
        )
        self.assertEqual(windows_command(["dir", "/b"], which=_which), 'cmd.exe /d /v:off /s /c "dir /b"')

    def test_an_argument_never_becomes_a_command(self) -> None:
        self.assertIn('"x&calc"', windows_command(["npm", "x&calc"], which=_which))
        self.assertEqual(windows_command(["ls", "x'; calc"], which=_which)[-1], "& 'ls' 'x''; calc'")
        self.assertEqual(windows_command(["ls", "$(calc)"], which=_which)[-1], "& 'ls' '$(calc)'")
        self.assertIn("'x\u2019\u2019; calc'", windows_command(["ls", "x\u2019; calc"], which=_which)[-1])
        for bad in ('"&calc', "%PATH%", "a\nb"):
            with self.assertRaises(WinArgError):
                windows_command(["npm", bad], which=_which)

    def test_programs_find_the_folders_of_the_person(self) -> None:
        with mock.patch.dict(os.environ, {"USERPROFILE": "C:\\u", "APPDATA": "C:\\a", "PATHEXT": ".EXE"}):
            env = Policy.load().filtered_env()
        self.assertEqual((env["USERPROFILE"], env["APPDATA"], env["PATHEXT"]), ("C:\\u", "C:\\a", ".EXE"))

    @skipUnless(sys.platform == "win32", "Windows only")
    def test_shell_words_really_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "gr\u00fcn.txt").write_text("x")
            for argv in (["dir", td], ["dir", "/b", td], ["Get-ChildItem", td, "-Name"]):
                result = run_argv(argv, policy=Policy.load())
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("gr\u00fcn.txt", result.stdout)


class TestOutside(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.out = self.root.parent / "outside"
        env = mock.patch.dict(os.environ, {"AGENTS_WORKSPACE": "ws1"})
        env.start()
        self.addCleanup(env.stop)

    def _everything(self):
        yield self._run("run", "--cwd", str(self.out), "--", *SHOW)
        yield self._run("write", str(self.out / "new" / "a.txt"), "--content", "one")
        yield self._run("write", "../outside/b.txt", "--content", "one")
        (self.out / "c.txt").write_text("one")
        yield self._run("edit", str(self.out / "c.txt"), "--old", "one", "--new", "two")

    def test_a_folder_outside_or_missing_runs_nothing(self) -> None:
        for folder in ("nothing", "file", str(self.out / "nothing")):
            self.assertNotEqual(self._run("run", "--cwd", folder, "--", *SHOW)[0], 0)

    def test_without_a_lock_the_whole_computer_is_reachable(self) -> None:
        for code, _out, err in self._everything():
            self.assertEqual((code, err), (0, ""))
        self.assertEqual((self.out / "new" / "a.txt").read_text(), "one")
        self.assertEqual((self.out / "c.txt").read_text(), "two")

    def test_with_a_lock_nothing_outside_is_touched(self) -> None:
        with mock.patch.dict(os.environ, {"AGENTS_WORKDIR_LOCK": "1"}):
            for code, _out, err in self._everything():
                self.assertNotEqual(code, 0)
                self.assertIn("escapes", err)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["c.txt"])

    def test_keys_of_the_host_stay_closed(self) -> None:
        host = self.root.parent / "host"
        (host / "keys").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"AGENTS_HOST_DIR": str(host)}):
            self.assertNotEqual(self._run("write", str(host / "keys" / "k"), "--content", "x")[0], 0)
            self.assertNotEqual(self._run("run", "--cwd", str(host / "keys"), "--", *SHOW)[0], 0)
        self.assertEqual(list((host / "keys").iterdir()), [])
