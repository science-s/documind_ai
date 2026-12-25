"""Sécurité (étape 8) : mots de passe et jetons de connexion.

MOTS DE PASSE — on ne les stocke JAMAIS en clair, ni même chiffrés : on stocke leur HACHAGE
bcrypt. Un hachage est à sens unique : on peut vérifier qu'un mot de passe correspond, mais on
ne peut pas retrouver le mot de passe à partir du hachage. bcrypt ajoute un « sel » aléatoire
(deux personnes avec le même mot de passe ont des hachages différents) et il est volontairement
LENT, ce qui rend très coûteux d'essayer des millions de mots de passe.

JETONS (JWT, JSON Web Token) — après une connexion réussie, l'API donne un jeton qui contient
l'identifiant de l'utilisateur et une date d'expiration, SIGNÉ avec la clé secrète (HS256).
Le client le renvoie à chaque requête (en-tête « Authorization: Bearer <jeton> »). L'API vérifie
la signature : un jeton modifié ou expiré est refusé. Pas besoin de stocker de session côté serveur.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings

ALGORITHM = "HS256"
SECRET_KEY = settings.secret_key or secrets.token_urlsafe(32)
if not settings.secret_key:
    logging.getLogger(__name__).warning(
        "SECRET_KEY absente du .env : clé aléatoire temporaire "
        "(les jetons seront invalides après un redémarrage)."
    )

# Hachage factice : sert à garder le même temps de réponse quand l'email n'existe pas
# (sinon, mesurer le temps de réponse révélerait quels emails ont un compte).
_DUMMY_HASH = bcrypt.hashpw(b"mot-de-passe-factice", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    """Vrai si le mot de passe correspond au hachage. Faux pour un hachage invalide (ex. « ! »)."""
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"), (password_hash or _DUMMY_HASH).encode()
        )
    except ValueError:  # « ! » (compte de démonstration) n'est pas un hachage bcrypt
        return False


def dummy_verify(password: str) -> None:
    """Même travail que verify_password, pour un email inconnu (temps de réponse constant)."""
    verify_password(password, _DUMMY_HASH)


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> int | None:
    """Identifiant de l'utilisateur si le jeton est valide (signature ET date), sinon None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
