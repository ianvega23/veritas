"""Match company names in market text. Deliberately simple and auditable.

Names that are also common words (Apple, Target, Meta) are `exact`: matched case-sensitively
on word boundaries. Everything else is case-insensitive on word boundaries.
Never log match reasons (see CLAUDE.md); callers get only the canonical company name.
"""

import re
from collections.abc import Iterable
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "companies.yaml"


class CompanyMatcher:
    def __init__(self, entries: Iterable[dict[str, object]]) -> None:
        self._patterns: list[tuple[str, re.Pattern[str]]] = []
        for e in entries:
            name = str(e["name"])
            terms = [name, *[str(a) for a in e.get("aliases") or []]]  # type: ignore[attr-defined]
            flags = 0 if e.get("exact") else re.IGNORECASE
            body = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
            self._patterns.append(
                (name, re.compile(rf"(?<![\w]){'(?:' + body + ')'}(?![\w])", flags))
            )

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "CompanyMatcher":
        return cls(yaml.safe_load(path.read_text(encoding="utf-8")))

    @property
    def names(self) -> list[str]:
        return [n for n, _ in self._patterns]

    def match(self, text: str) -> list[str]:
        return [name for name, pat in self._patterns if pat.search(text)]
