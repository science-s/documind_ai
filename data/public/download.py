"""Téléchargement des jeux de données PUBLICS de l'étape 11 (évaluation sur documents réels).

Ces données ne sont PAS publiées sur GitHub (licences de recherche, poids) : ce script les
recrée à l'identique, partout. Les échantillons sont tirés avec une graine fixe, et les
sources sont figées (numéro de version) : tout le monde évalue sur les mêmes documents.

| Jeu | Contenu | Ce qu'on évalue | Taille |
|---|---|---|---|
| SROIE (ICDAR 2019) | 60 vrais tickets de caisse scannés (Malaisie, anglais), avec le texte exact et entreprise, date, total | OCR, classification, extraction | ~6 Mo |
| XFUND-fr (partie validation) | 50 vrais formulaires remplis, EN FRANÇAIS, avec le texte exact de chaque zone | OCR, classification | ~29 Mo |
| RVL-CDIP (partie test, 25 par classe) | 400 documents administratifs scannés, 16 classes (facture, formulaire, lettre, mémo...) | classification | ~40 Mo |

Ces documents de TEST ne servent jamais à entraîner ni à régler quoi que ce soit : pour le
système, ce sont des documents JAMAIS VUS.

Le script télécharge aussi des documents réels d'ENTRAÎNEMENT, distincts des précédents
(ajoutés après la première mesure de l'étape 11, qui a montré qu'un classifieur entraîné sur
du synthétique seul ne reconnaît pas les vrais formulaires) :

| Jeu | Contenu | Usage |
|---|---|---|
| SROIE (autres tickets) | 150 tickets, aucun parmi les 60 de test | entraînement du classifieur |
| SROIE (validation) | 60 autres tickets, aucun parmi les précédents | mise au point de l'extraction |
| XFUND-fr (partie entraînement) | 149 formulaires français | entraînement du classifieur |
| RVL-CDIP (partie entraînement, 50 par classe) | 800 documents | entraînement du classifieur |

    python data/public/download.py                  # tout
    python data/public/download.py --only sroie     # un seul jeu (voir --help)

Relancer ne retélécharge pas ce qui est déjà là.
"""
import argparse
import csv
import io
import json
import random
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 42

# SROIE : copie corrigée du jeu officiel sur GitHub (626 tickets annotés), figée à un commit précis
SROIE_COMMIT = "27be4271b251c256f695acbade9a801bffe85994"
SROIE_RAW = f"https://raw.githubusercontent.com/zzzDavid/ICDAR-2019-SROIE/{SROIE_COMMIT}/data"
SROIE_TOTAL, SROIE_SAMPLE = 626, 60
SROIE_TRAIN, SROIE_DEV = 150, 60

# XFUND : publication officielle (Microsoft), version 1.0, langue française, partie validation
XFUND_URL = "https://github.com/doc-analysis/XFUND/releases/download/v1.0/fr.val"

# RVL-CDIP : sous-ensemble publié sur Hugging Face, 100 documents par classe (dont 25 en test)
RVL_URL = ("https://huggingface.co/datasets/jordyvl/rvl_cdip_100_examples_per_class/resolve/"
           "refs%2Fconvert%2Fparquet/default/{split}/0000.parquet")
# Ordre officiel des 16 classes de RVL-CDIP (utilisé si le fichier ne fournit pas les noms)
RVL_CLASSES = ["letter", "form", "email", "handwritten", "advertisement", "scientific_report",
               "scientific_publication", "specification", "file_folder", "news_article", "budget",
               "invoice", "presentation", "questionnaire", "resume", "memo"]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "DocuMind-AI (projet etudiant)"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def sroie_splits() -> dict[str, list[int]]:
    """Numéros des tickets de chaque partie. Le test est tiré EN PREMIER, avec la même graine
    qu'avant : ajouter les parties d'entraînement n'a pas changé les 60 tickets de test."""
    test = sorted(random.Random(SEED).sample(range(SROIE_TOTAL), SROIE_SAMPLE))
    rest = sorted(set(range(SROIE_TOTAL)) - set(test))
    picked = random.Random(SEED + 1).sample(rest, SROIE_TRAIN + SROIE_DEV)
    return {"sroie": test, "sroie_train": sorted(picked[:SROIE_TRAIN]), "sroie_dev": sorted(picked[SROIE_TRAIN:])}


def download_sroie(part: str = "sroie") -> None:
    out = HERE / part
    out.mkdir(exist_ok=True)
    ids = sroie_splits()[part]
    for i, n in enumerate(ids, 1):
        name = f"{n:03d}"
        if not (out / f"{name}.json").exists():
            (out / f"{name}.jpg").write_bytes(fetch(f"{SROIE_RAW}/img/{name}.jpg"))
            (out / f"{name}.txt").write_bytes(fetch(f"{SROIE_RAW}/box/{name}.csv"))   # texte exact, ligne par ligne
            (out / f"{name}.json").write_bytes(fetch(f"{SROIE_RAW}/key/{name}.json"))  # écrit en dernier : marque « fini »
        if i % 10 == 0 or i == len(ids):
            print(f"  {part} : {i}/{len(ids)}")


def download_xfund(split: str = "val") -> None:
    out = HERE / ("xfund_fr" if split == "val" else f"xfund_fr_{split}")
    out.mkdir(exist_ok=True)
    url = XFUND_URL.replace("fr.val", f"fr.{split}")
    if not (out / f"fr.{split}.json").exists():
        print(f"  XFUND-fr ({split}) : annotations...")
        (out / f"fr.{split}.json").write_bytes(fetch(url + ".json"))
    if not any(out.glob("*.jpg")):
        print(f"  XFUND-fr ({split}) : images ({'29' if split == 'val' else '77'} Mo)...")
        with zipfile.ZipFile(io.BytesIO(fetch(url + ".zip"))) as z:
            for member in z.namelist():
                if member.lower().endswith((".jpg", ".png")):
                    (out / Path(member).name).write_bytes(z.read(member))
    print(f"  XFUND-fr ({split}) : {len(list(out.glob('*.jpg')))} formulaires")


def download_rvl(split: str = "test") -> None:
    import pandas as pd          # déjà installé avec Streamlit (de même que pyarrow, qui lit le parquet)
    import pyarrow.parquet as pq
    from PIL import Image
    out = HERE / ("rvl_cdip" if split == "test" else f"rvl_cdip_{split}")
    prefix = "rvl" if split == "test" else f"rvl{split}"      # identifiants distincts d'une partie à l'autre
    if (out / "labels.csv").exists():
        print(f"  RVL-CDIP ({split}) : déjà téléchargé")
        return
    print(f"  RVL-CDIP ({split}) : téléchargement...")
    table = pq.read_table(io.BytesIO(fetch(RVL_URL.format(split=split))))
    names = RVL_CLASSES
    meta = (table.schema.metadata or {}).get(b"huggingface")
    if meta:   # Hugging Face enregistre les noms des classes dans le fichier : on les préfère
        label_info = json.loads(meta).get("info", {}).get("features", {}).get("label", {})
        names = label_info.get("names") or names
    df: pd.DataFrame = table.to_pandas()
    out.mkdir(exist_ok=True)
    rows = []
    for i, rec in enumerate(df.itertuples(index=False)):
        label = rec.label if isinstance(rec.label, str) else names[int(rec.label)]
        img = rec.image["bytes"] if isinstance(rec.image, dict) else rec.image
        path = out / label / f"{prefix}_{i:04d}.png"
        path.parent.mkdir(exist_ok=True)
        Image.open(io.BytesIO(img)).convert("L").save(path)   # niveaux de gris, comme l'original
        rows.append({"id": path.stem, "fichier": f"{label}/{path.name}", "classe_rvl": label})
    with (out / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "fichier", "classe_rvl"])
        w.writeheader()
        w.writerows(rows)
    print(f"  RVL-CDIP ({split}) : {len(rows)} documents, {len({r['classe_rvl'] for r in rows})} classes")


JOBS = {
    # documents de TEST (jamais utilisés pour entraîner ou régler)
    "sroie": download_sroie,
    "xfund": download_xfund,
    "rvl": download_rvl,
    # documents d'ENTRAÎNEMENT et de VALIDATION, distincts des précédents
    "sroie_train": lambda: download_sroie("sroie_train"),
    "sroie_dev": lambda: download_sroie("sroie_dev"),
    "xfund_train": lambda: download_xfund("train"),
    "rvl_train": lambda: download_rvl("train"),
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(JOBS))
    choice = ap.parse_args().only
    failed = []
    for name, job in JOBS.items():
        if choice and name != choice:
            continue
        print(f"{name} :")
        try:
            job()
        except Exception as exc:   # un jeu indisponible n'empêche pas de télécharger les autres
            print(f"  ÉCHEC : {type(exc).__name__} : {exc}")
            failed.append(name)
    sys.exit(f"Échec pour : {', '.join(failed)}" if failed else 0)
