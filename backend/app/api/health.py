"""Route d'état : le système est-il prêt ? (étape 8)

Utile pour l'interface (afficher « LLM indisponible ») et pour la démonstration : on voit
d'un coup d'œil si la base, Tesseract, le modèle TF-IDF et Ollama répondent.
- ok          : tout fonctionne ;
- degrade     : l'essentiel fonctionne, mais pas tout (ex. Ollama éteint : règles seules) ;
- hors_service: la base ou l'OCR ne répond pas, on ne peut pas analyser de documents.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai import llm_client
from app.api.deps import get_db
from app.config import settings

router = APIRouter(prefix="/api", tags=["Système"])


def _check_database(db: Session) -> dict:
    try:
        db.execute(text("SELECT 1"))
        return {
            "ok": True,
            "detail": db.get_bind().dialect.name,
        }  # postgresql ou sqlite
    except Exception as exc:
        return {"ok": False, "detail": f"{type(exc).__name__}"}


def _check_tesseract() -> dict:
    try:
        import pytesseract

        import app.ai.ocr.tesseract  # noqa: F401  (règle le chemin de tesseract.exe sous Windows)

        return {
            "ok": True,
            "detail": f"Tesseract {pytesseract.get_tesseract_version()}",
        }
    except Exception as exc:
        return {"ok": False, "detail": f"{type(exc).__name__}"}


@router.get("/health", summary="État des composants")
def health(db: Session = Depends(get_db)) -> dict:
    components = {
        "base_de_donnees": _check_database(db),
        "tesseract": _check_tesseract(),
        "classifieur": {
            "ok": settings.classifier_model_path.exists(),
            "detail": settings.classifier,
        },
        "ollama": {"ok": llm_client.is_available(), "detail": settings.ollama_model},
    }
    essential = components["base_de_donnees"]["ok"] and components["tesseract"]["ok"]
    if all(c["ok"] for c in components.values()):
        status = "ok"
    else:
        status = "degrade" if essential else "hors_service"
    return {
        "status": status,
        "extracteur": settings.extractor,
        "composants": components,
    }
