"""Méthode 1 (repère de base) : classification par mots-clés.

Ce n'est PAS le modèle final. C'est la méthode la plus simple qu'on puisse imaginer :
on compte les mots typiques de chaque catégorie, et la catégorie qui en a le plus gagne.

À quoi sert un repère de base (en anglais « baseline ») : si le modèle d'apprentissage
automatique ne fait pas nettement mieux que cette méthode naïve, il ne sert à rien.
C'est une comparaison qu'un jury attend.
"""

from app.ai.classification.base import (
    ClassificationResult,
    Classifier,
    clean_for_classification,
)

# Mots-clés écrits à la main (sans accents, en minuscules, comme le texte nettoyé)
KEYWORDS = {
    "facture": [
        "facture",
        "invoice",
        "total ttc",
        "total ht",
        "tva",
        "recu",
        "ticket",
        "receipt",
        "montant",
        "total",
        "especes",
        "rendu",
        "prix unitaire",
        "ice",
    ],
    "attestation": [
        "atteste",
        "attestation",
        "certifie",
        "certificat",
        "pour servir et valoir",
        "est inscrit",
        "a effectue un stage",
        "est employe",
        "delivree",
    ],
    "formulaire": [
        "formulaire",
        "fiche d'inscription",
        "demande de conge",
        "a remplir",
        "signature",
        "nom :",
        "prenom :",
        "date de naissance",
        "matricule",
    ],
}


class KeywordClassifier(Classifier):
    name = "keywords"

    def __init__(self, threshold: float = 0.5):
        # part minimale des mots-clés trouvés pour la catégorie gagnante
        self.threshold = threshold

    def classify(self, text: str) -> ClassificationResult:
        clean = clean_for_classification(text)
        hits = {cat: sum(clean.count(k) for k in kws) for cat, kws in KEYWORDS.items()}
        total = sum(hits.values())
        if total == 0:  # aucun mot-clé : document inconnu
            return ClassificationResult(
                "autre", 1.0, {c: 0.0 for c in KEYWORDS} | {"autre": 1.0}
            )
        scores = {c: h / total for c, h in hits.items()} | {"autre": 0.0}
        best = max(hits, key=hits.get)
        if scores[best] < self.threshold:  # aucune catégorie ne domine
            return ClassificationResult("autre", 1 - scores[best], scores)
        return ClassificationResult(best, scores[best], scores)
