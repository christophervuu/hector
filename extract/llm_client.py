"""
Ollama API client for local LLM inference.
No external LLM frameworks — raw HTTP via requests only.
"""

import json
import re

import requests

OLLAMA_URL = "http://localhost:11434"
DEFAULT_MODEL = "llama3.2"

_GENERATE_ENDPOINT = f"{OLLAMA_URL}/api/generate"
_TAGS_ENDPOINT = f"{OLLAMA_URL}/api/tags"


def check_ollama_running() -> bool:
    """Check if Ollama server is running and reachable."""
    try:
        response = requests.get(_TAGS_ENDPOINT, timeout=5)
        return response.status_code == 200
    except requests.exceptions.ConnectionError:
        return False
    except requests.exceptions.RequestException:
        return False


def check_model_available(model: str = DEFAULT_MODEL) -> bool:
    """
    Check if the specified model is available locally.
    Prints instructions if the model is not found.
    Returns False if Ollama is not reachable.
    """
    try:
        response = requests.get(_TAGS_ENDPOINT, timeout=5)
        if response.status_code != 200:
            return False
        data = response.json()
        available_models = [m.get("name", "") for m in data.get("models", [])]
        # Ollama model names can appear with or without a tag suffix (e.g. "llama3.2:latest")
        for name in available_models:
            if name == model or name.startswith(f"{model}:"):
                return True
        print(f"Model '{model}' not found. Run: ollama pull {model}")
        return False
    except requests.exceptions.ConnectionError:
        return False
    except requests.exceptions.RequestException:
        return False


def _clean_json_response(raw: str) -> str:
    """
    Strip markdown code fences and truncate trailing text after the
    outermost closing brace/bracket.
    """
    text = raw.strip()

    # Remove markdown code fences: ```json ... ``` or ``` ... ```
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    text = text.strip()

    # Find the outermost matching closing delimiter
    first_char = text[0] if text else ""
    if first_char == "{":
        closing = "}"
    elif first_char == "[":
        closing = "]"
    else:
        # Not obviously JSON — return as-is and let the caller handle it
        return text

    depth = 0
    in_string = False
    escape_next = False

    for i, ch in enumerate(text):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in ("{", "["):
            depth += 1
        elif ch in ("}", "]"):
            depth -= 1
            if depth == 0:
                return text[: i + 1]

    return text


def call_llm(prompt: str, model: str = DEFAULT_MODEL) -> dict:
    """
    Send a prompt to Ollama and return the parsed JSON response.

    Raises:
        ConnectionError: If Ollama is not running.
        ValueError: If the response cannot be parsed as JSON after retries.
    """
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.1,
            "num_predict": 4096,
        },
    }

    def _post(p: str) -> str:
        payload["prompt"] = p
        try:
            response = requests.post(_GENERATE_ENDPOINT, json=payload, timeout=300)
            response.raise_for_status()
        except requests.exceptions.ConnectionError as exc:
            raise ConnectionError(
                f"Could not connect to Ollama at {OLLAMA_URL}. "
                "Make sure Ollama is running: 'ollama serve'"
            ) from exc
        return response.json().get("response", "")

    # First attempt
    raw = _post(prompt)
    cleaned = _clean_json_response(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Retry once with explicit instruction
    retry_prompt = (
        prompt
        + "\n\nYour previous response was not valid JSON. "
        "Return ONLY valid JSON with no other text."
    )
    raw2 = _post(retry_prompt)
    cleaned2 = _clean_json_response(raw2)
    try:
        return json.loads(cleaned2)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"LLM response could not be parsed as JSON after retries.\n"
            f"Last cleaned response:\n{cleaned2}"
        ) from exc
