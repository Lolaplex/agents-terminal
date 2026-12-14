"""AGENTS_WORKDIR_ALLOW read-only roots, grep accounting, and glob."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase, mock, skipUnless

from agents_terminal.__main__ import main
from agents_terminal.manifest import help_json
from agents_terminal.mutate import edit_file, write_file
from agents_terminal.readonly import ReadonlyError, glob_files, grep_files, list_directory, read_file, stat_path


def _can_symlink() -> bool:
    if getattr(os, "symlink", None) is None:
        return False
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        try:
            os.symlink(tmp / "a", tmp / "b")
        except (OSError, NotImplementedError):
            return False
    return True


_SYMLINK_OK = _can_symlink()
_SYMLINK_SKIP = "os.symlink unavailable (Windows needs Developer Mode or admin; WinError 1314)"


class TestAllowlistReadRoots(TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "ws"
        self.allow = self.tmp / "shared"
        self.second = self.tmp / "second"
        self.outside = self.tmp / "outside"
        for path in (self.root, self.allow, self.second, self.outside):
            path.mkdir()
        (self.root / "local.txt").write_text("local token\n", encoding="utf-8")
        (self.allow / "shared.txt").write_text("shared token\nline two\n", encoding="utf-8")
        (self.allow / "nested").mkdir()
        (self.allow / "nested" / "deep.py").write_text("token\n", encoding="utf-8")
        (self.second / "second.txt").write_text("second root\n", encoding="utf-8")
        (self.outside / "secret.txt").write_text("outside secret\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._td.cleanup()

    def _allow_env(self, *roots: Path) -> dict[str, str]:
        return {
            "AGENTS_WORKDIR_ALLOW": os.pathsep.join(str(path) for path in roots),
            "AGENTS_WORKSPACE_ALLOW": "",
        }

    def test_read_list_grep_stat_glob_succeed_on_allow_root(self) -> None:
        with mock.patch.dict(os.environ, self._allow_env(self.allow), clear=False):
            target = self.allow / "shared.txt"
            read = read_file(self.root, str(target))
            listed = list_directory(self.root, str(self.allow))
            found = grep_files(self.root, "shared", str(self.allow))
            described = stat_path(self.root, str(target))
            globbed = glob_files(self.root, "**/*.py", str(self.allow))
        self.assertEqual(read["content"], "shared token\nline two\n")
        self.assertEqual(read["path"], "shared.txt")
        self.assertIn("shared.txt", [entry["name"] for entry in listed["entries"]])
        self.assertEqual([hit["path"] for hit in found["matches"]], ["shared.txt"])
        self.assertEqual(described["type"], "file")
        self.assertEqual(described["path"], "shared.txt")
        self.assertEqual(globbed["matches"], ["nested/deep.py"])

    def test_pathsep_parses_multiple_allow_roots(self) -> None:
        with mock.patch.dict(os.environ, self._allow_env(self.allow, self.second), clear=False):
            first = read_file(self.root, str(self.allow / "shared.txt"), limit=1)
            second = read_file(self.root, str(self.second / "second.txt"))
        self.assertEqual(first["content"], "shared token\n")
        self.assertEqual(second["content"], "second root\n")

    def test_write_and_edit_refuse_allow_root(self) -> None:
        target = self.allow / "shared.txt"
        before = target.read_bytes()
        with mock.patch.dict(os.environ, self._allow_env(self.allow), clear=False):
            with self.assertRaises(ReadonlyError) as write_ctx:
                write_file(self.root, str(self.allow / "new.txt"), "tamper\n")
            with self.assertRaises(ReadonlyError) as edit_ctx:
                edit_file(self.root, str(target), old="shared", new="changed")
        self.assertEqual(write_ctx.exception.message, "path escapes workspace root")
        self.assertEqual(edit_ctx.exception.message, "path escapes workspace root")
        self.assertFalse((self.allow / "new.txt").exists())
        self.assertEqual(target.read_bytes(), before)

    def test_allow_root_traversal_and_outside_absolute_are_refused(self) -> None:
        traversal = str(self.allow / ".." / "outside" / "secret.txt")
        with mock.patch.dict(os.environ, self._allow_env(self.allow), clear=False):
            for op in (
                lambda: read_file(self.root, traversal),
                lambda: list_directory(self.root, str(self.outside)),
                lambda: grep_files(self.root, "secret", str(self.outside)),
                lambda: stat_path(self.root, str(self.outside / "secret.txt")),
                lambda: glob_files(self.root, "*.txt", str(self.outside)),
            ):
                with self.assertRaises(ReadonlyError) as ctx:
                    op()
                self.assertEqual(ctx.exception.message, "path escapes workspace root")

    @skipUnless(_SYMLINK_OK, _SYMLINK_SKIP)
    def test_allow_root_symlink_escape_is_refused(self) -> None:
        os.symlink(self.outside, self.allow / "leakdir")
        os.symlink(self.outside / "secret.txt", self.allow / "leak")
        with mock.patch.dict(os.environ, self._allow_env(self.allow), clear=False):
            for op in (
                lambda: read_file(self.root, str(self.allow / "leak")),
                lambda: list_directory(self.root, str(self.allow / "leakdir")),
                lambda: grep_files(self.root, "secret", str(self.allow / "leakdir")),
                lambda: glob_files(self.root, "*.txt", str(self.allow / "leakdir")),
            ):
                with self.assertRaises(ReadonlyError) as ctx:
                    op()
                self.assertEqual(ctx.exception.message, "path escapes workspace root")
            described = stat_path(self.root, str(self.allow / "leak"))
        self.assertEqual(described["type"], "symlink")
        self.assertNotIn("outside secret", json.dumps(described))

    def test_denied_paths_stay_denied_inside_allow_root(self) -> None:
        host = self.tmp / "host"
        host.mkdir()
        secret = host / "secrets.json"
        secret.write_text('{"TOKEN":"secret"}\n', encoding="utf-8")
        env = self._allow_env(host)
        env["AGENTS_HOST_DIR"] = str(host)
        with mock.patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ReadonlyError) as ctx:
                read_file(self.root, str(secret))
            with self.assertRaises(ReadonlyError) as stat_ctx:
                stat_path(self.root, str(secret))
            found = grep_files(self.root, "secret", str(host))
        self.assertEqual(ctx.exception.message, "path escapes workspace root")
        self.assertEqual(stat_ctx.exception.message, "path escapes workspace root")
        self.assertEqual(found["matches"], [])


class TestSearchAccountingAndGlob(TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name) / "ws"
        self.root.mkdir()
        (self.root / "a.txt").write_text("token\n", encoding="utf-8")
        (self.root / "b.txt").write_text("none\n", encoding="utf-8")
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "c.py").write_text("token\n", encoding="utf-8")
        (sub / "d.md").write_text("none\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_grep_files_searched_exact_for_walk_and_glob_filter(self) -> None:
        walked = grep_files(self.root, "token", ".")
        self.assertEqual(walked["files_searched"], 4)
        self.assertEqual(sorted(hit["path"] for hit in walked["matches"]), ["a.txt", "sub/c.py"])
        filtered = grep_files(self.root, "token", ".", glob="*.py")
        self.assertEqual(filtered["files_searched"], 1)
        self.assertEqual([hit["path"] for hit in filtered["matches"]], ["sub/c.py"])
        direct = grep_files(self.root, "token", "a.txt")
        self.assertEqual(direct["files_searched"], 1)
        self.assertFalse(direct["truncated"])
        capped = grep_files(self.root, "token", ".", max_matches=1)
        self.assertEqual(len(capped["matches"]), 1)
        self.assertTrue(capped["truncated"])
        self.assertEqual(capped["files_searched"], 4)

    def test_grep_skips_noise_dirs_but_explicit_noise_root_is_searchable(self) -> None:
        git = self.root / ".git"
        git.mkdir()
        (git / "hidden.txt").write_text("token\n", encoding="utf-8")
        walked = grep_files(self.root, "token", ".")
        self.assertEqual(sorted(hit["path"] for hit in walked["matches"]), ["a.txt", "sub/c.py"])
        self.assertEqual(walked["files_searched"], 4)
        explicit = grep_files(self.root, "token", ".git")
        self.assertEqual([hit["path"] for hit in explicit["matches"]], [".git/hidden.txt"])
        self.assertEqual(explicit["files_searched"], 1)

    def test_glob_matches_limit_skips_noise_dirs_and_reports_counts(self) -> None:
        git = self.root / ".git"
        git.mkdir()
        (git / "hidden.txt").write_text("hidden\n", encoding="utf-8")
        result = glob_files(self.root, "**/*.txt", ".")
        self.assertEqual(result["matches"], ["a.txt", "b.txt"])
        self.assertEqual(result["files_searched"], 2)
        self.assertFalse(result["truncated"])
        root_only = glob_files(self.root, "*.txt", ".")
        self.assertEqual(root_only["matches"], ["a.txt", "b.txt"])
        recursive = glob_files(self.root, "sub/*.md", ".")
        self.assertEqual(recursive["matches"], ["sub/d.md"])
        limited = glob_files(self.root, "**/*", ".", limit=1)
        self.assertEqual(len(limited["matches"]), 1)
        self.assertTrue(limited["truncated"])
        self.assertEqual(limited["files_searched"], 4)

    def test_glob_usage_errors(self) -> None:
        with self.assertRaises(ReadonlyError) as empty:
            glob_files(self.root, "", ".")
        self.assertEqual(empty.exception.code, 2)
        with self.assertRaises(ReadonlyError) as limit:
            glob_files(self.root, "*", ".", limit=0)
        self.assertEqual(limit.exception.code, 2)

    def test_help_json_glob_is_read_only(self) -> None:
        spec = help_json()["commands"]["glob"]
        self.assertEqual(spec["side_effects"], "read-only")
        self.assertFalse(spec["mutates"])
        self.assertTrue(spec["annotations"]["readOnlyHint"])
        self.assertFalse(spec["annotations"]["destructiveHint"])
        self.assertFalse(spec["annotations"]["openWorldHint"])
        self.assertIn("pattern", spec["parameters"]["required"])
        self.assertIn("limit", spec["parameters"]["properties"])


class TestAllowlistCli(TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        tmp = Path(self._td.name)
        self.root = tmp / "ws"
        self.allow = tmp / "shared"
        self.root.mkdir()
        self.allow.mkdir()
        (self.allow / "shared.txt").write_text("shared token\n", encoding="utf-8")
        self.env = {
            "AGENTS_WORKDIR": str(self.root),
            "AGENTS_WORKDIR_ALLOW": str(self.allow),
            "AGENTS_WORKSPACE_ALLOW": "",
            "AGENTS_TERMINAL_POLICY": "",
            "AGENTS_TERMINAL_DRIVER": "subprocess",
            "AGENTS_NO_UPDATE_CHECK": "1",
        }

    def tearDown(self) -> None:
        self._td.cleanup()

    def _run(self, argv: list[str]) -> tuple[int, str, str]:
        out = StringIO()
        err = StringIO()
        with mock.patch.dict(os.environ, self.env, clear=False):
            with redirect_stdout(out), redirect_stderr(err):
                code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_read_grep_glob_allow_root_and_json_shape(self) -> None:
        target = str(self.allow / "shared.txt")
        code, out, err = self._run(["read", target])
        self.assertEqual((code, out, err), (0, "shared token\n", ""))
        code, out, _err = self._run(["grep", "shared", str(self.allow), "--json"])
        self.assertEqual(code, 0)
        found = json.loads(out)
        self.assertEqual(found["files_searched"], 1)
        self.assertEqual(found["matches"][0]["path"], "shared.txt")
        code, out, _err = self._run(["glob", "*.txt", str(self.allow), "--json"])
        self.assertEqual(code, 0)
        globbed = json.loads(out)
        self.assertEqual(globbed["matches"], ["shared.txt"])
        self.assertEqual(globbed["files_searched"], 1)
        self.assertFalse(globbed["truncated"])
        code, out, _err = self._run(["glob", "*.txt", "--root", str(self.allow), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["matches"], ["shared.txt"])

    def test_cli_write_refuses_allow_root(self) -> None:
        target = str(self.allow / "new.txt")
        code, out, err = self._run(["write", target, "--content", "tamper\n"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err, "path escapes workspace root\n")
        self.assertFalse((self.allow / "new.txt").exists())
