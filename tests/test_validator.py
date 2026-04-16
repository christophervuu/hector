"""
Tests for extract/validator.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from extract.validator import validate_output

SCALAR_FIELDS = {
    "name": {"type": "text", "description": "Name"},
    "count": {"type": "number", "description": "Count"},
    "active": {"type": "boolean", "description": "Active flag"},
    "condition": {
        "type": "text",
        "description": "Condition",
        "expected_values": ["Good", "Fair", "Poor"],
    },
}

ARRAY_FIELDS = {
    "items": {
        "type": "array",
        "description": "List of items",
        "items": {
            "label": {"type": "text", "description": "Label"},
            "value": {"type": "number", "description": "Value"},
        },
    }
}


# ---------------------------------------------------------------------------
# Number coercion
# ---------------------------------------------------------------------------
class TestNumberCoercion:
    def test_string_integer_coerced(self):
        data, _ = validate_output({"count": "150"}, SCALAR_FIELDS)
        assert data["count"] == 150
        assert isinstance(data["count"], int)

    def test_string_float_coerced(self):
        data, _ = validate_output({"count": "3.14"}, SCALAR_FIELDS)
        assert abs(data["count"] - 3.14) < 1e-9

    def test_na_string_becomes_null(self):
        data, _ = validate_output({"count": "N/A"}, SCALAR_FIELDS)
        assert data["count"] is None

    def test_none_stays_null(self):
        data, _ = validate_output({"count": None}, SCALAR_FIELDS)
        assert data["count"] is None

    def test_actual_int_unchanged(self):
        data, _ = validate_output({"count": 42}, SCALAR_FIELDS)
        assert data["count"] == 42

    def test_actual_float_unchanged(self):
        data, _ = validate_output({"count": 1.5}, SCALAR_FIELDS)
        assert data["count"] == 1.5

    def test_non_numeric_string_becomes_null_with_warning(self):
        data, warnings = validate_output({"count": "abc"}, SCALAR_FIELDS)
        assert data["count"] is None
        assert any("count" in w for w in warnings)


# ---------------------------------------------------------------------------
# Boolean coercion
# ---------------------------------------------------------------------------
class TestBooleanCoercion:
    def test_string_true(self):
        data, _ = validate_output({"active": "true"}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_string_True_capitalised(self):
        data, _ = validate_output({"active": "True"}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_string_yes(self):
        data, _ = validate_output({"active": "Yes"}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_string_y(self):
        data, _ = validate_output({"active": "y"}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_int_one(self):
        data, _ = validate_output({"active": 1}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_string_false(self):
        data, _ = validate_output({"active": "false"}, SCALAR_FIELDS)
        assert data["active"] is False

    def test_string_no(self):
        data, _ = validate_output({"active": "No"}, SCALAR_FIELDS)
        assert data["active"] is False

    def test_int_zero(self):
        data, _ = validate_output({"active": 0}, SCALAR_FIELDS)
        assert data["active"] is False

    def test_actual_bool_true(self):
        data, _ = validate_output({"active": True}, SCALAR_FIELDS)
        assert data["active"] is True

    def test_actual_bool_false(self):
        data, _ = validate_output({"active": False}, SCALAR_FIELDS)
        assert data["active"] is False

    def test_none_stays_null(self):
        data, _ = validate_output({"active": None}, SCALAR_FIELDS)
        assert data["active"] is None

    def test_unknown_string_becomes_null_with_warning(self):
        data, warnings = validate_output({"active": "maybe"}, SCALAR_FIELDS)
        assert data["active"] is None
        assert any("active" in w for w in warnings)


# ---------------------------------------------------------------------------
# Array validation
# ---------------------------------------------------------------------------
class TestArrayValidation:
    def test_list_of_objects_passes(self):
        extracted = {"items": [{"label": "A", "value": 1}]}
        data, _ = validate_output(extracted, ARRAY_FIELDS)
        assert isinstance(data["items"], list)
        assert len(data["items"]) == 1

    def test_single_object_wrapped_in_list(self):
        extracted = {"items": {"label": "A", "value": 1}}
        data, warnings = validate_output(extracted, ARRAY_FIELDS)
        assert isinstance(data["items"], list)
        assert len(data["items"]) == 1
        assert any("wrapped" in w for w in warnings)

    def test_null_becomes_empty_list(self):
        extracted = {"items": None}
        data, _ = validate_output(extracted, ARRAY_FIELDS)
        assert data["items"] == []

    def test_string_becomes_empty_list_with_warning(self):
        extracted = {"items": "not a list"}
        data, warnings = validate_output(extracted, ARRAY_FIELDS)
        assert data["items"] == []
        assert any("items" in w for w in warnings)

    def test_array_items_coerced(self):
        extracted = {"items": [{"label": "X", "value": "99"}]}
        data, _ = validate_output(extracted, ARRAY_FIELDS)
        assert data["items"][0]["value"] == 99


# ---------------------------------------------------------------------------
# Missing and extra fields
# ---------------------------------------------------------------------------
class TestMissingFields:
    def test_missing_text_field_defaults_to_null(self):
        data, _ = validate_output({}, SCALAR_FIELDS)
        assert data["name"] is None

    def test_missing_number_field_defaults_to_null(self):
        data, _ = validate_output({}, SCALAR_FIELDS)
        assert data["count"] is None

    def test_missing_boolean_field_defaults_to_null(self):
        data, _ = validate_output({}, SCALAR_FIELDS)
        assert data["active"] is None

    def test_missing_array_defaults_to_empty_list(self):
        data, _ = validate_output({}, ARRAY_FIELDS)
        assert data["items"] == []


class TestExtraFields:
    def test_extra_field_stripped(self):
        extracted = {"name": "Alice", "unknown_field": "surprise"}
        data, warnings = validate_output(extracted, SCALAR_FIELDS)
        assert "unknown_field" not in data
        assert any("unknown_field" in w for w in warnings)


# ---------------------------------------------------------------------------
# Expected values
# ---------------------------------------------------------------------------
class TestExpectedValues:
    def test_valid_expected_value_no_warning(self):
        data, warnings = validate_output({"condition": "Good"}, SCALAR_FIELDS)
        assert data["condition"] == "Good"
        assert not any("condition" in w and "expected" in w for w in warnings)

    def test_invalid_expected_value_generates_warning(self):
        data, warnings = validate_output({"condition": "Excellent"}, SCALAR_FIELDS)
        assert data["condition"] == "Excellent"  # value kept
        assert any("condition" in w for w in warnings)

    def test_null_value_no_expected_values_warning(self):
        # null values should not trigger expected_values warning
        data, warnings = validate_output({"condition": None}, SCALAR_FIELDS)
        assert data["condition"] is None
        assert not any("expected" in w.lower() for w in warnings)
