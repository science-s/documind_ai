"""Lecture des documents : texte natif des PDF, sinon OCR.

Règle simple qui fait gagner du temps ET des erreurs :
- un PDF « natif » (produit par un logiciel : Word, logiciel de facturation...) contient déjà
  son texte. On le lit directement avec PyMuPDF : instantané et sans aucune erreur ;
- un PDF scanné ou une image ne contient que des pixels : il faut l'OCR.

L'interface `OCREngine` permet de brancher plusieurs moteurs (Tesseract maintenant,
PaddleOCR en option) sans changer le reste du code.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pymupdf

# moins de 40 caractères sur une page : on la considère comme scannée
MIN_NATIVE_CHARS = 40
RENDER_DPI = 300  # résolution conseillée pour l'OCR (points par pouce)


@dataclass
class OCRResult:
    text: str
    confidence: (
        float | None
    )  # confiance moyenne de l'OCR (0..1), None pour un texte natif
    pages: int = 1
    source: str = "ocr"  # "native" (texte du PDF) ou "ocr"
    page_texts: list[str] = field(default_factory=list)


class OCREngine(ABC):
    """Contrat que doit respecter tout moteur OCR : une image en entrée, du texte en sortie."""

    name = "base"

    @abstractmethod
    def image_to_text(self, image: np.ndarray) -> tuple[str, float | None]:
        """Image RGB (tableau numpy hauteur x largeur x 3) -> (texte, confiance moyenne 0..1)."""


def load_image(path: Path) -> np.ndarray:
    """Ouvre une image et respecte l'orientation enregistrée par l'appareil photo (EXIF)."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return np.array(img)


def _pixmap_to_array(pix: pymupdf.Pixmap) -> np.ndarray:
    """Page PDF rendue en image (Pixmap PyMuPDF) -> tableau numpy RGB."""
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
        pix.height, pix.width, pix.n
    )
    return arr[:, :, :3].copy() if pix.n >= 3 else np.repeat(arr, 3, axis=2)


class DocumentReader:
    def __init__(self, engine: OCREngine, preprocess: bool = True, max_pages: int = 5):
        self.engine = engine
        self.preprocess = preprocess
        # limite : un PDF de 200 pages ne doit pas bloquer le serveur
        self.max_pages = max_pages

    def _ocr(self, image: np.ndarray) -> tuple[str, float | None]:
        if self.preprocess:
            from app.ai.ocr.preprocess import preprocess_image

            image = preprocess_image(image)
        return self.engine.image_to_text(image)

    def read(self, path: Path, mime_type: str, force_ocr: bool = False) -> OCRResult:
        path = Path(path)
        # Cas 1 : une image -> OCR obligatoire
        if mime_type != "application/pdf":
            text, conf = self._ocr(load_image(path))
            return OCRResult(
                text=text, confidence=conf, pages=1, source="ocr", page_texts=[text]
            )

        # Cas 2 : un PDF -> page par page, texte natif si possible, sinon OCR
        texts, confs, used_ocr = [], [], False
        with pymupdf.open(path) as pdf:
            n_pages = pdf.page_count
            for page in list(pdf)[: self.max_pages]:
                native = page.get_text("text").strip()
                if len(native) >= MIN_NATIVE_CHARS and not force_ocr:
                    texts.append(native)
                    continue
                used_ocr = True
                pix = page.get_pixmap(dpi=RENDER_DPI)  # la page devient une image
                text, conf = self._ocr(_pixmap_to_array(pix))
                texts.append(text)
                if conf is not None:
                    confs.append(conf)
        return OCRResult(
            text="\n\n".join(texts),
            confidence=(sum(confs) / len(confs)) if confs else None,
            pages=n_pages,
            source="ocr" if used_ocr else "native",
            page_texts=texts,
        )


def get_ocr_engine(name: str = "tesseract", lang: str = "fra+eng") -> OCREngine:
    """Fabrique : renvoie le moteur demandé dans la configuration."""
    if name == "paddle":
        from app.ai.ocr.paddle import (
            PaddleEngine,
        )  # option, ajoutée plus tard si besoin

        return PaddleEngine(lang=lang)
    from app.ai.ocr.tesseract import TesseractEngine

    return TesseractEngine(lang=lang)
