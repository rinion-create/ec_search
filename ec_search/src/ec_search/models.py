"""Plain data containers shared by the loader, generator and search engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Concept:
    """One entry of the base keyword library (a canonical label and its keywords)."""

    id: str
    level: int
    key: str
    keywords: dict[str, tuple[str, ...]]
    adrep: str | None = None

    def terms(self, lang: str) -> list[str]:
        return list(self.keywords.get(lang, ()))


@dataclass(frozen=True, slots=True)
class Node:
    """One classification path (L0 > L1 > L2 > L3) of a customer taxonomy."""

    key: str
    path: tuple[str, ...]

    @property
    def display(self) -> str:
        return " > ".join(p for p in self.path if p)


@dataclass(frozen=True, slots=True)
class Match:
    """One ranked search hit."""

    node: Node
    score: float
    tier: str
    matched: str
    level: int
    kind: str
    lang: str | None

    @property
    def path(self) -> tuple[str, ...]:
        return self.node.path


@dataclass(slots=True)
class Config:
    """Effective configuration: base defaults overlaid with customer config.json."""

    level_names: list[str]
    languages: list[str]
    invalid_values: dict[int, set[str]] = field(default_factory=dict)
    max_words: int = 3
    max_freq: int = 20
    comma_head_lookup: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        langs = list(data["languages"])
        if not langs or langs[0] != "EN":
            raise ValueError("languages must start with 'EN'")
        return cls(
            level_names=list(data["level_names"]),
            languages=langs,
            invalid_values={int(k): set(v) for k, v in data.get("invalid_values", {}).items()},
            max_words=int(data.get("max_words", 3)),
            max_freq=int(data.get("max_freq", 20)),
            comma_head_lookup=bool(data.get("comma_head_lookup", True)),
        )

    @property
    def last_level(self) -> int:
        return len(self.level_names) - 1
