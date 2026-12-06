"""Optional OpenRouter commentary. Risk/action decisions stay in app.trading."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

import aiohttp

log = logging.getLogger(__name__)
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemini-3.8-flash"
_LAST_REQUEST: dict[int, float] = {}
USER_COOLDOWN_SECONDS = 30


async def review_trade(metrics: dict, user_id: int | None = None) -> str:
    """Return a short Persian risk review, or empty string when unavailable.

    Only deterministic aggregate results are sent; raw candles, symbol, order
    levels, trigger text, user IDs and chat history are not sent to OpenRouter.
    The LLM cannot modify the action, plan, score, sizing or JSON result.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    model = os.environ.get("OPENROUTER_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    if not api_key:
        return ""
    now = time.monotonic()
    if user_id is not None and now - _LAST_REQUEST.get(user_id, 0) < USER_COOLDOWN_SECONDS:
        return ""
    if user_id is not None:
        _LAST_REQUEST[user_id] = now

    summary = {
        "action_from_deterministic_engine": metrics.get("action"),
        "confluence_score": metrics.get("score"),
        "score_components": metrics.get("components"),
        "risk_reward": metrics.get("rr"),
        "expected_value_r": metrics.get("ev"),
        "hard_filters": metrics.get("hard_reasons"),
        "derived_market_context": metrics.get("context"),
    }
    body = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 180,
        "messages": [
            {
                "role": "system",
                "content": (
                    "تو بازبین ریسک کمکی هستی. فقط JSON خلاصهٔ موتور قطعی را تفسیر کن. "
                    "دستور نهایی، امتیاز، اندازه، ورود/حدضرر/تارگت یا احتمال را تغییر نده و سیگنال تازه نساز. "
                    "قیمت، خبر، دادهٔ بیرونی یا دلیل تکنیکالِ ذکرنشده اختراع نکن. "
                    "فارسی، حداکثر دو bullet کوتاه: مهم‌ترین ضعف/تناقض و برداشت محتاطانه. "
                    "اگر داده برای نتیجه‌گیری کافی نیست، صریح بگو. فقط متن ساده، بدون HTML و بدون JSON."
                ),
            },
            {"role": "user", "content": json.dumps(summary, ensure_ascii=False)},
        ],
    }
    timeout = aiohttp.ClientTimeout(total=18, connect=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                ENDPOINT,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=body,
            ) as response:
                if response.status < 200 or response.status >= 300:
                    log.warning("OpenRouter review unavailable (HTTP %s)", response.status)
                    return ""
                data = await response.json(content_type=None)
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return ""
        return content.strip()[:900]
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, IndexError, TypeError, ValueError):
        log.warning("OpenRouter review unavailable; deterministic result retained", exc_info=True)
        return ""
