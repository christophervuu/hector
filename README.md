# PDF Field Extraction Pipeline

Extracts structured data from PDF inspection reports using **PyMuPDF** for text/table extraction and a **local Ollama LLM** for field parsing. Output is validated JSON ready to feed into downstream automation (e.g., `playwright-fill/fill_form.py`).

```
PDF file → PyMuPDF (text + tables) → Ollama LLM (local) → Validated JSON
```

No cloud services, no LLM frameworks — just `PyMuPDF`, `requests`, and `pytest`.

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.10+ | Required for `tuple[...]` type hints |
| [Ollama](https://ollama.com) | Local LLM server |
| `llama3.2` model | 8 GB+ RAM recommended; GPU recommended for speed |

**Install Ollama (Linux/macOS):**
```bash
curl -fsSL https://ollama.com/install.sh | sh
```

**Install Ollama (Windows):** Download the installer from [https://ollama.com/download](https://ollama.com/download).

**Pull the model:**
```bash
ollama pull llama3.2
```

---

## Installation

```bash
pip install -r requirements.txt
```

---

## Quick Start

```bash
# 1. Verify Ollama is ready
python cli.py check

# 2. List available schemas
python cli.py list-schemas

# 3. Extract fields from a PDF
python cli.py extract --pdf "form-1-examples/KLRX 205085 LT 01262026.pdf" --schema schemas/leak_test.json

# 4. Save the result to a file
python cli.py extract --pdf report.pdf --schema schemas/leak_test.json --output result.json
```

---

## Creating a New Schema

Add a JSON file to the `schemas/` directory. No Python changes required.

**Schema structure:**
```json
{
  "form_type": "Human-readable form name",
  "description": "Optional description",
  "fields": {
    "field_name": {
      "type": "text|number|date|boolean|array",
      "description": "What this field contains",
      "format": "MM/DD/YYYY",        // date fields only
      "expected_values": ["A", "B"]  // optional constraint hint
    }
  }
}
```

**Field types:**

| Type | Description | LLM output |
|---|---|---|
| `text` | Any string value | `"some text"` or `null` |
| `number` | Integer or float | `150` or `3.14` |
| `date` | Date string | Use `"format"` to specify (e.g. `"MM/DD/YYYY"`) |
| `boolean` | True/false | `true` or `false` |
| `array` | Repeating rows (e.g. component table) | JSON array; use `"items"` to define sub-fields |

**Array field example:**
```json
"components": {
  "type": "array",
  "description": "Tested components",
  "items": {
    "component": { "type": "text", "description": "Component name" },
    "result": {
      "type": "text",
      "description": "Test result",
      "expected_values": ["Pass", "Fail", "N/A"]
    }
  }
}
```

---

## How It Works

1. **PDF Extraction** (`extract/pdf_extractor.py`)  
   PyMuPDF reads every page. `page.get_text("text")` extracts selectable text; `page.find_tables()` extracts tabular data as lists of rows.

2. **Prompt Building** (`extract/prompt_builder.py`)  
   Constructs a prompt listing the exact fields to extract (with types, descriptions, and `expected_values`), followed by the raw PDF text (truncated to 6000 chars) and any table data in pipe-delimited format.

3. **LLM Inference** (`extract/llm_client.py`)  
   POSTs the prompt to `http://localhost:11434/api/generate` with `stream: false`. Uses `temperature: 0.1` for deterministic output. Strips markdown fences and truncates trailing text. Retries once on invalid JSON.

4. **Validation** (`extract/validator.py`)  
   Coerces types (e.g. `"150"` → `150`, `"Yes"` → `true`), sets missing fields to `null`/`[]`, strips extra fields, and emits warnings for `expected_values` mismatches.

---

## Troubleshooting

**`Could not connect to Ollama`**  
Run `ollama serve` in a separate terminal, or ensure the Ollama desktop app is running.

**`Model 'llama3.2' not found`**  
Run `ollama pull llama3.2`. Requires ~2 GB download.

**PDF has no selectable text (scanned image)**  
PyMuPDF cannot extract text from image-only PDFs. You would need an OCR step (e.g. `pytesseract`) before passing content to the LLM — this is not currently in scope.

**LLM returns bad JSON**  
The pipeline retries once automatically. If still failing, try a larger or more capable model: `--model llama3.1:8b` or `--model mistral`.

**Slow inference**  
Without a GPU, `llama3.2` on CPU takes 30–120 seconds per call depending on hardware. GPU acceleration is strongly recommended for production use.

---

## Running Tests

```bash
# Run all unit tests (no Ollama required — HTTP calls are mocked)
pytest tests/ -v

# Generate the fixture PDF first (requires PyMuPDF)
python tests/create_test_pdf.py
pytest tests/ -v
```

---

## Project Structure

```
c:\dev\hector\
├── README.md
├── requirements.txt
├── cli.py                        # CLI: extract / check / list-schemas
├── extract/
│   ├── __init__.py
│   ├── pdf_extractor.py          # PyMuPDF text + table extraction
│   ├── llm_client.py             # Ollama HTTP client
│   ├── prompt_builder.py         # Schema-driven prompt construction
│   ├── validator.py              # Type coercion + output validation
│   └── pipeline.py               # Orchestrates the full pipeline
├── schemas/
│   ├── leak_test.json            # Leak test inspection schema
│   └── general_inspection.json  # General asset inspection schema
├── tests/
│   ├── __init__.py
│   ├── create_test_pdf.py        # Generates tests/fixtures/mock_leak_test.pdf
│   ├── test_pdf_extractor.py
│   ├── test_prompt_builder.py
│   ├── test_validator.py
│   ├── test_llm_client.py
│   └── fixtures/                 # Generated test PDFs (gitignored)
├── form-1-examples/              # Real leak test PDFs
├── playwright-fill/              # TOPS form auto-filler (separate component)
└── chrome-extension/             # Field Mapper extension (separate component)
```
