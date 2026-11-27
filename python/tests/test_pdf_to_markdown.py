import sys
from types import SimpleNamespace

import pytest

from pdf_to_markdown import convert_pdf


class FakeDocument:
    is_pdf = True
    needs_pass = False
    page_count = 2

    def __init__(self) -> None:
        self.chunks = [
            {"metadata": {"page_number": 1}, "text": "first page " * 10},
            {"metadata": {"page_number": 2}, "text": "short"},
        ]

    def __enter__(self) -> "FakeDocument":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def to_markdown(self, **kwargs: object) -> list[dict]:
        assert kwargs["use_ocr"] is False
        return self.chunks

    def __getitem__(self, index: int) -> SimpleNamespace:
        return SimpleNamespace(
            get_pixmap=lambda dpi: SimpleNamespace(tobytes=lambda fmt: f"page {index + 1}".encode())
        )


@pytest.fixture
def document(monkeypatch: pytest.MonkeyPatch) -> FakeDocument:
    fake = FakeDocument()
    monkeypatch.setitem(
        sys.modules,
        "pymupdf",
        SimpleNamespace(Document=FakeDocument, open=lambda path: fake),
    )
    return fake


def test_writes_page_markers_and_requested_images(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    output = tmp_path / "result.md"

    sparse = convert_pdf(source, output, [2])

    assert output.read_text(encoding="utf-8") == (
        f"## PDF page 1\n\n{'first page ' * 9}first page\n\n## PDF page 2\n\nshort\n"
    )
    assert (tmp_path / "result-page-2.png").read_bytes() == b"page 2"
    assert sparse == [2]


def test_invalid_image_page_creates_no_output(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    output = tmp_path / "result.md"

    with pytest.raises(ValueError, match="between 1 and 2"):
        convert_pdf(source, output, [3])
    assert not output.exists()


def test_unexpected_page_order_creates_no_output(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    output = tmp_path / "result.md"
    document.chunks[1]["metadata"]["page_number"] = 1

    with pytest.raises(RuntimeError, match="unexpected order"):
        convert_pdf(source, output, [])
    assert not output.exists()


def test_invalid_extractor_page_creates_no_output(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    output = tmp_path / "result.md"
    document.chunks[0]["text"] = None

    with pytest.raises(RuntimeError, match="invalid page"):
        convert_pdf(source, output, [])
    assert not output.exists()


def test_missing_input_creates_no_output(tmp_path, document) -> None:
    output = tmp_path / "result.md"

    with pytest.raises(ValueError, match="Input is not a file"):
        convert_pdf(tmp_path / "missing.pdf", output, [])
    assert not output.exists()


def test_password_protected_pdf_is_rejected(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    document.needs_pass = True
    output = tmp_path / "result.md"

    with pytest.raises(ValueError, match="Password-protected"):
        convert_pdf(source, output, [])
    assert not output.exists()


def test_existing_image_is_not_overwritten(tmp_path, document) -> None:
    source = tmp_path / "source.pdf"
    source.touch()
    output = tmp_path / "result.md"
    image = tmp_path / "result-page-1.png"
    image.write_bytes(b"existing")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        convert_pdf(source, output, [1])
    assert image.read_bytes() == b"existing"
    assert not output.exists()
