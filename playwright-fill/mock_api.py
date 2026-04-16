"""
mock_api.py — Simulates a PDF extraction API for the playwright-fill tool.

In production, replace the body of extract_fields_from_pdf() with a real HTTP
call that POSTs the PDF file to an extraction endpoint and returns the parsed
field values as a dictionary. Example real implementation:

    import aiohttp, aiofiles

    async def extract_fields_from_pdf(pdf_path: str) -> dict:
        async with aiofiles.open(pdf_path, 'rb') as f:
            data = await f.read()
        async with aiohttp.ClientSession() as session:
            async with session.post(
                'https://api.example.com/extract',
                data={'file': data},
                headers={'Authorization': 'Bearer YOUR_TOKEN'},
            ) as resp:
                resp.raise_for_status()
                return await resp.json()

The function signature and return shape (dict[str, str | list]) must stay the
same so that fill_form.py requires no changes when the real API is wired in.
"""

import json
import os


async def extract_fields_from_pdf(pdf_path: str) -> dict:
    """
    Mock: load field values from mock_data.json in the same directory.

    In production this would POST the PDF to an extraction API and return
    structured field data keyed by the field names in config.json.

    Args:
        pdf_path: Path to the PDF file (not read in this mock implementation).

    Returns:
        Dictionary mapping field names to string values (or lists of strings
        for multi-value fields).
    """
    mock_data_path = os.path.join(os.path.dirname(__file__), "mock_data.json")
    with open(mock_data_path, "r", encoding="utf-8") as fh:
        return json.load(fh)
