# Playwright Auto-Fill

Connects to an already-open Chrome browser via CDP and auto-fills form fields
using data extracted from a PDF. The PDF extraction API is **mocked** and will
be replaced with a real API call in a future iteration.

---

## Prerequisites

- Python 3.9+
- Google Chrome installed

---

## Installation

```bash
pip install -r requirements.txt
playwright install chromium
```

---

## 1. Launch Chrome with Remote Debugging

Chrome must be started with `--remote-debugging-port=9222` **before** running
the script. Use a separate `--user-data-dir` so you get a clean, isolated
debug session.

**Windows**
```bat
"C:\Program Files\Google\Chrome\Application\chrome.exe" ^
  --remote-debugging-port=9222 ^
  --user-data-dir=%TEMP%\chrome-debug
```

**macOS**
```bash
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome-debug
```

**Linux**
```bash
google-chrome \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome-debug
```

---

## 2. Navigate to the Form Page

1. In the Chrome window that opened above, browse to the data-entry page.
2. Log in manually if required.
3. Confirm you are on the correct form page — the script targets the **first
   open tab** and will print the URL before filling.

---

## 3. Inspect the Form Fields

Run the inspector against the page you navigated to in step 2:

```bash
python inspector.py
```

The inspector will:

1. Connect to Chrome via CDP.
2. Wait 2 seconds for JS-rendered content to settle (increase with `--wait N`).
3. Find every `input`, `select`, `textarea`, and ARIA combobox on the page,
   **including fields inside iframes**.
4. Print a table showing each field's frame, tag, type, id, name, and a
   suggested CSS selector.
5. Write a draft `config.json` in the `playwright-autofill/` folder. Each entry
   includes both the selector and the frame URL so the filler knows which iframe
   context to target.

If `config.json` already exists, the script will warn you.
Pass `--force` to overwrite it, `--show-url` to confirm the correct page is
active, or `--wait N` to increase the settle delay for slow-loading dashboards.

After the file is written, open `config.json` and rename the generic keys
(`field_0`, `field_1`, …) to the field names your data API returns.  
Then copy the selectors into `field_mapping.py` so `fill_form.py` can use them.

---

## 4. Run the Script

```bash
python fill_form.py path/to/document.pdf
```

The script will:

1. Connect to Chrome via CDP.
2. Print the URL of the active page.
3. Call the (mocked) PDF extraction API and display the extracted data.
4. Iterate over every field in `FIELD_MAPPING`, fill each one, and report
   the status per field.
5. Print a summary of fields filled vs. skipped.

**The script does not submit the form.** Review the values in Chrome and
submit manually when satisfied.

---

## 5. Test with the Sample Form

For local testing, open `test_form.html` directly in the debug Chrome instance:

- **Windows**: drag the file into the Chrome window, or use
  `File → Open File…`
- **URL bar shortcut**: type `file:///C:/path/to/playwright-autofill/test_form.html`

All six default input fields match the selectors in `field_mapping.py`, so
the script should fill every field and show a green highlight on each filled
input.

---

## 6. Updating `field_mapping.py` for a Real Web App

1. Open the target page in Chrome.
2. Right-click the field you want to target → **Inspect**.
3. In the **Elements** panel, locate a stable identifier — prefer `id`, then
   a unique `name`, then a short CSS path.
4. Copy the selector and update `field_mapping.py`:

```python
FIELD_MAPPING = {
    "name":           "#customer-name",       # ← replace with real selector
    "date":           "[name='transaction_date']",
    "amount":         ".form-amount input",
    # …
}
```

Re-run the script after saving — no other files need to change.

---

## 7. Mock API Note

`mock_api.py` returns hardcoded sample data and simulates a 1-second API
delay. It does **not** read or parse the PDF path you provide.

When the real extraction API is ready, replace the body of
`get_extracted_data()` in `mock_api.py` with an HTTP call (e.g. using
`requests`). The function signature and return dictionary shape must stay the
same so that `fill_form.py` requires no changes:

```python
import requests

def get_extracted_data(pdf_path: str) -> dict:
    with open(pdf_path, "rb") as f:
        response = requests.post(
            "https://api.example.com/extract",
            files={"file": f},
            headers={"Authorization": "Bearer YOUR_TOKEN"},
        )
    response.raise_for_status()
    return response.json()
```

---

## Project Structure

```
playwright-autofill/
├── requirements.txt     # Python dependencies
├── fill_form.py         # Main auto-fill script
├── inspector.py         # Field discovery → config.json
├── field_mapping.py     # CSS selector configuration
├── mock_api.py          # Mocked PDF extraction API
├── test_form.html       # Local test form
└── README.md            # This file
```
