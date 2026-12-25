"""Export des résultats (étape 8.5) : CSV pour Excel, ou JSON pour d'autres programmes.

Une ligne par document : ses informations générales, puis un champ par colonne (version
VALIDÉE si elle existe, sinon automatique). Les documents de catégories différentes n'ont pas
les mêmes champs : les colonnes sont l'union de tous les champs, dans l'ordre de fields.py.

Trois précautions pour Excel en français :
- séparateur « ; » (la virgule sert de séparateur décimal en français) ;
- montants écrits avec une virgule décimale (« 32918,02 ») ;
- encodage UTF-8 avec BOM (marque au début du fichier) : sans elle, Excel affiche mal les accents.
Et une précaution de SÉCURITÉ : un texte qui commence par = + - @ serait exécuté comme une
FORMULE par Excel (injection de formule) ; on le préfixe d'une apostrophe pour qu'il reste du texte.
"""

import csv
import io
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import crud
from app.db.models import Document, DocumentStatus
from app.schemas.fields import FIELD_SPECS

BASE_COLUMNS = [
    "id",
    "fichier",
    "categorie",
    "sous_type",
    "statut",
    "version",
    "confiance",
    "date_import",
]
# Tous les champs connus, dans l'ordre de fields.py, sans doublon
FIELD_COLUMNS = list(
    dict.fromkeys(s.name for specs in FIELD_SPECS.values() for s in specs)
)
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def build_rows(
    db: Session,
    owner_id: int,
    status: DocumentStatus | None = None,
    category: str | None = None,
) -> list[dict]:
    query = select(Document).where(Document.owner_id == owner_id)
    if status is not None:
        query = query.where(Document.status == status)
    if category is not None:
        query = query.where(Document.category == category)
    rows = []
    for doc in db.scalars(query.order_by(Document.created_at.desc())):
        ext = crud.current_extraction(doc)
        rows.append(
            {
                "id": str(doc.id),
                "fichier": doc.filename,
                "categorie": doc.category,
                "sous_type": doc.subtype,
                "statut": doc.status.value,
                "version": ext.kind.value if ext else None,
                "confiance": doc.overall_confidence,
                # « 13/12/2026 22:01 » (UTC) : un format que le tableur reconnaît comme une date
                "date_import": (
                    doc.created_at.strftime("%d/%m/%Y %H:%M")
                    if doc.created_at
                    else None
                ),
                "champs": dict(ext.fields) if ext else {},
            }
        )
    return rows


def to_json(rows: list[dict]) -> str:
    return json.dumps(rows, ensure_ascii=False, indent=2)


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}".replace(
            ".", ","
        )  # virgule décimale pour Excel en français
    text = str(value)
    return (
        "'" + text if text.startswith(FORMULA_START) else text
    )  # anti-injection de formule


def to_csv(rows: list[dict]) -> str:
    used = [
        c for c in FIELD_COLUMNS if any(c in r["champs"] for r in rows)
    ]  # seulement les champs présents
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(BASE_COLUMNS + used)
    for r in rows:
        writer.writerow(
            [_cell(r[c]) for c in BASE_COLUMNS]
            + [_cell(r["champs"].get(c)) for c in used]
        )
    return "﻿" + buffer.getvalue()  # BOM UTF-8 : Excel reconnaît les accents
