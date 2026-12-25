"""Expérience 3 — Extraction des champs : règles, LLM et hybride.

Pour isoler l'extraction, on lui donne la VRAIE catégorie (les erreurs de classification sont
mesurées dans l'expérience 2). Métriques : précision, rappel, F1 par champ ; F1 micro et macro ;
Exact Match par document ; taux d'invention ; temps par document.

Les règles sont évaluées sur le texte natif ET le texte OCR. Le LLM et l'hybride, lents sur
un ordinateur sans carte graphique, seulement sur le texte OCR (les conditions réelles).
Leurs réponses sont mises en cache (experiments/cache/llm_cache.json) : relancer est instantané.

    python -m experiments.eval_extraction                # règles + LLM + hybride si Ollama tourne
    python -m experiments.eval_extraction --limit 20     # essai rapide sur 20 documents
    python -m experiments.eval_extraction --no-llm       # règles seules
    python -m experiments.eval_extraction --split train --limit 24   # VALIDATION (voir ci-dessous)
    python -m experiments.eval_extraction --no-cache     # sans cache : mesure le vrai temps du LLM (long)

Temps par document : une réponse lue dans le cache ne prend rien. Le temps du LLM n'est donc
affiché que s'il a vraiment été appelé pour tous les documents ; sinon la colonne indique
« cache » au lieu d'un faux 0,0 s. Pour le mesurer : --no-cache (environ 30 minutes).

Validation contre test : pour régler un choix de conception (par exemple la règle de l'hybride),
on mesure sur des documents d'ENTRAÎNEMENT (`--split train`), jamais sur le test. Le test ne sert
qu'à la mesure finale ; le régler en le regardant serait une fuite d'information.
"""

import argparse
import time

from app.ai import llm_client  # noqa: E402
from app.ai.extraction.hybrid import HybridExtractor  # noqa: E402
from app.ai.extraction.llm import LLMExtractor  # noqa: E402
from app.ai.extraction.rules import RulesExtractor  # noqa: E402
from app.ai.extraction.validators import validate  # noqa: E402
from app.config import settings  # noqa: E402
from experiments.common import (
    CACHE,
    FieldScorer,
    load_docs,
    md_table,
    native_text,
    ocr_texts,
    values_match,
    write_csv,
)


def run(
    engine: str = "tesseract",
    use_llm: bool = True,
    limit: int | None = None,
    show_errors: bool = True,
    split: str = "test",
    use_cache: bool = True,
):
    docs = [
        d for d in load_docs(split) if d["category"] != "autre"
    ]  # « autre » n'a pas de champs
    if limit:
        docs = docs[:: max(1, len(docs) // limit)][
            :limit
        ]  # échantillon réparti sur les catégories
    ocr = ocr_texts(docs, engine, preprocess=True)
    ocr_name = f"OCR {engine}"
    inputs = {
        "texte natif": {d["id"]: native_text(d["pdf"]) for d in docs},
        ocr_name: {d["id"]: ocr[d["id"]]["text"] for d in docs},
    }

    plans = [
        ("texte natif", "règles", RulesExtractor()),
        (ocr_name, "règles", RulesExtractor()),
    ]
    if use_llm and llm_client.is_available():
        if use_cache:
            llm_client.enable_disk_cache(CACHE / "llm_cache.json")
        plans += [
            (ocr_name, "llm", LLMExtractor()),
            (ocr_name, "hybride", HybridExtractor()),
        ]
        print(
            f"LLM : {settings.ollama_model}. Comptez quelques secondes par document "
            "(seulement la première fois, ensuite le cache répond)."
        )
    elif use_llm:
        print(
            f"Ollama injoignable ou modèle {settings.ollama_model} absent : règles seules."
        )

    summary_rows, field_rows, errors = [], [], {}
    for input_name, ext_name, ext in plans:
        texts = inputs[input_name]
        scorer, by_cat = FieldScorer(), {}
        t0 = time.perf_counter()
        cached_before = llm_client.STATS["cached"]
        for i, d in enumerate(docs, 1):
            res = validate(ext.extract(texts[d["id"]], d["category"]), texts[d["id"]])
            pred = res.values()
            scorer.add(d["fields"], pred)
            by_cat.setdefault(d["category"], FieldScorer()).add(d["fields"], pred)
            for k, v in d["fields"].items():
                if not values_match(v, pred.get(k)):
                    errors.setdefault((input_name, ext_name, k), []).append(
                        (d["id"], v, pred.get(k))
                    )
            if ext_name != "règles" and i % 10 == 0:
                print(f"  {ext_name} : {i}/{len(docs)} documents")
        seconds = (time.perf_counter() - t0) / len(docs)
        from_cache = llm_client.STATS["cached"] - cached_before
        summary_rows.append(
            {
                "entree": input_name,
                "extracteur": ext_name,
                **scorer.summary(),
                # une réponse du cache ne coûte rien : on n'affiche pas un faux 0,0 s
                "secondes_par_doc": "cache" if from_cache else round(seconds, 2),
            }
        )
        for cat, sc in by_cat.items():
            for row in sc.per_field():
                field_rows.append(
                    {
                        "entree": input_name,
                        "extracteur": ext_name,
                        "categorie": cat,
                        **row,
                    }
                )
    llm_client.save_disk_cache()

    suffix = "" if split == "test" else f"_{split}"
    write_csv(summary_rows, f"exp3_extraction_resume{suffix}.csv")
    write_csv(field_rows, f"exp3_extraction_par_champ{suffix}.csv")
    print(md_table(summary_rows))

    # Tableau F1 par champ sur texte OCR : une colonne par extracteur
    table = {}
    for r in field_rows:
        if r["entree"] == ocr_name:
            table.setdefault((r["categorie"], r["champ"]), {})[r["extracteur"]] = r[
                "f1"
            ]
    names = [e for i, e, _ in plans if i == ocr_name]
    print("F1 par champ (texte OCR) :")
    print(
        md_table(
            [
                {"categorie": c, "champ": f, **{f"f1_{n}": v.get(n) for n in names}}
                for (c, f), v in sorted(table.items())
            ]
        )
    )
    if show_errors:
        print("Exemples d'erreurs (texte OCR) — attendu / extrait :")
        for (inp, ext, field), errs in sorted(
            errors.items(), key=lambda kv: (kv[0][1], -len(kv[1]))
        ):
            if inp == ocr_name:
                print(
                    f"  [{ext}] {field} ({len(errs)} erreurs) : "
                    + " ; ".join(f"{gt!r} / {pred!r}" for _, gt, pred in errs[:2])
                )
    print("\nRésultats enregistrés dans experiments/results/exp3_extraction_*.csv")
    return summary_rows, field_rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--split", default="test", choices=["test", "train"])
    ap.add_argument(
        "--no-cache",
        action="store_true",
        help="interroge vraiment le LLM pour mesurer son temps",
    )
    a = ap.parse_args()
    print(
        f"Jeu évalué : {'TEST' if a.split == 'test' else 'VALIDATION (documents d entraînement)'}"
    )
    run(use_llm=not a.no_llm, limit=a.limit, split=a.split, use_cache=not a.no_cache)
