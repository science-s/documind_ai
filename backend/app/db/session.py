"""Connexion à la base de données (étape 7).

Trois objets, créés une seule fois au démarrage et partagés par tout le projet :
- `engine`       : le « moteur », qui sait joindre la base (adresse lue dans settings.database_url)
                   et garde un petit stock de connexions ouvertes (le « pool ») pour aller vite ;
- `SessionLocal` : une fabrique de sessions. Une session = une conversation avec la base,
                   pendant laquelle on lit, ajoute, modifie, puis on valide (commit) ou on annule ;
- `session_scope()` : ouvre une session, VALIDE si tout s'est bien passé, ANNULE en cas d'erreur,
                   et la ferme dans tous les cas. On ne laisse jamais une base à moitié modifiée.
"""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.models import Base


def make_engine(url: str):
    if url.startswith("sqlite"):
        # SQLite (tests, ou poste sans PostgreSQL) : autoriser plusieurs fils d'exécution (FastAPI, étape 8)
        eng = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(eng, "connect")
        def _foreign_keys_on(dbapi_conn, _):
            # SQLite n'applique les clés étrangères (ON DELETE CASCADE...) que si on le lui demande
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
        return eng
    # pool_pre_ping : vérifie qu'une connexion du stock est toujours vivante avant de s'en servir
    return create_engine(url, pool_pre_ping=True)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope():
    """Utilisation :  with session_scope() as db:  db.add(...)   -> validé à la sortie du bloc."""
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()        # tout s'est bien passé : on enregistre
    except Exception:
        db.rollback()      # une erreur : on annule TOUT ce qui a été fait dans la session
        raise
    finally:
        db.close()


def init_db(bind=None) -> None:
    """Crée les tables qui n'existent pas encore (ne touche pas aux tables existantes)."""
    Base.metadata.create_all(bind=bind or engine)


def drop_db(bind=None) -> None:
    """Supprime toutes les tables ET leurs données. Réservé au développement."""
    Base.metadata.drop_all(bind=bind or engine)
