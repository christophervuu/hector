"""
CLI entry point for the PDF extraction pipeline.

Usage:
    python cli.py extract --pdf path/to/file.pdf --schema schemas/leak_test.json
    python cli.py extract --pdf report.pdf --schema schemas/leak_test.json --model llama3.2 --output result.json
    python cli.py check
    python cli.py list-schemas
"""

import argparse
import glob
import json
import os
import sys


def cmd_extract(args):
    """Run the full PDF extraction pipeline."""
    # Import here so --help works even without PyMuPDF installed
    from extract.pipeline import extract_from_pdf
    from extract.llm_client import DEFAULT_MODEL

    model = args.model or DEFAULT_MODEL

    try:
        result = extract_from_pdf(
            pdf_path=args.pdf,
            schema_path=args.schema,
            model=model,
        )
    except (FileNotFoundError, RuntimeError, ConnectionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    output_json = json.dumps(result, indent=2)
    print(output_json)

    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output_json)
            print(f"\nResult written to: {args.output}", flush=True)
        except OSError as exc:
            print(f"Warning: could not write output file: {exc}", file=sys.stderr)


def cmd_check(args):
    """Verify Ollama is running and the default model is available."""
    from extract.llm_client import check_ollama_running, check_model_available, DEFAULT_MODEL

    model = getattr(args, "model", None) or DEFAULT_MODEL

    print("Checking Ollama connectivity...")
    if check_ollama_running():
        print("  ✅ Ollama is running.")
    else:
        print("  ❌ Ollama is NOT reachable. Start it with: ollama serve")
        sys.exit(1)

    print(f"Checking model '{model}'...")
    if check_model_available(model):
        print(f"  ✅ Model '{model}' is available.")
    else:
        print(f"  ❌ Model '{model}' is NOT available. Run: ollama pull {model}")
        sys.exit(1)

    print("All checks passed.")


def cmd_list_schemas(args):
    """List all JSON schema files in the schemas/ directory."""
    schemas_dir = os.path.join(os.path.dirname(__file__), "schemas")
    pattern = os.path.join(schemas_dir, "*.json")
    schema_files = sorted(glob.glob(pattern))

    if not schema_files:
        print(f"No schema files found in: {schemas_dir}")
        return

    print(f"{'File':<40}  {'Form Type'}")
    print("-" * 70)
    for path in schema_files:
        filename = os.path.basename(path)
        form_type = "(unknown)"
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            form_type = data.get("form_type", "(no form_type field)")
        except (OSError, json.JSONDecodeError):
            form_type = "(could not read file)"
        print(f"{filename:<40}  {form_type}")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="PDF field extraction pipeline using PyMuPDF and Ollama.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # extract subcommand
    p_extract = subparsers.add_parser(
        "extract",
        help="Extract structured fields from a PDF using a schema.",
    )
    p_extract.add_argument("--pdf", required=True, help="Path to the PDF file.")
    p_extract.add_argument(
        "--schema", required=True, help="Path to the JSON schema file."
    )
    p_extract.add_argument(
        "--model",
        default=None,
        help="Ollama model name (default: llama3.2).",
    )
    p_extract.add_argument(
        "--output",
        default=None,
        help="Optional path to write the JSON result to a file.",
    )
    p_extract.set_defaults(func=cmd_extract)

    # check subcommand
    p_check = subparsers.add_parser(
        "check",
        help="Verify that Ollama is running and the model is available.",
    )
    p_check.add_argument(
        "--model",
        default=None,
        help="Model to check (default: llama3.2).",
    )
    p_check.set_defaults(func=cmd_check)

    # list-schemas subcommand
    p_list = subparsers.add_parser(
        "list-schemas",
        help="List available schema files in the schemas/ directory.",
    )
    p_list.set_defaults(func=cmd_list_schemas)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
