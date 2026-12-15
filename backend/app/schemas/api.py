"""Formats des données échangées par l'API (étape 8), avec Pydantic.

Chaque classe décrit un JSON : FastAPI VÉRIFIE automatiquement les données reçues (un email
mal formé ou un mot de passe trop court est refusé avec une erreur 422, avant même d'arriver
dans notre code) et documente ces formats dans /docs.
Les formats de SORTIE ne contiennent jamais le hachage du mot de passe.
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255, examples=["salma@exemple.ma"])
    password: str = Field(min_length=8, max_length=72, description="8 caractères minimum")  # bcrypt : 72 octets max
    full_name: str | None = Field(default=None, max_length=120)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)    # se construit directement depuis l'objet de la base
    id: int
    email: str
    full_name: str | None
    is_admin: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ----------------------------------------------------------------------------- documents (8.3)
class DocumentSummary(BaseModel):
    """Une ligne de l'historique."""
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    status: str                       # en_cours | a_verifier | traite | valide | erreur
    category: str | None
    subtype: str | None
    overall_confidence: float | None
    needs_review: bool
    error_message: str | None
    created_at: datetime


class FieldOut(BaseModel):
    """Un champ extrait, avec tout ce qu'il faut pour le vérifier."""
    name: str
    label: str
    value: str | float | None
    confidence: float
    source: str                       # rules | llm | calcul | humain | none
    flags: list[str]                  # alertes : incoherence_montants, non_trouve_dans_texte...


class CorrectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    field_name: str
    old_value: str | float | None
    new_value: str | float | None
    source: str | None
    created_at: datetime


class DocumentDetail(DocumentSummary):
    """Le détail complet d'un document, pour l'écran de vérification."""
    mime_type: str
    size_bytes: int
    text_source: str | None           # native | ocr
    classification_confidence: float | None
    ocr_confidence: float | None
    version: str | None               # auto | validated : la version des champs affichés
    fields: list[FieldOut]
    warnings: list[str]
    ocr_text: str | None
    corrections: list[CorrectionOut]


class ValidateIn(BaseModel):
    """Les valeurs validées par l'humain. On peut n'envoyer que les champs corrigés :
    les autres gardent la valeur proposée. "" ou null = le champ est vide sur le document."""
    fields: dict[str, str | float | None] = Field(
        default_factory=dict, examples=[{"numero_facture": "INV-2024-1689", "total_ttc": "32 918,02"}])


# ----------------------------------------------------------------------------- statistiques (8.5)
class StatsOut(BaseModel):
    documents: int
    par_statut: dict[str, int]
    par_categorie: dict[str, int]
    valides: int
    valides_sans_correction: int
    corrections_par_champ: dict[str, int]
    corrections_par_source: dict[str, int]
    champs_verifies: int
    taux_correction: float | None      # corrections / champs vérifiés
    confiance_moyenne: float | None


# ----------------------------------------------------------------------------- intégration n8n (10.1)
class N8nResult(BaseModel):
    """Réponse SIMPLE pour n8n : de quoi décider où ranger le fichier et quoi écrire au journal."""
    document_id: uuid.UUID
    fichier: str
    doublon: bool                     # déjà importé : n8n le range sans le retraiter
    statut: str
    a_verifier: bool                  # True -> alerte
    categorie: str | None
    confiance: float | None
    champs: dict[str, str | float | None]
    alertes: list[str]
    erreur: str | None
    lien: str                         # où le vérifier dans l'interface


class N8nReport(BaseModel):
    date: str
    documents_du_jour: int
    du_jour_par_statut: dict[str, int]
    a_verifier_en_attente: int
    total_documents: int
    taux_correction: float | None
    confiance_moyenne: float | None
