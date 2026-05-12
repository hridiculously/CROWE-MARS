"""Threshold → bucket mapping. Pure function; safe to call without DB or config."""

from __future__ import annotations

from typing import Literal

from mars.config import BucketSettings

BucketName = Literal["high", "medium", "low", "drop"]


def bucket(score: float, thresholds: BucketSettings) -> BucketName:
    if score >= thresholds.high_min:
        return "high"
    if score >= thresholds.medium_min:
        return "medium"
    if score >= thresholds.low_min:
        return "low"
    return "drop"
