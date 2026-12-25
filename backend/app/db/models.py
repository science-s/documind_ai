"""Tables de la base de données (étape 7), décrites en Python avec SQLAlchemy.

Chaque classe = une table ; chaque attribut `Mapped[...]` = une colonne. SQLAlchemy traduit
ces classes en SQL (CREATE TABLE ...) et les lignes de la base en objets Python.

Quatre tables :
- users        : les comptes (la connexion sera ajoutée à l'étape 8) ;
- documents    : un fichier importé et le résultat global de son analyse ;
- extractions  : les champs extraits, en DEUX versions : « auto » (la machine) et « validated »
                 (après vérification humaine). La version automatique n'est jamais écrasée ;
- corrections  : une ligne par champ modifié par l'humain (avant / après / source).

Choix de conception :
- les champs extraits sont en JSON (JSONB sous PostgreSQL) : une facture et une attestation
  n'ont pas les mêmes champs, une colonne par champ demanderait une table par catégorie ;
- ce qui sert à filtrer (statut, catégorie, confiance, date) reste en colonnes normales ;
- le fichier lui-même est sur le disque (STORAGE_DIR) : la base garde son chemin et son empreinte.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# JSONB sous PostgreSQL (stockage binaire, interrogeable), JSON simple ailleurs (SQLite des tests)
JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Classe mère de toutes les tables : SQLAlchemy y enregistre leur description."""


class DocumentStatus(str, enum.Enum):
    """Cycle de vie d'un document."""

    # importé, analyse en cours (étape 8 : traitement en tâche de fond)
    EN_COURS = "en_cours"
    # analysé, mais un humain doit vérifier (confiance faible, alerte)
    A_VERIFIER = "a_verifier"
    TRAITE = "traite"  # analysé, aucune alerte : peut partir sans relecture
    VALIDE = "valide"  # vérifié et validé par un humain
    ERREUR = "erreur"  # l'analyse a échoué (fichier illisible...)


class ExtractionKind(str, enum.Enum):
    AUTO = "auto"  # ce que la machine a proposé
    VALIDATED = "validated"  # ce que l'humain a validé


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(
        String(255)
    )  # jamais le mot de passe en clair (étape 8)
    full_name: Mapped[str | None] = mapped_column(String(120))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now()

    documents: Mapped[list["Document"]] = relationship(back_populates="owner")


class Document(Base):
    __tablename__ = "documents"
    # Un même utilisateur ne peut pas importer deux fois le même fichier (même empreinte)
    __table_args__ = (
        UniqueConstraint("owner_id", "sha256", name="uq_document_owner_sha256"),
    )

    # UUID plutôt que 1, 2, 3... : un identifiant impossible à deviner dans une adresse web (étape 8)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    # Le fichier
    filename: Mapped[str] = mapped_column(
        String(255)
    )  # nom d'origine, pour l'affichage
    stored_path: Mapped[str] = mapped_column(
        String(500)
    )  # où il est rangé sur le disque
    mime_type: Mapped[str] = mapped_column(String(100))  # application/pdf, image/png...
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(
        String(64), index=True
    )  # empreinte : détecte les doublons

    # Le résultat global de l'analyse
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(
            DocumentStatus,
            native_enum=False,
            length=20,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=DocumentStatus.EN_COURS,
        index=True,
    )
    category: Mapped[str | None] = mapped_column(
        String(20), index=True
    )  # facture, attestation...
    subtype: Mapped[str | None] = mapped_column(String(20))
    classification_confidence: Mapped[float | None] = mapped_column(Float)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)  # None = texte natif
    overall_confidence: Mapped[float | None] = mapped_column(Float)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    text_source: Mapped[str | None] = mapped_column(String(10))  # native | ocr
    ocr_text: Mapped[str | None] = mapped_column(Text)  # texte lu, pour l'aperçu
    error_message: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    owner: Mapped[User] = relationship(back_populates="documents")
    # cascade : supprimer un document supprime aussi ses extractions et corrections
    extractions: Mapped[list["Extraction"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="Extraction.id",
    )
    corrections: Mapped[list["Correction"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="Correction.id",
    )


class Extraction(Base):
    __tablename__ = "extractions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ExtractionKind] = mapped_column(
        Enum(
            ExtractionKind,
            native_enum=False,
            length=10,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    extractor: Mapped[str | None] = mapped_column(
        String(20)
    )  # rules | llm | hybrid | humain
    fields: Mapped[dict] = mapped_column(
        JSONType
    )  # {"total_ttc": 3600.0, "date": "2026-11-14"}
    field_meta: Mapped[dict] = mapped_column(
        JSONType, default=dict
    )  # {"total_ttc": {"confidence": 0.9, "source": "rules", "flags": []}}
    warnings: Mapped[list] = mapped_column(JSONType, default=list)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _now()

    document: Mapped[Document] = relationship(back_populates="extractions")


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    field_name: Mapped[str] = mapped_column(String(50), index=True)
    old_value: Mapped[object | None] = mapped_column(
        JSONType
    )  # valeur proposée par la machine
    new_value: Mapped[object | None] = mapped_column(
        JSONType
    )  # valeur corrigée par l'humain
    source: Mapped[str | None] = mapped_column(
        String(20)
    )  # d'où venait l'ancienne : rules, llm, calcul, none
    corrected_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _now()

    document: Mapped[Document] = relationship(back_populates="corrections")
