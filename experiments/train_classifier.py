"""Entraîne le classifieur TF-IDF et l'enregistre dans backend/models/.

Données d'entraînement : le texte natif des 270 PDF du split « train » (gabarits 0 à 2).
Pour chaque document, on ajoute DEUX copies bruitées qui imitent les erreurs d'OCR
(lettres confondues, caractères perdus, mots collés ou coupés) : c'est l'AUGMENTATION
DE DONNÉES.

Pourquoi : en production, le classifieur recevra du texte OCR, donc abîmé. On pourrait
OCRiser les 270 images d'entraînement, mais c'est lent (6 minutes chez vous). Le bruit
simulé est instantané et rend le modèle robuste. L'évaluation, elle, se fera sur le VRAI
texte OCR des images de test (expérience 2) : c'est elle qui dira si l'idée fonctionne.

    python -m experiments.train_classifier
"""

import argparse
import json
import random

from app.ai.classification.tfidf import TfidfClassifier, train  # noqa: E402
from app.config import settings  # noqa: E402
from experiments.common import ROOT, load_docs, native_text

# Confusions typiques de l'OCR : un « e » lu « c », un « l » lu « 1 », « rn » lu « m »...
CONFUSIONS = {
    "e": "c",
    "i": "l",
    "l": "1",
    "o": "0",
    "a": "o",
    "rn": "m",
    "m": "rn",
    "é": "e",
    "à": "a",
    "s": "5",
}


def ocr_noise(text: str, rate: float, rng: random.Random) -> str:
    """Abîme un texte comme le ferait l'OCR. `rate` = proportion approximative de caractères touchés."""
    out = []
    for ch in text:
        r = rng.random()
        if r < rate * 0.5 and ch.lower() in CONFUSIONS:
            out.append(CONFUSIONS[ch.lower()])  # lettre confondue
        elif r < rate * 0.7:
            continue  # caractère perdu
        elif r < rate * 0.8 and ch == " ":
            continue  # deux mots collés
        elif r < rate * 0.9 and ch.isalpha():
            out.append(ch + " ")  # mot coupé en deux
        else:
            out.append(ch)
    return "".join(out)


def default_extra_dirs() -> list[str]:
    """Textes réels supplémentaires (ajoutés à l'étape 11 dans data/public/extra/)."""
    base = ROOT / "data" / "public" / "extra"
    return (
        [str(p.relative_to(ROOT)) for p in sorted(base.iterdir()) if p.is_dir()]
        if base.exists()
        else []
    )


def build_training_set(
    extra_dirs: list[str], seed: int = 0
) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    texts, labels = [], []
    for d in load_docs("train"):
        base = native_text(d["pdf"])
        texts.append(base)  # le texte propre
        labels.append(d["category"])
        for rate in (0.05, 0.12):  # + deux copies bruitées (5 % et 12 %)
            texts.append(ocr_noise(base, rate, rng))
            labels.append(d["category"])
    for folder in extra_dirs:  # textes réels : <dossier>/*.json {"text", "category"}
        for js in sorted((ROOT / folder).glob("*.json")):
            item = json.loads(js.read_text(encoding="utf-8"))
            texts.append(item["text"])
            labels.append(item["category"])
    return texts, labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--extra",
        nargs="*",
        default=None,
        help="dossiers de textes réels (défaut : data/public/extra/*)",
    )
    args = ap.parse_args()
    extra = default_extra_dirs() if args.extra is None else args.extra
    if extra:
        print("Textes réels ajoutés :", ", ".join(extra))
    texts, labels = build_training_set(extra)
    print(
        f"Entraînement sur {len(texts)} textes : "
        + ", ".join(f"{c}={labels.count(c)}" for c in sorted(set(labels)))
    )
    clf = TfidfClassifier(
        pipeline=train(texts, labels), threshold=settings.classifier_threshold
    )
    clf.save(settings.classifier_model_path)
    print(f"Modèle enregistré : {settings.classifier_model_path}")
    print("\nMots qui pèsent le plus pour chaque catégorie :")
    for cat, words in clf.top_features().items():
        print(f"  {cat:12s} {', '.join(words)}")


if __name__ == "__main__":
    main()
