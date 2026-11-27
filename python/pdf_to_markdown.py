"""Convert a digital PDF to page-numbered Markdown and optional page images."""

import argparse
import re
import sys
from pathlib import Path


def convert_pdf(source: Path, output: Path, image_pages: list[int]) -> list[int]:
    """Write Markdown and requested page images; return pages with little extracted text."""
    try:
        import pymupdf
    except ModuleNotFoundError as exc:
        if exc.name != "pymupdf":
            raise
        raise RuntimeError("PyMuPDF 2.x is required; see .agents/skills/pdf/SKILL.md") from exc

    if not source.is_file():
        raise ValueError(f"Input is not a file: {source}")
    if not output.parent.is_dir():
        raise ValueError(f"Output directory does not exist: {output.parent}")
    if output.suffix.lower() != ".md":
        raise ValueError("Output must have a .md extension")
    if not hasattr(pymupdf.Document, "to_markdown"):
        raise RuntimeError("PyMuPDF 2.x is required for Markdown extraction")

    with pymupdf.open(source) as document:
        if not document.is_pdf:
            raise ValueError("Input must be a PDF")
        if document.needs_pass:
            raise ValueError("Password-protected PDFs are not supported")
        if document.page_count == 0:
            raise ValueError("PDF has no pages")
        pages = sorted(set(image_pages))
        if any(page < 1 or page > document.page_count for page in pages):
            raise ValueError(f"Image page numbers must be between 1 and {document.page_count}")

        images = [output.with_name(f"{output.stem}-page-{page}.png") for page in pages]
        for path in [output, *images]:
            if path.exists() or path.is_symlink():
                raise FileExistsError(f"Refusing to overwrite: {path}")

        chunks = document.to_markdown(page_chunks=True, use_ocr=False, show_progress=False)
        if not isinstance(chunks, list) or len(chunks) != document.page_count:
            raise RuntimeError("Extractor returned an unexpected number of pages")

        markdown = []
        sparse_pages = []
        for number, chunk in enumerate(chunks, 1):
            if (
                not isinstance(chunk, dict)
                or not isinstance(chunk.get("metadata"), dict)
                or not isinstance(chunk.get("text"), str)
            ):
                raise RuntimeError("Extractor returned an invalid page")
            if chunk["metadata"].get("page_number") != number:
                raise RuntimeError("Extractor returned pages in an unexpected order")
            text = chunk["text"].strip()
            if len(re.sub(r"\W", "", text)) < 80:
                sparse_pages.append(number)
            markdown.append(f"## PDF page {number}\n\n{text}\n")

        for page, image in zip(pages, images, strict=True):
            png = document[page - 1].get_pixmap(dpi=120).tobytes("png")
            with image.open("xb") as file:
                file.write(png)
        with output.open("x", encoding="utf-8") as file:
            file.write("\n".join(markdown))

    return sparse_pages


def main(argv: list[str] | None = None) -> int:
    """Run the PDF-to-Markdown command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="input PDF")
    parser.add_argument("output", type=Path, help="new Markdown file")
    parser.add_argument(
        "--images",
        type=int,
        nargs="+",
        default=[],
        metavar="PAGE",
        help="render selected 1-based PDF page numbers next to the Markdown",
    )
    args = parser.parse_args(argv)
    try:
        sparse_pages = convert_pdf(args.source, args.output, args.images)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}. Partial output files may remain.", file=sys.stderr)
        return 1
    if sparse_pages:
        print(
            "Warning: little extracted text on PDF pages "
            f"{', '.join(map(str, sparse_pages))}; check the originals and consider OCR.",
            file=sys.stderr,
        )
    print("Review tables and figures against the PDF; images are not interpreted.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
