"""
LLM-based market assessment signal using Claude.

Workflow:
1. Fetch top N markets by volume
2. For each market, search for recent relevant news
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

from data.polymarket.gamma import Market
from signals.base import SignalResult
from config.settings import (
    ANTHROPIC_API_KEY,
    LLM_MODEL_FAST,
    LLM_MAX_TOKENS,
    LLM_MIN_CONFIDENCE,
    LLM_MIN_EDGE,
    LLM_BATCH_SIZE,
)

log = logging.getLogger(__name__)

_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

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
    Simple news context fetch.
    Uses the Gamma market description + web search if available.
    Returns a short text summary of relevant recent events.
    """
    # In production this would call a news API (Perplexity, Serper, etc.)
    # For now returns empty string — the LLM uses its training knowledge
    return ""


async def assess_market(market: Market) -> Optional[SignalResult]:
    """
    Assess a single market using Claude. Returns SignalResult or None.
    """
    news = await _search_news(market.question)
    prompt = _build_prompt(market, news)

    try:
        response = _client.messages.create(
            model=LLM_MODEL_FAST,
            max_tokens=LLM_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text.strip()

        # Parse JSON robustly
        json_match = re.search(r'\{[^{}]+\}', text, re.DOTALL)
        if not json_match:
            log.warning("LLM returned non-JSON for market %s: %s", market.id[:8], text[:100])
            return None

        data = json.loads(json_match.group())
        prob = float(data["probability"])
        conf = float(data["confidence"])
        rationale = str(data.get("rationale", ""))

        # Clamp
        prob = max(0.01, min(0.99, prob))
        conf = max(0.10, min(0.95, conf))

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        log.warning("LLM parse error for market %s: %s", market.id[:8], e)
        return None
    except anthropic.APIError as e:
        log.error("Anthropic API error: %s", e)
        return None

    edge = prob - market.yes_price

    # Filter: need meaningful edge AND sufficient confidence
    if abs(edge) < LLM_MIN_EDGE or conf < LLM_MIN_CONFIDENCE:
        return None

    direction = "YES" if edge > 0 else "NO"
    token_id = market.yes_token_id if direction == "YES" else market.no_token_id
    effective_price = market.yes_price if direction == "YES" else market.no_price
    effective_model_prob = prob if direction == "YES" else (1 - prob)
    effective_edge = effective_model_prob - effective_price

    log.info(
        "LLM signal: %s → %s edge=%+.3f conf=%.2f | %s",
        market.question[:50], direction, edge, conf, rationale[:60]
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
    Scan a list of markets concurrently in batches.
    Returns all actionable signals sorted by edge * confidence.
    """
    signals = []
    for i in range(0, len(markets), LLM_BATCH_SIZE):
        batch = markets[i:i + LLM_BATCH_SIZE]
        results = await asyncio.gather(*[assess_market(m) for m in batch])
        for sig in results:
            if sig and sig.is_actionable:
                signals.append(sig)
        # Small pause between batches to respect rate limits
        if i + LLM_BATCH_SIZE < len(markets):
            await asyncio.sleep(1)

    # Sort by expected utility: |edge| * confidence
    signals.sort(key=lambda s: abs(s.edge) * s.confidence, reverse=True)
    return signals
