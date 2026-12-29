"""Terminal policy loaded from env or default overlay path."""

from __future__ import annotations

import json
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    from agents_workspace import Host, Workspace, allowed_roots, denied_paths
    from agents_workspace.compat import read_alias as _read_alias
except ImportError:
    Host = None  # type: ignore[assignment]
    Workspace = None  # type: ignore[assignment]
    allowed_roots = None  # type: ignore[assignment]
    denied_paths = None  # type: ignore[assignment]

    def _read_alias(env, new: str, old: str) -> str:  # type: ignore[misc]
        src = os.environ if env is None else env
        return str(src.get(new) or src.get(old) or "").strip()

_DEFAULT_ENV_ALLOW = (
    "PATH",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "WINDIR",
    "HOME",
    "USER",
    "SHELL",
    "LANG",
    "LC_ALL",
    "TERM",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    # Windows: without these no program finds the person's folders, and only
    # .exe files start. They exist on no other system.
    "ALLUSERSPROFILE", "APPDATA", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432",
    "COMPUTERNAME", "COMSPEC", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "NUMBER_OF_PROCESSORS", "OS", "PATHEXT",
    "PROCESSOR_ARCHITECTURE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PSMODULEPATH",
    "PUBLIC", "SYSTEMDRIVE", "USERDOMAIN", "USERNAME", "USERPROFILE",
)


@dataclass
class Policy:
    cwd: str | None = None
    timeout_sec: int = 60
    home: bool = False
    read: bool = False
    write: bool = False
    net: bool = False
    driver: str = "auto"
    openshell_workspace: str | None = None
    env_allow: tuple[str, ...] = field(default_factory=lambda: _DEFAULT_ENV_ALLOW)

    @classmethod
    def load(cls, path: str | None = None) -> "Policy":
        raw_path = path or os.environ.get("AGENTS_TERMINAL_POLICY", "").strip()
        data: dict[str, Any] = {}
        if raw_path:
            p = Path(raw_path).expanduser()
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
        allow = data.get("env_allow")
        if allow is None:
            extra_env = os.environ.get("AGENTS_TERMINAL_ENV_ALLOW") or os.environ.get("AGENTS_TERMINAL_EXTRA_ENV", "")
            base = list(_DEFAULT_ENV_ALLOW)
            if _flag("AGENTS_TERMINAL_ALLOW_GH_TOKEN"):
                base.extend(["GITHUB_TOKEN", "GH_TOKEN"])
            if extra_env.strip():
                base.extend([x.strip() for x in extra_env.split(",") if x.strip()])
            allow = base
        driver = str(data.get("driver") or os.environ.get("AGENTS_TERMINAL_DRIVER", "auto")).strip().lower()
        return cls(
            cwd=str(data["cwd"]) if data.get("cwd") else None,
            timeout_sec=int(data.get("timeout_sec") or 60),
            home=bool(data.get("home", False)),
            read=bool(data.get("read", False)),
            write=bool(data.get("write", False)),
            net=bool(data.get("net", False)),
            driver=driver or "auto",
            openshell_workspace=str(data["openshell_workspace"]) if data.get("openshell_workspace") else None,
            env_allow=tuple(str(x) for x in allow),
        )

    def check_request(self, *, read: bool, write: bool, net: bool) -> str | None:
        if read and not self.read:
            return "read denied (no driver)"
        if write and not self.write:
            return "write denied (no driver)"
        if net and not self.net:
            return "net denied (no driver)"
        return None

    def filtered_env(self) -> dict[str, str]:
        passthrough = os.environ.get("AGENTS_TERMINAL_ENV_PASSTHROUGH", "").strip().lower() in ("1", "true", "yes")
        if passthrough:
            return dict(os.environ)
        out: dict[str, str] = {}
        for key in self.env_allow:
            val = os.environ.get(key)
            if val is not None:
                out[key] = val
        return out

    def workdir(self) -> Path:
        """Directory ``run`` uses as its working directory. This does not create it."""
        if self.cwd:
            return Path(self.cwd).expanduser().resolve()
        return self.workdir_root()

    def workdir_root(self) -> Path:
        if self.openshell_workspace:
            return Path(self.openshell_workspace).expanduser().resolve()
        raw = _read_alias(None, "AGENTS_WORKDIR", "AGENTS_WORKSPACE_DIR")
        if raw:
            return Path(raw).expanduser().resolve()
        if Workspace is not None:
            return Workspace.from_env().workdir.resolve()
        return Path.cwd().resolve()

    # deprecated aliases, one release
    def work_root(self) -> Path:
        import warnings
        warnings.warn("work_root() is deprecated; use workdir()", DeprecationWarning, stacklevel=2)
        return self.workdir()

    def workspace_dir(self) -> Path:
        import warnings
        warnings.warn("workspace_dir() is deprecated; use workdir_root()", DeprecationWarning, stacklevel=2)
        return self.workdir_root()


_ESCAPE = "path escapes workspace root"
_WIN_ABS = re.compile(r"[A-Za-z]:[\\/][^\"'\s),;]+")
_UNC = re.compile(r"\\\\[^\"'\s),;]+")
_EMBED_REL = re.compile(r"(?:^|[\s\"'=])(\.\.[\\/][^\"'\s),;]*)")
_POSIX_ABS = re.compile(r"(?:^|[\s\"'=])(/[^\"'\s),;]+)")
_NT_POSIX_DRIVE = re.compile(r"(?:^|[\s\"'=])(/[A-Za-z][/\\][^\"'\s),;]*)")
_NT_ROOTED = re.compile(r"(?:^|[\s\"'=])(\\(?!\\)[^\"'\s),;\\][^\"'\s),;]*)")


def _flag(name: str) -> bool:
    """Boolean config: ``1``, ``true``, ``yes``, or ``on``. Anything else is off."""
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _flag_alias(new: str, old: str) -> bool:
    val = _read_alias(None, new, old)
    return val.strip().lower() in {"1", "true", "yes", "on"} if val else False


def workdir_root() -> Path | None:
    """Resolved workdir root when the lock is on, else None.

    ``AGENTS_WORKDIR`` only says where work happens. The boundary is
    enforced only when ``AGENTS_WORKDIR_LOCK`` is truthy, so a host that
    sets a working directory is never confined by accident.
    """
    if not _flag_alias("AGENTS_WORKDIR_LOCK", "AGENTS_WORKSPACE_LOCK"):
        return None
    try:
        path = Policy.load().workdir_root()
    except (OSError, RuntimeError, ValueError):
        return None
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError):
        return path


def _normalize_key(raw: str) -> str:
    text = os.path.normcase(os.path.normpath(raw))
    for prefix in ("\\\\?\\unc\\", "\\\\?\\"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    return text


def _path_key(path: Path, *, follow_symlinks: bool = True) -> str:
    try:
        expanded = path.expanduser()
        if follow_symlinks:
            resolved = expanded.resolve(strict=False)
        elif expanded.name and expanded.parent != expanded:
            resolved = expanded.parent.resolve(strict=False) / expanded.name
        else:
            resolved = expanded.resolve(strict=False)
        return _normalize_key(str(resolved))
    except (OSError, RuntimeError):
        return ""


def _under(root: Path, path: Path, *, follow_symlinks: bool = True) -> bool:
    root_s = _path_key(root)
    child_s = _path_key(path, follow_symlinks=follow_symlinks)
    if not root_s or not child_s:
        return False
    if child_s == root_s:
        return True
    prefix = root_s if root_s.endswith(os.sep) else root_s + os.sep
    return child_s.startswith(prefix)


def _host_dir_fallback() -> Path:
    raw = os.environ.get("AGENTS_HOST_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".agents"


def _denied_spec() -> tuple[Path | None, list[Path]]:
    """Resolved host dir and denied paths (``agents_workspace.denied_paths`` + fallback)."""
    if Workspace is not None and denied_paths is not None:
        try:
            ws = Workspace.from_env()
            return ws.host.dir, list(denied_paths(ws))
        except (OSError, RuntimeError, ValueError):
            pass
    host_dir = Host.from_env().dir if Host is not None else _host_dir_fallback()
    items = [
        host_dir / "keys",
        host_dir / "secrets.json",
        host_dir / "secrets",
        host_dir / "mcp.json",
        host_dir / "mcp",
        host_dir / "agents.json",
        host_dir / "users.json",
        host_dir / "approval-allowlist.json",
        host_dir / "run" / "approvals",
        host_dir / "logs",
        host_dir / "clients",
    ]
    raw_ws = os.environ.get("AGENTS_WORKSPACE_ROOT", "").strip()
    if raw_ws:
        ws_root = Path(raw_ws).expanduser()
        items.extend([ws_root / "secrets.json", ws_root / "members.json"])
    return host_dir, items


def is_denied_path(path: Path, *, follow_symlinks: bool = True) -> bool:
    """True when ``path`` resolves to host secrets/keys/control-plane or ws secrets/members."""
    target_key = _path_key(path, follow_symlinks=follow_symlinks)
    if not target_key:
        return True
    host_dir, items = _denied_spec()
    for blocked in items:
        if _under(blocked, path, follow_symlinks=follow_symlinks):
            return True
    if host_dir is not None:
        host_key = _path_key(host_dir)
        if host_key:
            prefix = host_key if host_key.endswith(os.sep) else host_key + os.sep
            if target_key.startswith(prefix):
                rel = target_key[len(prefix) :]
                parts = [p for p in rel.split(os.sep) if p]
                if parts and parts[0].lower().startswith("secrets"):
                    return True
                if (
                    len(parts) >= 3
                    and parts[0].lower() == "workspaces"
                    and parts[2].lower() in ("secrets.json", "members.json")
                ):
                    return True
    return False


def workdir_allow_roots(env: Mapping[str, str] | None = None) -> list[Path]:
    """Additional roots named by ``AGENTS_WORKDIR_ALLOW``.

    The separator contract is the same as ``agents_workspace.allowed_roots``:
    entries split on ``os.pathsep``; the deprecated workspace alias remains
    readable.
    """
    allow = _read_alias(env, "AGENTS_WORKDIR_ALLOW", "AGENTS_WORKSPACE_ALLOW")
    return [Path(part.strip()).expanduser() for part in allow.split(os.pathsep) if part.strip()]


def _internal_roots() -> list[Path]:
    """Dirs the workspace lock must not treat as escapes.

    Canonical list lives in ``agents_workspace.allowed_roots`` (ws tree,
    host infra, env-listed dirs, allow list); the terminal adds the active
    workdir. Host memory/skills do not exist — never allowed (D-host-layer).
    """
    if Workspace is not None and allowed_roots is not None:
        try:
            ws = Workspace.from_env()
            return [ws.workdir, *allowed_roots(ws)]
        except (OSError, RuntimeError, ValueError):
            return []
    return workdir_allow_roots()


def _permitted(path: Path, root: Path) -> bool:
    if is_denied_path(path):
        return False
    if _under(root, path):
        return True
    for base in _internal_roots():
        if _under(base, path):
            return True
    return False


def _pieces(text: str) -> list[str]:
    if text.startswith("-"):
        eq = text.find("=")
        return [] if eq < 0 else _pieces(text[eq + 1 :])
    raw = Path(text).expanduser()
    if raw.is_absolute() or ".." in raw.parts:
        return [text]
    if not any(ch.isspace() for ch in text):
        return [text]
    if (
        _WIN_ABS.search(text)
        or _UNC.search(text)
        or _EMBED_REL.search(text)
        or (os.name != "nt" and _POSIX_ABS.search(text))
    ):
        try:
            return [part for part in shlex.split(text, posix=(os.name != "nt")) if part]
        except ValueError:
            return text.split()
    return [text]


def _is_symlink(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def _piece_paths(piece: str, base: Path) -> list[Path]:
    if not piece or piece == "." or "://" in piece:
        return []
    if os.name == "nt" and re.fullmatch(r"/[A-Za-z?][\w.-]*", piece):
        return []
    if os.name == "nt":
        if re.match(r"/[A-Za-z][/\\]", piece):
            return [Path(piece)]
        if piece.startswith("\\") and not piece.startswith("\\\\"):
            return [Path(piece)]
    raw = Path(piece).expanduser()
    if raw.is_absolute() or ".." in raw.parts:
        return [raw if raw.is_absolute() else base / raw]
    if "/" in piece or "\\" in piece:
        return [base / raw]
    candidate = base / raw
    try:
        linked = candidate.is_symlink()
        exists = candidate.exists()
    except OSError:
        return [candidate]
    if linked or exists:
        return [candidate]
    return []


def _argv_paths(argv: Sequence[str], base: Path) -> list[Path]:
    found: list[Path] = []
    for index, arg in enumerate(argv):
        text = str(arg).strip()
        if not text:
            continue
        if index == 0:
            raw = Path(text).expanduser()
            if not raw.is_absolute() and (
                ".." in raw.parts or "/" in text or "\\" in text or _is_symlink(base / raw)
            ):
                found.append(base / raw)
            continue
        for piece in _pieces(text):
            found.extend(_piece_paths(piece, base))
        for match in _WIN_ABS.findall(text):
            found.append(Path(match))
        for match in _UNC.findall(text):
            found.append(Path(match))
        for match in _EMBED_REL.findall(text):
            found.append(base / match)
        if os.name != "nt":
            for match in _POSIX_ABS.findall(text):
                found.append(Path(match))
        else:
            for match in _NT_POSIX_DRIVE.findall(text):
                found.append(Path(match))
            for match in _NT_ROOTED.findall(text):
                found.append(Path(match))
    return found


def refuse_workspace(cwd: str | Path | None, argv: Sequence[str] = ()) -> str | None:
    """Refuse a cwd or command path that resolves outside the locked workspace.

    The lock is off unless ``AGENTS_WORKDIR_LOCK`` is truthy. Skills, modules,
    memory, traces, schedules, the host dir, and every entry of
    ``AGENTS_WORKDIR_ALLOW`` stay reachable. Symlink targets count.
    """
    root = workdir_root()
    if root is None:
        return None
    explicit: Path | None = None
    if cwd is not None and str(cwd).strip():
        explicit = Path(str(cwd)).expanduser()
        if not _permitted(explicit, root):
            return _ESCAPE
    base = explicit if explicit is not None else Path.cwd()
    try:
        base = base.resolve(strict=False)
    except (OSError, RuntimeError):
        return _ESCAPE
    for path in _argv_paths(argv, base):
        if not _permitted(path, root):
            return _ESCAPE
    return None

