"""Draft a reviewer note with a language model through an OpenAI-compatible chat completions API.

Input:  one application's experience and project_idea, the areas it requested, and the
        settings LLM_BASE_URL, LLM_MODEL, LLM_API_KEY (and optional LLM_TIMEOUT) from the environment
Output: a draft dict per application, checked by verify.py, with drafted_by "llm" or
        "offline_fallback" (when the model failed twice or the API was down)

What the model sees: ONLY experience, project_idea (each cut to 1,500 characters) and the
requested areas. Never the name, contact details, date of birth, guardian or anything else.
This module is only imported when --offline is NOT set, so offline mode never loads openai.
"""
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import openai

from brasswork.config import (
    LLM_MAX_RETRIES, LLM_MAX_TOKENS, LLM_MIN_INTERVAL_SECONDS, LLM_TEMPERATURE, LLM_TIMEOUT_SECONDS,
    MAX_FIELD_CHARS, RATE_LIMIT_WAITS_SECONDS, REPAIR_MESSAGE, REPLY_KEYS, TRUNCATION_MARK,
)
from brasswork.draft_offline import draft_offline
from brasswork.load import Application, AreasFile
from brasswork.verify import read_free_text, verify_draft

logger = logging.getLogger(__name__)
PROMPTS_FOLDER = Path(__file__).parent / "prompts"


@dataclass
class ModelSettings:
    """Where the model lives and which one to use, read from environment variables."""

    base_url: str
    model: str
    api_key: str
    timeout: float
    min_interval: float = 0  # seconds to pause between applications


def read_number(name: str, default: float) -> float:
    """A number from an environment variable, or default if it's not set. Raises ValueError if unreadable."""
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        raise ValueError(f"{name} must be a number of seconds") from None


def read_settings() -> ModelSettings:
    """Read LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, LLM_TIMEOUT and LLM_MIN_INTERVAL. Raises ValueError if one is wrong.

    LLM_API_KEY may be empty for a local model (e.g. Ollama), which needs no key.
    """
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not base_url or not model:
        raise ValueError("LLM_BASE_URL and LLM_MODEL must be set (see .env.example), or use --offline")
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    return ModelSettings(base_url=base_url, model=model, api_key=api_key,
                         timeout=read_number("LLM_TIMEOUT", LLM_TIMEOUT_SECONDS),
                         min_interval=read_number("LLM_MIN_INTERVAL", LLM_MIN_INTERVAL_SECONDS))


def make_client(settings: ModelSettings) -> openai.OpenAI:
    """An OpenAI-compatible client pointed at the configured endpoint."""
    return openai.OpenAI(
        base_url=settings.base_url,
        api_key=settings.api_key or "not-needed",  # the library insists on some value
        timeout=settings.timeout,
        max_retries=LLM_MAX_RETRIES,  # waits longer each time on 429 / network errors
    )


def load_system_prompt(prompt_version: str, areas_file: AreasFile) -> str:
    """Read prompts/draft_<version>.txt and fill in the real area ids from areas.json.

    .replace() rather than .format(), because the prompt itself contains { } characters.
    """
    template = (PROMPTS_FOLDER / f"draft_{prompt_version}.txt").read_text(encoding="utf-8")
    area_list = ", ".join(f"{area_id} ({area.get('name', area_id)})" for area_id, area in areas_file.areas.items())
    return template.replace("{area_ids}", area_list)


def truncate(text: str, limit: int = MAX_FIELD_CHARS) -> tuple[str, bool]:
    """Cut text to at most `limit` characters at a word boundary. Returns (text, was_cut).

    >>> truncate("one two three", 9)
    ('one two…[truncated]', True)
    """
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    if " " in cut:
        cut = cut[: cut.rindex(" ")]  # don't stop in the middle of a word
    return cut + TRUNCATION_MARK, True


def build_user_message(texts: dict[str, str], requested_areas: list[str], areas_file: AreasFile) -> str:
    """The user message: requested areas, then the applicant's text as JSON inside <application> tags.

    json.dumps escapes quotes and newlines, and "</" becomes "<\\/" (the same text in JSON), so
    the applicant can't "close" the data block and write instructions after it.
    """
    names = [f"{area_id} ({areas_file.areas[area_id].get('name', area_id)})" if area_id in areas_file.areas
             else area_id for area_id in requested_areas]
    shortened = {field: truncate(text)[0] for field, text in texts.items()}
    data = json.dumps(shortened, ensure_ascii=False).replace("</", "<\\/")
    return (f"Requested areas: {', '.join(names) if names else 'not given'}\n"
            f"<application>\n{data}\n</application>")


def parse_reply(reply: str | None) -> dict:
    """Turn the model's reply text into a dict, or raise ValueError saying what was wrong.

    Cleaning first (prompt-library A3): drop <think> blocks, drop ``` fences,
    keep the text from the first { to the last }.
    """
    if not reply:
        raise ValueError("the reply was empty")
    text = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL)
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("the reply contained no JSON object")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as error:
        raise ValueError(f"the reply was not valid JSON ({error.msg})") from None
    if not isinstance(data, dict):
        raise ValueError("the reply was not a JSON object")
    for key, expected_type in REPLY_KEYS.items():
        if not isinstance(data.get(key), expected_type):
            raise ValueError(f'"{key}" is missing or is not a {expected_type.__name__}')
    return data


def ask_model(client: openai.OpenAI, model: str, messages: list[dict]) -> str | None:
    """Send one chat completions request and return the reply text.

    On a 429 (too many requests) wait 15, then 30, then 60 seconds and try again;
    after that the RateLimitError is raised and this application falls back to offline.
    """
    for wait in (*RATE_LIMIT_WAITS_SECONDS, None):  # None marks the last try
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, temperature=LLM_TEMPERATURE, max_tokens=LLM_MAX_TOKENS,
            )
            return response.choices[0].message.content
        except openai.RateLimitError:
            if wait is None:
                raise
            logger.warning("rate limited by the provider; waiting %d seconds", wait)
            time.sleep(wait)


def draft_with_model(client: openai.OpenAI, model: str, system_prompt: str, user_message: str) -> dict:
    """Ask the model for a draft, with one repair retry if the reply can't be used.

    Raises ValueError (bad reply twice) or openai.OpenAIError (API down, timeout, bad key).
    """
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}]
    reply = ask_model(client, model, messages)
    try:
        return parse_reply(reply)
    except ValueError as error:
        logger.info("unusable reply, asking once more: %s", error)
        messages += [{"role": "assistant", "content": reply or ""},
                     {"role": "user", "content": REPAIR_MESSAGE.format(error=error)}]
        return parse_reply(ask_model(client, model, messages))  # a second failure is raised


def draft_one(client: openai.OpenAI, settings: ModelSettings, system_prompt: str, texts: dict[str, str],
              requested_areas: list[str], areas_file: AreasFile) -> tuple[dict, str, float]:
    """One application's raw draft. Returns (raw draft, drafted_by, seconds taken).

    If the model fails for this application, it gets an offline draft instead (and needs_review).
    """
    started = time.perf_counter()
    try:
        raw = draft_with_model(client, settings.model, system_prompt,
                               build_user_message(texts, requested_areas, areas_file))
        drafted_by = "llm"
    except (ValueError, openai.OpenAIError) as error:  # one bad application never stops the run
        logger.warning("model failed, using the offline drafter: %s", error)
        raw, drafted_by = draft_offline(texts, requested_areas), "offline_fallback"
    return raw, drafted_by, time.perf_counter() - started


def draft_applications(applications: list[Application], areas_file: AreasFile, settings: ModelSettings,
                       prompt_version: str) -> list[dict]:
    """Model drafts for every application, checked by verify.py and sorted by application_id."""
    client = make_client(settings)
    system_prompt = load_system_prompt(prompt_version, areas_file)
    drafts = []
    for application in sorted(applications, key=lambda a: a.data["application_id"]):
        texts = read_free_text(application.data)
        requested = list(dict.fromkeys(application.data["requested_areas"]))
        raw, drafted_by, _ = draft_one(client, settings, system_prompt, texts, requested, areas_file)
        time.sleep(settings.min_interval)  # optional pause to stay under a free tier's per-minute limit
        model_name = settings.model if drafted_by == "llm" else ""
        drafts.append(verify_draft(raw, application.data["application_id"], texts, set(areas_file.areas),
                                   drafted_by=drafted_by, model=model_name))
    return drafts
