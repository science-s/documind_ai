"""Routes de connexion (étape 8) : créer un compte, se connecter, « qui suis-je ».

Le formulaire de connexion suit la norme OAuth2 (champs « username » et « password ») : c'est
ce qui permet au bouton « Authorize » de la page /docs de fonctionner. Ici, username = l'email.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core import security
from app.db import crud
from app.db.models import User
from app.schemas.api import Token, UserCreate, UserOut

router = APIRouter(prefix="/api/auth", tags=["Connexion"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un compte",
)
def register(data: UserCreate, db: Session = Depends(get_db)):
    if crud.get_user_by_email(db, data.email) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Un compte existe déjà avec cet email."
        )
    # Tant qu'il n'existe aucun administrateur, le nouveau compte le devient (le compte de
    # démonstration de l'étape 7, qui ne peut pas se connecter, n'est pas administrateur).
    no_admin_yet = (
        db.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True)))
        == 0
    )
    return crud.create_user(
        db,
        data.email,
        security.hash_password(data.password),
        data.full_name,
        is_admin=no_admin_yet,
    )


@router.post("/login", response_model=Token, summary="Se connecter (username = email)")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = crud.get_user_by_email(db, form.username)
    if user is None:
        security.dummy_verify(form.password)  # même durée de réponse qu'un vrai compte
        ok = False
    else:
        ok = security.verify_password(form.password, user.password_hash)
    if not ok:
        # Même message dans les deux cas : on ne révèle pas si l'email existe
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Email ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=security.create_access_token(user.id))


@router.get("/me", response_model=UserOut, summary="Mon compte")
def me(user: User = Depends(get_current_user)):
    return user
