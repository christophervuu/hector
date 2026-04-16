"""
Build extraction prompts from PDF content and a schema definition.
"""


def build_extraction_prompt(
    full_text: str,
    tables: list,
    field_definitions: dict,
    max_text_length: int = 6000,
) -> str:
    """
    Build a prompt for the LLM to extract structured fields from PDF content.

    Args:
        full_text: Raw text extracted from the PDF.
        tables: List of {"page": int, "rows": list[list[str]]} from pdf_extractor.
        field_definitions: The "fields" dict from a schema file.
        max_text_length: Truncate full_text to this many characters.

    Returns:
        The complete prompt string.
    """
    # Truncate document text
    text_snippet = full_text[:max_text_length]
    if len(full_text) > max_text_length:
        text_snippet += "\n[... document truncated ...]"

    # Build field definitions section
    field_lines = []
    for field_name, field_meta in field_definitions.items():
        field_type = field_meta.get("type", "text")
        description = field_meta.get("description", "")
        fmt = field_meta.get("format", "")
        expected = field_meta.get("expected_values", [])

        if field_type == "array":
            items = field_meta.get("items", {})
            item_lines = []
            for sub_name, sub_meta in items.items():
                sub_type = sub_meta.get("type", "text")
                sub_desc = sub_meta.get("description", "")
                sub_expected = sub_meta.get("expected_values", [])
                sub_line = f"    - {sub_name} ({sub_type}): {sub_desc}"
                if sub_expected:
                    sub_line += f" [expected: {', '.join(sub_expected)}]"
                item_lines.append(sub_line)
            line = f"- {field_name} (array of objects): {description}"
            if item_lines:
                line += "\n" + "\n".join(item_lines)
        else:
            line = f"- {field_name} ({field_type}): {description}"
            if fmt:
                line += f" [format: {fmt}]"
            if expected:
                line += f" [expected: {', '.join(expected)}]"

        field_lines.append(line)

    fields_section = "\n".join(field_lines)

    # Build tables section
    tables_section = ""
    if tables:
        table_parts = []
        for table_info in tables:
            page_num = table_info.get("page", 0)
            rows = table_info.get("rows", [])
            if not rows:
                continue
            pipe_rows = "\n".join(" | ".join(str(cell) for cell in row) for row in rows)
            table_parts.append(f"[Page {page_num}]\n{pipe_rows}")
        if table_parts:
            tables_section = "\n\n".join(table_parts)

    # Assemble prompt
    prompt_parts = [
        "You are a document data extraction assistant.",
        "Extract the requested fields from the document content below.",
        "",
        "RULES:",
        "- Return ONLY valid JSON. No explanation, no markdown fences, no trailing text.",
        "- If a field is not found in the document, use null.",
        "- For date fields, use the format specified.",
        "- For number fields, return numeric values (not strings).",
        "- For boolean fields, return true or false.",
        "- For array fields, return a JSON array with one object per row found.",
        "- Match values exactly as they appear in the document.",
        "",
        "REQUESTED FIELDS:",
        fields_section,
        "",
        "DOCUMENT TEXT:",
        text_snippet,
    ]

    if tables_section:
        prompt_parts += [
            "",
            "TABLES FOUND IN DOCUMENT:",
            tables_section,
        ]

    prompt_parts += [
        "",
        "JSON output:",
    ]

    return "\n".join(prompt_parts)
