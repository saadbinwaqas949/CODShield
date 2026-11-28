"""Talks to Google Gemini using standard API calls."""
import json
import os
import re
import time
from dotenv import load_dotenv
import httpx
from openai import OpenAI

load_dotenv()
_client = None

# Create and reuse the configured Gemini API client.
def _get_client():
    global _client
    if _client is None:
        # A single SDK retry can use the timeout twice; keep the default total
        # wait comfortably below the chat page's 60-second response window.
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))
        if timeout <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be greater than zero")
        # Bypass the dead local proxy found in the shell environment so Gemini
        # is reached directly.
        http_client = httpx.Client(trust_env=False, timeout=timeout)
        _client = OpenAI(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=os.environ["GEMINI_API_KEY"],
            timeout=timeout,
            max_retries=1,
            http_client=http_client,
        )
    return _client

# Request a JSON response from Gemini and record usage when available.
def ask_json(system, history, cur=None):
    # Model availability changes week to week; see DEFAULT_MODEL below.
    model = os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
    max_tokens = int(os.getenv("LLM_MAX_TOKENS", "1500"))
    if max_tokens <= 0:
        raise ValueError("LLM_MAX_TOKENS must be greater than zero")
    reasoning_effort = os.getenv("GEMINI_REASONING_EFFORT")
    if reasoning_effort is None and "flash-lite" not in model:
        reasoning_effort = "low"
    total_tokens_in = total_tokens_out = 0
    usage_seen = False
    parsed = None

    for attempt in range(2):
        request_history = history
        if attempt:
            request_history = history + [{
                "role": "user",
                "content": "Return ONLY a valid JSON object containing 'reply' and 'order' keys. No extra markdown text.",
            }]
        started = time.perf_counter()
        try:
            request_options = dict(
                model=model,
                messages=[{"role": "system", "content": system}] + request_history,
                max_tokens=max_tokens,
            )
            # Flash-Lite defaults to minimal thinking; omit the option unless overridden.
            if reasoning_effort:
                request_options["reasoning_effort"] = reasoning_effort
            resp = _get_client().chat.completions.create(**request_options)
        except Exception:
            if cur is not None:
                cur.execute(
                    "insert into agent_runs (agent,model,tokens_in,tokens_out,latency_ms) values (%s,%s,%s,%s,%s)",
                    ("sales", model, None, None, int((time.perf_counter() - started) * 1000))
                )
            raise

        usage = getattr(resp, "usage", None)
        tokens_in = getattr(usage, "prompt_tokens", None) if usage else None
        tokens_out = getattr(usage, "completion_tokens", None) if usage else None
        if tokens_in is not None:
            total_tokens_in += tokens_in
            usage_seen = True
        if tokens_out is not None:
            total_tokens_out += tokens_out
            usage_seen = True

        if cur is not None:
            cur.execute(
                "insert into agent_runs (agent,model,tokens_in,tokens_out,latency_ms) values (%s,%s,%s,%s,%s)",
                ("sales", model, tokens_in, tokens_out, int((time.perf_counter() - started) * 1000))
            )

        text = resp.choices[0].message.content or ""
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
        
        # Clean markdown code blocks if Gemini wraps json in them
        text = re.sub(r"^```json\s*", "", text, flags=re.M)
        text = re.sub(r"^```\s*$", "", text, flags=re.M)
        
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                candidate = json.loads(text[start:end + 1])
                if isinstance(candidate, dict) and "reply" in candidate and "order" in candidate:
                    parsed = candidate
                    break
            except json.JSONDecodeError:
                pass

    return {
        "result": parsed,
        "tokens_in": total_tokens_in if usage_seen else None,
        "tokens_out": total_tokens_out if usage_seen else None,
    }


# ---------- Native Gemini API: JSON out, text/image/audio in ----------
GEMINI_NATIVE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class AIUnavailable(RuntimeError):
    """AI is switched off (AI_PROVIDER=fake or no key) or the request failed."""


# Flash-Lite is the default: cheapest per token (docs/DECISION_MEMO.md) and, on
# 2026-11-29, the only Flash model answering this key while 3.6/3.7/3.8 Flash
# returned 503 "high demand" or timed out. One fallback model is tried on overload.
DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-flash-lite-latest"
_RETRY_ON = {"http_429", "http_500", "http_502", "http_503", "http_504", "ReadTimeout", "ConnectTimeout",
             "ConnectError", "RemoteProtocolError"}


def _models(model=None):
    first = model or os.getenv("GEMINI_PARSER_MODEL") or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
    second = os.getenv("GEMINI_FALLBACK_MODEL", FALLBACK_MODEL)
    return [first] + ([second] if second and second != first else [])


def generate_json(prompt, parts=(), cur=None, agent="parser", seller_id=None, model=None,
                  max_tokens=None):
    """Ask Gemini for one JSON value. `parts` are extra inputs, for example
    {"inline_data": {"mime_type": "image/jpeg", "data": <base64>}}.
    Token use is logged to agent_runs (no prompt text is stored)."""
    from config import ai_enabled
    if not ai_enabled():
        raise AIUnavailable("ai_off")
    error = None
    for name in _models(model):
        try:
            return _generate_once(name, prompt, parts, cur, agent, seller_id, max_tokens)
        except AIUnavailable as exc:
            error = exc
            if str(exc) not in _RETRY_ON:
                break
    raise error


def _generate_once(model, prompt, parts, cur, agent, seller_id, max_tokens):
    timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))
    config = {"responseMimeType": "application/json", "temperature": 0.1,
              "maxOutputTokens": int(max_tokens or os.getenv("LLM_MAX_TOKENS", "1500"))}
    if model.startswith("gemini-3") and "lite" not in model:
        config["thinkingConfig"] = {"thinkingLevel": "low"}
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}, *parts]}],
            "generationConfig": config}
    started = time.perf_counter()
    tokens_in = tokens_out = None
    try:
        with httpx.Client(trust_env=False, timeout=timeout) as client:
            resp = client.post(GEMINI_NATIVE_URL.format(model=model), json=body,
                               headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
        if resp.status_code != 200:
            raise AIUnavailable(f"http_{resp.status_code}")
        data = resp.json()
        usage = data.get("usageMetadata") or {}
        tokens_in = usage.get("promptTokenCount")
        tokens_out = (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)
        candidates = data.get("candidates") or []
        parts_out = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(p.get("text", "") for p in parts_out if not p.get("thought"))
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise AIUnavailable("bad_json")
    except httpx.HTTPError as exc:
        raise AIUnavailable(type(exc).__name__)
    finally:
        if cur is not None:
            cur.execute(
                "insert into agent_runs (agent,model,tokens_in,tokens_out,latency_ms,seller_id) "
                "values (%s,%s,%s,%s,%s,%s)",
                (agent, model, tokens_in, tokens_out, int((time.perf_counter() - started) * 1000), seller_id))
