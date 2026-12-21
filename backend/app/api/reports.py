"""Statistiques et export (étape 8.5).

/api/stats calcule les indicateurs à partir des VRAIES validations humaines (table corrections) :
c'est la mesure de qualité en conditions réelles, après le jeu de test.
/api/export renvoie un fichier à télécharger, CSV (Excel) ou JSON, avec les mêmes filtres
que l'historique. Avec ?category=facture (ou attestation, formulaire, autre), seuls les documents
de ce type sont exportés, et le CSV n'a que les colonnes de ce type ; sans filtre, tous les documents.
"""
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.db import crud
from app.db.models import DocumentStatus, User
from app.schemas.api import StatsOut
from app.services import export

router = APIRouter(prefix="/api", tags=["Statistiques et export"])


@router.get("/stats", response_model=StatsOut, summary="Indicateurs du tableau de bord")
def stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return crud.stats(db, user.id)


@router.get("/export", summary="Exporter (CSV pour Excel, ou JSON)")
def export_documents(fmt: str = Query("csv", alias="format", pattern="^(csv|json)$"),
                     status_filter: DocumentStatus | None = Query(None, alias="status"),
                     category: str | None = Query(None, pattern="^(facture|attestation|formulaire|autre)$"),
                     db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    rows = export.build_rows(db, user.id, status=status_filter, category=category)
    name = f"docusense_export_{category or 'tous'}_{date.today():%Y%m%d}.{fmt}"
    if fmt == "json":
        content, media = export.to_json(rows), "application/json; charset=utf-8"
    else:
        content, media = export.to_csv(rows), "text/csv; charset=utf-8"
    # attachment : le navigateur propose d'ENREGISTRER le fichier
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
