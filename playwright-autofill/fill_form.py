"""
fill_form.py — Connects to an already-open Chrome browser via CDP and fills
form fields on the current page using data extracted from a PDF.

Usage:
    python fill_form.py path/to/document.pdf

Prerequisites:
    Chrome must be running with --remote-debugging-port=9222.
    See README.md for the exact launch commands per OS.
"""

import argparse
import time

from playwright.sync_api import sync_playwright, Error as PlaywrightError

from mock_api import get_extracted_data
from field_mapping import FIELD_MAPPING

CDP_ENDPOINT = "http://localhost:9222"
FILL_DELAY_MS = 200  # Delay between fields (ms) — helps reactive frameworks settle


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Auto-fill a web form using data extracted from a PDF."
    )
    parser.add_argument(
        "pdf_path",
        help="Path to the PDF file to extract data from.",
    )
    return parser.parse_args()


def connect_to_browser(playwright):
    """Connect to an already-running Chrome instance via CDP."""
    try:
        browser = playwright.chromium.connect_over_cdp(CDP_ENDPOINT)
        return browser
    except Exception as exc:
        print(
            f"\n❌  Could not connect to Chrome at {CDP_ENDPOINT}.\n"
            "    Make sure Chrome is running with the remote debugging flag:\n\n"
            "    Windows:\n"
            '      "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"'
            " --remote-debugging-port=9222 --user-data-dir=%TEMP%\\chrome-debug\n\n"
            "    macOS:\n"
            '      /Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome'
            " --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-debug\n\n"
            "    Linux:\n"
            "      google-chrome --remote-debugging-port=9222"
            " --user-data-dir=/tmp/chrome-debug\n"
        )
        raise SystemExit(1) from exc


def get_active_page(browser):
    """Return the first page from the browser's first context."""
    contexts = browser.contexts
    if not contexts:
        print(
            "❌  No browser contexts found.\n"
            "    Please open a tab in Chrome and navigate to the form page first."
        )
        raise SystemExit(1)

    pages = contexts[0].pages
    if not pages:
        print(
            "❌  No open tabs found in the first browser context.\n"
            "    Please open a tab in Chrome and navigate to the form page first."
        )
        raise SystemExit(1)

    return pages[0]


def display_extracted_data(data: dict) -> None:
    print("\n📋  Extracted data:")
    for key, value in data.items():
        print(f"    {key:<18} {value}")
    print()


def fill_fields(page, data: dict) -> tuple[int, int]:
    """
    Fill form fields based on FIELD_MAPPING.

    Returns:
        (filled_count, skipped_count)
    """
    filled = 0
    skipped = 0

    for field_key, selector in FIELD_MAPPING.items():
        value = data.get(field_key)
        if value is None:
            print(f"  ⚠️   {field_key:<18} no data available — skipping")
            skipped += 1
            continue

        try:
            element = page.query_selector(selector)
        except PlaywrightError as exc:
            print(f"  ⚠️   {field_key:<18} selector error ({exc}) — skipping")
            skipped += 1
            continue

        if element is None:
            print(
                f"  ⚠️   {field_key:<18} selector '{selector}' not found on page — skipping"
            )
            skipped += 1
            continue

        page.fill(selector, value)

        # Dispatch input + change events so reactive frameworks (React, Vue, Angular)
        # pick up the programmatic change.
        page.dispatch_event(selector, "input", {"bubbles": True})
        page.dispatch_event(selector, "change", {"bubbles": True})

        print(f"  ✅  {field_key:<18} filled  →  {value}")
        filled += 1

        page.wait_for_timeout(FILL_DELAY_MS)

    return filled, skipped


def main() -> None:
    args = parse_args()

    # --- Extract data (mocked for now) ---
    data = get_extracted_data(args.pdf_path)
    display_extracted_data(data)

    # --- Connect to browser and fill form ---
    with sync_playwright() as playwright:
        browser = connect_to_browser(playwright)
        page = get_active_page(browser)

        print(f"🌐  Active page: {page.url}\n")
        print("✏️   Filling fields...\n")

        filled, skipped = fill_fields(page, data)

    # --- Summary ---
    total = filled + skipped
    print(
        f"\n{'─' * 40}\n"
        f"  Done.  Filled: {filled}/{total}   Skipped: {skipped}/{total}\n"
        f"{'─' * 40}\n"
        "  Review the form in Chrome and submit manually when ready."
    )


if __name__ == "__main__":
    main()
