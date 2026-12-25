"""Expérience 2 — Classification des documents.

On compare le repère par mots-clés, le TF-IDF et (étape 6) le LLM en zero-shot, sur deux entrées :
- le texte natif des PDF de test : la borne haute (lecture parfaite) ;
- le texte OCR des images de test : les conditions réelles (réutilise le cache de l'étape 3).
Métriques : accuracy, F1 macro, F1 par catégorie, matrice de confusion.

    python -m experiments.eval_classification            # + LLM si Ollama tourne (texte OCR seulement)
    python -m experiments.eval_classification --no-llm
"""

import argparse

from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from app.ai import llm_client  # noqa: E402
from app.ai.classification.keywords import KeywordClassifier  # noqa: E402
from app.ai.classification.llm import LLMClassifier  # noqa: E402
from app.ai.classification.tfidf import TfidfClassifier  # noqa: E402
from app.config import settings  # noqa: E402
from app.schemas.fields import CATEGORIES  # noqa: E402
from experiments.common import (
    CACHE,
    load_docs,
    md_table,
    native_text,
    ocr_texts,
    write_csv,
)


def run(engine: str = "tesseract", use_llm: bool = True) -> tuple[list[dict], dict]:
    docs = load_docs("test")
    y_true = [d["category"] for d in docs]
    ocr = ocr_texts(docs, engine, preprocess=True)
    inputs = {
        "texte natif": [native_text(d["pdf"]) for d in docs],
        f"OCR {engine}": [ocr[d["id"]]["text"] for d in docs],
    }
    classifiers = {
        "mots-clés": KeywordClassifier(),
        "tfidf": TfidfClassifier(
            settings.classifier_model_path, settings.classifier_threshold
        ),
    }

    plans = [(i, n, c) for i in inputs for n, c in classifiers.items()]
    if use_llm and llm_client.is_available():
        llm_client.enable_disk_cache(CACHE / "llm_cache.json")
        plans.append((f"OCR {engine}", "llm zero-shot", LLMClassifier()))
        print(
            f"LLM : {settings.ollama_model} sur les {len(docs)} textes OCR (quelques secondes chacun la première fois)."
        )
    elif use_llm:
        print("Ollama injoignable : classification LLM ignorée.")

    rows, details = [], {}
    for input_name, clf_name, clf in plans:
        texts = inputs[input_name]
        results = [clf.classify(t) for t in texts]
        y_pred = [r.category for r in results]
        per_class = f1_score(
            y_true, y_pred, labels=CATEGORIES, average=None, zero_division=0
        )
        rows.append(
            {
                "entree": input_name,
                "classifieur": clf_name,
                "accuracy": round(accuracy_score(y_true, y_pred), 3),
                "f1_macro": round(
                    f1_score(y_true, y_pred, average="macro", zero_division=0), 3
                ),
                **{f"f1_{c}": round(v, 3) for c, v in zip(CATEGORIES, per_class)},
                "confiance_moyenne": round(
                    sum(r.confidence for r in results) / len(results), 3
                ),
            }
        )
        errors = [
            (d["id"], d["category"], p)
            for d, p in zip(docs, y_pred)
            if p != d["category"]
        ]
        details[(input_name, clf_name)] = (
            confusion_matrix(y_true, y_pred, labels=CATEGORIES).tolist(),
            errors,
        )

    llm_client.save_disk_cache()
    write_csv(rows, "exp2_classification.csv")
    print(md_table(rows))
    for key, (cm, errors) in details.items():
        print(
            f"Matrice de confusion — {key[1]} sur {key[0]} (lignes = vraie catégorie, colonnes = prédite)"
        )
        print(" " * 15 + "".join(f"{c:>13s}" for c in CATEGORIES))
        for cat, line in zip(CATEGORIES, cm):
            print(f"   {cat:12s}" + "".join(f"{v:>13d}" for v in line))
        for doc_id, true, pred in errors[:5]:
            print(f"     erreur : {doc_id} ({true}) classé « {pred} »")
        print()
    print("Résultats enregistrés dans experiments/results/exp2_classification.csv")
    return rows, details


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    run(use_llm=not ap.parse_args().no_llm)
