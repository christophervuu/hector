# playwright-fill

Fills form fields in an already-open Chrome tab using a `config.json` exported
from the **Field Mapper** Chrome extension and mock PDF-extracted data.

---

## Prerequisites

### 1. Install dependencies

```
pip install playwright
playwright install chromium
```

### 2. Launch Chrome with remote debugging enabled

Chrome must be running **before** you run the fill script.

**Windows**
```
"C:\Program Files\Google\Chrome\Application\chrome.exe" ^
  --remote-debugging-port=9222 ^
  --user-data-dir=%TEMP%\chrome-debug
```

**macOS**
```
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome-debug
```

**Linux**
```
google-chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome-debug
```

> **Tip:** Use a dedicated `--user-data-dir` so the debug-enabled instance stays
> separate from your regular Chrome profile.

### 3. Navigate to the target page

Open the form you want to fill and log in if required. The script assumes you are
already on the correct page and will not navigate for you.

### 4. Place `config.json` next to the script

Export your field mapping from the Field Mapper extension popup (⬇ Export JSON)
and save the downloaded `config.json` into this `playwright-fill/` directory.

---

## Running the fill script

```
python fill_form.py
```

Or with explicit paths:

```
python fill_form.py --config config.json --pdf invoice.pdf
```

| Argument | Default | Description |
|---|---|---|
| `--config` | `config.json` | Path to the exported field mapping |
| `--pdf` | `invoice.pdf` | Path to the source PDF (currently mocked — see below) |

---

## PDF API note

The `--pdf` argument and the `mock_pdf_api()` function inside `fill_form.py` are
**stubs**. The function returns a hardcoded dictionary of field values.

The PDF file does not need to exist while the API is mocked.

To connect a real API, replace `mock_pdf_api()` with an actual HTTP call, for
example:

```python
import requests

def mock_pdf_api(pdf_path: str) -> dict:
    with open(pdf_path, 'rb') as f:
        response = requests.post('https://your-api/parse', files={'pdf': f})
    response.raise_for_status()
    return response.json()
```

---

## Expected output

```
📄  Extracting data from: invoice.pdf (mocked)

📋  Extracted data:
    pickup_date              2025-04-15
    carrier_name             ACME Trucking
    ...

🌐  Active page: https://tops.kbxl.com/...

✏️   Filling fields...

  ✅  pickup_date             filled  →  2025-04-15
  ✅  carrier_name            filled  →  ACME Trucking
  ⚠️  load_number             no matching API value — skipping

────────────────────────────────────────────────────
  Done.  Filled: 5/7   Skipped: 2/7
────────────────────────────────────────────────────

✅  All fields filled. Review the form in Chrome, then press Enter to exit.
```
