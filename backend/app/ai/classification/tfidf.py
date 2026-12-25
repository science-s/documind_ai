"""Méthode 2 (modèle principal) : TF-IDF + régression logistique.

Deux étapes :
1. TF-IDF transforme un texte en vecteur de nombres. Chaque mot (ou morceau de mot) reçoit
   un poids : élevé s'il est fréquent DANS ce document (TF, « term frequency ») mais rare
   dans l'ensemble des documents (IDF, « inverse document frequency »). Un mot présent
   partout (« le », « de ») pèse presque zéro ; un mot discriminant (« atteste ») pèse lourd.
2. La régression logistique apprend, à partir des exemples d'entraînement, quels poids
   mènent à quelle catégorie, et donne une PROBABILITÉ pour chaque catégorie.

Pourquoi ce choix plutôt qu'un réseau de neurones :
- peu de données (270 documents) : un modèle linéaire suffit et sur-apprend peu ;
- rapide (entraînement en quelques secondes, prédiction en millisecondes), sans GPU ;
- explicable : on peut afficher les mots qui ont le plus pesé.

Deux idées importantes :
- en plus des mots, on utilise des n-grammes de CARACTÈRES (morceaux de 3 à 5 lettres :
  « fac », « act », « ctu »...). Ils restent reconnaissables quand l'OCR abîme un mot
  (« factura », « fac ture ») ;
- sous un seuil de probabilité (0,6), le document est classé « autre » au lieu d'être
  forcé dans une catégorie.
"""

from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.ai.classification.base import (
    ClassificationResult,
    Classifier,
    clean_for_classification,
)


def build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            # mots seuls et paires de mots (« total ttc »), présents dans au moins 2 documents
            ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            # morceaux de 3 à 5 caractères, pris à l'intérieur des mots
            (
                "chars",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    min_df=2,
                    sublinear_tf=True,
                    max_features=30000,
                ),
            ),
        ]
    )
    # class_weight="balanced" : chaque catégorie compte autant, même si elle a moins d'exemples
    clf = LogisticRegression(max_iter=2000, C=5.0, class_weight="balanced")
    return Pipeline([("features", features), ("clf", clf)])


def train(texts: list[str], labels: list[str]) -> Pipeline:
    pipe = build_pipeline()
    pipe.fit([clean_for_classification(t) for t in texts], labels)
    return pipe


class TfidfClassifier(Classifier):
    name = "tfidf"

    def __init__(
        self,
        model_path: Path | None = None,
        threshold: float = 0.6,
        pipeline: Pipeline | None = None,
    ):
        if pipeline is None:
            if model_path is None or not Path(model_path).exists():
                raise FileNotFoundError(
                    f"Modèle introuvable : {model_path}. Lancez d'abord `python -m experiments.train_classifier`."
                )
            pipeline = joblib.load(model_path)
        self.pipeline = pipeline
        self.threshold = threshold

    def save(self, path: Path) -> None:
        """Enregistre le modèle entraîné dans un fichier (format joblib)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.pipeline, path)

    def classify(self, text: str) -> ClassificationResult:
        proba = self.pipeline.predict_proba([clean_for_classification(text)])[0]
        scores = {c: round(float(p), 4) for c, p in zip(self.pipeline.classes_, proba)}
        best = max(scores, key=scores.get)
        if scores[best] < self.threshold:
            return ClassificationResult(
                "autre", scores.get("autre", 1 - scores[best]), scores
            )
        return ClassificationResult(best, scores[best], scores)

    def top_features(self, n: int = 8) -> dict[str, list[str]]:
        """Les n mots ou morceaux qui poussent le plus vers chaque catégorie (explicabilité)."""
        names = self.pipeline.named_steps["features"].get_feature_names_out()
        coefs = self.pipeline.named_steps["clf"].coef_
        out = {}
        for cls, row in zip(self.pipeline.classes_, coefs):
            best = row.argsort()[::-1]
            words = [
                names[i].split("__", 1)[1]
                for i in best
                if names[i].startswith("words__")
            ][:n]
            out[cls] = words
        return out
