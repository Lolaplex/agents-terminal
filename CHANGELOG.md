# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- Without a lock, `run --cwd`, `write` and `edit` reach folders outside the workspace, as `read` and `list` already did. With a lock, and for host secrets and keys, nothing changes.
- Windows: `npm` and other batch files start, `dir` and PowerShell commands run without naming a shell, programs find the person's folders (`USERPROFILE`, `APPDATA`, ...), and output in the console code page is readable.

### Added
- Added stdlib-only PDF page rasterizer `agents_terminal.pdfimage` (`rasterize_pdf`, `available_rasterizer`) with `pdftoppm` or, on macOS, PDFKit. Both give all pages up to the limit. Loud errors when unavailable.
- `run` and `bg` take `--cwd DIR`, a folder inside the workspace. Agents no longer need a shell with `cd` for it.
- `read` extracts text from XLSX (one tab-separated line per row, a heading per sheet) and PPTX (slide by slide) with the standard library.
- `AGENTS_WORKDIR_ALLOW` roots (pathsep-separated, with the deprecated workspace alias preserved) are readable by `read`, `list`, `grep`/`search`, `stat`, and the new `glob` command. Resolution keeps realpath, symlink, traversal, and `denied_paths` confinement; `write` and `edit` still refuse those roots because the allowlist is read-only.
- `glob PATTERN [PATH] [--root PATH] [--limit N] [--json]` matches regular files with slash-aware `*`/`?`/`**` semantics, skips VCS and generated dependency directories during walks, and reports `files_searched` plus `truncated`. It is published in `--help-json` as `side_effects: "read-only"`.
- `grep`/`search` JSON output now reports exact `files_searched` after file selection and `--glob` filtering.
- `--help-json` emits `cordis_expose: true` so agents-harness auto-mounts this package's commands as Cordis tools when no checked-in manifest exists (#32/#34).
- Notify-on-complete: when `AGENTS_TERMINAL_NOTIFY_URL` is set, the `bg` supervisor POSTs one JSON (`text`, `proc`, `argv`, `code`, `stdout_tail`, `stderr_tail`) to that webhook on child exit — e.g. a relay `/v1/alert` — so a finished proc lands as a message instead of burning model calls on idle `proc poll` loops. `AGENTS_TERMINAL_NOTIFY_SECRET` sends an `X-Relay-Secret` header. `proc` payloads report `notified`/`notify_error`; delivery failures never fail the proc.
- `abi/OPENSHELL-BG.md`: investigation of an openshell-backed `bg`. Persistent named sandboxes (`sandbox create --detach`) plus `sandbox exec` and tar-over-SSH `download` cover the proc model; recommendation is a persistent sandbox behind an opt-in env switch, pending verification on a real gateway host. Refusal stays in place meanwhile.
- `bg --pty` runs the child on a pseudo-terminal (POSIX only): merged stdin/stdout/stderr stream lands in `out.log`, `proc write` types into the tty. Enables TUIs and interactive tools. Windows refuses with `pty mode requires a POSIX host`. `proc` payloads carry `pty` and `error` fields.
- `ssh` driver (`AGENTS_TERMINAL_DRIVER=ssh`): runs argv on a remote host via `ssh -o BatchMode=yes`. Env config `AGENTS_TERMINAL_SSH_HOST` (required), `_USER`, `_KEY`, `_PORT`, `_DIR` (remote workdir). Each argv element is `shlex.quote`d; `auto` never selects ssh. `bg` still refuses off the subprocess driver.
- `read` extracts text from PDF and DOCX files (stdlib only: ZIP+XML for DOCX paragraphs, zlib-stream `Tj`/`TJ` operators for PDF). Payload `encoding` reports `pdf`/`docx`; unreadable documents refuse with `unreadable document`. Extraction is capped at 64 MB.
- `read` transcodes UTF-16 files (LE/BE, BOM or NUL-density heuristic) to UTF-8 instead of refusing them as binary. The JSON payload reports `encoding` (`utf-8`, `utf-16-le`, `utf-16-be`). Short binary blobs still refuse.
- `run` auto-backgrounds argv that ends in a `&` marker (`cmd &`, `cmd&`, or a single `"cmd args &"` string) via the `bg` machinery and returns an `auto_backgrounded proc_<id>` receipt instead of blocking. Opaque string args (e.g. `bash -c 'x &'`) are left alone. `bg` strips the same marker before spawning.
- Signal-death explanations: `run`/`proc` results annotate signal-style exits — POSIX `-N` and shell `128+N` codes map to names (`SIGKILL: killed; likely OOM kill or external kill`), Windows NTSTATUS codes to `STATUS_*` names (`STATUS_ACCESS_VIOLATION`, `STATUS_CONTROL_C_EXIT`). `proc` payloads carry `exit_note`; text output appends it to `exit=N`.

### Changed
- `policy._internal_roots()` now delegates to `agents_workspace.allowed_roots()` (single source for the lock allow list); the terminal still prepends the active workdir. Behaviour unchanged.
- Tests pin `AGENTS_HOST_DIR` instead of the removed `AGENTS_HOME` alias; the internal-dirs fixture reads host infra (`run/`) rather than the host root, matching the host-is-infra-only model.

### Added
- `bg -- <argv...>` spawns argv detached as a background process and prints `proc_<id>`. A per-proc `agents_terminal.procsup` supervisor execs argv with `shell=False` (no batch file or shell line, so metacharacters in arguments can never form a second command), feeds `in.txt` appends to the child stdin on every platform, and writes `exit.json` with the exact code. Per-proc state (`meta.json`, `out.log`, `err.log`, `in.txt`, `exit.json`) lives under `AGENTS_TERMINAL_PROCS_DIR` (default `<workspace>/procs`). `bg` is refused when the effective driver is openshell — a detached host process would bypass the sandbox; `driver=auto` resolves the same way `run` does.
- `proc <action>` (alias `process`) manages background processes: `list`, `poll`, `wait --timeout SEC`, `log --stream out|err|both --tail N`, `kill` (kills the process tree; taskkill `/T` on Windows plus a KILL_ON_JOB_CLOSE job so a dead supervisor never orphans the child, process-group TERM→KILL on POSIX), `write --data TEXT` appends to the stdin feed on all platforms. `proc` accepts the id positionally or via `--id`. Both commands are published via `--help-json` as mutating.

### Changed
- `.mailmap` maps legacy `Klix`/`Felix Kempf` author names to `Klix927` (no history rewrite; display only).

### Changed
- abi docs/README name `AGENTS_WORKDIR`/`AGENTS_WORKDIR_LOCK`/`AGENTS_WORKDIR_ALLOW`
  and the `<ws>/work` default; old `AGENTS_WORKSPACE_*`/`AGENTS_HOME` names
  only appear as deprecated-alias notes.

### Changed
- Renames via shared alias helper: `workdir()`/`workdir_root()` replace `work_root()`/`workspace_dir()`/`workspace_root()` (deprecated aliases warn); `AGENTS_WORKDIR_LOCK` (alias `AGENTS_WORKSPACE_LOCK`), `AGENTS_WORKDIR_ALLOW` (alias `AGENTS_WORKSPACE_ALLOW`), `AGENTS_WORKSPACE_DIR` only a deprecated alias of `AGENTS_WORKDIR`.
- The workspace boundary is its own switch. `AGENTS_WORKSPACE_DIR` only names the working directory; `AGENTS_WORKSPACE_LOCK=1|true|yes|on` confines `run` and every path to it. A host that sets a working directory is no longer confined by accident.
- `AGENTS_WORKSPACE_ALLOW` adds allowed roots
- Lock internal roots now come from the resolver: workdir + the active workspace dir + host infra (keys, secrets, run, cache, logs, clients, agents.json, mcp.json, users.json). `~/.agents` is no longer implicitly allowed; under a different host it counts as a foreign tree and is denied.
- Update-check cache lives at `<host>/cache/updates/`., separated by the OS path separator.

### Added
- Read-only commands `list`, `read`, `grep` (`search`), and `stat`. They observe the workspace root and cannot create, modify, delete, or spawn a process. `read` accepts `--offset` (1-based line) and `--limit`.
- `write PATH [--stdin | --content TEXT] [--create-only] [--json]`. Writes UTF-8 text inside the workspace root, creates missing parent directories inside the root, and writes atomically with `os.replace`. An existing file keeps its line endings; a new file uses LF. A symlink, directory, or binary target is refused.
- `edit PATH --old TEXT --new TEXT [--replace-all] [--stdin-json] [--json]`. Exact string replacement with no regex. `--old` must match exactly once unless `--replace-all`; failures leave the file unchanged. An exact match on the file's own bytes wins, so a file with mixed line endings keeps every byte it had; only when that finds nothing does matching fall back to line-ending tolerance. `--stdin-json` reads `{"old", "new"}` from stdin for multi-line edits without shell quoting. Text output is a unified diff plus a summary line.
- `--help-json` declares per-command side effects. Canonical field `commands.<name>.side_effects` is `read-only` or `mutating`. `mutates` and MCP `annotations.readOnlyHint` mirror that fact. `run`, `write`, and `edit` are `mutating`. Missing `side_effects` metadata means mutating. See `abi/METADATA.md`.

### Security
- A set workspace refuses tool paths and working directories outside that root. Skills, modules, memory, traces, schedules, and the agent home stay reachable. An unset or blank workspace leaves commands unchanged.
- Without `O_NOFOLLOW` or `dir_fd`, read-only commands fail closed: the real path must stay inside the root, and symlinks, junctions, and reparse points are rejected before an open. `stat` uses that same confinement. `write` and `edit` reuse it.

## [0.0.5] - 2026-10-06

### Added
- CLI (and MCP, when present) check PyPI at most once per day for a newer release and print one stderr / tool-response line (`uv tool upgrade …`). Disabled with `AGENTS_NO_UPDATE_CHECK=1` or when `CI` is set; offline/timeout stays silent.

## [0.0.4] - 2026-09-26

### Added
- ABI contract in `abi/` for policy, drivers, and the `run` command.

### Changed
- README documents the single `run` command, driver selection, and env allowlist including `AGENTS_TERMINAL_EXTRA_ENV` and `AGENTS_TERMINAL_ENV_PASSTHROUGH`.

## [0.0.3] - 2026-09-26

### Changed
- CI runs only on pull requests to `main`.
- Refined README with full benchmark specification (architecture diagram, security rationale, environment configuration table, and testing instructions).

### Added
- Forward `GITHUB_TOKEN`, `GH_TOKEN`, and git author env vars by default in terminal policy.
- Support `AGENTS_TERMINAL_ENV_ALLOW`, `AGENTS_TERMINAL_EXTRA_ENV`, and `AGENTS_TERMINAL_ENV_PASSTHROUGH` for extra environment forwarding.
- Default execution CWD to resolved `workspace_dir()` (`AGENTS_WORKSPACE_DIR` or `~/.agents/workspace`) with automatic directory creation.

### Removed
- GitHub Release is no longer cut automatically on `v*.*.*` tags (manual `gh release create` from CHANGELOG instead).

## [0.0.2] - 2026-09-05

### Added
- Policy-bound sandbox CLI for coding agents.
- Dual drivers: `subprocess` fallback and `openshell` container isolation.
- Structured JSON API (`--help-json`) and Cordis `call_job mcp.terminal`.

[Unreleased]: https://github.com/Lolaplex/agents-terminal/compare/v0.0.5...HEAD
[0.0.5]: https://github.com/Lolaplex/agents-terminal/compare/v0.0.4...v0.0.5
[0.0.4]: https://github.com/Lolaplex/agents-terminal/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/Lolaplex/agents-terminal/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/Lolaplex/agents-terminal/releases/tag/v0.0.2
