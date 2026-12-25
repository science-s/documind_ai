"""Expérience 1 — Qualité de l'OCR, avec et sans prétraitement.

Sur les images de TEST (108 images, gabarits jamais vus), on compare le texte lu par l'OCR
au texte exact enregistré par le générateur.
Métriques : CER et WER (plus bas = mieux) et temps par page, au global et par niveau
de dégradation (propre / moyen / difficile).

    python -m experiments.eval_ocr
"""

import argparse
import statistics

from experiments.common import cer, load_docs, md_table, ocr_texts, wer, write_csv

LEVELS = {"clean": "propre", "medium": "moyen", "hard": "difficile"}


def run(engines=("tesseract",)) -> list[dict]:
    docs = load_docs("test")
    rows = []
    for engine in engines:
        for prep in (False, True):
            results = ocr_texts(docs, engine, prep)
            by_level: dict[str, list] = {}
            for d in docs:
                r = results[d["id"]]
                by_level.setdefault(d["degradation"]["level"], []).append(
                    (cer(d["text"], r["text"]), wer(d["text"], r["text"]), r["seconds"])
                )
            all_vals = [v for vals in by_level.values() for v in vals]
            for level, vals in [("global", all_vals)] + [
                (lv, by_level[lv]) for lv in LEVELS if lv in by_level
            ]:
                rows.append(
                    {
                        "moteur": engine,
                        "pretraitement": "oui" if prep else "non",
                        "niveau": LEVELS.get(level, level),
                        "n": len(vals),
                        "CER": round(statistics.mean(v[0] for v in vals), 4),
                        "WER": round(statistics.mean(v[1] for v in vals), 4),
                        "secondes_par_page": round(
                            statistics.mean(v[2] for v in vals), 2
                        ),
                    }
                )
    write_csv(rows, "exp1_ocr.csv")
    print(md_table(rows))
    print("Résultats enregistrés dans experiments/results/exp1_ocr.csv")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", nargs="*", default=["tesseract"])
    run(ap.parse_args().engines)
