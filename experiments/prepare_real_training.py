"""Prépare les documents réels d'ENTRAÎNEMENT du classifieur (étape 11).

Constat de la première mesure : entraîné sur nos documents synthétiques SEULS, le TF-IDF ne
reconnaît que 4 % des vrais formulaires XFUND et 6 factures RVL-CDIP sur 25. Il a appris le
vocabulaire de nos gabarits, pas ce qu'est un formulaire. Remède : lui montrer aussi de vrais
documents, en gardant d'autres vrais documents, jamais vus, pour le test.

Ce script :
1. garde une copie du modèle actuel (tfidf_classifier_synthetique.joblib) pour la comparaison ;
2. vérifie qu'AUCUN document d'entraînement n'est aussi un document de test ;
3. lit (OCR, mis en cache) les documents d'entraînement : 150 tickets SROIE, 149 formulaires
   XFUND-fr, 800 documents RVL-CDIP. Comptez 30 à 50 minutes la première fois ;
4. écrit leurs textes dans data/public/extra/, que train_classifier ajoute automatiquement.

    python data/public/download.py                    # documents d'entraînement (une fois)
    python -m experiments.prepare_real_training
    python -m experiments.train_classifier            # réentraîne avec synthétique + réel
    python -m experiments.eval_classification --no-llm   # le synthétique reste-t-il bon ?
    python -m experiments.eval_real classification       # avant / après sur les documents de test
"""

import json
import shutil
import sys

from app.config import settings  # noqa: E402
from experiments.common import DATA
from experiments.eval_real import read_texts
from experiments.real_data import load_all, load_training

EXTRA = DATA / "public" / "extra"
FOLDERS = {"SROIE": "sroie", "XFUND-fr": "xfund_fr", "RVL-CDIP": "rvl_cdip"}


def baseline_path():
    return settings.classifier_model_path.with_name(
        "tfidf_classifier_synthetique.joblib"
    )


def main() -> None:
    backup = baseline_path()
    if not backup.exists() and settings.classifier_model_path.exists():
        shutil.copy(settings.classifier_model_path, backup)
        print(f"Copie du modèle « synthétique seul » : {backup.name}")

    train, test = load_training(), load_all()
    if not train:
        sys.exit(
            "Aucun document d'entraînement : lancez d'abord  python data/public/download.py"
        )
    common_ids = {d["id"] for d in train} & {d["id"] for d in test}
    common_files = {d["path"].name for d in train} & {d["path"].name for d in test}
    if common_ids or common_files:
        sys.exit(
            f"ERREUR : documents à la fois en entraînement et en test : {sorted(common_ids | common_files)[:5]}"
        )
    print(
        f"Vérifié : {len(train)} documents d'entraînement, aucun parmi les {len(test)} documents de test."
    )

    texts = read_texts(train, True)
    for d in train:
        folder = EXTRA / FOLDERS[d["source"]]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{d['id']}.json").write_text(
            json.dumps(
                {"text": texts[d["id"]]["text"], "category": d["category"]},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    counts = {}
    for d in train:
        counts[(d["source"], d["category"])] = (
            counts.get((d["source"], d["category"]), 0) + 1
        )
    for (source, cat), n in sorted(counts.items()):
        print(f"  {source:9s} {cat:11s} {n}")
    print(
        f"Textes écrits dans {EXTRA.relative_to(DATA.parent)}. Étape suivante : python -m experiments.train_classifier"
    )


if __name__ == "__main__":
    main()
