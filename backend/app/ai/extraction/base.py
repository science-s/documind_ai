"""Structures communes de l'extraction."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class FieldValue:
    value: object  # valeur normalisée (str, float ou None)
    confidence: float  # 0..1
    source: str  # rules | llm | none
    flags: list[str] = field(
        default_factory=list
    )  # ex. "non_trouve_dans_texte", "incoherence_montants"


@dataclass
class ExtractionResult:
    category: str
    subtype: str | None
    fields: dict[str, FieldValue]
    warnings: list[str] = field(default_factory=list)

    def values(self) -> dict:
        return {k: v.value for k, v in self.fields.items()}

    def meta(self) -> dict:
        return {
            k: {
                "confidence": round(v.confidence, 3),
                "source": v.source,
                "flags": v.flags,
            }
            for k, v in self.fields.items()
        }


class Extractor(ABC):
    name = "base"

    @abstractmethod
    def extract(
        self, text: str, category: str, subtype: str | None = None
    ) -> ExtractionResult: ...
