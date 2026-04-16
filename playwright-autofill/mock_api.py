"""
mock_api.py — Simulates a PDF extraction API.

Replace the body of get_extracted_data() with a real HTTP call once the
production API is available. The function signature and return shape should
remain the same so that fill_form.py requires no changes.
"""

import time


def get_extracted_data(pdf_path: str) -> dict:
    """
    Simulate calling a PDF extraction API.

    Args:
        pdf_path: Path to the PDF file (not actually read in this mock).

    Returns:
        Dictionary of field names to extracted values.
    """
    print(f"📄 [MOCK] Extracting data from: {pdf_path}")
    time.sleep(1)  # Simulate API latency

    return {
        "name": "John Doe",
        "date": "2026-04-06",
        "amount": "1500.00",
        "invoice_number": "INV-2026-0042",
        "address": "123 Main St, Springfield, IL 62701",
        "email": "john.doe@example.com",
    }
