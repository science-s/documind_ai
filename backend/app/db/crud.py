"""Opérations sur la base (étape 7) : créer, lire, valider, supprimer.

CRUD = Create, Read, Update, Delete. Toutes les fonctions reçoivent la session `db` en
paramètre (elles ne l'ouvrent pas elles-mêmes) : c'est l'appelant qui décide quand valider
(commit). L'API de l'étape 8 et les tests appellent ces mêmes fonctions.

Règle centrale : la version AUTOMATIQUE d'une extraction n'est jamais modifiée. La validation
humaine crée une SECONDE version (« validated ») et une ligne dans `corrections` pour chaque
champ changé.
"""

import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.extraction.base import ExtractionResult
from app.ai.extraction.normalize import canonical
from app.db.models import (
    Correction,
    Document,
    DocumentStatus,
    Extraction,
    ExtractionKind,
    User,
)


# ----------------------------------------------------------------------------- utilisateurs
def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.lower().strip()))


def create_user(
    db: Session,
    email: str,
    password_hash: str,
    full_name: str | None = None,
    is_admin: bool = False,
) -> User:
    user = User(
        email=email.lower().strip(),
        password_hash=password_hash,
        full_name=full_name,
        is_admin=is_admin,
    )
    db.add(user)
    db.flush()  # envoie l'INSERT tout de suite : user.id est alors connu
    return user


# ----------------------------------------------------------------------------- documents
def find_duplicate(db: Session, owner_id: int, sha256: str) -> Document | None:
    """Ce fichier (même empreinte) a-t-il déjà été importé par cet utilisateur ?"""
    return db.scalar(
        select(Document).where(Document.owner_id == owner_id, Document.sha256 == sha256)
    )


def create_document(
    db: Session,
    owner: User,
    filename: str,
    stored_path: str,
    mime_type: str,
    size_bytes: int,
    sha256: str,
) -> Document:
    doc = Document(
        owner=owner,
        filename=filename,
        stored_path=stored_path,
        mime_type=mime_type,
        size_bytes=size_bytes,
        sha256=sha256,
        status=DocumentStatus.EN_COURS,
    )
    db.add(doc)
    db.flush()
    return doc


def save_analysis(
    db: Session,
    doc: Document,
    *,
    category: str,
    subtype: str | None,
    classification_confidence: float,
    text_source: str,
    ocr_text: str,
    ocr_confidence: float | None,
    extraction: ExtractionResult,
    extractor_name: str,
    overall_confidence: float,
    needs_review: bool,
) -> Extraction:
    """Enregistre le résultat de l'analyse : infos globales + version AUTOMATIQUE des champs."""
    doc.category, doc.subtype = category, subtype
    doc.classification_confidence = classification_confidence
    doc.text_source, doc.ocr_text, doc.ocr_confidence = (
        text_source,
        ocr_text,
        ocr_confidence,
    )
    doc.overall_confidence, doc.needs_review = overall_confidence, needs_review
    doc.status = DocumentStatus.A_VERIFIER if needs_review else DocumentStatus.TRAITE
    doc.error_message = None
    auto = Extraction(
        kind=ExtractionKind.AUTO,
        extractor=extractor_name,
        fields=extraction.values(),
        field_meta=extraction.meta(),
        warnings=list(extraction.warnings),
    )
    doc.extractions.append(auto)
    db.flush()
    return auto


def mark_error(db: Session, doc: Document, message: str) -> None:
    doc.status, doc.error_message, doc.needs_review = (
        DocumentStatus.ERREUR,
        message[:2000],
        True,
    )
    db.flush()


def get_document(db: Session, owner_id: int, document_id: uuid.UUID) -> Document | None:
    """Le document, SEULEMENT s'il appartient à cet utilisateur (sinon None, comme s'il n'existait pas)."""
    return db.scalar(
        select(Document).where(
            Document.id == document_id, Document.owner_id == owner_id
        )
    )


def list_documents(
    db: Session,
    owner_id: int,
    status: DocumentStatus | None = None,
    category: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Document]:
    """Historique d'un utilisateur, le plus récent d'abord, avec filtres facultatifs."""
    query = select(Document).where(Document.owner_id == owner_id)
    if status is not None:
        query = query.where(Document.status == status)
    if category is not None:
        query = query.where(Document.category == category)
    query = (
        query.order_by(Document.created_at.desc(), Document.id)
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(query))


def delete_document(db: Session, doc: Document) -> None:
    """Supprime le document ; ses extractions et corrections suivent (cascade)."""
    db.delete(doc)
    db.flush()


# ----------------------------------------------------------------------------- extractions
def auto_extraction(doc: Document) -> Extraction | None:
    """La dernière version automatique (une relance de l'analyse en ajoute une nouvelle)."""
    autos = [e for e in doc.extractions if e.kind == ExtractionKind.AUTO]
    return autos[-1] if autos else None


def current_extraction(doc: Document) -> Extraction | None:
    """La version à afficher : la dernière validée si elle existe, sinon l'automatique."""
    validated = [e for e in doc.extractions if e.kind == ExtractionKind.VALIDATED]
    return validated[-1] if validated else auto_extraction(doc)


def _same(a, b) -> bool:
    """Même règle que l'évaluation : montants à 1 centime près, texte sans casse ni accents."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 0.01
    return canonical(a) == canonical(b)


def validate_document(
    db: Session, doc: Document, user: User, corrected_fields: dict
) -> list[Correction]:
    """Validation humaine.

    `corrected_fields` = les valeurs telles que l'humain les a validées (déjà normalisées).
    Pour chaque champ différent de la proposition automatique : une ligne `corrections`.
    Puis une extraction « validated » complète, et le document passe au statut VALIDE.
    """
    auto = auto_extraction(doc)
    if auto is None:
        raise ValueError("Ce document n'a pas encore été analysé : rien à valider.")
    previous = current_extraction(doc)  # on compare à la dernière version affichée
    final = dict(previous.fields)
    corrections = []
    for name, new in corrected_fields.items():
        if name not in final:
            raise ValueError(f"Champ inconnu pour ce document : {name}")
        old = final[name]
        if not _same(old, new):
            source = (previous.field_meta or {}).get(name, {}).get("source", "none")
            corrections.append(
                Correction(
                    field_name=name,
                    old_value=old,
                    new_value=new,
                    source=source,
                    corrected_by=user.id,
                )
            )
            final[name] = new
    doc.corrections.extend(corrections)
    meta = {
        name: {
            **(previous.field_meta or {}).get(name, {}),
            **(
                {"source": "humain", "confidence": 1.0}
                if any(c.field_name == name for c in corrections)
                else {}
            ),
        }
        for name in final
    }
    doc.extractions.append(
        Extraction(
            kind=ExtractionKind.VALIDATED,
            extractor="humain",
            fields=final,
            field_meta=meta,
            warnings=[],
            created_by=user.id,
        )
    )
    doc.status, doc.needs_review = DocumentStatus.VALIDE, False
    db.flush()
    return corrections


# ----------------------------------------------------------------------------- statistiques
def stats(db: Session, owner_id: int) -> dict:
    """Indicateurs du tableau de bord, calculés à partir des VRAIES validations humaines."""
    by_status = dict(
        db.execute(
            select(Document.status, func.count())
            .where(Document.owner_id == owner_id)
            .group_by(Document.status)
        ).all()
    )
    by_category = dict(
        db.execute(
            select(Document.category, func.count())
            .where(Document.owner_id == owner_id)
            .group_by(Document.category)
        ).all()
    )
    validated = list(
        db.scalars(
            select(Document).where(
                Document.owner_id == owner_id, Document.status == DocumentStatus.VALIDE
            )
        )
    )
    corrections = [c for d in validated for c in d.corrections]
    # Champs passés sous les yeux d'un humain = tous les champs des documents validés
    reviewed_fields = sum(
        len(auto.fields) for d in validated if (auto := auto_extraction(d)) is not None
    )
    avg_conf = db.scalar(
        select(func.avg(Document.overall_confidence)).where(
            Document.owner_id == owner_id
        )
    )
    return {
        "documents": sum(by_status.values()),
        "par_statut": {s.value: n for s, n in by_status.items()},
        "par_categorie": {(c or "non classé"): n for c, n in by_category.items()},
        "valides": len(validated),
        "valides_sans_correction": sum(1 for d in validated if not d.corrections),
        "corrections_par_champ": dict(
            Counter(c.field_name for c in corrections).most_common()
        ),
        "corrections_par_source": dict(
            Counter(c.source for c in corrections).most_common()
        ),
        "champs_verifies": reviewed_fields,
        # LA mesure de qualité en conditions réelles : part des champs que l'humain a dû corriger
        "taux_correction": (
            round(len(corrections) / reviewed_fields, 3) if reviewed_fields else None
        ),
        "confiance_moyenne": (
            round(float(avg_conf), 3) if avg_conf is not None else None
        ),
    }
