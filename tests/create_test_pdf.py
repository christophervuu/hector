"""
Generate a mock leak test inspection PDF for testing.

Run:
    python tests/create_test_pdf.py

Output:
    tests/fixtures/mock_leak_test.pdf
"""

import os
import sys

# Allow running from any working directory
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import fitz  # PyMuPDF

OUTPUT_PATH = os.path.join(ROOT, "tests", "fixtures", "mock_leak_test.pdf")

COMPONENT_ROWS = [
    ["LPT", "Hydrostatic", "TW-001", "Yes", "72", "F", "Pass", "", "", "N/A", "", ""],
    ["Manway", "Liquid Film", "TW-002", "Yes", "71", "F", "Pass", "", "", "N/A", "", ""],
    [
        "Safety Valve",
        "Liquid Film",
        "TW-001",
        "No",
        "70",
        "F",
        "Fail",
        "CC-03",
        "Retightened",
        "Pass",
        "",
        "",
    ],
    [
        "Outlet Valve",
        "Hydrostatic",
        "TW-003",
        "Yes",
        "72",
        "F",
        "Pass",
        "",
        "",
        "N/A",
        "",
        "",
    ],
]

COMPONENT_HEADERS = [
    "Component",
    "L Method",
    "Torque ID",
    "Torque Test",
    "Temp",
    "UOM",
    "Test1 Result",
    "Test1 CC",
    "Test1 RM",
    "Test2 Result",
    "Test2 CC",
    "Test2 RM",
]


def create_mock_pdf():
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)  # US Letter

    # -----------------------------------------------------------------------
    # Title
    # -----------------------------------------------------------------------
    page.insert_text(
        (72, 60),
        "LEAK TEST INSPECTION REPORT",
        fontsize=16,
        fontname="helv",
        color=(0, 0, 0),
    )

    # -----------------------------------------------------------------------
    # Header fields
    # -----------------------------------------------------------------------
    headers = [
        ("Inspection Date:", "01/26/2026"),
        ("Asset Number:", "KLRX 205085"),
        ("Test Pressure:", "150 PSI"),
        ("Inspector Name:", "John Smith"),
        ("Cert Level:", "Level II"),
    ]

    y = 100
    for label, value in headers:
        page.insert_text((72, y), label, fontsize=10, fontname="helv", color=(0, 0, 0))
        page.insert_text((200, y), value, fontsize=10, fontname="helv", color=(0, 0, 0))
        y += 20

    # -----------------------------------------------------------------------
    # Component table — drawn as lines + text
    # -----------------------------------------------------------------------
    y += 20
    page.insert_text(
        (72, y), "Component Test Results:", fontsize=11, fontname="helv", color=(0, 0, 0)
    )
    y += 16

    col_widths = [70, 70, 50, 50, 35, 30, 50, 40, 60, 50, 40, 50]
    col_x = [72]
    for w in col_widths[:-1]:
        col_x.append(col_x[-1] + w)

    row_height = 16
    all_rows = [COMPONENT_HEADERS] + COMPONENT_ROWS

    for row_idx, row in enumerate(all_rows):
        for col_idx, cell in enumerate(row):
            x = col_x[col_idx]
            page.insert_text(
                (x, y),
                str(cell),
                fontsize=7,
                fontname="helv",
                color=(0, 0, 0),
            )
        y += row_height

    doc.save(OUTPUT_PATH)
    doc.close()
    print(f"Mock PDF created: {OUTPUT_PATH}")


if __name__ == "__main__":
    create_mock_pdf()
