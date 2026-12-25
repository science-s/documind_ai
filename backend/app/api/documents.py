"""Routes des documents (étapes 8.3 et 8.4) : importer, lister, détail, fichier d'origine,
valider avec corrections, relancer l'analyse, supprimer.

Toutes exigent d'être connecté (Depends(get_current_user)) et ne donnent accès qu'aux
documents de l'utilisateur. Un document d'un autre utilisateur répond 404, exactement comme
un document inexistant : on ne révèle même pas son existence.

L'import répond tout de suite (202 Accepted, statut « en_cours ») et l'analyse continue en
TÂCHE DE FOND : avec le LLM, elle peut prendre 10 à 30 secondes. Le client interroge ensuite
GET /api/documents/{id} jusqu'à ce que le statut change.
"""

import uuid
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.ai.extraction.normalize import normalize_value
from app.api.deps import get_current_user, get_db, get_session_factory, get_storage_dir
from app.config import settings
from app.db import crud
from app.db.models import Document, DocumentStatus, User
from app.schemas.api import (
    CorrectionOut,
    DocumentDetail,
    DocumentSummary,
    FieldOut,
    ValidateIn,
)
from app.schemas.fields import get_specs
from app.services import pipeline, storage

router = APIRouter(prefix="/api/documents", tags=["Documents"])


def owned_document(document_id: uuid.UUID, db: Session, user: User) -> Document:
    """Le document s'il appartient à l'utilisateur ; sinon 404 (absent OU pas à lui)."""
    doc = crud.get_document(db, user.id, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable.")
    return doc


def to_detail(doc: Document) -> DocumentDetail:
    """Assemble le détail : la version courante des champs, avec libellé, confiance, source, alertes."""
    ext = crud.current_extraction(doc)
    fields = []
    if ext is not None:
        specs = get_specs(doc.category, doc.subtype) if doc.category else []
        labels = {s.name: s.label for s in specs}
        # PostgreSQL (JSONB) ne garde pas l'ordre des clés : on remet l'ordre de fields.py
        order = [s.name for s in specs if s.name in ext.fields] + [
            n for n in ext.fields if n not in labels
        ]
        for name in order:
            value = ext.fields[name]
            meta = (ext.field_meta or {}).get(name, {})
            fields.append(
                FieldOut(
                    name=name,
                    label=labels.get(name, name),
                    value=value,
                    confidence=meta.get("confidence", 0.0),
                    source=meta.get("source", "none"),
                    flags=meta.get("flags", []),
                )
            )
    auto = crud.auto_extraction(doc)
    return DocumentDetail(
        **DocumentSummary.model_validate(doc).model_dump(),
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        text_source=doc.text_source,
        classification_confidence=doc.classification_confidence,
        ocr_confidence=doc.ocr_confidence,
        version=ext.kind.value if ext else None,
        fields=fields,
        warnings=list(auto.warnings) if auto else [],
        ocr_text=doc.ocr_text,
        corrections=[CorrectionOut.model_validate(c) for c in doc.corrections],
    )


@router.post(
    "",
    response_model=DocumentSummary,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Importer un document (PDF, PNG ou JPEG)",
)
async def upload(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session_factory=Depends(get_session_factory),
    storage_dir: Path = Depends(get_storage_dir),
):
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(
        max_bytes + 1
    )  # on ne lit jamais plus que la limite (+1 pour la détecter)
    try:
        doc, duplicate = pipeline.register_upload(
            db, user, file.filename or "document", data, storage_dir
        )
    except storage.FileTooLarge as exc:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(exc))
    except storage.UnsupportedType as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc))
    except storage.UnsupportedFile as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    if duplicate:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"message": "Ce document a déjà été importé.", "document_id": str(doc.id)},
        )
    db.commit()  # le document doit exister AVANT la tâche de fond
    background.add_task(pipeline.process_document_by_id, doc.id, session_factory)
    return doc


@router.get(
    "",
    response_model=list[DocumentSummary],
    summary="Historique (le plus récent d'abord)",
)
def list_documents(
    status_filter: DocumentStatus | None = Query(None, alias="status"),
    category: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return crud.list_documents(
        db, user.id, status=status_filter, category=category, limit=limit, offset=offset
    )


@router.get(
    "/{document_id}", response_model=DocumentDetail, summary="Détail d'un document"
)
def get_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return to_detail(owned_document(document_id, db, user))


@router.get("/{document_id}/file", summary="Fichier d'origine (aperçu)")
def get_file(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = owned_document(document_id, db, user)
    if not Path(doc.stored_path).exists():
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Fichier introuvable sur le disque."
        )
    # inline : le navigateur AFFICHE le fichier (aperçu à côté des champs) au lieu de le télécharger
    return FileResponse(
        doc.stored_path,
        media_type=doc.mime_type,
        filename=doc.filename,
        content_disposition_type="inline",
    )


# ----------------------------------------------------------------------------- 8.4
def _require_analyzed(doc: Document) -> None:
    if doc.status in (DocumentStatus.EN_COURS, DocumentStatus.ERREUR):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Impossible : le document est au statut « {doc.status.value} ».",
        )


@router.post(
    "/{document_id}/validate",
    response_model=DocumentDetail,
    summary="Valider (avec corrections)",
)
def validate(
    document_id: uuid.UUID,
    body: ValidateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = owned_document(document_id, db, user)
    _require_analyzed(doc)
    specs = (
        {s.name: s for s in get_specs(doc.category, doc.subtype)}
        if doc.category != "autre"
        else {}
    )
    cleaned = {}
    for name, raw in body.fields.items():
        if name not in specs:
            raise HTTPException(422, f"Champ inconnu pour ce document : {name}")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            cleaned[name] = None  # champ vide sur le document
            continue
        # Même normalisation que l'extraction (étape 1) : « 14/11/2026 » -> « 2026-11-14 »...
        value = normalize_value(specs[name].type, raw)
        if value is None:
            raise HTTPException(
                422, f"Valeur invalide pour « {specs[name].label} » : {raw!r}"
            )
        cleaned[name] = value
    crud.validate_document(db, doc, user, cleaned)
    return to_detail(doc)


@router.post(
    "/{document_id}/reprocess",
    response_model=DocumentSummary,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Relancer l'analyse",
)
def reprocess(
    document_id: uuid.UUID,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session_factory=Depends(get_session_factory),
):
    """Utile si l'analyse a échoué ou si Ollama était éteint. Un document VALIDÉ n'est pas relancé :
    la validation humaine fait foi."""
    doc = owned_document(document_id, db, user)
    if doc.status in (DocumentStatus.EN_COURS, DocumentStatus.VALIDE):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Impossible de relancer : le document est au statut « {doc.status.value} ».",
        )
    doc.status, doc.error_message = DocumentStatus.EN_COURS, None
    db.commit()
    background.add_task(pipeline.process_document_by_id, doc.id, session_factory)
    return doc


@router.delete(
    "/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprimer"
)
def delete(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = owned_document(document_id, db, user)
    path = doc.stored_path
    crud.delete_document(db, doc)  # extractions et corrections suivent (cascade)
    db.commit()  # d'abord la base...
    storage.delete_file(
        path
    )  # ...puis le fichier : jamais de ligne qui pointe vers rien
