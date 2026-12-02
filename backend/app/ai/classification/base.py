"""Interface commune des classifieurs de documents.

Un classifieur reçoit le TEXTE d'un document (sortie de l'étape 3) et répond :
« c'est une facture, avec telle probabilité ». Comme pour l'OCR, chaque méthode respecte
le même contrat, ce qui permet de les comparer et d'en changer par configuration.
"""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.ai.extraction.normalize import strip_accents


@dataclass
class ClassificationResult:
    category: str             # facture | attestation | formulaire | autre
    confidence: float         # probabilité de la catégorie retenue (0..1)
    scores: dict[str, float]  # probabilité de chaque catégorie


class Classifier(ABC):
    name = "base"

    @abstractmethod
    def classify(self, text: str) -> ClassificationResult: ...


def clean_for_classification(text: str) -> str:
    """Prépare le texte : minuscules, sans accents, chiffres remplacés par 0.

    Pourquoi remplacer les chiffres : pour reconnaître une facture, la FORME compte
    (« total ttc : 0 000,00 dh »), pas la valeur exacte (« 3 600,00 »). Sinon le modèle
    apprendrait des milliers de nombres différents qui ne servent à rien.
    """
    text = strip_accents(text.lower())
    text = re.sub(r"\d", "0", text)
    return re.sub(r"\s+", " ", text).strip()


def get_classifier(name: str = "tfidf", model_path=None, threshold: float = 0.6) -> Classifier:
    """Fabrique : renvoie le classifieur demandé.

    Si le modèle TF-IDF n'a pas encore été entraîné, on retombe sur les mots-clés :
    l'application reste utilisable au lieu de planter.
    """
    if name == "llm":
        from app.ai.classification.llm import LLMClassifier
        return LLMClassifier()
    if name == "tfidf":
        from app.ai.classification.tfidf import TfidfClassifier
        try:
            return TfidfClassifier(model_path, threshold)
        except FileNotFoundError:
            pass
    from app.ai.classification.keywords import KeywordClassifier
    return KeywordClassifier()
