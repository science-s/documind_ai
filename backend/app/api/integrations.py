"""Routes pour n8n (étape 10) : l'automatisation parle à DocuSense par l'API.

Différences avec les routes de l'interface :
- n8n s'identifie avec une CLÉ D'API dans l'en-tête « X-API-Key » (pas d'utilisateur ni de
  mot de passe) ; la clé est comparée en TEMPS CONSTANT (secrets.compare_digest) pour ne rien
  révéler par la durée de la comparaison ;
- l'import est SYNCHRONE : la réponse arrive après l'analyse, avec le résultat, parce que n8n
  en a besoin pour décider de la suite (ranger le fichier, écrire une alerte) ;
- un doublon n'est pas une erreur : n8n le range simplement, sans le retraiter.
"""

import secrets
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Security,
    UploadFile,
    status,
)
from fastapi.security import APIKeyHeader
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_storage_dir
from app.config import settings
from app.db import crud
from app.db.models import Document, DocumentStatus, User
from app.schemas.api import N8nReport, N8nResult
from app.services import pipeline, storage

router = APIRouter(prefix="/api/integrations/n8n", tags=["Intégration n8n"])
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_n8n_key(key: str | None = Security(api_key_header)) -> None:
    if not settings.n8n_api_key:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Intégration n8n désactivée : N8N_API_KEY absente du fichier .env.",
        )
    if not key or not secrets.compare_digest(key, settings.n8n_api_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé d'API invalide.")


def n8n_owner(db: Session = Depends(get_db)) -> User:
    user = (
        crud.get_user_by_email(db, settings.n8n_owner_email)
        if settings.n8n_owner_email
        else None
    )
    if user is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "N8N_OWNER_EMAIL ne correspond à aucun compte DocuSense.",
        )
    return user


@router.post(
    "/documents",
    response_model=N8nResult,
    dependencies=[Depends(require_n8n_key)],
    summary="Analyser un document envoyé par n8n (attend le résultat)",
)
def ingest(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    owner: User = Depends(n8n_owner),
    storage_dir: Path = Depends(get_storage_dir),
):
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    try:
        doc, duplicate = pipeline.ingest_file(
            db, owner, file.filename or "document", data, storage_dir
        )
    except storage.FileTooLarge as exc:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(exc))
    except storage.UnsupportedType as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc))
    except storage.UnsupportedFile as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    ext = crud.current_extraction(doc)
    auto = crud.auto_extraction(doc)
    return N8nResult(
        document_id=doc.id,
        fichier=doc.filename,
        doublon=duplicate,
        statut=doc.status.value,
        a_verifier=doc.status in (DocumentStatus.A_VERIFIER, DocumentStatus.ERREUR),
        categorie=doc.category,
        confiance=doc.overall_confidence,
        champs=dict(ext.fields) if ext else {},
        alertes=list(auto.warnings) if auto else [],
        erreur=doc.error_message,
        lien=f"{settings.frontend_url}/verification",
    )


@router.get(
    "/report",
    response_model=N8nReport,
    dependencies=[Depends(require_n8n_key)],
    summary="Rapport du jour (pour le workflow quotidien)",
)
def report(db: Session = Depends(get_db), owner: User = Depends(n8n_owner)):
    today = datetime.now(timezone.utc).date()
    start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    rows = db.execute(
        select(Document.status, func.count())
        .where(Document.owner_id == owner.id, Document.created_at >= start)
        .group_by(Document.status)
    ).all()
    du_jour = {s.value: n for s, n in rows}
    s = crud.stats(db, owner.id)
    return N8nReport(
        date=today.isoformat(),
        documents_du_jour=sum(du_jour.values()),
        du_jour_par_statut=du_jour,
        a_verifier_en_attente=s["par_statut"].get("a_verifier", 0),
        total_documents=s["documents"],
        taux_correction=s["taux_correction"],
        confiance_moyenne=s["confiance_moyenne"],
    )
