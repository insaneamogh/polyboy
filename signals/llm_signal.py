"""
LLM-based market assessment signal using Claude.

Workflow:
1. Fetch top N markets by volume
2. For each market, fetch recent news via Serper Google Search API
3. Send to claude-sonnet-4-6 with calibrated prompt
4. Parse {probability, confidence, rationale}
5. Compute edge vs current market price
6. Signal if |edge| > threshold and confidence > threshold

Rate: scan every 30 min, batch of 5 concurrent calls.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Optional

import anthropic
import httpx

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import (
    ANTHROPIC_API_KEY,
    LLM_MODEL_FAST,
    LLM_MAX_TOKENS,
    LLM_MIN_CONFIDENCE,
    LLM_MIN_EDGE,
    LLM_BATCH_SIZE,
    SERPER_API_KEY,
    NEWS_SEARCH_ENABLED,
    NEWS_SNIPPETS_PER_MARKET,
)

log = logging.getLogger(__name__)

_client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

_SYSTEM_PROMPT = """You are a calibrated prediction market analyst. Your job is to estimate the TRUE probability that a given event will resolve YES, given all available information.

CRITICAL CALIBRATION RULES:
- Be calibrated: if you say 70%, you should be right about 70% of the time
- Avoid anchoring on the current market price
- Account for base rates and reference classes
- If you are highly uncertain, express that in confidence (0.3-0.5)
- Only express high confidence (>0.75) when evidence is strong and clear

Output ONLY valid JSON in exactly this format:
{"probability": 0.XX, "confidence": 0.XX, "rationale": "brief explanation max 100 words"}

probability: your estimate of P(YES resolves), between 0.01 and 0.99
confidence: how certain you are in your probability estimate, between 0.1 and 0.95
rationale: key factors driving your estimate"""


def _build_prompt(market: Market, news: str = "") -> str:
    return f"""Market question: {market.question}

Resolution date: {market.end_date.strftime('%Y-%m-%d') if market.end_date else 'Unknown'}
Current market price (YES token): ${market.yes_price:.3f} (implies {market.yes_price*100:.1f}% probability)
24h trading volume: ${market.volume_24h:,.0f}
Category: {market.category}

Recent relevant context:
{news if news else 'No recent news available. Use base rates and general knowledge.'}

Estimate the TRUE probability this resolves YES. Consider whether the current market price is accurate or mispriced."""


async def _search_news(question: str) -> str:
    """
    Fetch recent news context via Serper Google Search API.
    Returns newline-joined snippets, or "" if not configured / call fails.
    """
    if not NEWS_SEARCH_ENABLED or not SERPER_API_KEY:
        return ""

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": question, "num": NEWS_SNIPPETS_PER_MARKET, "gl": "us", "hl": "en"},
            )
            resp.raise_for_status()
            data = resp.json()

        snippets: list[str] = []

        # Top news results (most relevant for recent events)
        for item in data.get("news", [])[:3]:
            title = item.get("title", "")
            snippet = item.get("snippet", "")
            if snippet:
                snippets.append(f"[NEWS] {title}: {snippet}")

        # Organic search results
        for result in data.get("organic", []):
            if len(snippets) >= NEWS_SNIPPETS_PER_MARKET:
                break
            title = result.get("title", "")
            snippet = result.get("snippet", "")
            if snippet:
                snippets.append(f"{title}: {snippet}")

        log.debug("Serper: %d snippets for '%s'", len(snippets), question[:40])
        return "\n".join(snippets[:NEWS_SNIPPETS_PER_MARKET])

    except Exception as exc:
        log.debug("News search failed for '%s': %s", question[:40], exc)
        return ""


async def assess_market(market: Market) -> Optional[SignalResult]:
    """
    Assess a single market using Claude with optional Serper news context.
    Retries Anthropic calls up to 3x with exponential backoff.
    """
    from utils.retry import retry_async

    news = await _search_news(market.question)
    prompt = _build_prompt(market, news)

    async def _call_claude() -> dict:
        response = await _client.messages.create(
            model=LLM_MODEL_FAST,
            max_tokens=LLM_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text.strip()
        json_match = re.search(r'\{[^{}]+\}', text, re.DOTALL)
        if not json_match:
            raise ValueError(f"LLM returned non-JSON: {text[:100]}")
        return json.loads(json_match.group())

    data = await retry_async(
        _call_claude,
        max_attempts=3,
        initial_delay=2.0,
        exceptions=(anthropic.APIError, anthropic.RateLimitError, ValueError, json.JSONDecodeError),
        label=f"llm:{market.id[:8]}",
    )

    if data is None:
        return None

    try:
        prob = float(data["probability"])
        conf = float(data["confidence"])
        rationale = str(data.get("rationale", ""))
    except (KeyError, ValueError) as exc:
        log.warning("LLM parse error for market %s: %s", market.id[:8], exc)
        return None

    prob = max(0.01, min(0.99, prob))
    conf = max(0.10, min(0.95, conf))

    edge = prob - market.yes_price
    if abs(edge) < LLM_MIN_EDGE or conf < LLM_MIN_CONFIDENCE:
        return None

    direction = "YES" if edge > 0 else "NO"
    token_id = market.yes_token_id if direction == "YES" else market.no_token_id
    effective_price = market.yes_price if direction == "YES" else market.no_price
    effective_model_prob = prob if direction == "YES" else (1 - prob)
    effective_edge = effective_model_prob - effective_price

    news_tag = " [+news]" if news else ""
    log.info(
        "LLM signal%s: %s -> %s edge=%+.3f conf=%.2f | %s",
        news_tag, market.question[:50], direction, edge, conf, rationale[:60],
    )

    return SignalResult(
        market_id=market.id,
        token_id=token_id,
        direction=direction,
        model_prob=effective_model_prob,
        market_price=effective_price,
        edge=effective_edge,
        confidence=conf,
        strategy="llm_claude",
        rationale=rationale,
    )


async def scan_markets(markets: list[Market]) -> list[SignalResult]:
    """
    Scan a list of markets in concurrent batches.
    Returns actionable signals sorted by |edge| * confidence.
    """
    signals: list[SignalResult] = []
    for i in range(0, len(markets), LLM_BATCH_SIZE):
        batch = markets[i:i + LLM_BATCH_SIZE]
        results = await asyncio.gather(*[assess_market(m) for m in batch])
        for sig in results:
            if sig and sig.is_actionable:
                signals.append(sig)
        if i + LLM_BATCH_SIZE < len(markets):
            await asyncio.sleep(1)

    signals.sort(key=lambda s: abs(s.edge) * s.confidence, reverse=True)
    return signals
