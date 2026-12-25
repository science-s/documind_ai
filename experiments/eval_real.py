"""Expérience 4 (étape 11) — Évaluation sur des documents RÉELS, jamais vus pendant la conception.

Les expériences 1 à 3 mesuraient le système sur nos documents synthétiques. Ici, la même
mesure sur de vrais documents : c'est elle qui dit si le système GÉNÉRALISE.
Règle : on ne réentraîne rien et on ne corrige aucune règle en regardant ces résultats.
Seul le seuil de revue est réglé (partie « calibration »), sur une moitié des documents,
et vérifié sur l'autre moitié.

    python data/public/download.py                          # une fois : les jeux publics
    python -m experiments.eval_real ocr                     # 11.2  qualité de l'OCR
    python -m experiments.eval_real classification          # 11.3  (ajouter --llm pour le LLM, long)
    python -m experiments.eval_real extraction              # 11.4  règles, LLM, hybride
    python -m experiments.eval_real extraction --dev        #       sur les tickets de VALIDATION
    python -m experiments.eval_real extraction --texte-exact   # diagnostic : sans les erreurs de l'OCR
    python -m experiments.eval_real calibration             # 11.5  seuil de revue

Les textes OCR et les réponses du LLM sont mis en cache (experiments/cache/) : relancer est rapide.
"""

import argparse
import difflib
import json
import statistics
import time

from app.ai import llm_client  # noqa: E402
from app.config import settings  # noqa: E402
from app.schemas.fields import CATEGORIES  # noqa: E402
from experiments.common import (
    CACHE,
    FieldScorer,
    canonical,
    cer,
    md_table,
    values_match,
    wer,
    write_csv,
)
from experiments.real_data import load_all, load_real, load_sroie, load_xfund

MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
# « presque juste » : au moins 80 % de caractères communs (voir approx_match)
TEXT_SIMILARITY = 0.8


# ----------------------------------------------------------------------------- lecture (OCR) en cache
def read_texts(docs: list[dict], preprocess: bool = True) -> dict[str, dict]:
    """Texte de chaque document (texte natif des PDF, sinon OCR), mis en cache comme à l'étape 3."""
    from app.ai.ocr.base import DocumentReader, get_ocr_engine

    cache_file = CACHE / f"ocr_reel_{'prep' if preprocess else 'raw'}.json"
    cache = (
        json.loads(cache_file.read_text(encoding="utf-8"))
        if cache_file.exists()
        else {}
    )
    todo = [d for d in docs if d["id"] not in cache]
    reader = (
        DocumentReader(
            get_ocr_engine(settings.ocr_engine, settings.ocr_lang),
            preprocess=preprocess,
        )
        if todo
        else None
    )
    for i, d in enumerate(todo, 1):
        t0 = time.perf_counter()
        res = reader.read(d["path"], MIME.get(d["path"].suffix.lower(), "image/png"))
        cache[d["id"]] = {
            "text": res.text,
            "confidence": res.confidence,
            "source": res.source,
            "seconds": round(time.perf_counter() - t0, 3),
        }
        if i % 25 == 0 or i == len(todo):
            print(
                f"  lecture {'avec' if preprocess else 'sans'} prétraitement : {i}/{len(todo)}"
            )
            cache_file.write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8"
            )
    return cache


# ----------------------------------------------------------------------------- comparaisons
def word_recall(ref: str, hyp: str) -> float:
    """Part des mots attendus retrouvés par l'OCR, SANS tenir compte de l'ordre.

    Complète le CER : sur un formulaire en colonnes, l'OCR peut lire juste mais dans un autre
    ordre que l'annotation ; le CER le compte comme des erreurs, pas cette mesure.
    """
    from collections import Counter

    tok = lambda t: Counter(w for w in canonical(t).split() if w)  # noqa: E731
    r, h = tok(ref), tok(hyp)
    return sum((r & h).values()) / max(1, sum(r.values()))


def approx_match(gt, pred) -> bool:
    """Comme values_match, mais un TEXTE est accepté s'il est presque identique (≥ 80 % de similarité).

    Exemple : « MR. D.I.Y. (M) SDN BHD » attendu, « MR D.I.Y (M) SDN BHD » extrait. Le résultat
    strict (exact) reste la mesure principale ; celle-ci dit si la valeur est utilisable après
    une petite correction.
    """
    if values_match(gt, pred):
        return True
    if isinstance(gt, str) and isinstance(pred, str):
        return (
            difflib.SequenceMatcher(None, canonical(gt), canonical(pred)).ratio()
            >= TEXT_SIMILARITY
        )
    return False


def comparable(doc: dict, pred: dict) -> dict:
    """Valeurs extraites, renommées comme la vérité terrain.

    SROIE dit « company » ; DocuSense dit « marchand » si le ticket est reconnu comme un reçu et
    « fournisseur » s'il est reconnu comme une facture : les deux comptent pour le même champ.
    """
    out = {k: pred.get(k) for k in doc["fields"]}
    for a, b in (("marchand", "fournisseur"), ("fournisseur", "marchand")):
        if a in out and out[a] is None:
            out[a] = pred.get(b)
    return out


# ----------------------------------------------------------------------------- 11.2 OCR
def cer_ci(ref: str, hyp: str) -> float:
    """CER sans tenir compte des majuscules : les annotateurs de SROIE ont tout écrit en MAJUSCULES,
    même ce qui est imprimé en minuscules (« Company Reg. No. » annoté « COMPANY REG. NO. »).
    """
    return cer(ref.lower(), hyp.lower())


def wer_ci(ref: str, hyp: str) -> float:
    return wer(ref.lower(), hyp.lower())


def run_ocr() -> list[dict]:
    docs = [d for d in load_sroie() + load_xfund() if d.get("text")]
    if not docs:
        raise SystemExit(
            "Aucun document : lancez d'abord  python data/public/download.py"
        )
    rows = []
    for prep in (False, True):
        texts = read_texts(docs, prep)
        for source in ("SROIE", "XFUND-fr"):
            sel = [d for d in docs if d["source"] == source]
            if not sel:
                continue
            rows.append(
                {
                    "jeu": source,
                    "pretraitement": "oui" if prep else "non",
                    "n": len(sel),
                    "CER": round(
                        statistics.mean(
                            cer_ci(d["text"], texts[d["id"]]["text"]) for d in sel
                        ),
                        4,
                    ),
                    "WER": round(
                        statistics.mean(
                            wer_ci(d["text"], texts[d["id"]]["text"]) for d in sel
                        ),
                        4,
                    ),
                    "mots_retrouves": round(
                        statistics.mean(
                            word_recall(d["text"], texts[d["id"]]["text"]) for d in sel
                        ),
                        3,
                    ),
                    "secondes_par_page": round(
                        statistics.mean(texts[d["id"]]["seconds"] for d in sel), 2
                    ),
                }
            )
    write_csv(rows, "exp4_ocr_reel.csv")
    print(md_table(rows))
    print(
        "Rappel (étape 3, synthétique, test) : CER 6,84 % sans prétraitement -> 3,76 % avec."
    )
    print("Résultats enregistrés dans experiments/results/exp4_ocr_reel.csv")
    return rows


# ----------------------------------------------------------------------------- 11.3 classification
def run_classification(use_llm: bool = False) -> list[dict]:
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

    from app.ai.classification.keywords import KeywordClassifier
    from app.ai.classification.tfidf import TfidfClassifier

    docs = load_all()
    if not docs:
        raise SystemExit(
            "Aucun document : lancez d'abord  python data/public/download.py"
        )
    texts = read_texts(docs, True)
    classifiers = {"mots-clés": KeywordClassifier()}
    baseline = settings.classifier_model_path.with_name(
        "tfidf_classifier_synthetique.joblib"
    )
    if (
        baseline.exists()
    ):  # le modèle d'avant le réentraînement (synthétique seul), pour comparer
        classifiers["tfidf synthétique seul"] = TfidfClassifier(
            baseline, settings.classifier_threshold
        )
    classifiers["tfidf"] = TfidfClassifier(
        settings.classifier_model_path, settings.classifier_threshold
    )
    if use_llm and llm_client.is_available():
        from app.ai.classification.llm import LLMClassifier

        llm_client.enable_disk_cache(CACHE / "llm_cache.json")
        classifiers["llm zero-shot"] = LLMClassifier()
        print(
            f"LLM : {settings.ollama_model} sur {len(docs)} documents (long la première fois, ensuite en cache)."
        )
    elif use_llm:
        print("Ollama injoignable : classification LLM ignorée.")

    preds = {}
    for name, clf in classifiers.items():
        results = []
        for i, d in enumerate(docs, 1):
            results.append(clf.classify(texts[d["id"]]["text"]))
            if name.startswith("llm") and i % 25 == 0:
                print(f"  {name} : {i}/{len(docs)}")
                llm_client.save_disk_cache()
        preds[name] = results
    llm_client.save_disk_cache()

    rows = []
    groups = [("tous", docs)] + [
        (s, [d for d in docs if d["source"] == s])
        for s in ("SROIE", "XFUND-fr", "RVL-CDIP", "réel")
    ]
    for name in classifiers:
        by_id = {d["id"]: r for d, r in zip(docs, preds[name])}
        for group, sel in groups:
            if not sel:
                continue
            y_true = [d["category"] for d in sel]
            y_pred = [by_id[d["id"]].category for d in sel]
            labels = [c for c in CATEGORIES if c in y_true]
            rows.append(
                {
                    "jeu": group,
                    "classifieur": name,
                    "n": len(sel),
                    "accuracy": round(accuracy_score(y_true, y_pred), 3),
                    # F1 macro seulement sur les catégories présentes dans ce jeu
                    "f1_macro": round(
                        f1_score(
                            y_true,
                            y_pred,
                            labels=labels,
                            average="macro",
                            zero_division=0,
                        ),
                        3,
                    ),
                    "confiance_moyenne": round(
                        statistics.mean(by_id[d["id"]].confidence for d in sel), 3
                    ),
                }
            )
    write_csv(rows, "exp4_classification_reel.csv")
    print(md_table(rows))

    main = "tfidf"
    by_id = {d["id"]: r for d, r in zip(docs, preds[main])}
    y_true = [d["category"] for d in docs]
    cm = confusion_matrix(
        y_true, [by_id[d["id"]].category for d in docs], labels=CATEGORIES
    )
    print(
        f"Matrice de confusion — {main}, tous les jeux (lignes = vraie catégorie, colonnes = prédite)"
    )
    print(" " * 15 + "".join(f"{c:>13s}" for c in CATEGORIES))
    for cat, line in zip(CATEGORIES, cm.tolist()):
        print(f"   {cat:12s}" + "".join(f"{v:>13d}" for v in line))

    rvl = [d for d in docs if d["source"] == "RVL-CDIP"]
    if rvl:
        detail = []
        for cls in sorted({d["classe_rvl"] for d in rvl}):
            sel = [d for d in rvl if d["classe_rvl"] == cls]
            got = [by_id[d["id"]].category for d in sel]
            detail.append(
                {
                    "classe_rvl": cls,
                    "attendu": sel[0]["category"],
                    "n": len(sel),
                    **{c: got.count(c) for c in CATEGORIES},
                }
            )
        write_csv(detail, "exp4_classification_rvl_detail.csv")
        print(f"\nRVL-CDIP classe par classe ({main}) : où vont les documents ?")
        print(md_table(detail))
    print("Résultats enregistrés dans experiments/results/exp4_classification_*.csv")
    return rows


# ----------------------------------------------------------------------------- 11.4 extraction
def run_extraction(
    use_llm: bool = True, dev: bool = False, exact_text: bool = False
) -> list[dict]:
    """dev=True : tickets de VALIDATION (sroie_dev), les seuls qu'on regarde pour améliorer les règles.

    exact_text=True : DIAGNOSTIC. On donne aux extracteurs le texte exact transcrit par les
    annotateurs de SROIE au lieu du texte de l'OCR. L'écart entre les deux mesures est la part
    des erreurs due à l'OCR ; ce qui reste est la part due à l'extraction elle-même.
    """
    from app.ai.extraction.hybrid import HybridExtractor
    from app.ai.extraction.llm import LLMExtractor
    from app.ai.extraction.rules import RulesExtractor
    from app.ai.extraction.validators import validate

    pool = load_sroie("sroie_dev") if dev else load_sroie() + load_real()
    docs = [d for d in pool if d.get("fields") and d["category"] != "autre"]
    if exact_text:
        docs = [
            d for d in docs if d.get("text")
        ]  # seuls les jeux qui fournissent le texte exact
    if not docs:
        raise SystemExit(
            "Aucun document : lancez d'abord  python data/public/download.py"
        )
    texts = (
        {d["id"]: {"text": d["text"]} for d in docs}
        if exact_text
        else read_texts(docs, True)
    )
    plans = [("règles", RulesExtractor())]
    if use_llm and llm_client.is_available():
        llm_client.enable_disk_cache(CACHE / "llm_cache.json")
        plans += [("llm", LLMExtractor()), ("hybride", HybridExtractor())]
        print(
            f"LLM : {settings.ollama_model}, {len(docs)} documents. Comptez 15 à 40 s par document la première "
            "fois (deux extracteurs), ensuite le cache répond."
        )
    elif use_llm:
        print("Ollama injoignable : règles seules.")

    summary, per_field, errors = [], [], {}
    for name, ext in plans:
        scorers: dict[str, FieldScorer] = {}
        approx: dict[str, list[bool]] = {}
        for i, d in enumerate(docs, 1):
            text = texts[d["id"]]["text"]
            res = validate(ext.extract(text, d["category"], d.get("subtype")), text)
            pred = comparable(d, res.values())
            scorers.setdefault(d["source"], FieldScorer()).add(d["fields"], pred)
            approx.setdefault(d["source"], []).append(
                all(approx_match(v, pred.get(k)) for k, v in d["fields"].items())
            )
            for k, v in d["fields"].items():
                if not values_match(v, pred.get(k)):
                    errors.setdefault((name, k), []).append((d["id"], v, pred.get(k)))
            if name != "règles" and i % 10 == 0:
                print(f"  {name} : {i}/{len(docs)}")
                llm_client.save_disk_cache()
        for source, sc in scorers.items():
            s = sc.summary()
            summary.append(
                {
                    "jeu": source,
                    "extracteur": name,
                    "documents": s["documents"],
                    "f1_micro": s["f1_micro"],
                    "precision_micro": s["precision_micro"],
                    "rappel_micro": s["rappel_micro"],
                    "exact_match_doc": s["exact_match_doc"],
                    "exact_match_approche": round(
                        sum(approx[source]) / len(approx[source]), 3
                    ),
                    "inventions": s["inventions"],
                    "champs_vides_attendus": s["champs_vides_attendus"],
                }
            )
            for row in sc.per_field():
                per_field.append({"jeu": source, "extracteur": name, **row})
    llm_client.save_disk_cache()
    suffix = ("_validation" if dev else "") + ("_texte_exact" if exact_text else "")
    write_csv(summary, f"exp4_extraction_reel_resume{suffix}.csv")
    write_csv(per_field, f"exp4_extraction_reel_par_champ{suffix}.csv")
    print(md_table(summary))
    print("F1 par champ :")
    print(md_table(per_field))
    print("Exemples d'erreurs — attendu / extrait :")
    for (name, field), errs in sorted(errors.items()):
        print(
            f"  [{name}] {field} ({len(errs)} erreurs) : "
            + " ; ".join(f"{gt!r} / {p!r}" for _, gt, p in errs[:3])
        )
    print(
        "Rappel (étape 6, synthétique, test, hybride) : F1 0,982, Exact Match 89,3 %."
    )
    print("Résultats enregistrés dans experiments/results/exp4_extraction_reel_*.csv")
    return summary


# ----------------------------------------------------------------------------- 11.5 seuil de revue
THRESHOLDS = [round(0.30 + 0.05 * i, 2) for i in range(14)]  # 0,30 ... 0,95
TARGET_RECALL = 0.90  # règle fixée AVANT de regarder : envoyer en revue au moins 90 % des documents faux


def run_calibration() -> list[dict]:
    """Toute la chaîne, comme en production : classification, extraction, contrôles, confiance.

    Un document est « juste » si sa catégorie est juste ET tous ses champs annotés sont
    utilisables (exacts, ou presque exacts pour un texte : approx_match).
    Pour chaque seuil possible, on mesure :
      - la part des documents envoyés en revue (le travail demandé à l'humain) ;
      - la part des documents FAUX envoyés en revue (les erreurs attrapées) ;
      - la part de documents faux parmi ceux acceptés sans revue (les erreurs qui passent).
    Le seuil est CHOISI sur la moitié « calibration » et VÉRIFIÉ sur la moitié « test ».
    """
    from app.ai.classification.tfidf import TfidfClassifier
    from app.ai.extraction.hybrid import HybridExtractor
    from app.ai.extraction.validators import overall_confidence, validate
    from app.services.pipeline import decide_review

    docs = [d for d in load_sroie() + load_real() if d.get("fields")]
    if not docs:
        raise SystemExit(
            "Aucun document : lancez d'abord  python data/public/download.py"
        )
    texts = read_texts(docs, True)
    if llm_client.is_available():
        llm_client.enable_disk_cache(CACHE / "llm_cache.json")
    else:
        print(
            "ATTENTION : Ollama injoignable, l'hybride tourne avec les règles seules (résultat non représentatif)."
        )
    clf = TfidfClassifier(settings.classifier_model_path, settings.classifier_threshold)
    ext = HybridExtractor()

    per_doc = []
    for i, d in enumerate(docs):
        t = texts[d["id"]]
        cls = clf.classify(t["text"])
        res = validate(ext.extract(t["text"], cls.category), t["text"])
        overall = overall_confidence(res, cls.confidence, t["confidence"])
        pred = comparable(d, res.values())
        ok = cls.category == d["category"] and all(
            approx_match(v, pred.get(k)) for k, v in d["fields"].items()
        )
        per_doc.append(
            {
                "id": d["id"],
                "jeu": d["source"],
                "partie": "calibration" if i % 2 == 0 else "test",
                "categorie_vraie": d["category"],
                "categorie_predite": cls.category,
                "confiance_globale": overall,
                "juste": ok,
                **{
                    f"revue_{th}": decide_review(res, cls.category, overall, th)
                    for th in THRESHOLDS
                },
            }
        )
        if (i + 1) % 10 == 0:
            print(f"  chaîne complète : {i + 1}/{len(docs)}")
    llm_client.save_disk_cache()

    def measure(rows, th):
        wrong = [r for r in rows if not r["juste"]]
        auto = [r for r in rows if not r[f"revue_{th}"]]
        return {
            "envoyes_en_revue": round(
                sum(r[f"revue_{th}"] for r in rows) / len(rows), 3
            ),
            "erreurs_attrapees": (
                round(sum(r[f"revue_{th}"] for r in wrong) / len(wrong), 3)
                if wrong
                else None
            ),
            "acceptes_sans_revue": len(auto),
            "erreurs_parmi_acceptes": (
                round(sum(not r["juste"] for r in auto) / len(auto), 3)
                if auto
                else None
            ),
        }

    table = []
    for part in ("calibration", "test"):
        rows = [r for r in per_doc if r["partie"] == part]
        for th in THRESHOLDS:
            table.append(
                {
                    "partie": part,
                    "seuil": th,
                    "n": len(rows),
                    "documents_faux": sum(not r["juste"] for r in rows),
                    **measure(rows, th),
                }
            )
    write_csv(
        [{k: v for k, v in r.items() if not k.startswith("revue_")} for r in per_doc],
        "exp4_calibration_documents.csv",
    )
    write_csv(table, "exp4_calibration_seuils.csv")
    print(md_table([r for r in table if r["partie"] == "calibration"]))

    calib = [r for r in table if r["partie"] == "calibration"]
    ok_rows = [
        r
        for r in calib
        if r["erreurs_attrapees"] is not None
        and r["erreurs_attrapees"] >= TARGET_RECALL
    ]
    chosen = ok_rows[0]["seuil"] if ok_rows else THRESHOLDS[-1]
    test_rows = {r["seuil"]: r for r in table if r["partie"] == "test"}
    print(
        f"Règle : le plus petit seuil qui envoie en revue au moins {TARGET_RECALL:.0%} des documents faux "
        f"(partie calibration) -> seuil choisi : {chosen}"
    )
    print("Vérification sur la partie TEST (jamais utilisée pour choisir) :")
    print(
        md_table(
            [
                {
                    "seuil": th,
                    **{
                        k: v
                        for k, v in test_rows[th].items()
                        if k not in ("partie", "seuil")
                    },
                }
                for th in sorted({0.7, chosen})
            ]
        )
    )
    print("Résultats enregistrés dans experiments/results/exp4_calibration_*.csv")
    return table


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "experience", choices=["ocr", "classification", "extraction", "calibration"]
    )
    ap.add_argument(
        "--llm", action="store_true", help="classification : ajouter le LLM (long)"
    )
    ap.add_argument("--no-llm", action="store_true", help="extraction : règles seules")
    ap.add_argument(
        "--dev",
        action="store_true",
        help="extraction : tickets de validation (mise au point)",
    )
    ap.add_argument(
        "--texte-exact",
        action="store_true",
        help="extraction : texte des annotateurs au lieu de l'OCR",
    )
    a = ap.parse_args()
    if a.experience == "ocr":
        run_ocr()
    elif a.experience == "classification":
        run_classification(use_llm=a.llm)
    elif a.experience == "extraction":
        run_extraction(use_llm=not a.no_llm, dev=a.dev, exact_text=a.texte_exact)
    else:
        run_calibration()
