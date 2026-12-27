"""
Extracts structured review attributes from a headphone video transcript using Claude.

Set ANTHROPIC_API_KEY in your environment or .env file.
Falls back to a keyword heuristic parser if the API key is unavailable.
"""

import json
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Output schema (returned by both parsers)
# ---------------------------------------------------------------------------

EMPTY_ATTRIBUTES = {
    "sound_quality": None,
    "comfort": None,
    "battery_life": None,
    "build_quality": None,
    "price_value": None,
    "pros": [],
    "cons": [],
    "overall_sentiment": None,   # "positive" | "negative" | "mixed" | "neutral"
    "sentiment_score": None,     # float 0.0–1.0 (1.0 = most positive)
    "parser": "none",
}


# ---------------------------------------------------------------------------
# Claude parser
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You are a product review analyst specialising in consumer audio equipment.
You will receive a YouTube video transcript reviewing a headphone product.
Extract key review attributes and return ONLY valid JSON — no prose, no markdown fences.
"""

_USER_TEMPLATE = """\
Brand: {brand}
Model: {model}

Transcript (truncated to first 6000 words):
{transcript}

Extract the following attributes from the reviewer's perspective and return JSON:
{{
  "sound_quality": "<1-2 sentence summary or null>",
  "comfort": "<1-2 sentence summary or null>",
  "battery_life": "<1-2 sentence summary or null>",
  "build_quality": "<1-2 sentence summary or null>",
  "price_value": "<1-2 sentence summary or null>",
  "pros": ["<pro 1>", "<pro 2>", ...],
  "cons": ["<con 1>", "<con 2>", ...],
  "overall_sentiment": "<positive|negative|mixed|neutral>",
  "sentiment_score": <float 0.0-1.0>
}}

Rules:
- Use null for attributes not discussed.
- pros/cons should be concise bullet phrases (max 8 each).
- sentiment_score: 1.0 = glowing recommendation, 0.0 = strongly negative.
- Return only the JSON object, nothing else.
"""


def parse_with_claude(transcript: str, brand: str, model: str) -> dict:
    """Extract review attributes via the Claude API. Returns EMPTY_ATTRIBUTES on failure."""
    try:
        import anthropic
    except ImportError:
        logger.warning("anthropic package not installed; falling back to heuristic parser")
        return parse_with_heuristics(transcript, brand, model)

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        logger.warning("ANTHROPIC_API_KEY not set; falling back to heuristic parser")
        return parse_with_heuristics(transcript, brand, model)

    # Truncate transcript to ~6000 words to stay within token budget
    truncated = " ".join(transcript.split()[:6000])

    client = anthropic.Anthropic(api_key=api_key)
    try:
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=_SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": _USER_TEMPLATE.format(
                        brand=brand, model=model, transcript=truncated
                    ),
                }
            ],
        )
        raw = message.content[0].text.strip()
        # Strip accidental markdown fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        attrs = json.loads(raw)
        attrs["parser"] = "claude"
        return {**EMPTY_ATTRIBUTES, **attrs}
    except json.JSONDecodeError as exc:
        logger.error("Claude returned invalid JSON: %s", exc)
    except Exception as exc:
        logger.error("Claude API call failed: %s", exc)

    return {**EMPTY_ATTRIBUTES, "parser": "claude_failed"}


# ---------------------------------------------------------------------------
# Heuristic fallback parser
# ---------------------------------------------------------------------------

_SENTIMENT_POSITIVE = re.compile(
    r"\b(great|excellent|amazing|fantastic|love|best|superb|outstanding|impressive|"
    r"highly recommend|worth it|solid|good|comfortable|clear|crisp|powerful)\b",
    re.IGNORECASE,
)
_SENTIMENT_NEGATIVE = re.compile(
    r"\b(bad|poor|terrible|awful|disappointing|uncomfortable|cheap|flimsy|weak|"
    r"not recommend|overpriced|mediocre|below average|breaks|broken)\b",
    re.IGNORECASE,
)

_TOPIC_PATTERNS = {
    "sound_quality": re.compile(
        r"(?:sound|audio|bass|treble|highs?|mids?|lows?|clarity|frequency|EQ|equalizer|"
        r"soundstage|detail|vocal|instrumental)",
        re.IGNORECASE,
    ),
    "comfort": re.compile(
        r"(?:comfort|fit|ear pad|cushion|headband|clamp|weight|wearing|pressure|fatigue)",
        re.IGNORECASE,
    ),
    "battery_life": re.compile(
        r"(?:battery|charge|hours?|playtime|endurance|USB-C|charging)",
        re.IGNORECASE,
    ),
    "build_quality": re.compile(
        r"(?:build|quality|plastic|metal|hinge|construction|durable|sturdy|premium|cheap)",
        re.IGNORECASE,
    ),
    "price_value": re.compile(
        r"(?:price|value|cost|worth|dollar|money|budget|premium|expensive|affordable|cheap)",
        re.IGNORECASE,
    ),
}


def _extract_sentences_for_topic(text: str, pattern: re.Pattern, max_sentences: int = 2) -> str | None:
    sentences = re.split(r"(?<=[.!?])\s+", text)
    matches = [s.strip() for s in sentences if pattern.search(s)]
    if not matches:
        return None
    return " ".join(matches[:max_sentences])


def parse_with_heuristics(transcript: str, brand: str, model: str) -> dict:
    """
    Simple keyword-based fallback when Claude is unavailable.
    Less accurate but always returns something.
    """
    attrs = dict(EMPTY_ATTRIBUTES)
    attrs["parser"] = "heuristic"

    for field, pattern in _TOPIC_PATTERNS.items():
        attrs[field] = _extract_sentences_for_topic(transcript, pattern)

    pos_count = len(_SENTIMENT_POSITIVE.findall(transcript))
    neg_count = len(_SENTIMENT_NEGATIVE.findall(transcript))
    total = pos_count + neg_count or 1
    score = round(pos_count / total, 2)
    attrs["sentiment_score"] = score

    if score >= 0.7:
        attrs["overall_sentiment"] = "positive"
    elif score <= 0.3:
        attrs["overall_sentiment"] = "negative"
    elif 0.4 <= score <= 0.6:
        attrs["overall_sentiment"] = "mixed"
    else:
        attrs["overall_sentiment"] = "neutral"

    return attrs


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def parse_review(transcript: str, brand: str, model: str, use_claude: bool = True) -> dict:
    """
    Parse review attributes from *transcript*.

    Tries Claude if use_claude=True and ANTHROPIC_API_KEY is set;
    otherwise falls back to the heuristic parser.
    """
    if use_claude:
        return parse_with_claude(transcript, brand, model)
    return parse_with_heuristics(transcript, brand, model)
