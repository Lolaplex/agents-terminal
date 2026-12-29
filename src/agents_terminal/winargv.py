"""How a command starts on Windows.

``CreateProcess`` finds only ``.exe`` files. ``npm`` is a batch file, and
``dir`` or ``Get-ChildItem`` exist only inside a shell.
"""

from __future__ import annotations

import re
import shutil
from typing import Callable, Sequence

_BATCH = (".cmd", ".bat")
_CMD_ONLY = frozenset({"assoc", "ftype", "mklink", "ver", "vol"})
_CMD_BUILTINS = _CMD_ONLY | {"copy", "del", "dir", "erase", "md", "mkdir", "move", "rd", "ren", "rmdir", "type"}
_PARAMETER = re.compile(r"-[A-Za-z][A-Za-z]*:?")


class WinArgError(ValueError):
    """The command cannot be handed to a shell without changing its meaning."""


def _cmd_line(program: str, args: Sequence[str]) -> str:
    for arg in args:
        if any(ch in arg for ch in '"\r\n%'):
            raise WinArgError(f'a batch file cannot take quotes, percent signs or line breaks: {arg[:80]!r}. Use powershell -Command')
    words = [program if program.lower() in _CMD_BUILTINS else f'"{program}"']
    for arg in args:
        if re.fullmatch(r"[\w./\\:@=+-]+", arg):
            words.append(arg)
        else:
            tail = len(arg) - len(arg.rstrip("\\"))
            words.append(f'"{arg}{chr(92) * tail}"')
    return f'cmd.exe /d /v:off /s /c "{" ".join(words)}"'


def _powershell(argv: Sequence[str]) -> list[str]:
    words = [w if _PARAMETER.fullmatch(w) else "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", w) + "'" for w in argv[1:]]
    head = "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", argv[0]) + "'"
    return ["powershell", "-NoProfile", "-Command", " ".join(["&", head, *words])]


def windows_command(
    argv: Sequence[str],
    path: str | None = None,
    which: Callable[..., str | None] = shutil.which,
) -> list[str] | str:
    """What ``subprocess`` gets for ``argv``. Arguments never become shell code."""
    words = [str(word) for word in argv]
    name, args = words[0], words[1:]
    low = name.lower()
    if low in _CMD_ONLY or (low in _CMD_BUILTINS and any(re.fullmatch(r"/[A-Za-z][\w:-]*", a) for a in args)):
        return _cmd_line(name, args)
    found = which(name, path=path)
    if found is None:
        if "/" in name or "\\" in name:
            return words
        return _powershell(words)
    if found.lower().endswith(_BATCH):
        return _cmd_line(found, args)
    if found.lower().endswith((".exe", ".com")):
        return [found, *args]
    return words
