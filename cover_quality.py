"""Rule-based quality gate for short, high-contrast Reel cover copy.

This is a creative quality proxy, not a prediction of actual click-through rate.
"""
from __future__ import annotations

import re

_WORD_RE = re.compile(r"[A-Z0-9']+")
_STOP = {
    "A", "AN", "AND", "ARE", "AS", "AT", "BE", "BEEN", "BEING", "BUT",
    "BY", "DO", "DOES", "FOR", "FROM", "GET", "GOT", "HAS", "HAVE",
    "HE", "HER", "HIS", "I", "IF", "IN", "INTO", "IS", "IT", "ITS",
    "JUST", "LIKE", "ME", "MY", "NO", "NOT", "OF", "ON", "OR", "OUR",
    "OUT", "SO", "THAT", "THE", "THEIR", "THEM", "THEN", "THERE",
    "THIS", "TO", "UP", "US", "WAS", "WE", "WHEN", "WHERE", "WHO",
    "WHY", "WILL", "WITH", "YOU", "YOUR",
}
_POWER = {
    "ALONE", "BILL", "BROKEN", "COST", "CONTROL", "COMFORT", "DAMAGE",
    "DEAD", "DISCIPLINE", "DRIFT", "EXCUSES", "FAILURE", "FEAR", "FIGHT",
    "HARD", "HIDING", "IDENTITY", "LATER", "LOSE", "LOST", "MANUAL",
    "MIND", "NOISE", "PAIN", "PRESSURE", "PROOF", "QUIT", "REGRET",
    "RESET", "RISE", "RULE", "SILENCE", "STANDARD", "STOP", "STRONG",
    "TIME", "TRUTH", "WEAK", "WEAKNESS", "WIN", "WINS", "WORK",
}
_BANNED = {"CLICK", "FOLLOW", "LIKE", "SHARE", "SUBSCRIBE", "COMMENT"}


def cover_words(phrase: str) -> list[str]:
    return _WORD_RE.findall(str(phrase or "").upper())


def cover_quality_score(phrase: str, context: str = "") -> float:
    words = cover_words(phrase)
    if not 2 <= len(words) <= 3:
        return -100.0
    if any(word in _BANNED for word in words):
        return -100.0

    context_words = set(_WORD_RE.findall(str(context or "").upper())) - _STOP
    meaningful = set(words) - _STOP
    overlap = len(meaningful & context_words)
    power = len(meaningful & _POWER)
    if not meaningful or (overlap == 0 and power == 0):
        return -100.0

    score = 2.0 * overlap + 2.5 * power
    if len(words) == 2:
        score += 1.0
    if len(words) == 3 and words[0] not in _STOP:
        score += 0.5
    if any(len(word) >= 7 for word in words):
        score += 0.5
    if any(word.isdigit() for word in words):
        score -= 1.5
    return score


def select_cover(original: str, candidates: list[str], context: str = "", recent: list[str] | None = None) -> tuple[str, float]:
    recent_keys = {str(value).strip().upper() for value in (recent or [])}
    pool = []
    seen = set()
    for value in [original, *(candidates or [])]:
        phrase = " ".join(cover_words(value))
        key = phrase.upper()
        if key and key not in seen:
            seen.add(key)
            pool.append(phrase)

    fresh_ranked = []
    all_ranked = []
    for phrase in pool:
        score = cover_quality_score(phrase, context)
        if score > -50:
            all_ranked.append((score, phrase))
            if phrase.upper() not in recent_keys:
                fresh_ranked.append((score, phrase))

    ranked = fresh_ranked or all_ranked
    if not ranked:
        raise ValueError("No cover candidate passed the 2–3 word relevance and impact gate.")

    ranked.sort(key=lambda item: (item[0], -len(item[1])), reverse=True)
    score, phrase = ranked[0]
    if score < 2.5:
        raise ValueError(f"Best cover candidate scored {score:.1f}, below the minimum quality threshold.")
    return phrase, score
