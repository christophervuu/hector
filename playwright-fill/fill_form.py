"""
fill_form.py — Connects to an already-open Chrome browser via CDP and fills
form fields on the current page.

Reads a config.json exported from the Field Mapper Chrome extension, loads
field values (from a data file or a mock PDF-extraction API), then targets the
correct iframe context for each field and fills it.

Usage:
    python fill_form.py [--config config.json] [--data mock_data.json]
    python fill_form.py [--config config.json] [--pdf invoice.pdf]
    python fill_form.py --dry-run

Options:
    --config  Path to the exported field mapping (default: config.json).
    --data    Path to a JSON file of field values. Overrides --pdf.
    --pdf     Path to the source PDF (mock only — file need not exist).
    --dry-run Print what would be filled without touching the browser.

Prerequisites:
    Chrome must be running with --remote-debugging-port=9222.
    See README.md for the exact launch commands per OS.
"""

import argparse
import asyncio
import json
import os
import re
from datetime import datetime
from urllib.parse import unquote

from playwright.async_api import async_playwright, Error as PlaywrightError
from mock_api import extract_fields_from_pdf

CDP_ENDPOINT = "http://localhost:9222"


# ── Mock PDF API ──────────────────────────────────────────────────────────────

def mock_pdf_api(pdf_path: str) -> dict:
    """
    Simulates calling an API that extracts structured data from a PDF.
    In production, this would POST the PDF to an endpoint and return parsed fields.
    """
    return {
        "inspection_date":   "2026-04-08",
        "pickup_date":       "2025-04-15",
        "carrier_name":      "ACME Trucking",
        "load_number":       "LD-123456",
        "origin_city":       "Chicago",
        "destination_city":  "Dallas",
        "weight":            "42000",
        "rate":              "2500.00",
        "test_pressure":      "150 PSI",
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fill a web form using config.json from the Field Mapper extension."
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Path to config.json exported from the Field Mapper extension (default: config.json).",
    )
    parser.add_argument(
        "--data",
        default=None,
        help="Path to a JSON file of field values. Overrides --pdf when provided.",
    )
    parser.add_argument(
        "--pdf",
        default="invoice.pdf",
        help=(
            "Path to the PDF to extract data from. "
            "Currently mocked — the file does not need to exist."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be filled without connecting to the browser.",
    )
    return parser.parse_args()


# ── Config loading ────────────────────────────────────────────────────────────

def load_config(config_path: str) -> dict:
    if not os.path.exists(config_path):
        print(f"❌  Config file not found: {config_path}")
        raise SystemExit(1)
    with open(config_path, "r", encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except json.JSONDecodeError as exc:
            print(f"❌  Invalid JSON in {config_path}: {exc}")
            raise SystemExit(1) from exc


# ── Browser helpers ───────────────────────────────────────────────────────────

async def connect_to_browser(playwright):
    """Connect to an already-running Chrome instance via CDP."""
    try:
        return await playwright.chromium.connect_over_cdp(CDP_ENDPOINT)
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


async def get_active_page(browser, target_url: str = ""):
    """Return the best matching page from the browser.

    Iterates ALL contexts (not just contexts[0]) because Chrome with extensions
    installed places the extension service-worker context first — the actual
    browser tabs live in a later context.

    Skips DevTools panels, Chrome-internal pages, and empty-URL entries.
    If target_url is provided, prefers the tab whose URL contains it.
    Falls back to the first usable content tab.
    """
    contexts = browser.contexts
    if not contexts:
        print(
            "\u274c  No browser contexts found.\n"
            "    Please open a tab in Chrome and navigate to the form page first."
        )
        raise SystemExit(1)

    _SKIP = ("devtools://", "chrome://", "chrome-extension://")
    all_pages = [p for ctx in contexts for p in ctx.pages]
    content_pages = [p for p in all_pages if p.url and not p.url.startswith(_SKIP)]

    if not content_pages:
        all_urls = [p.url for ctx in contexts for p in ctx.pages]
        print(
            "\u274c  No content tabs found.\n"
            "    All pages seen by Playwright:\n"
            + "\n".join(f"      {u!r}" for u in all_urls) + "\n"
            "    Please navigate to the form page in a regular Chrome tab first."
        )
        raise SystemExit(1)

    # Prefer the tab that matches target_url
    if target_url:
        target_base = _frame_url_base(target_url)
        for p in content_pages:
            if target_base in _frame_url_base(p.url):
                return p
        try:
            from urllib.parse import urlparse
            target_host = urlparse(target_url).netloc
            for p in content_pages:
                if target_host and target_host in p.url:
                    return p
        except Exception:
            pass

    return content_pages[0]


# Extension fallback selectors like 'input:nth-of-type(14)' encode a global
# document index, not a CSS sibling position — must be resolved via JS.
_NTH_GLOBAL_RE = re.compile(r'^(\w+):nth-of-type\((\d+)\)$')


def _frame_url_base(url: str) -> str:
    """Return the base path of a URL, stripping query string and all Angular matrix params."""
    return unquote(url).split("?")[0].split(";")[0]


def _frame_urls_match(url_a: str, url_b: str) -> bool:
    """
    Compare two frame URLs by base path only.

    Angular matrix params (;key=value segments) are ignored entirely because
    they include session- and inspection-specific values (serviceEventLocationId,
    assetId, assetNbr, inputAssetNumber, etc.) that change every browser session
    or every time a different inspection is opened. The CSS selector stored
    alongside the frame URL provides sufficient additional specificity.
    """
    return _frame_url_base(url_a) == _frame_url_base(url_b)


def find_frame(page, frame_url: str):
    """
    Return the Playwright Frame matching frame_url, or None.

    Use 'main' to target the top-level document. For iframes, pass the URL
    stored in config.json. Volatile session params (e.g. serviceEventLocationId)
    are ignored so the match survives across browser sessions.
    """
    if frame_url == "main":
        return page.main_frame
    for frame in page.frames:
        if _frame_urls_match(frame.url, frame_url):
            return frame
    print("    Available frames:")
    for f in page.frames:
        print(f"      {f.url!r}")
    return None


# ── Filling ───────────────────────────────────────────────────────────────────

async def _element_exists(frame, selector: str) -> bool:
    """Return True if the selector resolves to an element in the frame."""
    m = _NTH_GLOBAL_RE.match(selector)
    if m:
        tag, idx = m.group(1), int(m.group(2)) - 1
        return await frame.evaluate(
            "([tag, idx]) => document.querySelectorAll(tag)[idx] != null",
            [tag, idx],
        )
    el = await frame.query_selector(selector)
    return el is not None


# Field types that use ARIA click-to-open interaction rather than direct fill.
_ARIA_TYPES = {"listbox", "combobox", "aria-listbox", "aria-combobox"}


async def fill_field(frame, selector: str, value: str, field_type: str = "") -> None:
    """
    Fill a single field using the appropriate strategy for its type.

    Strategy selection order:
      1. ARIA listbox/combobox  — click to open, then click matching option text.
      2. Declared type 'select' — Playwright select_option().
      3. Global-nth legacy selector — native prototype setter + events.
      4. Dynamic tag detection   — select_option() for <select>, fill() otherwise.
    """
    # Strategy 1 — Date / calendar picker (e.g. PrimeNG p-calendar)
    #
    # PrimeNG only commits to Angular's ngModel when a day cell is clicked.
    # The click handler is on the <a> or <span> child INSIDE the <td>, not
    # the <td> itself. Playwright's has_text locator fails due to whitespace
    # normalisation and wrong target element. Use JS evaluate instead for
    # exact textContent matching directly on the correct child element.
    if field_type.lower() == "date":
        try:
            parsed = datetime.strptime(value, "%m/%d/%Y")
            day = str(parsed.day)  # e.g. "12" from "04/12/2026"
        except ValueError:
            day = None

        loc = frame.locator(selector).first
        await loc.click()                               # open calendar overlay
        await frame.wait_for_timeout(300)
        await loc.press_sequentially(value, delay=60)   # type — navigates to correct month
        await frame.wait_for_timeout(500)

        if day:
            clicked = await frame.evaluate("""
                (day) => {
                    const cells = document.querySelectorAll(
                        '.p-datepicker td:not(.p-datepicker-other-month)'
                    );
                    for (const td of cells) {
                        // PrimeNG v14 uses <a>, v15+ uses <span class="p-element">
                        const child = td.querySelector('a, span.p-element, span[class]');
                        const target = child || td;
                        if (target.textContent.trim() === day) {
                            target.click();
                            return true;
                        }
                    }
                    return false;
                }
            """, day)
            await frame.wait_for_timeout(400)
            if clicked:
                return

        # Fallback if JS click failed
        await loc.evaluate("el => el.blur()")
        await frame.wait_for_timeout(400)
        return

    # Strategy 2 — ARIA interactive dropdowns
    if field_type.lower() in _ARIA_TYPES:
        await frame.click(selector)
        await frame.wait_for_timeout(300)
        try:
            await frame.locator(f"text={value}").first.click()
        except Exception:
            # Fallback: try selecting via fill if click fails.
            await frame.fill(selector, value)
        return

    # Strategy 3 — declared select type
    if field_type.lower() == "select":
        await frame.select_option(selector, value)
        await frame.evaluate(
            """(selector) => {
                const el = document.querySelector(selector);
                if (el) {
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }""",
            selector,
        )
        return

    # Strategy 4 — legacy global-nth selector from old extension version
    m = _NTH_GLOBAL_RE.match(selector)
    if m:
        tag, idx = m.group(1), int(m.group(2)) - 1
        await frame.evaluate(
            """([tag, idx, val]) => {
                const el = document.querySelectorAll(tag)[idx];
                if (!el) return;
                const proto = el.tagName === 'SELECT'
                    ? window.HTMLSelectElement.prototype
                    : window.HTMLInputElement.prototype;
                const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
                setter.call(el, val);
                el.dispatchEvent(new Event('input',  { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }""",
            [tag, idx, value],
        )
        return

    # Strategy 5 — dynamic tag detection (fallback / backward compat)
    tag = await frame.evaluate(
        "(sel) => { const el = document.querySelector(sel); return el ? el.tagName.toLowerCase() : null; }",
        selector,
    )
    if tag == "select":
        await frame.select_option(selector, value)
    else:
        await frame.fill(selector, value)

    await frame.evaluate(
        """(selector) => {
            const el = document.querySelector(selector);
            if (el) {
                el.dispatchEvent(new Event('input',  { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }
        }""",
        selector,
    )


# ── Main ──────────────────────────────────────────────────────────────────────

async def main() -> None:
    args   = parse_args()
    config = load_config(args.config)
    fields = config.get("fields", {})

    if not fields:
        print("⚠️   No fields found in config.json — nothing to fill.")
        return

    # Respect field_order when present; fall back to insertion order.
    field_order = config.get("field_order") or list(fields.keys())

    # ── Load field values ────────────────────────────────────────────────────
    if args.data:
        if not os.path.exists(args.data):
            print(f"❌  Data file not found: {args.data}")
            raise SystemExit(1)
        with open(args.data, "r", encoding="utf-8") as fh:
            api_data = json.load(fh)
        print(f"\n📂  Loaded data from: {args.data}\n")
    else:
        print(f"\n📄  Extracting data from: {args.pdf} (mocked)\n")
        api_data = await extract_fields_from_pdf(args.pdf)

    print("📋  Field values:")
    for k, v in api_data.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            display = f"[{len(v)} row(s)]"
        elif isinstance(v, list):
            display = ", ".join(v)
        else:
            display = v
        print(f"    {k:<24} {display}")
    print()

    # ── Dry-run mode ─────────────────────────────────────────────────────────
    if args.dry_run:
        print("🧑‍💻  DRY RUN — no browser interaction\n")
        print("✏️   Would fill (in order):\n")
        for key in field_order:
            field_cfg = fields.get(key)
            if field_cfg is None:
                continue
            selector   = field_cfg.get("selector", "")
            frame_url  = field_cfg.get("frame", "main")
            field_type = field_cfg.get("type", "")
            if field_type == "click":
                print(f"  🖱️   {key:<24} →  click")
                print(f"         selector: {selector}")
                print(f"         frame:    {frame_url}")
                continue
            value = api_data.get(key)
            opts  = field_cfg.get("options_observed", [])
            if value is None:
                print(f"  ⚠️   {key:<24} no matching value in data")
            else:
                display = ", ".join(value) if isinstance(value, list) else value
                strategy = "aria-click" if field_type.lower() in _ARIA_TYPES else field_type or "auto"
                print(f"  🟡  {key:<24} →  {display}")
                print(f"         strategy: {strategy}")
                print(f"         selector: {selector}")
                print(f"         frame:    {frame_url}")
                if opts and not isinstance(value, list) and value not in opts:
                    print(f"         ⚠️  '{value}' not in observed options: {opts}")
        return

    async with async_playwright() as playwright:
        browser    = await connect_to_browser(playwright)
        target_url = config.get("target_url", "")
        page       = await get_active_page(browser, target_url)

        print(f"🌐  Active page: {page.url}\n")

        # Warn (don't error) if page URL doesn't match the configured target.
        if target_url and target_url not in page.url:
            print(f"⚠️   Page URL does not contain expected target_url:")
            print(f"    expected : {target_url}")
            print(f"    actual   : {page.url}")
            print()

        print("✏️   Filling fields...\n")

        filled  = 0
        clicked = 0
        skipped = 0
        total   = len(field_order)

        for key in field_order:
            field_cfg = fields.get(key)
            if field_cfg is None:
                print(f"  ⚠️   {key:<24} key not in fields config — skipping")
                skipped += 1
                continue

            selector   = field_cfg.get("selector", "")
            frame_url  = field_cfg.get("frame", "main")
            field_type = field_cfg.get("type", "")

            # ── Repeat group ─────────────────────────────────────────────────
            if field_type == "repeat":
                rows = api_data.get(key, [])
                if not isinstance(rows, list):
                    print(f"  ⚠️   {key:<24} 'repeat' expects a list in data — skipping")
                    skipped += 1
                    continue
                sub_fields = field_cfg.get("fields", {})
                sub_order  = list(sub_fields.keys())
                print(f"  🔁  {key:<24} {len(rows)} row(s) × {len(sub_order)} field(s)")
                for row_idx, row in enumerate(rows):
                    print(f"       row {row_idx + 1}/{len(rows)}")
                    for sub_key in sub_order:
                        sub_cfg      = sub_fields.get(sub_key)
                        if sub_cfg is None:
                            continue
                        sub_selector = sub_cfg.get("selector", "")
                        sub_frame_url = sub_cfg.get("frame", "main")
                        sub_type     = sub_cfg.get("type", "")
                        sub_frame    = find_frame(page, sub_frame_url)
                        if sub_frame is None:
                            print(f"         ⚠️  {sub_key} frame not found — skipping")
                            continue
                        if sub_type == "click":
                            try:
                                loc = sub_frame.locator(sub_selector)
                                if sub_cfg.get("use_last_match"):
                                    await loc.last.click()
                                else:
                                    await loc.first.click()
                                print(f"         🖱️  {sub_key} clicked")
                            except PlaywrightError as exc:
                                print(f"         ❌  {sub_key} click error: {exc}")
                        else:
                            sub_value = row.get(sub_key)
                            if sub_value is None:
                                print(f"         ⚠️  {sub_key} no value in row data — skipping")
                                continue
                            fill_val = ", ".join(sub_value) if isinstance(sub_value, list) else sub_value
                            try:
                                await fill_field(sub_frame, sub_selector, fill_val, sub_type)
                                print(f"         ✅  {sub_key} = {fill_val}")
                            except PlaywrightError as exc:
                                print(f"         ❌  {sub_key} fill error: {exc}")
                    await page.wait_for_timeout(500)
                clicked += 1
                continue

            # ── Click action ─────────────────────────────────────────────────
            if field_type == "click":
                frame = find_frame(page, frame_url)
                if frame is None:
                    print(f"  ⚠️   {key:<24} frame not found ({frame_url!r}) — skipping")
                    skipped += 1
                    continue
                try:
                    exists = await _element_exists(frame, selector)
                except PlaywrightError as exc:
                    print(f"  ❌  {key:<24} selector error: {exc} — skipping")
                    skipped += 1
                    continue
                if not exists:
                    print(f"  ⚠️   {key:<24} selector not found ({selector!r}) — skipping")
                    skipped += 1
                    continue
                try:
                    await frame.locator(selector).first.click()
                    print(f"  🖱️   {key:<24} clicked  →  {selector}")
                    clicked += 1
                except PlaywrightError as exc:
                    print(f"  ❌  {key:<24} click error: {exc} — skipping")
                    skipped += 1
                continue

            # ── Check data value ─────────────────────────────────────────────
            value = api_data.get(key)
            if value is None:
                print(f"  ⚠️   {key:<24} no matching value in data — skipping")
                skipped += 1
                continue
            fill_value = ", ".join(value) if isinstance(value, list) else value

            # ── Find target frame ────────────────────────────────────────────
            frame = find_frame(page, frame_url)
            if frame is None:
                print(f"  ⚠️   {key:<24} frame not found ({frame_url!r}) — skipping")
                skipped += 1
                continue

            # ── Find element ─────────────────────────────────────────────────
            try:
                exists = await _element_exists(frame, selector)
            except PlaywrightError as exc:
                print(f"  ❌  {key:<24} selector error: {exc} — skipping")
                skipped += 1
                continue

            if not exists:
                print(f"  ⚠️   {key:<24} selector not found ({selector!r}) — skipping")
                skipped += 1
                continue

            # ── Fill ─────────────────────────────────────────────────────────
            try:
                await fill_field(frame, selector, fill_value, field_type)
                print(f"  ✅  {key:<24} filled  →  {fill_value}")
                filled += 1
            except PlaywrightError as exc:
                print(f"  ❌  {key:<24} fill error: {exc} — skipping")
                skipped += 1

    print(
        f"\n{'─' * 52}\n"
        f"  Done.  Filled: {filled}/{total}   Clicked: {clicked}/{total}   Skipped: {skipped}/{total}\n"
        f"{'─' * 52}"
    )
    print("\n✅  Done. Review the form in Chrome, then press Enter to exit.")
    input()


if __name__ == "__main__":
    asyncio.run(main())
