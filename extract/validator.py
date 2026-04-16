"""
Validate and coerce the LLM's extracted JSON output against the schema.
"""


def validate_output(extracted: dict, field_definitions: dict) -> tuple:
    """
    Validate and clean the LLM's extracted output against the schema.

    Returns:
        (cleaned_data, warnings)
        - cleaned_data: dict with validated and coerced values
        - warnings: list of human-readable warning strings
    """
    cleaned = {}
    warnings = []

    # Strip extra fields not in the schema
    for key in extracted:
        if key not in field_definitions:
            warnings.append(f"Extra field ignored: '{key}'")

    for field_name, field_meta in field_definitions.items():
        field_type = field_meta.get("type", "text")
        raw_value = extracted.get(field_name)

        if field_type == "array":
            cleaned[field_name] = _coerce_array(field_name, raw_value, field_meta, warnings)
        elif field_type == "number":
            cleaned[field_name] = _coerce_number(field_name, raw_value, warnings)
        elif field_type == "boolean":
            cleaned[field_name] = _coerce_boolean(field_name, raw_value, warnings)
        else:
            # text / date — keep as-is; None stays None
            cleaned[field_name] = raw_value

        # expected_values check (non-array scalars only)
        if field_type not in ("array",):
            expected = field_meta.get("expected_values")
            if expected and cleaned[field_name] is not None:
                if cleaned[field_name] not in expected:
                    warnings.append(
                        f"Field '{field_name}' value '{cleaned[field_name]}' "
                        f"is not one of the expected values: {expected}"
                    )

    return cleaned, warnings


# ---------------------------------------------------------------------------
# Type coercion helpers
# ---------------------------------------------------------------------------

def _coerce_number(field_name: str, value, warnings: list):
    """Coerce value to a number (int or float). Returns None on failure."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped in ("", "N/A", "n/a", "NA", "null", "None"):
            return None
        try:
            return int(stripped)
        except ValueError:
            pass
        try:
            return float(stripped)
        except ValueError:
            pass
        warnings.append(
            f"Field '{field_name}': could not coerce '{value}' to number; set to null."
        )
        return None
    warnings.append(
        f"Field '{field_name}': unexpected type {type(value).__name__} for number field; set to null."
    )
    return None


def _coerce_boolean(field_name: str, value, warnings: list):
    """Coerce value to a Python bool. Returns None on failure."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        normalised = value.strip().lower()
        if normalised in ("true", "yes", "1", "y"):
            return True
        if normalised in ("false", "no", "0", "n"):
            return False
        if normalised in ("", "n/a", "null", "none"):
            return None
        warnings.append(
            f"Field '{field_name}': could not coerce '{value}' to boolean; set to null."
        )
        return None
    warnings.append(
        f"Field '{field_name}': unexpected type {type(value).__name__} for boolean field; set to null."
    )
    return None


def _coerce_array(field_name: str, value, field_meta: dict, warnings: list) -> list:
    """Ensure value is a list of objects, validating each item's sub-fields."""
    if value is None:
        return []
    if isinstance(value, str):
        warnings.append(
            f"Field '{field_name}': expected array but got string; set to []."
        )
        return []
    if isinstance(value, dict):
        # LLM returned a single object instead of a list — wrap it
        warnings.append(
            f"Field '{field_name}': expected array but got single object; wrapped in list."
        )
        value = [value]
    if not isinstance(value, list):
        warnings.append(
            f"Field '{field_name}': unexpected type {type(value).__name__} for array field; set to []."
        )
        return []

    item_definitions = field_meta.get("items", {})
    cleaned_items = []
    for idx, item in enumerate(value):
        if not isinstance(item, dict):
            warnings.append(
                f"Field '{field_name}[{idx}]': item is not an object; skipped."
            )
            continue
        cleaned_item, item_warnings = validate_output(item, item_definitions)
        for w in item_warnings:
            warnings.append(f"Field '{field_name}[{idx}]' -> {w}")
        cleaned_items.append(cleaned_item)

    return cleaned_items
