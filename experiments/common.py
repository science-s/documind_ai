"""Outils partagés par les expériences : chargement des données, OCR mis en cache, métriques.

Les expériences se lancent depuis la racine du projet :  python -m experiments.eval_ocr
Ce fichier grandit avec les étapes : métriques OCR (étape 3), métriques d'extraction (étape 5).
"""

import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import jiwer  # noqa: E402

from app.ai.extraction.normalize import canonical  # noqa: E402

DATA = ROOT / "data"
RESULTS = ROOT / "experiments" / "results"
CACHE = ROOT / "experiments" / "cache"
RESULTS.mkdir(parents=True, exist_ok=True)
CACHE.mkdir(parents=True, exist_ok=True)


# ----------------------------------------------------------------------------- données
def load_docs(split: str, root: Path | None = None) -> list[dict]:
    """Vérités terrain d'un split (« train » ou « test »), avec les chemins du PDF et de l'image."""
    root = root or DATA / "synthetic"
    docs = []
    for js in sorted((root / split).glob("*/*.json")):
        gt = json.loads(js.read_text(encoding="utf-8"))
        gt["pdf"] = js.with_suffix(".pdf")
        gt["image"] = next(
            (p for p in (js.with_suffix(".png"), js.with_suffix(".jpg")) if p.exists()),
            None,
        )
        docs.append(gt)
    if not docs:
        sys.exit(
            f"Aucun document dans {root / split}. Lancez d'abord data/generator/generate.py"
        )
    return docs


def native_text(pdf: Path) -> str:
    import pymupdf

    with pymupdf.open(pdf) as d:
        return "\n".join(page.get_text("text") for page in d)


def ocr_texts(
    docs: list[dict], engine: str = "tesseract", preprocess: bool = True
) -> dict[str, dict]:
    """OCR des images, mis en CACHE dans experiments/cache/.

    L'OCR est l'étape la plus lente (environ une demi-seconde par page). Les expériences
    suivantes réutiliseront ce résultat au lieu de tout recalculer.
    Supprimez le fichier de cache si vous modifiez le prétraitement.
    """
    from app.ai.ocr.base import DocumentReader, get_ocr_engine

    cache_file = CACHE / f"ocr_{engine}_{'prep' if preprocess else 'raw'}.json"
    cache = (
        json.loads(cache_file.read_text(encoding="utf-8"))
        if cache_file.exists()
        else {}
    )
    todo = [d for d in docs if d["id"] not in cache and d.get("image")]
    reader = (
        DocumentReader(get_ocr_engine(engine), preprocess=preprocess) if todo else None
    )
    for i, d in enumerate(todo, 1):
        t0 = time.perf_counter()
        res = reader.read(d["image"], "image/png")
        cache[d["id"]] = {
            "text": res.text,
            "confidence": res.confidence,
            "seconds": round(time.perf_counter() - t0, 3),
        }
        if i % 20 == 0 or i == len(todo):
            print(
                f"  OCR {engine} {'avec' if preprocess else 'sans'} prétraitement : {i}/{len(todo)}"
            )
            cache_file.write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8"
            )
    return cache


# ----------------------------------------------------------------------------- métriques OCR
def _norm(t: str) -> str:
    """On ignore la mise en forme (retours à la ligne, espaces multiples) : seul le contenu compte."""
    return " ".join(t.split())


def cer(ref: str, hyp: str) -> float:
    """Character Error Rate : (insertions + suppressions + substitutions) / nb de caractères attendus."""
    return jiwer.cer(_norm(ref), _norm(hyp) or " ")


def wer(ref: str, hyp: str) -> float:
    """Word Error Rate : même calcul, mais mot par mot."""
    return jiwer.wer(_norm(ref), _norm(hyp) or " ")


# ----------------------------------------------------------------------------- métriques d'extraction
def values_match(gt, pred) -> bool:
    """Une valeur extraite est-elle juste ? Montants : 1 centime près ; texte : casse, accents, espaces ignorés."""
    if gt is None or pred is None:
        return gt is None and pred is None
    if isinstance(gt, (int, float)) and isinstance(pred, (int, float)):
        return abs(float(gt) - float(pred)) <= 0.01
    return canonical(gt) == canonical(pred)


class FieldScorer:
    """Précision, rappel et F1 par champ, Exact Match par document, taux d'invention.

    Pour chaque champ d'un document, on compare la valeur attendue et la valeur extraite :
    - valeur extraite juste                   -> vrai positif (TP)
    - valeur extraite fausse                  -> faux positif (FP) ET faux négatif (FN)
    - valeur attendue, mais rien d'extrait    -> faux négatif (FN)
    - rien d'attendu (null), mais une valeur  -> faux positif (FP), compté aussi comme INVENTION
    - rien d'attendu, rien d'extrait          -> juste, rien à compter
    """

    def __init__(self):
        self.stats: dict[str, dict[str, int]] = {}
        self.docs = self.exact = 0
        self.invented = self.null_fields = 0

    def add(self, gt_fields: dict, pred_fields: dict) -> bool:
        all_ok = True
        for name, gt in gt_fields.items():
            pred = pred_fields.get(name)
            s = self.stats.setdefault(name, {"tp": 0, "fp": 0, "fn": 0, "n": 0})
            s["n"] += 1
            if values_match(gt, pred):
                if gt is not None:
                    s["tp"] += 1
                continue
            all_ok = False
            if pred is not None:
                s["fp"] += 1
            if gt is not None:
                s["fn"] += 1
            if gt is None:
                self.invented += 1
        self.null_fields += sum(1 for v in gt_fields.values() if v is None)
        self.docs += 1
        self.exact += all_ok
        return all_ok

    @staticmethod
    def _prf(tp, fp, fn):
        p = (
            tp / (tp + fp) if tp + fp else 0.0
        )  # précision : parmi ce qu'on a extrait, la part juste
        r = (
            tp / (tp + fn) if tp + fn else 0.0
        )  # rappel : parmi ce qu'il fallait trouver, la part trouvée
        return p, r, (2 * p * r / (p + r) if p + r else 0.0)

    def per_field(self) -> list[dict]:
        rows = []
        for name, s in sorted(self.stats.items()):
            p, r, f = self._prf(s["tp"], s["fp"], s["fn"])
            rows.append(
                {
                    "champ": name,
                    "n": s["n"],
                    "precision": round(p, 3),
                    "rappel": round(r, 3),
                    "f1": round(f, 3),
                }
            )
        return rows

    def summary(self) -> dict:
        tp = sum(s["tp"] for s in self.stats.values())
        fp = sum(s["fp"] for s in self.stats.values())
        fn = sum(s["fn"] for s in self.stats.values())
        p, r, f = self._prf(tp, fp, fn)
        return {
            "documents": self.docs,
            "precision_micro": round(p, 3),
            "rappel_micro": round(r, 3),
            "f1_micro": round(f, 3),
            "f1_macro": round(
                sum(x["f1"] for x in self.per_field()) / max(1, len(self.stats)), 3
            ),
            "exact_match_doc": round(self.exact / max(1, self.docs), 3),
            # Le taux seul peut tromper : 13 inventions sur 15 champs vides donnent 86,7 %.
            # On affiche donc aussi les deux nombres qui le composent.
            "champs_vides_attendus": self.null_fields,
            "inventions": self.invented,
            "taux_invention": (
                round(self.invented / self.null_fields, 3) if self.null_fields else None
            ),
        }


# ----------------------------------------------------------------------------- sorties
def write_csv(rows: list[dict], name: str) -> Path:
    path = RESULTS / name
    if rows:
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return path


def md_table(rows: list[dict]) -> str:
    if not rows:
        return "_(aucune donnée)_\n"
    cols = list(rows[0].keys())
    out = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        out += (
            "| " + " | ".join("" if r[c] is None else str(r[c]) for c in cols) + " |\n"
        )
    return out
