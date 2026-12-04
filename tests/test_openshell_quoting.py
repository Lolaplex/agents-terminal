"""Tests that _openshell_cmd shell-quotes argv for the WSL bash -lc string."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
import unittest
from unittest.mock import patch

from agents_terminal.openshell_driver import _openshell_cmd


def _inner(argv: list[str], cache: str = "/tmp/cache") -> list[str] | None:
    if sys.platform != "win32" or not shutil.which("wsl"):
        return None
    with patch.dict(os.environ, {"AGENTS_OPENSHELL_DIR": cache}, clear=False):
        return _openshell_cmd(argv)


@unittest.skipUnless(sys.platform == "win32" and shutil.which("wsl"), "Windows + WSL only")
class TestOpenShellQuoting(unittest.TestCase):
    def test_metacharacters_are_quoted(self):
        argv = [
            "sandbox",
            "create",
            "--",
            "echo",
            "x; id",
            "$(whoami)",
            "`id`",
            "a b",
            "it's",
            "a|b",
            "x>y",
            "less&more",
        ]
        full = _inner(argv)
        self.assertIsNotNone(full)
        self.assertEqual(full[:4], ["wsl", "-e", "bash", "-lc"])
        inner = full[4]
        for token in argv:
            quoted = shlex.quote(token)
            if quoted == token:
                continue
            self.assertIn(quoted, inner, f"{token!r} not shell-quoted in {inner!r}")
        # bare metachar tokens must never appear unquoted
        self.assertNotIn("x; id'", inner.replace(shlex.quote("x; id"), ""))
        self.assertNotIn("$(whoami)", inner.replace(shlex.quote("$(whoami)"), ""))
        self.assertNotIn("`id`", inner.replace(shlex.quote("`id`"), ""))

    def test_roundtrip_preserves_tokens(self):
        argv = ["openshell-arg", "plain", "with space", "semi;colon"]
        full = _inner(argv)
        inner = full[4]
        cmd_part = inner.split("; ")[-1]
        tokens = shlex.split(cmd_part)
        self.assertEqual(tokens, ["openshell", *argv])

    def test_cache_path_is_quoted(self):
        full = _inner(["x"], cache="/tmp/ca che/;rm -rf")
        inner = full[4]
        self.assertIn(shlex.quote("/tmp/ca che/;rm -rf"), inner)

    def test_exports_are_separate_statements(self):
        full = _inner(["x"])
        inner = full[4]
        self.assertIn("; ", inner)
        self.assertTrue(inner.split("; ")[-1].startswith("openshell"))


if __name__ == "__main__":
    unittest.main()
