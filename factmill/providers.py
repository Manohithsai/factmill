"""Model providers behind one interface, with retries, latency and cost accounting.

Named models only. Nothing here invents a result: a failed call returns ok=False and the
pipeline records the failure instead of substituting a guess.
"""
import json
import os
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import requests

from .config import ROOT, PRICES

ENV_FILE = ROOT / ".env"


def _load_env():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

# Models we will compare. Order is the order they appear in the benchmark table.
MODELS = {
    "groq": [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
        "allam-2-7b",
    ],
    "gemini": ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.5-flash-lite"],
    "openrouter": [
        "meta-llama/llama-3.3-70b-instruct:free",
        "google/gemma-3-27b-it:free",
    ],
    "pollinations": ["openai"],
    "local": ["qwen2.5-0.5b-instruct"],
}

KEY_ENV = {
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "pollinations": None,
    "local": None,
}


def price_for(provider: str, model: str):
    exact = PRICES.get(f"{provider}:{model}")
    if exact:
        return exact
    for k, v in PRICES.items():
        if k.endswith("*") and k.startswith(provider + ":"):
            return v
        if k.startswith(provider + ":"):
            return v
    return (0.0, 0.0)


@dataclass
class CallResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1
    error: str = ""
    cost_usd: float = 0.0
    raw: dict = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        d.pop("raw", None)
        return d


class ProviderError(Exception):
    pass


def _post(url, headers, payload, timeout):
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code >= 400:
        raise ProviderError(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def _openai_style(base_url, key, model, messages, temperature, max_tokens, json_mode, timeout,
                  reasoning_effort=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    if json_mode and not any(tag in model for tag in ("gpt-oss", "allam")):
        payload["response_format"] = {"type": "json_object"}
    data = _post(base_url, headers, payload, timeout)
    text = data["choices"][0]["message"].get("content") or ""
    usage = data.get("usage") or {}
    return text, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), data


def _gemini(key, model, messages, temperature, max_tokens, json_mode, timeout):
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
        for m in messages
        if m["role"] != "system"
    ]
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={key}"
    )
    data = _post(url, {"Content-Type": "application/json"}, payload, timeout)
    cand = (data.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or [{}]
    text = "".join(p.get("text", "") for p in parts)
    usage = data.get("usageMetadata") or {}
    return text, int(usage.get("promptTokenCount") or 0), int(usage.get("candidatesTokenCount") or 0), data


def _cache_key(model_ref, messages, temperature, max_tokens, json_mode):
    import hashlib
    blob = json.dumps([model_ref, messages, temperature, max_tokens, json_mode],
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(blob.encode()).hexdigest()


_LAST_CALL = {"ts": 0.0}


def _pace():
    """Free tiers throttle per network. FACTMILL_CALL_GAP spaces calls out instead of
    burning retries on 429s."""
    gap = float(os.environ.get("FACTMILL_CALL_GAP") or 0)
    if gap <= 0:
        return
    wait = gap - (time.time() - _LAST_CALL["ts"])
    if wait > 0:
        time.sleep(wait)
    _LAST_CALL["ts"] = time.time()


def chat(model_ref: str, messages, temperature: float = 0.0, max_tokens: int = 700,
         json_mode: bool = True, timeout: int = 90, retries: int = 3,
         backoff: float = 2.0) -> CallResult:
    """One model call. model_ref is 'provider:model'."""
    provider, _, model = model_ref.partition(":")
    if not model:
        raise ValueError(f"model_ref must be provider:model, got {model_ref!r}")
    # Replay mode: serve the recorded response for this exact request, so a rerun is
    # comparable and a test costs nothing. Record mode writes the response for later replay.
    cache_path = None
    if provider != "replay":
        from .config import CACHE
        d = CACHE / "llm"
        d.mkdir(parents=True, exist_ok=True)
        cache_path = d / (_cache_key(model_ref, messages, temperature, max_tokens, json_mode) + ".json")
        if os.environ.get("FACTMILL_REPLAY") == "1" and cache_path.exists():
            rec = json.loads(cache_path.read_text())
            r = CallResult(**rec)
            r.latency_ms = 0
            return r
    if provider == "replay":
        from .config import CACHE
        d = CACHE / "llm"
        p2 = d / (_cache_key(model_ref, messages, temperature, max_tokens, json_mode) + ".json")
        if p2.exists():
            return CallResult(**json.loads(p2.read_text()))
        return CallResult(ok=False, provider=provider, model=model, error="no recorded response")
    # Reasoning models spend the token budget thinking before they write anything, so the
    # budget is raised for them and the effort is pinned low: this task needs short JSON,
    # not a long chain of thought.
    reasoning = None
    if provider == "groq" and ("gpt-oss" in model or "qwen" in model):
        reasoning = os.environ.get("FACTMILL_REASONING_EFFORT", "low")
        max_tokens = max(max_tokens, 3000)
    key = None
    env_name = KEY_ENV.get(provider)
    if env_name:
        key = os.environ.get(env_name)
        if not key:
            return CallResult(ok=False, provider=provider, model=model,
                              error=f"missing {env_name}")
    res = CallResult(ok=False, provider=provider, model=model)
    attempt = 0
    for attempt in range(1, retries + 1):
        _pace()
        t0 = time.time()
        try:
            if provider == "groq":
                text, pt, ct, raw = _openai_style(
                    "https://api.groq.com/openai/v1/chat/completions", key, model,
                    messages, temperature, max_tokens, json_mode, timeout, reasoning)
            elif provider == "openrouter":
                text, pt, ct, raw = _openai_style(
                    "https://openrouter.ai/api/v1/chat/completions", key, model,
                    messages, temperature, max_tokens, json_mode, timeout)
            elif provider == "pollinations":
                text, pt, ct, raw = _openai_style(
                    "https://text.pollinations.ai/openai", None, model,
                    messages, temperature, max_tokens, json_mode, timeout)
            elif provider == "local":
                base = os.environ.get("LOCAL_BASE_URL", "http://127.0.0.1:8080/v1/chat/completions")
                text, pt, ct, raw = _openai_style(base, None, model, messages,
                                                  temperature, max_tokens, json_mode, timeout)
            elif provider == "gemini":
                text, pt, ct, raw = _gemini(key, model, messages, temperature,
                                            max_tokens, json_mode, timeout)
            else:
                return CallResult(ok=False, provider=provider, model=model,
                                  error=f"unknown provider {provider}")
            pin, pout = price_for(provider, model)
            res = CallResult(
                ok=True, text=text, provider=provider, model=model,
                prompt_tokens=pt, completion_tokens=ct,
                latency_ms=int((time.time() - t0) * 1000), attempts=attempt,
                cost_usd=round(pin * pt / 1e6 + pout * ct / 1e6, 8), raw=raw)
            if cache_path is not None and os.environ.get("FACTMILL_RECORD") == "1":
                cache_path.write_text(json.dumps(res.to_dict()))
            return res
        except Exception as e:  # network, HTTP, malformed JSON
            res = CallResult(ok=False, provider=provider, model=model,
                             latency_ms=int((time.time() - t0) * 1000), attempts=attempt,
                             error=str(e)[:300])
            if attempt < retries:
                time.sleep(backoff * attempt)
    return res


def parse_json(text: str):
    """Tolerant JSON extraction: models sometimes wrap JSON in prose or fences."""
    if not text:
        return None
    t = text.strip()
    if t.startswith("```"):
        t = t.split("```")[1] if "```" in t[3:] else t[3:]
        t = t.lstrip("json").strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(t[start:end + 1])
        except Exception:
            return None
    return None


def available():
    """Which model refs this environment can actually call right now."""
    out = []
    for provider, models in MODELS.items():
        env_name = KEY_ENV.get(provider)
        if env_name and not os.environ.get(env_name):
            continue
        for m in models:
            out.append(f"{provider}:{m}")
    return out
