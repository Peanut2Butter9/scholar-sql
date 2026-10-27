"""Gemini calls with JSON-schema output, retries and the free-tier daily quota.

Same retry policy as ScholarRAG (src/rag.py there). The pipeline only needs a callable
llm(system, prompt, schema) -> dict, so another provider can be swapped in by writing one function.
"""
import os, time
from functools import partial

import db

DEFAULT_MODEL = "gemini-3.5-flash-lite"


class DailyQuotaExceeded(RuntimeError):
    """Kuota harian free tier habis: mencoba ulang hari ini tidak ada gunanya."""


def call_with_retry(fn, tries=5, wait=20):
    """Ulangi panggilan API saat 429/503 (rate limit per menit atau model sedang penuh)."""
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:
            msg = str(e)
            if "PerDay" in msg:
                raise DailyQuotaExceeded(msg[:300]) from e
            if any(s in msg for s in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE")) and attempt < tries - 1:
                time.sleep(wait * (attempt + 1))
                continue
            raise


def generate(client, system, prompt, schema, model=DEFAULT_MODEL, tries=5):
    """One call, temperature 0; `parsed` is the output as a dict, or None if it was not valid JSON."""
    from google.genai import types
    config = types.GenerateContentConfig(system_instruction=system, temperature=0,
                                         response_mime_type="application/json", response_schema=schema)
    t0 = time.perf_counter()
    r = call_with_retry(lambda: client.models.generate_content(model=model, contents=prompt, config=config), tries=tries)
    u = r.usage_metadata
    return {"model": model, "parsed": r.parsed.model_dump() if r.parsed is not None else None, "raw": r.text,
            "latency_s": round(time.perf_counter() - t0, 2), "tokens_in": u.prompt_token_count or 0,
            "tokens_out": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)}   # thinking ikut dibayar


def gemini(model=DEFAULT_MODEL, tries=5):
    """LLM callable for the pipeline, with GEMINI_API_KEY from .env."""
    from dotenv import load_dotenv
    from google import genai
    load_dotenv(db.ROOT / ".env")
    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY kosong; isi file .env terlebih dahulu")
    return partial(generate, genai.Client(api_key=os.getenv("GEMINI_API_KEY")), model=model, tries=tries)
