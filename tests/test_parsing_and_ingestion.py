from pathlib import Path

import pytest

from contractiq.identity import normalize_contract_id
from contractiq.ingestion.store import DocumentRepository, identify_contract
from contractiq.parsing.errors import ParserError
from contractiq.parsing.pdfplumber_parser import PdfPlumberParser
from contractiq.parsing.pypdfium_parser import PdfiumParser
from contractiq.parsing.quality import needs_ocr
from contractiq.parsing.document import assemble_document


PDF_DIR_NAME = "pdfs"


def _pdfs(cuad_root: Path) -> list[Path]:
    files = sorted((cuad_root / PDF_DIR_NAME).glob("*.pdf"))
    if len(files) < 2:
        pytest.fail("expected two real CUAD PDFs under data/raw/cuad/pdfs")
    return files


def test_pdfium_reads_real_cuad_pdfs_with_stable_offsets(cuad_root: Path) -> None:
    parser = PdfiumParser()
    assert parser.name == "pypdfium2"
    for path in _pdfs(cuad_root):
        document = parser.parse(path)
        assert document.pages
        assert document.parser_version
        assert not needs_ocr(document, min_alnum_chars=40)
        for page in document.pages:
            assert document.text[page.document_char_start : page.document_char_end] == page.text
        quote = "Agreement"
        start = document.text.find(quote)
        assert start >= 0
        assert document.text[start : start + len(quote)] == quote


def test_pdfplumber_also_reads_the_same_files(cuad_root: Path) -> None:
    parser = PdfPlumberParser()
    for path in _pdfs(cuad_root):
        document = parser.parse(path)
        assert len(document.pages) >= 1
        assert not needs_ocr(document, min_alnum_chars=40)
        assert parser.name == "pdfplumber"


def test_sparse_text_is_flagged_for_ocr_and_not_run() -> None:
    blank = assemble_document("fixture", "0", [" \n ", ""])
    assert needs_ocr(blank, min_alnum_chars=40)
    rich = assemble_document("fixture", "0", ["A" * 40])
    assert not needs_ocr(rich, min_alnum_chars=40)


def test_corrupt_pdf_raises_parser_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4\nthis is not a real pdf")
    with pytest.raises(ParserError):
        PdfiumParser().parse(path)


def test_ingestion_hashes_and_identifies_without_labels(tmp_path: Path, cuad_root: Path) -> None:
    source = _pdfs(cuad_root)[0]
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    contract_id = normalize_contract_id(source.name)
    known = {contract_id}
    first = repository.add_pdf(source, cuad_contract_id=identify_contract(source.name, known))
    second = repository.add_pdf(source, cuad_contract_id=contract_id)
    assert first.document_id == first.sha256 == second.document_id
    assert first.cuad_contract_id == contract_id
    assert Path(first.blob_path).read_bytes() == source.read_bytes()
    assert identify_contract("not-a-contract.pdf", known) is None
    repository.close()

    other = tmp_path / "notes.pdf"
    other.write_bytes(b"not a pdf")
    repository = DocumentRepository(tmp_path / "docs.sqlite", tmp_path / "blobs")
    with pytest.raises(ValueError):
        repository.add_pdf(other)
    repository.close()
