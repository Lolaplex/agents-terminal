"""Stdlib-only PDF rasterization to PNG pages via system tools.

Probes ``pdftoppm`` (poppler, Linux/macOS), then PDFKit of macOS through
``osascript``. Fails loud with :class:`DocumentError` when no
rasterizer exists or the probe command yields no PNGs.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .docextract import DocumentError

# ``sips`` and ``qlmanage`` give only the first page.
_PDFKIT = """
ObjC.import('Quartz'); ObjC.import('AppKit');
function run(argv) {
  const pdf = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  if (pdf.isNil()) throw new Error('not a readable PDF');
  const count = Math.min(Number(pdf.pageCount), Number(argv[2]));
  for (let i = 0; i < count; i++) {
    const page = pdf.pageAtIndex(i);
    const box = page.boundsForBox($.kPDFDisplayBoxCropBox).size;
    const turned = Math.abs(Number(page.rotation)) % 180 === 90;
    const scale = Math.min(150 / 72, 4000 / Math.max(box.width, box.height));
    const size = turned ? $.NSMakeSize(box.height * scale, box.width * scale)
                        : $.NSMakeSize(box.width * scale, box.height * scale);
    const image = page.thumbnailOfSizeForBox(size, $.kPDFDisplayBoxCropBox);
    const bitmap = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation);
    const png = bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
    png.writeToFileAtomically(argv[1] + '/page-' + String(i + 1).padStart(3, '0') + '.png', true);
  }
}
"""

__all__ = ["available_rasterizer", "rasterize_pdf", "DocumentError"]


def available_rasterizer() -> str | None:
    """The first rasterizer present on PATH: pdftoppm or osascript."""
    for tool in ("pdftoppm", "osascript"):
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
        raise DocumentError("no PDF rasterizer available (install poppler)")

    before = {p.name for p in out.glob("*.png")}
    if tool == "pdftoppm":
        _run(["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(src), str(out / "page")])
    else:
        _run(["osascript", "-l", "JavaScript", "-e", _PDFKIT, str(src.resolve()), str(out.resolve()), str(max_pages)])

    pages = sorted(p for p in out.glob("*.png") if p.name not in before)
    if not pages:
        raise DocumentError("the PDF has no page that could be shown")
    return pages
