"""Contrôles de cohérence et calcul de la confiance.

Règles décidées à l'étape 2 (avec vos ajustements) :
- HT + TVA = TTC, avec une tolérance d'arrondi de 0,05 ;
- une date future n'est PAS une erreur (document prévisionnel possible) : simple avertissement ;
- une valeur produite par le LLM qui n'apparaît pas dans le texte OCR est signalée
  (« non_trouve_dans_texte ») et sa confiance est divisée par deux : c'est le garde-fou
  contre les hallucinations, et la base de la métrique « taux de champs inventés » ;
- un identifiant (numéro de facture, référence, numéro de dossier) doit contenir au moins un
  chiffre et ne doit pas contenir de date. Décidé sur le jeu de VALIDATION, où le LLM avait
  rendu « 26 février 2026 » comme référence, « N° » seul, et une suite de dates comme numéro
  de dossier. La valeur refusée n'est pas perdue : elle est citée dans les avertissements,
  pour la personne qui vérifie le document.
"""

import re
from datetime import date
from difflib import SequenceMatcher

from app.ai.extraction.base import ExtractionResult, FieldValue
from app.ai.extraction.normalize import (
    DATE_ISO,
    DATE_NUMERIC,
    DATE_TEXT,
    MONTHS,
    canonical,
    strip_accents,
)
from app.schemas.fields import get_specs

AMOUNT_TOLERANCE = 0.05
IDENTIFIER_FIELDS = ("numero_facture", "reference", "numero_dossier")


def contains_date(value: str) -> bool:
    """Le texte contient-il une date (14/11/2026, 2026-11-14 ou 14 novembre 2026) ?"""
    text = strip_accents(str(value))
    if DATE_ISO.search(text) or DATE_NUMERIC.search(text):
        return True
    return any(m[2].lower() in MONTHS for m in DATE_TEXT.finditer(text))


def is_valid_identifier(value) -> bool:
    """Un identifiant a au moins un chiffre et n'est pas (ou ne contient pas) une date."""
    text = str(value)
    return any(c.isdigit() for c in text) and not contains_date(text)


def is_grounded(value, text: str) -> bool:
    """La valeur (ou une forme très proche) figure-t-elle dans le texte source ?"""
    if value is None:
        return True
    needle, hay = canonical(value), canonical(text)
    if not needle or needle in hay:
        return True
    tokens = [t for t in re.split(r"[\s,;:/]+", needle) if len(t) > 1]
    if tokens and all(t in hay for t in tokens):
        return True
    # tolérance aux petites erreurs d'OCR : meilleure fenêtre glissante
    n = len(needle)
    best = max(
        (
            SequenceMatcher(None, needle, hay[i : i + n]).ratio()
            for i in range(0, max(1, len(hay) - n + 1), max(1, n // 4))
        ),
        default=0,
    )
    return best >= 0.85


def validate(
    result: ExtractionResult, text: str, today: date | None = None
) -> ExtractionResult:
    today = today or date.today()
    specs = {s.name: s for s in get_specs(result.category, result.subtype)}
    f = result.fields

    # 1. Ancrage des valeurs LLM dans le texte (les montants et dates sont normalisés, on ne teste que le texte)
    for name, fv in f.items():
        spec = specs.get(name)
        if (
            fv.source == "llm"
            and spec
            and spec.type == "text"
            and not is_grounded(fv.value, text)
        ):
            fv.flags.append("non_trouve_dans_texte")
            fv.confidence *= 0.5

    # 1b. Identifiants : ni une date, ni un simple libellé sans chiffre
    for name in IDENTIFIER_FIELDS:
        fv = f.get(name)
        if (
            fv is not None
            and fv.value is not None
            and not is_valid_identifier(fv.value)
        ):
            label = specs[name].label if name in specs else name
            result.warnings.append(
                f"{label} « {fv.value} » refusé : ce n'est pas un identifiant."
            )
            f[name] = FieldValue(None, 0.0, fv.source, ["identifiant_refuse"])

    # 2a. Montant manquant déduit des deux autres (TTC = HT + TVA), marqué « calcule »
    amounts = ("total_ht", "tva", "total_ttc")
    if all(k in f for k in amounts):
        missing = [k for k in amounts if f[k].value is None]
        if len(missing) == 1:
            ht_, tva_, ttc_ = (f[k].value for k in amounts)
            value = {
                "total_ht": lambda: ttc_ - tva_,
                "tva": lambda: ttc_ - ht_,
                "total_ttc": lambda: ht_ + tva_,
            }[missing[0]]()
            if value >= 0:
                f[missing[0]] = FieldValue(round(value, 2), 0.8, "calcul", ["calcule"])

    # 2b. Cohérence des montants
    ht, tva, ttc = (
        f.get(k).value if f.get(k) else None for k in ("total_ht", "tva", "total_ttc")
    )
    if None not in (ht, tva, ttc):
        if abs(ht + tva - ttc) <= AMOUNT_TOLERANCE:
            for k in ("total_ht", "tva", "total_ttc"):
                f[k].confidence = min(1.0, f[k].confidence + 0.1)
        else:
            for k in ("total_ht", "tva", "total_ttc"):
                f[k].flags.append("incoherence_montants")
                f[k].confidence *= 0.6
            result.warnings.append(
                f"HT + TVA ({ht + tva:.2f}) différent du TTC ({ttc:.2f})."
            )

    # 3. Dates futures : avertissement seulement
    for name, spec in specs.items():
        value = f[name].value if name in f else None
        if spec.type == "date" and value and value > today.isoformat():
            f[name].flags.append("date_future")
            result.warnings.append(
                f"{spec.label} dans le futur ({value}) : document prévisionnel ?"
            )

    # 4. Champs obligatoires manquants
    for name, spec in specs.items():
        if spec.required and (name not in f or f[name].value is None):
            f[name].flags.append("obligatoire_manquant")
    return result


def overall_confidence(
    result: ExtractionResult, cls_confidence: float, ocr_confidence: float | None
) -> float:
    """Confiance globale = classification × moyenne des champs obligatoires × √(confiance OCR)."""
    specs = get_specs(result.category, result.subtype)
    required = [
        result.fields[s.name].confidence
        for s in specs
        if s.required and s.name in result.fields
    ]
    fields_score = sum(required) / len(required) if required else 1.0
    ocr_factor = (ocr_confidence**0.5) if ocr_confidence else 1.0
    return round(cls_confidence * fields_score * ocr_factor, 3)


def has_blocking_flags(result: ExtractionResult) -> bool:
    return any(
        fl in ("obligatoire_manquant", "incoherence_montants", "non_trouve_dans_texte")
        for fv in result.fields.values()
        for fl in fv.flags
    )
