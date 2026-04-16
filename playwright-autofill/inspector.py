"""
inspector.py — Connects to an already-open Chrome browser via CDP and
discovers all fillable form fields (input, select, textarea, and ARIA
custom dropdowns) on the current page, including fields inside iframes.

Outputs:
  • A formatted table to stdout showing each field's frame, tag, type, id,
    name, and a recommended CSS selector.
  • A draft config.json where each entry is { "selector": "…", "frame": "…" }
    so fill_form.py can target the correct frame context.

Usage:
    python inspector.py [--force] [--show-url] [--wait N]

Options:
    --force      Overwrite config.json without prompting if it already exists.
    --show-url   Print the active page URL before discovery.
    --wait N     Seconds to wait for JS-rendered content before scanning
                 (default: 2). Increase for slow-loading dashboards.

Prerequisites:
    Chrome must be running with --remote-debugging-port=9222.
    See README.md for the exact launch commands per OS.
"""

import argparse
import asyncio
import json
import os
import re

from playwright.async_api import async_playwright, Error as PlaywrightError

CDP_ENDPOINT = "http://localhost:9222"
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")

# Element types that carry a user-visible value and can be filled/selected.
# Includes ARIA-based custom dropdowns used by many ASP.NET component libraries.
FILLABLE_TAGS = (
    "input:not([type='hidden']):not([type='submit'])"
    ":not([type='button']):not([type='reset']):not([type='image']), "
    "select, "
    "textarea, "
    "[role='combobox'], "
    "[role='listbox']"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Inspect form fields on the current Chrome page and generate config.json."
        )
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite config.json without prompting if it already exists.",
    )
    parser.add_argument(
        "--show-url",
        action="store_true",
        help="Print the active page URL before discovery.",
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=2.0,
        metavar="N",
        help="Seconds to wait for JS-rendered content before scanning (default: 2).",
    )
    return parser.parse_args()


async def connect_to_browser(playwright):
    """Connect to an already-running Chrome instance via CDP."""
    try:
        browser = await playwright.chromium.connect_over_cdp(CDP_ENDPOINT)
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


async def get_active_page(browser):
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


async def discover_fields_in_frame(frame, frame_label: str, index_offset: int) -> list[dict]:
    """
    Query fillable elements in a single frame and return their metadata.

    frame_label is stored on each field so the caller knows which frame it
    belongs to. index_offset keeps the global field index consistent across
    frames so key names like 'field_N' don't collide.
    """
    try:
        elements = await frame.query_selector_all(FILLABLE_TAGS)
    except Exception:
        # Frame may have navigated away or be cross-origin — skip it.
        return []

    fields = []
    for local_idx, element in enumerate(elements):
        global_idx = index_offset + local_idx
        try:
            info = await element.evaluate(
                """(el, idx) => {
                    const tag = el.tagName.toLowerCase();
                    const id = el.id || '';
                    const name = el.name || '';
                    const type = el.type || el.getAttribute('type') || '';
                    const placeholder = el.placeholder || '';
                    const role = el.getAttribute('role') || '';

                    // ── Label resolution (most-reliable → least-reliable) ─────
                    let labelText = '';

                    // 1. <label for="id">
                    if (id) {
                        const lbl = document.querySelector('label[for="' + id + '"]');
                        if (lbl) labelText = lbl.innerText.trim();
                    }
                    // 2. aria-label
                    if (!labelText) {
                        labelText = el.getAttribute('aria-label') || '';
                    }
                    // 3. aria-labelledby
                    if (!labelText) {
                        const lblId = el.getAttribute('aria-labelledby');
                        if (lblId) {
                            const lbl = document.getElementById(lblId);
                            if (lbl) labelText = lbl.innerText.trim();
                        }
                    }
                    // 4. Ancestor <label>
                    if (!labelText) {
                        const parentLabel = el.closest('label');
                        if (parentLabel) {
                            labelText = parentLabel.innerText
                                .replace(el.value || '', '')
                                .trim();
                        }
                    }
                    // 5. title attribute
                    if (!labelText) {
                        labelText = el.getAttribute('title') || '';
                    }
                    // 6. Previous <td> in the same <tr>
                    //    Common in ASP.NET table-based form layouts.
                    if (!labelText) {
                        const td = el.closest('td');
                        if (td) {
                            const prevTd = td.previousElementSibling;
                            if (prevTd) labelText = prevTd.innerText.trim();
                        }
                    }
                    // 7. Previous sibling element's text
                    //    Covers div/span-wrapped label patterns.
                    if (!labelText) {
                        const prev = el.previousElementSibling;
                        if (prev && prev.innerText) {
                            const t = prev.innerText.trim();
                            if (t.length < 80) labelText = t;
                        }
                    }
                    // 8. Parent element text minus any child inputs
                    //    Last resort; only use short text to avoid noise.
                    if (!labelText) {
                        const parent = el.parentElement;
                        if (parent) {
                            const cloned = parent.cloneNode(true);
                            cloned.querySelectorAll('input,select,textarea,button').forEach(c => c.remove());
                            const t = cloned.innerText.trim();
                            if (t.length > 0 && t.length < 60) labelText = t;
                        }
                    }
                    // 9. placeholder as last resort
                    if (!labelText) {
                        labelText = placeholder;
                    }
                    // Strip trailing colons and required-field markers (* etc.)
                    labelText = labelText.replace(/[:\s*]+$/, '').trim();

                    // ── Selector priority: #id > [name=] > tag:nth-of-type ────
                    let selector = '';
                    if (id) {
                        selector = '#' + id;
                    } else if (name) {
                        selector = '[name="' + name + '"]';
                    } else {
                        // For ARIA roles use the role attribute as the selector base
                        const selectorBase = role ? ('[role="' + role + '"]') : tag;
                        const siblings = Array.from(document.querySelectorAll(selectorBase));
                        const nthIdx = siblings.indexOf(el) + 1;
                        selector = selectorBase + ':nth-of-type(' + nthIdx + ')';
                    }

                    // ── Key naming: label (sanitised) > name > id > field_N ──
                    // Sanitise labelText to snake_case for a readable config key.
                    let labelKey = '';
                    if (labelText) {
                        labelKey = labelText
                            .toLowerCase()
                            .replace(/[^a-z0-9]+/g, '_')
                            .replace(/^_+|_+$/g, '');
                    }
                    const key = labelKey || name || id || ('field_' + idx);

                    return { tag, id, name, type, role, placeholder, labelText, selector, key };
                }""",
                global_idx,
            )
        except Exception:
            continue

        info["frame"] = frame_label
        fields.append(info)

    return fields


async def discover_fields(page) -> list[dict]:
    """
    Discover fillable fields across all frames on the page (main + all iframes).

    Returns a flat list of field-info dicts, each with a 'frame' key indicating
    which frame context it belongs to ('main' for the top-level document).
    """
    all_fields: list[dict] = []

    for frame in page.frames:
        # Label the frame so the user can identify it in the table / config.
        if frame == page.main_frame:
            frame_label = "main"
        else:
            frame_label = frame.url or "(unnamed frame)"

        batch = await discover_fields_in_frame(frame, frame_label, len(all_fields))
        all_fields.extend(batch)

    return all_fields


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def print_table(fields: list[dict]) -> None:
    """Print a formatted discovery table to stdout."""
    if not fields:
        print("  (no fillable fields found)")
        return

    HEADERS = ["#", "Frame", "Label", "Tag", "Type", "ID", "Name", "Suggested Selector"]
    MAX_LENS = [4, 30, 30, 10, 10, 24, 24, 60]

    rows = [
        [
            str(idx),
            _truncate(f.get("frame", ""), MAX_LENS[1]),
            _truncate(f.get("labelText", ""), MAX_LENS[2]),
            f.get("tag", ""),
            f.get("type", "") or f.get("role", ""),
            _truncate(f.get("id", ""), MAX_LENS[5]),
            _truncate(f.get("name", ""), MAX_LENS[6]),
            _truncate(f.get("selector", ""), MAX_LENS[7]),
        ]
        for idx, f in enumerate(fields)
    ]

    widths = [len(h) for h in HEADERS]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    fmt = "  " + "  ".join(f"{{:<{w}}}" for w in widths)
    sep = "  " + "  ".join("─" * w for w in widths)

    print(fmt.format(*HEADERS))
    print(sep)
    for row in rows:
        print(fmt.format(*row))


def build_config(fields: list[dict]) -> dict:
    """
    Build the config.json 'fields' mapping from discovered elements.

    Each value is { "selector": "…", "frame": "…" } so fill_form.py can
    target the correct frame context.  For fields in the main document,
    frame is "main".

    Duplicate keys are disambiguated by appending _2, _3, … suffixes.
    """
    seen: dict[str, int] = {}
    config_fields: dict[str, dict] = {}

    for f in fields:
        base_key = f.get("key") or "field"
        if base_key in seen:
            seen[base_key] += 1
            key = f"{base_key}_{seen[base_key]}"
        else:
            seen[base_key] = 1
            key = base_key

        config_fields[key] = {
            "selector": f.get("selector", ""),
            "frame": f.get("frame", "main"),
        }

    return {"fields": config_fields}


def write_config(config: dict, force: bool) -> None:
    """Write config.json, warning if it already exists and --force was not given."""
    if os.path.exists(CONFIG_PATH) and not force:
        print(
            f"\n⚠️   config.json already exists:\n"
            f"    {CONFIG_PATH}\n"
            "    Pass --force to overwrite, or delete the file manually first."
        )
        return

    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2)
        fh.write("\n")

    print(f"\n✅  config.json written → {CONFIG_PATH}")
    print(
        "    Rename the generic keys (field_0, field_1, …) to match your\n"
        "    data API output. Each entry now includes the frame URL so\n"
        "    fill_form.py knows which iframe context to target."
    )


async def main_async() -> None:
    args = parse_args()

    async with async_playwright() as playwright:
        browser = await connect_to_browser(playwright)
        page = await get_active_page(browser)

        if args.show_url:
            print(f"\n🌐  Active page: {page.url}")

        if args.wait > 0:
            wait_ms = int(args.wait * 1000)
            print(f"\n⏳  Waiting {args.wait:g}s for JS-rendered content…")
            await page.wait_for_timeout(wait_ms)

        print("\n🔍  Discovering form fields across all frames…\n")
        fields = await discover_fields(page)

        if not fields:
            print(
                "  No fillable form elements found on this page or its iframes.\n"
                "  Try increasing --wait if the form is still loading, or confirm\n"
                "  the correct tab is active."
            )
            return

        # Report how many frames contributed fields
        frames_seen = {f["frame"] for f in fields}
        frame_note = f" across {len(frames_seen)} frame(s)" if len(frames_seen) > 1 else ""
        print(f"  Found {len(fields)} field(s){frame_note}:\n")
        print_table(fields)

        config = build_config(fields)
        write_config(config, args.force)


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
