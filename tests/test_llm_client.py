"""
Tests for extract/llm_client.py

All HTTP calls are mocked — no running Ollama instance required.
"""

import json
import os
import sys
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import requests

from extract.llm_client import (
    DEFAULT_MODEL,
    OLLAMA_URL,
    _clean_json_response,
    call_llm,
    check_model_available,
    check_ollama_running,
)


# ---------------------------------------------------------------------------
# _clean_json_response (pure function — no mocking needed)
# ---------------------------------------------------------------------------
class TestCleanJsonResponse:
    def test_strips_json_code_fence(self):
        raw = '```json\n{"key": "value"}\n```'
        result = _clean_json_response(raw)
        assert result == '{"key": "value"}'

    def test_strips_plain_code_fence(self):
        raw = '```\n{"key": "value"}\n```'
        result = _clean_json_response(raw)
        assert result == '{"key": "value"}'

    def test_strips_uppercase_json_fence(self):
        raw = '```JSON\n{"key": "value"}\n```'
        result = _clean_json_response(raw)
        assert result == '{"key": "value"}'

    def test_truncates_trailing_text_after_object(self):
        raw = '{"key": "value"} Here is some extra text that should be removed.'
        result = _clean_json_response(raw)
        assert result == '{"key": "value"}'

    def test_truncates_trailing_text_after_array(self):
        raw = '[1, 2, 3] Extra text here.'
        result = _clean_json_response(raw)
        assert result == '[1, 2, 3]'

    def test_no_change_for_clean_object(self):
        raw = '{"a": 1, "b": "two"}'
        result = _clean_json_response(raw)
        assert result == raw

    def test_no_change_for_clean_array(self):
        raw = '[{"a": 1}, {"b": 2}]'
        result = _clean_json_response(raw)
        assert result == raw

    def test_nested_object_not_truncated(self):
        raw = '{"outer": {"inner": "val"}} trailing'
        result = _clean_json_response(raw)
        parsed = json.loads(result)
        assert parsed["outer"]["inner"] == "val"

    def test_string_with_braces_not_confused(self):
        raw = '{"key": "value with } brace"} trailing'
        result = _clean_json_response(raw)
        parsed = json.loads(result)
        assert parsed["key"] == "value with } brace"


# ---------------------------------------------------------------------------
# check_ollama_running
# ---------------------------------------------------------------------------
class TestCheckOllamaRunning:
    def test_returns_true_when_reachable(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        with patch("extract.llm_client.requests.get", return_value=mock_response):
            assert check_ollama_running() is True

    def test_returns_false_on_connection_error(self):
        with patch(
            "extract.llm_client.requests.get",
            side_effect=requests.exceptions.ConnectionError,
        ):
            assert check_ollama_running() is False

    def test_returns_false_on_non_200(self):
        mock_response = MagicMock()
        mock_response.status_code = 500
        with patch("extract.llm_client.requests.get", return_value=mock_response):
            assert check_ollama_running() is False


# ---------------------------------------------------------------------------
# check_model_available
# ---------------------------------------------------------------------------
class TestCheckModelAvailable:
    def _mock_tags_response(self, model_names):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "models": [{"name": n} for n in model_names]
        }
        return mock_response

    def test_returns_true_when_model_present_exact(self):
        with patch(
            "extract.llm_client.requests.get",
            return_value=self._mock_tags_response(["llama3.2"]),
        ):
            assert check_model_available("llama3.2") is True

    def test_returns_true_when_model_present_with_tag(self):
        with patch(
            "extract.llm_client.requests.get",
            return_value=self._mock_tags_response(["llama3.2:latest"]),
        ):
            assert check_model_available("llama3.2") is True

    def test_returns_false_when_model_absent(self, capsys):
        with patch(
            "extract.llm_client.requests.get",
            return_value=self._mock_tags_response(["mistral"]),
        ):
            result = check_model_available("llama3.2")
        assert result is False
        captured = capsys.readouterr()
        assert "ollama pull llama3.2" in captured.out

    def test_returns_false_on_connection_error(self):
        with patch(
            "extract.llm_client.requests.get",
            side_effect=requests.exceptions.ConnectionError,
        ):
            assert check_model_available("llama3.2") is False


# ---------------------------------------------------------------------------
# call_llm
# ---------------------------------------------------------------------------
class TestCallLlm:
    def _mock_generate(self, response_text):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"response": response_text}
        mock_response.raise_for_status = MagicMock()
        return mock_response

    def test_returns_parsed_json_on_success(self):
        payload = '{"name": "Alice", "count": 3}'
        with patch(
            "extract.llm_client.requests.post",
            return_value=self._mock_generate(payload),
        ):
            result = call_llm("Extract data", model="llama3.2")
        assert result == {"name": "Alice", "count": 3}

    def test_strips_markdown_fences_automatically(self):
        payload = '```json\n{"name": "Bob"}\n```'
        with patch(
            "extract.llm_client.requests.post",
            return_value=self._mock_generate(payload),
        ):
            result = call_llm("Extract data", model="llama3.2")
        assert result == {"name": "Bob"}

    def test_raises_connection_error_when_ollama_not_running(self):
        with patch(
            "extract.llm_client.requests.post",
            side_effect=requests.exceptions.ConnectionError,
        ):
            try:
                call_llm("Prompt", model="llama3.2")
                assert False, "Expected ConnectionError"
            except ConnectionError as exc:
                assert "ollama serve" in str(exc)

    def test_retries_on_invalid_json_then_succeeds(self):
        # First call returns garbage, second call returns valid JSON
        bad_response = self._mock_generate("This is not JSON at all.")
        good_response = self._mock_generate('{"status": "ok"}')

        with patch(
            "extract.llm_client.requests.post",
            side_effect=[bad_response, good_response],
        ):
            result = call_llm("Prompt", model="llama3.2")
        assert result == {"status": "ok"}

    def test_raises_value_error_after_two_failed_attempts(self):
        bad_response = self._mock_generate("Still not JSON.")
        with patch(
            "extract.llm_client.requests.post",
            side_effect=[bad_response, bad_response],
        ):
            import pytest
            with pytest.raises(ValueError, match="could not be parsed"):
                call_llm("Prompt", model="llama3.2")

    def test_retry_prompt_includes_instruction(self):
        """Verify the retry appends the correction instruction."""
        bad_response = self._mock_generate("garbage")
        good_response = self._mock_generate('{"ok": true}')
        calls = []

        def capture_post(url, json=None, timeout=None, **kwargs):
            calls.append(json.get("prompt", "") if json else "")
            return bad_response if len(calls) == 1 else good_response

        with patch("extract.llm_client.requests.post", side_effect=capture_post):
            call_llm("Original prompt", model="llama3.2")

        retry_prompt = calls[1]
        assert "not valid JSON" in retry_prompt
        assert "Original prompt" in retry_prompt
