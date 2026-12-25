"""Classification par LLM en « zero-shot » : sans aucun exemple d'entraînement.

On décrit simplement les catégories dans la consigne, et le modèle pré-entraîné choisit.
Comparée au TF-IDF (entraîné par nous) dans l'expérience 2.
"""

from app.ai.classification.base import ClassificationResult, Classifier
from app.ai.llm_client import chat_json
from app.schemas.fields import CATEGORIES

SYSTEM = """Tu classes des documents administratifs à partir de leur texte (issu d'un OCR, parfois bruité).
Catégories possibles :
- facture : facture fournisseur ou reçu / ticket de caisse (montants, total, TVA)
- attestation : attestation de scolarité, de travail ou de stage (« atteste que », « certifie »)
- formulaire : fiche d'inscription ou demande de congé à remplir (champs Nom, Prénom, etc.)
- autre : tout autre document (lettre, CV, article, compte rendu, rapport...)
Réponds uniquement en JSON avec la catégorie et ta confiance entre 0 et 1."""

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "confidence": {"type": "number"},
    },
    "required": ["category", "confidence"],
}


class LLMClassifier(Classifier):
    name = "llm"

    def classify(self, text: str) -> ClassificationResult:
        out = chat_json(SYSTEM, f'Texte du document :\n"""\n{text[:3000]}\n"""', SCHEMA)
        category = out.get("category") if out.get("category") in CATEGORIES else "autre"
        conf = min(max(float(out.get("confidence", 0.5)), 0.0), 1.0)
        scores = {c: (conf if c == category else (1 - conf) / 3) for c in CATEGORIES}
        return ClassificationResult(category, conf, scores)
