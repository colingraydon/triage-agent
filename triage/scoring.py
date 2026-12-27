"""Turns a rating into a final score, and decides what is worth an email."""

from datetime import datetime

from .models import Issue, Rating


def final_score(issue: Issue, rating: Rating, config: dict, now: datetime | None = None) -> int:
    s = config["scoring"]
    score = s["confidence_weight"] * rating.confidence + s["mergeability_weight"] * rating.mergeability
    age = issue.age_days(now)
    score += next((points for days, points in sorted(s["freshness_bonus"].items()) if age <= days), 0)
    score += s["tier_bonus"].get(issue.tier, 0)
    return min(100, round(score))


def vetoes(rating: Rating) -> list[str]:
    """Reasons to skip an issue whatever its score."""
    return [reason for reason, applies in (
        ("needs buy-in", rating.needs_buy_in),
        ("claimed", rating.claimed),
        ("not reproducible", rating.reproducible == "no"),
    ) if applies]


def should_email(rating: Rating, score: int, config: dict) -> bool:
    t = config["thresholds"]
    return (not vetoes(rating) and rating.confidence >= t["confidence"]
            and rating.mergeability >= t["mergeability"] and score >= t["score"])
