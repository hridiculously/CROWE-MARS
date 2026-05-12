"""MARS configuration loader.

All settings live in `config.yaml` (path from `MARS_CONFIG` env var, default `./config.yaml`).
Pydantic validates on load; bad config = fast-fail with a precise error.

The `llm.backend` setting auto-falls back to `"local"` if `openai`/`anthropic` is selected
but the matching API-key env var is empty. An INFO log line announces the fallback.
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from mars.logging import get_logger

log = get_logger(__name__)


# ---------- sub-models ----------


class LLMSettings(BaseModel):
    backend: Literal["local", "openai", "anthropic"] = "local"
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    anthropic_model: str = "claude-haiku-4-5"
    local_ner_model_path: str = "/models/xlm-roberta-ner-hrl-int8"
    local_indic_ner_model_path: str = "/models/indic-ner"
    local_translate_model_path: str = "/models/nllb-200-distilled-int8"


class BucketSettings(BaseModel):
    high_min: Annotated[float, Field(ge=0.0, le=1.0)] = 0.85
    medium_min: Annotated[float, Field(ge=0.0, le=1.0)] = 0.60
    low_min: Annotated[float, Field(ge=0.0, le=1.0)] = 0.30

    @model_validator(mode="after")
    def _ordered(self) -> BucketSettings:
        if not (self.low_min <= self.medium_min <= self.high_min):
            raise ValueError(
                "buckets must be ordered: low_min <= medium_min <= high_min, "
                f"got {self.low_min}, {self.medium_min}, {self.high_min}"
            )
        return self


class WeightSettings(BaseModel):
    name_similarity: Annotated[float, Field(ge=0.0, le=1.0)] = 0.40
    phonetic: Annotated[float, Field(ge=0.0, le=1.0)] = 0.10
    dob_match: Annotated[float, Field(ge=0.0, le=1.0)] = 0.20
    country_or_company_overlap: Annotated[float, Field(ge=0.0, le=1.0)] = 0.15
    source_tier: Annotated[float, Field(ge=0.0, le=1.0)] = 0.10
    recency: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05

    @model_validator(mode="after")
    def _sum_to_one(self) -> WeightSettings:
        total = (
            self.name_similarity
            + self.phonetic
            + self.dob_match
            + self.country_or_company_overlap
            + self.source_tier
            + self.recency
        )
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"weights must sum to 1.0, got {total:.6f}")
        return self


class SanctionsSettings(BaseModel):
    # OFAC SDN_ADVANCED.XML download — URL verified live on 2026-05-12, returns ~124 MB
    # text/xml with namespace
    #   https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ADVANCED_XML
    # and schema Version="3". The historical www.treasury.gov URL 302-redirects here.
    # If Treasury moves it again, override via env: MARS_SANCTIONS__OFAC_SDN_URL=...
    ofac_sdn_url: str = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN_ADVANCED.XML"
    refresh_cron: Annotated[str, StringConstraints(min_length=1)] = "0 6 * * *"
    delta_alert_threshold: Annotated[int, Field(ge=0)] = 50
    http_timeout_seconds: Annotated[int, Field(gt=0)] = 180  # 124 MB needs longer than 60s


class HTTPSettings(BaseModel):
    user_agent: str = "MARS/0.1 (+https://github.com/hridiculously/mars)"
    per_host_concurrency: Annotated[int, Field(gt=0)] = 4
    timeout_seconds: Annotated[int, Field(gt=0)] = 20
    respect_robots_txt: bool = True


class NewsSettings(BaseModel):
    gdelt_doc_url: str = "https://CHANGE_ME_PHASE_2/api/v2/doc/doc"
    google_news_rss_template: str = (
        "https://CHANGE_ME_PHASE_2/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
    )
    http: HTTPSettings = HTTPSettings()
    cache_ttl_seconds: Annotated[int, Field(ge=0)] = 3600


class FeedConfig(BaseModel):
    url: str
    tier: Literal[1, 2, 3] = 2


class StorageSettings(BaseModel):
    database_url: str = "sqlite:///./mars.db"
    full_text_archive: bool = True
    article_retention_days: int | None = None


class AuditSettings(BaseModel):
    chain_strict: bool = True
    include_code_version: bool = True
    include_model_versions: bool = True


class UISettings(BaseModel):
    show_compliance_footer: bool = True
    session_idle_timeout_minutes: Annotated[int, Field(gt=0)] = 30
    session_secret_env: str = "MARS_SESSION_SECRET"


class NERSettings(BaseModel):
    chunk_chars: Annotated[int, Field(gt=0)] = 3000
    chunk_overlap_chars: Annotated[int, Field(ge=0)] = 200


class SnippetSettings(BaseModel):
    context_sentences: Annotated[int, Field(ge=0)] = 1
    max_chars: Annotated[int, Field(gt=0)] = 500


class ScoringSettings(BaseModel):
    recency_half_life_days: Annotated[int, Field(gt=0)] = 180
    source_tier_values: dict[int, float] = Field(default_factory=lambda: {1: 1.0, 2: 0.7, 3: 0.4})

    @field_validator("source_tier_values")
    @classmethod
    def _tiers_present(cls, v: dict[int, float]) -> dict[int, float]:
        if set(v.keys()) != {1, 2, 3}:
            raise ValueError(f"source_tier_values must have keys {{1,2,3}}, got {sorted(v)}")
        return v


# ---------- root settings ----------


_LANG_LITERAL = Literal["en", "es", "ru", "ar", "hi", "zh"]


def _default_rss_feeds() -> dict[_LANG_LITERAL, list[FeedConfig]]:
    out: dict[_LANG_LITERAL, list[FeedConfig]] = {
        "en": [],
        "es": [],
        "ru": [],
        "ar": [],
        "hi": [],
        "zh": [],
    }
    return out


class Settings(BaseSettings):
    """Top-level configuration, loaded from `config.yaml` + env."""

    model_config = SettingsConfigDict(
        env_nested_delimiter="__",
        env_prefix="MARS_",
        extra="forbid",
    )

    llm: LLMSettings = LLMSettings()
    buckets: BucketSettings = BucketSettings()
    weights: WeightSettings = WeightSettings()
    languages: list[_LANG_LITERAL] = ["en", "es", "ru", "ar", "hi", "zh"]
    sanctions: SanctionsSettings = SanctionsSettings()
    news: NewsSettings = NewsSettings()
    rss_feeds: dict[_LANG_LITERAL, list[FeedConfig]] = Field(default_factory=_default_rss_feeds)
    storage: StorageSettings = StorageSettings()
    audit: AuditSettings = AuditSettings()
    ui: UISettings = UISettings()
    ner: NERSettings = NERSettings()
    snippet: SnippetSettings = SnippetSettings()
    scoring: ScoringSettings = ScoringSettings()

    @model_validator(mode="after")
    def _llm_auto_fallback(self) -> Settings:
        """If a cloud backend is selected but its API key is missing, fall back to local."""
        if self.llm.backend == "openai" and not _has_key(self.llm.openai_api_key, "OPENAI_API_KEY"):
            log.info(
                "llm.backend=openai but OPENAI_API_KEY is not set — falling back to local mode"
            )
            self.llm.backend = "local"
        elif self.llm.backend == "anthropic" and not _has_key(
            self.llm.anthropic_api_key, "ANTHROPIC_API_KEY"
        ):
            log.info(
                "llm.backend=anthropic but ANTHROPIC_API_KEY is not set — "
                "falling back to local mode"
            )
            self.llm.backend = "local"
        return self


def _has_key(secret: SecretStr | None, env_var: str) -> bool:
    if secret and secret.get_secret_value():
        return True
    return bool(os.getenv(env_var, ""))


# ---------- loader ----------


DEFAULT_CONFIG_PATH = Path("config.yaml")


def load_settings(path: str | os.PathLike[str] | None = None) -> Settings:
    """Load + validate settings from a YAML file (or defaults if absent).

    Env vars override file values (`MARS_BUCKETS__HIGH_MIN=0.9`, etc.).
    """
    resolved = (
        Path(path) if path is not None else Path(os.getenv("MARS_CONFIG") or DEFAULT_CONFIG_PATH)
    )
    raw: dict[str, Any] = {}
    if resolved.is_file():
        with resolved.open("rb") as f:
            raw = yaml.safe_load(f) or {}
    elif path is not None:
        # Explicit path that doesn't exist is a hard error; absent default is OK.
        raise FileNotFoundError(f"config file not found: {resolved}")
    return Settings(**raw)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached accessor. Call `clear_settings_cache()` after rewriting `config.yaml` in tests."""
    return load_settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
