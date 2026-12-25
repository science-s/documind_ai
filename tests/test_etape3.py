"""Tests de l'étape 3 : lecture des PDF natifs, OCR et prétraitement."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data" / "generator"))
import generate  # noqa: E402
import pytesseract  # noqa: E402

import app.ai.ocr.tesseract  # noqa: E402,F401  (donne à pytesseract le chemin complet de tesseract.exe sous Windows)
from app.ai.ocr.base import DocumentReader, get_ocr_engine, load_image  # noqa: E402
from app.ai.ocr.preprocess import estimate_skew, rotate  # noqa: E402

try:
    pytesseract.get_tesseract_version()
    HAS_TESSERACT = True
except Exception:
    HAS_TESSERACT = False
needs_tesseract = pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract non installé")


@pytest.fixture(scope="module")
def facture(tmp_path_factory):
    """Une facture générée, avec son PDF natif et une image propre."""
    import random

    random.seed(3)
    doc = generate.gen_facture(0)
    pdf_bytes, text = generate.render_pdf(doc)
    folder = tmp_path_factory.mktemp("doc")
    (folder / "f.pdf").write_bytes(pdf_bytes)
    img, _ = generate.degrade(pdf_bytes, "clean")
    img.save(folder / "f.png")
    return folder, text, doc.fields


def test_pdf_natif_lu_sans_ocr(facture):
    folder, text, fields = facture
    res = DocumentReader(engine=None, preprocess=False).read(
        folder / "f.pdf", "application/pdf"
    )
    assert res.source == "native" and res.confidence is None
    assert fields["numero_facture"] in res.text  # texte exact, aucune erreur possible


@needs_tesseract
def test_ocr_sur_image_propre(facture):
    """Sur une image propre, l'OCR doit retrouver les informations clés.

    On ne teste pas le CER ici : Tesseract peut lire les blocs dans un autre ordre que celui
    du dessin (par exemple le bloc des totaux, aligné à droite, après la dernière ligne).
    Le contenu est juste, mais le CER, qui compare des séquences, le compterait comme erreur.
    """
    folder, text, fields = facture
    res = DocumentReader(get_ocr_engine("tesseract", "fra+eng"), preprocess=False).read(
        folder / "f.png", "image/png"
    )
    assert res.source == "ocr" and 0 < res.confidence <= 1
    assert fields["numero_facture"] in res.text
    assert fields["ice_fournisseur"] is None or fields["ice_fournisseur"] in res.text
    mots_attendus = set(text.split())
    mots_lus = set(res.text.split())
    assert (
        len(mots_attendus & mots_lus) / len(mots_attendus) > 0.85
    )  # 85 % des mots retrouvés


def test_redressement_retrouve_l_angle(facture):
    folder, _, _ = facture
    gray = load_image(folder / "f.png").mean(axis=2).astype(np.uint8)
    for angle in (-4.0, 2.5):
        penchee = rotate(gray, angle)
        estime = estimate_skew(penchee)
        assert abs(estime + angle) <= 0.5, (
            angle,
            estime,
        )  # l'angle de correction est l'opposé


def test_page_droite_non_tournee(facture):
    folder, _, _ = facture
    gray = load_image(folder / "f.png").mean(axis=2).astype(np.uint8)
    assert abs(estimate_skew(gray)) < 0.4
