"""
PDF text and table extraction using PyMuPDF (fitz).
"""

import fitz  # PyMuPDF


def extract_pdf_content(pdf_path: str) -> dict:
    """
    Extract text, tables, and metadata from a PDF file.

    Returns:
        {
            "full_text": "...",
            "tables": [{"page": 0, "rows": [["cell", "cell"], ...]}],
            "pages": [{"page_num": 0, "text": "..."}],
            "metadata": {"author": "...", "title": "...", ...}
        }

    Raises:
        FileNotFoundError: If the PDF file does not exist.
        RuntimeError: If the PDF cannot be opened or is not a valid PDF.
    """
    import os

    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        raise RuntimeError(f"Could not open PDF '{pdf_path}': {exc}") from exc

    if doc.is_encrypted:
        raise RuntimeError(f"PDF is encrypted and cannot be read: {pdf_path}")

    full_text_parts = []
    pages = []
    tables = []

    for page_index in range(len(doc)):
        page = doc[page_index]

        # Text extraction
        page_text = page.get_text("text")
        full_text_parts.append(page_text)
        pages.append({"page_num": page_index, "text": page_text})

        # Table extraction — PyMuPDF 1.23+; skip gracefully if unavailable
        try:
            found_tables = page.find_tables()
            for table in found_tables.tables:
                rows = table.extract()
                # Normalise cells: convert None to empty string
                normalised_rows = [
                    [str(cell) if cell is not None else "" for cell in row]
                    for row in rows
                ]
                tables.append({"page": page_index, "rows": normalised_rows})
        except Exception:
            # find_tables() may not be available on older PyMuPDF builds,
            # or may fail on a specific page — skip silently.
            pass

    full_text = "\f".join(full_text_parts)  # form-feed as page separator
    metadata = doc.metadata or {}

    doc.close()

    return {
        "full_text": full_text,
        "tables": tables,
        "pages": pages,
        "metadata": metadata,
    }
