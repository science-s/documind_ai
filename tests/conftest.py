"""Configuration commune des tests.

1. Rend importables le package `app` (dans backend/) et le package `experiments` (racine).
2. Fixtures partagées par plusieurs fichiers de tests (étapes 8 et 10). Pytest les trouve ici
   tout seul : aucun fichier de test n'a besoin de les importer.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

import pytest  # noqa: E402  (après sys.path : les imports de app en dépendent)
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.ai import llm_client  # noqa: E402
from app.ai.extraction.base import ExtractionResult, FieldValue  # noqa: E402
from app.api.deps import get_db, get_session_factory, get_storage_dir  # noqa: E402
from app.db.session import init_db, make_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import pipeline  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Client HTTP de test : vraie API, base SQLite temporaire, Ollama « éteint »."""
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    init_db(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _get_test_db():
        db = TestSession()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_test_db
    app.dependency_overrides[get_session_factory] = (
        lambda: TestSession
    )  # tâches de fond
    app.dependency_overrides[get_storage_dir] = lambda: tmp_path / "stockage"
    monkeypatch.setattr(
        llm_client, "is_available", lambda: False
    )  # pas d'appel à Ollama
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def fausse_analyse(monkeypatch):
    """Remplace l'IA (OCR, classification, LLM) par une réponse fixe : on teste l'API, pas l'IA."""

    def _analyze(path, mime):
        res = ExtractionResult(
            "facture",
            "facture",
            {  # ordre volontairement mélangé
                "total_ttc": FieldValue(3600.0, 1.0, "rules", []),
                "numero_facture": FieldValue("INV-2024-1688", 0.7, "llm"),
            },
            warnings=["un avertissement"],
        )
        return pipeline.Analysis(
            category="facture",
            subtype="facture",
            classification_confidence=0.99,
            text_source="ocr",
            text="texte lu",
            ocr_confidence=0.9,
            extraction=res,
            extractor_name="hybrid",
            overall_confidence=0.65,
            needs_review=True,
            seconds=0.1,
        )

    monkeypatch.setattr(pipeline, "analyze_file", _analyze)
