"""
Tests for extract/prompt_builder.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from extract.prompt_builder import build_extraction_prompt

SIMPLE_FIELDS = {
    "inspection_date": {
        "type": "date",
        "format": "MM/DD/YYYY",
        "description": "Date of inspection",
    },
    "asset_number": {
        "type": "text",
        "description": "Asset identifier",
    },
    "overall_condition": {
        "type": "text",
        "description": "Condition",
        "expected_values": ["Good", "Fair", "Poor"],
    },
}

ARRAY_FIELDS = {
    "components": {
        "type": "array",
        "description": "Tested components",
        "items": {
            "component": {"type": "text", "description": "Component name"},
            "result": {
                "type": "text",
                "description": "Test result",
                "expected_values": ["Pass", "Fail"],
            },
        },
    }
}


class TestPromptContainsFieldNames:
    def test_scalar_field_names_present(self):
        prompt = build_extraction_prompt("Some PDF text", [], SIMPLE_FIELDS)
        assert "inspection_date" in prompt
        assert "asset_number" in prompt
        assert "overall_condition" in prompt

    def test_array_field_name_present(self):
        prompt = build_extraction_prompt("Some PDF text", [], ARRAY_FIELDS)
        assert "components" in prompt

    def test_array_sub_field_names_present(self):
        prompt = build_extraction_prompt("Some PDF text", [], ARRAY_FIELDS)
        assert "component" in prompt
        assert "result" in prompt


class TestPromptContainsExpectedValues:
    def test_scalar_expected_values_present(self):
        prompt = build_extraction_prompt("Some PDF text", [], SIMPLE_FIELDS)
        assert "Good" in prompt
        assert "Fair" in prompt
        assert "Poor" in prompt

    def test_array_item_expected_values_present(self):
        prompt = build_extraction_prompt("Some PDF text", [], ARRAY_FIELDS)
        assert "Pass" in prompt
        assert "Fail" in prompt


class TestPromptTableFormatting:
    def test_pipe_delimited_rows(self):
        tables = [
            {
                "page": 0,
                "rows": [
                    ["Component", "Result"],
                    ["LPT", "Pass"],
                    ["Manway", "Fail"],
                ],
            }
        ]
        prompt = build_extraction_prompt("Text", tables, SIMPLE_FIELDS)
        assert "Component | Result" in prompt
        assert "LPT | Pass" in prompt
        assert "Manway | Fail" in prompt

    def test_no_tables_section_when_empty(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "TABLES FOUND IN DOCUMENT" not in prompt

    def test_tables_section_present(self):
        tables = [{"page": 0, "rows": [["A", "B"]]}]
        prompt = build_extraction_prompt("Text", tables, SIMPLE_FIELDS)
        assert "TABLES FOUND IN DOCUMENT" in prompt


class TestPromptTextTruncation:
    def test_long_text_is_truncated(self):
        long_text = "A" * 10000
        prompt = build_extraction_prompt(long_text, [], SIMPLE_FIELDS, max_text_length=6000)
        # The truncated marker should appear
        assert "truncated" in prompt
        # The raw over-length text should not appear verbatim
        assert "A" * 7000 not in prompt

    def test_short_text_not_truncated(self):
        short_text = "Hello world"
        prompt = build_extraction_prompt(short_text, [], SIMPLE_FIELDS, max_text_length=6000)
        assert "Hello world" in prompt
        assert "truncated" not in prompt

    def test_exact_limit_not_truncated(self):
        exact_text = "B" * 6000
        prompt = build_extraction_prompt(exact_text, [], SIMPLE_FIELDS, max_text_length=6000)
        assert "truncated" not in prompt


class TestPromptStructure:
    def test_has_rules_section(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "RULES:" in prompt

    def test_has_requested_fields_section(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "REQUESTED FIELDS:" in prompt

    def test_has_document_text_section(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "DOCUMENT TEXT:" in prompt

    def test_has_json_output_marker(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "JSON output:" in prompt

    def test_date_format_included(self):
        prompt = build_extraction_prompt("Text", [], SIMPLE_FIELDS)
        assert "MM/DD/YYYY" in prompt
