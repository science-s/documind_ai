"""Extracteur hybride : le meilleur des règles et du LLM (choix de production).

Version 2, après l'analyse de l'expérience 3 (12 documents de validation) :
la version 1 donnait toujours la priorité au LLM pour les champs de texte libre (stratégie
« llm »), même quand les règles les avaient trouvés derrière leur libellé. Le LLM les abîmait :
« année universitaire 2024/2025 » réduit à « 2024/2025 », le titre du formulaire pris pour
l'objet, la civilité ajoutée au nom. L'hybride faisait alors MOINS bien que les règles seules.

Principe retenu : les règles ont une précision proche de 1, on leur fait confiance quand elles
ont trouvé le libellé. Le LLM n'intervient que là où les règles sont faibles :
1. un champ que les règles n'ont PAS trouvé (libellé inconnu, comme « Réf. facture ») ;
2. un champ de texte libre (stratégie « llm ») que les règles n'ont trouvé qu'en solution de
   REPLI (confiance < 0,75, par exemple « la première ligne de l'en-tête » pour le fournisseur).
Un seul appel au LLM par document, pour ces champs-là. Si Ollama est éteint : règles seules.
"""

from app.ai.extraction.base import ExtractionResult, Extractor
from app.ai.extraction.llm import llm_extract_fields
from app.ai.extraction.rules import RulesExtractor
from app.ai.llm_client import LLMUnavailable
from app.schemas.fields import FieldSpec, get_specs

WEAK_RULE_CONFIDENCE = 0.75  # en dessous : la règle a utilisé une solution de repli


def needs_llm(spec: FieldSpec, value, confidence: float) -> bool:
    """Le LLM doit-il traiter ce champ ?"""
    if value is None:
        return True
    return spec.strategy == "llm" and confidence < WEAK_RULE_CONFIDENCE


class HybridExtractor(Extractor):
    name = "hybrid"

    def __init__(self):
        self.rules = RulesExtractor()

    def extract(
        self, text: str, category: str, subtype: str | None = None
    ) -> ExtractionResult:
        result = self.rules.extract(text, category, subtype)
        specs = get_specs(category, result.subtype)
        targets = [
            s
            for s in specs
            if needs_llm(
                s, result.fields[s.name].value, result.fields[s.name].confidence
            )
        ]
        if not targets:
            return result
        try:
            llm_fields = llm_extract_fields(text, targets, result.subtype)
        except LLMUnavailable:
            result.warnings.append(
                "LLM indisponible : champs extraits par les règles uniquement."
            )
            return result
        for s in targets:
            if (
                llm_fields[s.name].value is not None
            ):  # le LLM ne remplace jamais une valeur par « rien »
                result.fields[s.name] = llm_fields[s.name]
        return result


def get_extractor(name: str = "hybrid") -> Extractor:
    """Fabrique : renvoie l'extracteur demandé dans la configuration."""
    if name == "llm":
        from app.ai.extraction.llm import LLMExtractor

        return LLMExtractor()
    if name == "rules":
        return RulesExtractor()
    return HybridExtractor()
