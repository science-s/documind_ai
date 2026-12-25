"""Dépendances partagées par les routes de l'API (étape 8).

FastAPI appelle automatiquement ces fonctions pour chaque requête qui les demande avec
`Depends(...)`. Exemple : `def route(db: Session = Depends(get_db))` reçoit une session
ouverte, validée à la fin de la requête si tout s'est bien passé, annulée sinon.
Les tests remplacent `get_db` par une base SQLite temporaire (app.dependency_overrides).
"""

from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import SessionLocal

# Lit l'en-tête « Authorization: Bearer <jeton> » ; tokenUrl indique à /docs où se connecter
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_session_factory():
    """Fabrique de sessions pour les tâches de fond (elles s'exécutent après la requête)."""
    return SessionLocal


def get_storage_dir() -> Path:
    """Dossier où sont rangés les fichiers importés."""
    return settings.storage_dir


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """L'utilisateur connecté. Toute route qui en dépend est inaccessible sans jeton valide (401)."""
    user_id = decode_access_token(token)
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Jeton invalide ou expiré : reconnectez-vous.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
