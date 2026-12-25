"""Chargement des documents RÉELS de l'étape 11, au même format que les documents synthétiques.

Chaque document est un dictionnaire :
    id        identifiant unique (préfixé par le jeu : « sroie_006 », « xfund_fr_val_0 »...)
    source    SROIE | XFUND-fr | RVL-CDIP | réel
    path      chemin du fichier (image ou PDF)
    category  la vraie catégorie DocuSense (facture, attestation, formulaire, autre)
    text      le texte exact, quand le jeu le fournit (pour mesurer l'OCR), sinon absent
    fields    les vraies valeurs des champs, quand le jeu les fournit, sinon absent

Les vérités terrain des jeux publics sont converties à NOTRE convention (dates en AAAA-MM-JJ,
montants en nombres) par un code indépendant de celui qui est évalué : sinon, une erreur de
notre normalisation se retrouverait des deux côtés et deviendrait invisible.
"""

import csv
import json
import re

from experiments.common import DATA

PUBLIC = DATA / "public"
REAL = DATA / "real"

# RVL-CDIP a 16 classes ; trois correspondent à nos catégories, les autres sont « autre ».
# Il n'y a pas d'attestations dans RVL-CDIP : seuls les documents réels testent cette catégorie.
RVL_TO_CATEGORY = {
    "invoice": "facture",
    "form": "formulaire",
    "questionnaire": "formulaire",
}

MONTHS_EN = {
    m: i
    for i, m in enumerate(
        [
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "oct",
            "nov",
            "dec",
        ],
        1,
    )
}


def _gt_date(raw: str) -> str | None:
    """Date d'une annotation SROIE -> AAAA-MM-JJ. Formats vus : 11/01/2019, 14-03-18, 05 MAR 2018, 30 DEC 17."""
    s = raw.strip().lower()
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})\s*([a-z]{3})[a-z]*\s*(\d{2,4})", s)
        if not m or m[2] not in MONTHS_EN:
            return None
        d, mo, y = int(m[1]), MONTHS_EN[m[2]], int(m[3])
    y = y + 2000 if y < 100 else y
    return f"{y:04d}-{mo:02d}-{d:02d}" if 1 <= mo <= 12 and 1 <= d <= 31 else None


def _gt_amount(raw: str) -> float | None:
    """« RM 3.90 », « $8.20 », « 327.00 » -> 3.9, 8.2, 327.0"""
    m = re.search(r"\d+(?:[.,]\d+)?", raw.replace(",", ""))
    return round(float(m[0]), 2) if m else None


def load_sroie(folder: str = "sroie") -> list[dict]:
    """Tickets de caisse : texte exact (fichier .txt de boîtes) et 3 champs comparables aux nôtres.

    SROIE annote aussi l'adresse, que DocuSense n'extrait pas : on ne la compare pas.
    Le nom du commerce correspond à notre champ « marchand » (reçu) ou « fournisseur » (facture).
    """
    docs = []
    for js in sorted((PUBLIC / folder).glob("*.json")):
        key = json.loads(js.read_text(encoding="utf-8"))
        lines = []
        for row in (
            js.with_suffix(".txt")
            .read_text(encoding="utf-8", errors="replace")
            .splitlines()
        ):
            parts = row.split(
                ",", 8
            )  # 8 coordonnées, puis le texte (qui peut contenir des virgules)
            if len(parts) == 9 and parts[8].strip():
                lines.append(parts[8].strip())
        docs.append(
            {
                "id": f"sroie_{js.stem}",
                "source": "SROIE",
                "path": js.with_suffix(".jpg"),
                "category": "facture",
                "text": "\n".join(lines),
                "fields": {
                    "marchand": key.get("company") or None,
                    "date": _gt_date(key.get("date", "")),
                    "total_ttc": _gt_amount(key.get("total", "")),
                },
            }
        )
    return docs


def _reading_order(segments: list[dict]) -> str:
    """Remet les zones annotées dans l'ordre de lecture : de haut en bas, puis de gauche à droite.

    XFUND donne les zones dans un ordre quelconque. Sans ce tri, le CER compterait comme des
    erreurs de simples différences d'ordre entre l'annotation et l'OCR.
    """
    segs = sorted(
        (s for s in segments if s["text"].strip()),
        key=lambda s: (s["box"][1] + s["box"][3]) / 2,
    )
    lines: list[list[dict]] = []
    for s in segs:
        yc, h = (s["box"][1] + s["box"][3]) / 2, s["box"][3] - s["box"][1]
        last = lines[-1] if lines else None
        if last and abs(yc - (last[0]["box"][1] + last[0]["box"][3]) / 2) < 0.5 * h:
            last.append(s)
        else:
            lines.append([s])
    return "\n".join(
        " ".join(s["text"].strip() for s in sorted(line, key=lambda s: s["box"][0]))
        for line in lines
    )


def load_xfund(split: str = "val") -> list[dict]:
    """Formulaires français remplis : texte exact de chaque zone ; pas de champs comparables aux nôtres."""
    folder = PUBLIC / ("xfund_fr" if split == "val" else f"xfund_fr_{split}")
    ann = folder / f"fr.{split}.json"
    if not ann.exists():
        return []
    docs = []
    for d in json.loads(ann.read_text(encoding="utf-8"))["documents"]:
        path = folder / d["img"]["fname"]
        if path.exists():
            docs.append(
                {
                    "id": f"xfund_{path.stem}",
                    "source": "XFUND-fr",
                    "path": path,
                    "category": "formulaire",
                    "text": _reading_order(d["document"]),
                }
            )
    return docs


def load_rvl(split: str = "test") -> list[dict]:
    """Documents administratifs anglais des années 1990, 16 classes : seule la classe est annotée."""
    folder = PUBLIC / ("rvl_cdip" if split == "test" else f"rvl_cdip_{split}")
    labels = folder / "labels.csv"
    if not labels.exists():
        return []
    with labels.open(encoding="utf-8") as fh:
        return [
            {
                "id": r["id"],
                "source": "RVL-CDIP",
                "path": folder / r["fichier"],
                "classe_rvl": r["classe_rvl"],
                "category": RVL_TO_CATEGORY.get(r["classe_rvl"], "autre"),
            }
            for r in csv.DictReader(fh)
        ]


def load_real() -> list[dict]:
    """Documents réels anonymisés : data/real/<nom>.(pdf|png|jpg|jpeg) + <nom>.json (vérité terrain)."""
    docs = []
    for js in sorted(REAL.rglob("*.json")):
        gt = json.loads(js.read_text(encoding="utf-8"))
        path = next(
            (
                js.with_suffix(e)
                for e in (
                    ".pdf",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".PDF",
                    ".PNG",
                    ".JPG",
                    ".JPEG",
                )
                if js.with_suffix(e).exists()
            ),
            None,
        )
        if path is None or not gt.get("complet"):
            continue  # fichier absent, ou vérité terrain pas encore remplie
        fields = {k: v for k, v in (gt.get("fields") or {}).items()}
        docs.append(
            {
                "id": f"reel_{js.stem}",
                "source": "réel",
                "path": path,
                "category": gt["category"],
                "subtype": gt.get("subtype"),
                "fields": fields,
            }
        )
    return docs


LOADERS = {
    "SROIE": load_sroie,
    "XFUND-fr": load_xfund,
    "RVL-CDIP": load_rvl,
    "réel": load_real,
}


def load_training() -> list[dict]:
    """Documents réels d'ENTRAÎNEMENT du classifieur : distincts de tous les documents de test."""
    return load_sroie("sroie_train") + load_xfund("train") + load_rvl("train")


def load_all(sources=None) -> list[dict]:
    """Documents de TEST (par défaut : tous les jeux)."""
    docs = []
    for name, loader in LOADERS.items():
        if sources is None or name in sources:
            docs += loader()
    return docs
