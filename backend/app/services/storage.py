"""Stockage des fichiers importés (étape 7).

Trois règles de sécurité :
1. on vérifie le VRAI type du fichier en lisant ses premiers octets (sa « signature »), pas son
   extension : un programme renommé « facture.pdf » reste un programme, et il est refusé ;
2. on limite la taille (10 Mo par défaut) : un fichier énorme ne doit pas bloquer le serveur ;
3. on range le fichier sous un nom ALÉATOIRE (uuid), jamais sous le nom donné par l'utilisateur :
   un nom comme « ../../config.py » ne peut donc pas écrire ailleurs que dans le dossier prévu.
L'empreinte SHA-256 sert à détecter un fichier déjà importé.
"""

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

# (signature au début du fichier, type MIME, extension)
SIGNATURES = [
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
]
ALLOWED_EXTENSIONS = {ext for _, _, ext in SIGNATURES}


class UnsupportedFile(ValueError):
    """Fichier refusé : type non pris en charge, vide ou trop gros."""


class EmptyFile(UnsupportedFile):
    pass


class FileTooLarge(UnsupportedFile):
    pass


class UnsupportedType(UnsupportedFile):
    pass


@dataclass
class FileInfo:
    mime_type: str
    extension: str
    size_bytes: int
    sha256: str


def inspect_bytes(data: bytes, max_mb: int | None = None) -> FileInfo:
    """Vérifie le fichier et calcule son empreinte. Lève UnsupportedFile s'il est refusé."""
    max_mb = max_mb or settings.max_upload_mb
    if not data:
        raise EmptyFile("Fichier vide.")
    if len(data) > max_mb * 1024 * 1024:
        raise FileTooLarge(f"Fichier trop volumineux (maximum {max_mb} Mo).")
    for signature, mime, ext in SIGNATURES:
        if data.startswith(signature):
            return FileInfo(mime, ext, len(data), hashlib.sha256(data).hexdigest())
    raise UnsupportedType(
        "Type de fichier non pris en charge : PDF, PNG ou JPEG uniquement."
    )


def save_bytes(data: bytes, extension: str, folder: Path | None = None) -> Path:
    """Écrit le fichier sous un nom aléatoire dans le dossier de stockage et renvoie son chemin.

    Défense en profondeur contre la traversée de répertoire (« ../ ») : l'extension doit
    venir de la liste fixe SIGNATURES, et le chemin final doit rester DANS le dossier prévu.
    """
    if extension not in ALLOWED_EXTENSIONS:
        raise UnsupportedType(f"Extension refusée : {extension!r}")
    folder = Path(folder or settings.storage_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    path = (folder / f"{uuid.uuid4().hex}{extension}").resolve()
    if path.parent != folder:
        raise UnsupportedFile("Chemin de stockage invalide.")
    path.write_bytes(data)
    return path


def delete_file(path: str | Path) -> None:
    Path(path).unlink(missing_ok=True)
