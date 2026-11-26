"""One call to Groq. Every problem becomes a sentence the operator can read."""

import os

import httpx2

URL = "https://api.groq.com/openai/v1/chat/completions"
VISION_MODEL = "qwen/qwen3.8-27b"
TEXT_MODEL = "openai/gpt-oss-120b"


class GroqProblem(Exception):
    pass


def has_key() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def chat(model: str, content, max_tokens: int, timeout: float, schema: dict | None = None, post=httpx2.post) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0,
            "max_completion_tokens": max_tokens}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
    try:
        r = post(URL, json=body, timeout=timeout, headers={"Authorization": f"Bearer {os.environ.get('GROQ_API_KEY', '')}"})
    except httpx2.HTTPError:
        raise GroqProblem("can't reach Groq (no internet, or too slow)")
    if r.status_code == 401:
        raise GroqProblem("the Groq key was not accepted")
    if r.status_code == 429:
        raise GroqProblem("Groq's limit is used up, try again in a minute")
    if r.status_code != 200:
        raise GroqProblem(f"Groq had a problem ({r.status_code})")
    try:
        choice = r.json()["choices"][0]
        text = choice["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise GroqProblem("Groq sent an answer we can't use")
    if choice.get("finish_reason") != "stop" or not text:
        raise GroqProblem("Groq did not finish its answer")
    return text
