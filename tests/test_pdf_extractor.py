"""
Tests for extract/pdf_extractor.py
"""

import os
import sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from extract.pdf_extractor import extract_pdf_content

FIXTURE_PDF = os.path.join(ROOT, "tests", "fixtures", "mock_leak_test.pdf")


class TestExtractPdfContentStructure:
    """Verify the return structure without a fixture PDF."""

    def _make_minimal_pdf(self, tmp_path):
        """Create a one-page PDF with one line of text using PyMuPDF."""
        import fitz

        pdf_path = str(tmp_path / "minimal.pdf")
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 100), "Hello test PDF", fontsize=12)
        doc.save(pdf_path)
        doc.close()
        return pdf_path

    def test_return_keys(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert "full_text" in result
        assert "tables" in result
        assert "pages" in result
        assert "metadata" in result

    def test_full_text_is_string(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert isinstance(result["full_text"], str)

    def test_pages_structure(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert isinstance(result["pages"], list)
        assert len(result["pages"]) >= 1
        page = result["pages"][0]
        assert "page_num" in page
        assert "text" in page
        assert page["page_num"] == 0

    def test_tables_is_list(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert isinstance(result["tables"], list)

    def test_metadata_is_dict(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert isinstance(result["metadata"], dict)

    def test_text_content(self, tmp_path):
        pdf_path = self._make_minimal_pdf(tmp_path)
        result = extract_pdf_content(pdf_path)
        assert "Hello test PDF" in result["full_text"]


class TestExtractPdfContentErrors:
    def test_missing_file_raises_file_not_found(self):
        with pytest.raises(FileNotFoundError, match="PDF file not found"):
            extract_pdf_content("/nonexistent/path/to/file.pdf")

    def test_invalid_file_raises_runtime_error(self, tmp_path):
        bad_file = tmp_path / "not_a_pdf.pdf"
        bad_file.write_bytes(b"This is not a valid PDF content at all.")
        with pytest.raises((RuntimeError, Exception)):
            extract_pdf_content(str(bad_file))


@pytest.mark.skipif(
    not os.path.exists(FIXTURE_PDF),
    reason="Fixture PDF not generated. Run: python tests/create_test_pdf.py",
)
class TestExtractPdfContentFixture:
    def test_fixture_pdf_text_contains_title(self):
        result = extract_pdf_content(FIXTURE_PDF)
        assert "LEAK TEST INSPECTION REPORT" in result["full_text"]

    def test_fixture_pdf_has_expected_fields(self):
        result = extract_pdf_content(FIXTURE_PDF)
        text = result["full_text"]
        assert "KLRX 205085" in text
        assert "150 PSI" in text
        assert "John Smith" in text
