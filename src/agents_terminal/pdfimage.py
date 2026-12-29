"""Stdlib-only PDF rasterization to PNG pages via system tools.

Probes ``pdftoppm`` (poppler, Linux/macOS), then macOS ``sips``, then
macOS ``qlmanage``. Fails loud with :class:`DocumentError` when no
rasterizer exists or the probe command yields no PNGs.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .docextract import DocumentError

__all__ = ["available_rasterizer", "rasterize_pdf", "DocumentError"]


def available_rasterizer() -> str | None:
    """The first rasterizer present on PATH: pdftoppm, sips or qlmanage."""
    for tool in ("pdftoppm", "sips", "qlmanage"):
        if shutil.which(tool):
            return tool
    return None


def _run(argv: list[str]) -> None:
    proc = subprocess.run(argv, capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise DocumentError(f"PDF rasterizer failed: {' '.join(argv[:1])} rc={proc.returncode}")


def rasterize_pdf(path: Path | str, out_dir: Path | str, max_pages: int = 5) -> list[Path]:
    """Rasterize up to ``max_pages`` of the PDF to PNGs in ``out_dir``.

    Returns the sorted PNG paths. Raises DocumentError when no system
    rasterizer is available or the conversion yields nothing.
    """
    src, out = Path(path), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tool = available_rasterizer()
    if tool is None:
        raise DocumentError("no PDF rasterizer available (install poppler/pdftoppm or use macOS sips/qlmanage)")

    before = {p.name for p in out.glob("*.png")}
    if tool == "pdftoppm":
        _run(["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(src), str(out / "page")])
    elif tool == "sips":
        _run(["sips", "-s", "format", "png", str(src), "--out", str(out / "page-1.png")])
    else:  # qlmanage renders the first page thumbnail
        _run(["qlmanage", "-t", "-s", "2048", "-o", str(out), str(src)])

    pages = sorted(p for p in out.glob("*.png") if p.name not in before)
    # qlmanage names output <name>.pdf.png / page-1.png style; keep only up to max_pages.
    pages = pages[:max_pages]
    if not pages:
        raise DocumentError("no PDF rasterizer available (install poppler/pdftoppm or use macOS sips/qlmanage)")
    return pages
