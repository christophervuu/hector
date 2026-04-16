"""
Main extraction pipeline: PDF → text → LLM → validated JSON.
"""

import json
import os
import time

from extract.llm_client import (
    DEFAULT_MODEL,
    check_model_available,
    check_ollama_running,
    call_llm,
)
from extract.pdf_extractor import extract_pdf_content
from extract.prompt_builder import build_extraction_prompt
from extract.validator import validate_output


def extract_from_pdf(
    pdf_path: str,
    schema_path: str,
    model: str = DEFAULT_MODEL,
) -> dict:
    """
    Full extraction pipeline: PDF → text → LLM → validated JSON.

    Args:
        pdf_path: Path to the PDF file.
        schema_path: Path to the JSON schema file.
        model: Ollama model name to use.

    Returns:
        {
            "data": { ... extracted fields ... },
            "warnings": ["field X not found", ...],
            "metadata": { ... PDF metadata ... },
            "timing": {
                "pdf_extraction_sec": 0.3,
                "llm_inference_sec": 12.5,
                "total_sec": 12.8
            }
        }

    Raises:
        FileNotFoundError: If PDF or schema file is missing.
        RuntimeError: If Ollama is not running or the model is not available.
    """
    total_start = time.time()

    # ------------------------------------------------------------------
    # Pre-flight checks
    # ------------------------------------------------------------------
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    if not os.path.exists(schema_path):
        raise FileNotFoundError(f"Schema file not found: {schema_path}")

    if not check_ollama_running():
        raise RuntimeError(
            f"Could not connect to Ollama. Make sure Ollama is running: 'ollama serve'"
        )

    if not check_model_available(model):
        raise RuntimeError(
            f"Model '{model}' is not available. Run: ollama pull {model}"
        )

    # Load schema
    with open(schema_path, "r", encoding="utf-8") as f:
        schema = json.load(f)
    field_definitions = schema.get("fields", {})

    # ------------------------------------------------------------------
    # Step 1: PDF extraction
    # ------------------------------------------------------------------
    print("📄 Extracting text from PDF...", flush=True)
    pdf_start = time.time()
    pdf_result = extract_pdf_content(pdf_path)
    pdf_elapsed = time.time() - pdf_start
    print(f"   Done ({pdf_elapsed:.2f}s) — {len(pdf_result['pages'])} page(s), "
          f"{len(pdf_result['tables'])} table(s) found.", flush=True)

    # ------------------------------------------------------------------
    # Step 2: Prompt construction
    # ------------------------------------------------------------------
    prompt = build_extraction_prompt(
        full_text=pdf_result["full_text"],
        tables=pdf_result["tables"],
        field_definitions=field_definitions,
    )

    # ------------------------------------------------------------------
    # Step 3: LLM inference
    # ------------------------------------------------------------------
    print("🤖 Sending to LLM...", flush=True)
    llm_start = time.time()
    extracted_raw = call_llm(prompt, model=model)
    llm_elapsed = time.time() - llm_start
    print(f"   Done ({llm_elapsed:.2f}s).", flush=True)

    # ------------------------------------------------------------------
    # Step 4: Validation
    # ------------------------------------------------------------------
    cleaned_data, warnings = validate_output(extracted_raw, field_definitions)

    total_elapsed = time.time() - total_start
    print("✅ Extraction complete.", flush=True)

    return {
        "data": cleaned_data,
        "warnings": warnings,
        "metadata": pdf_result["metadata"],
        "timing": {
            "pdf_extraction_sec": round(pdf_elapsed, 3),
            "llm_inference_sec": round(llm_elapsed, 3),
            "total_sec": round(total_elapsed, 3),
        },
    }
