"""Tests de l'étape 7 : base de données (modèles et opérations).

Ils utilisent une base SQLite dans un dossier temporaire, créée et détruite à chaque test :
rapides, isolés, et ils passent même sans PostgreSQL. Les mêmes modèles fonctionnent sur
PostgreSQL (vérifié avec  python -m scripts.init_db).
"""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.extraction.base import ExtractionResult, FieldValue
from app.db import crud
from app.db.models import DocumentStatus, Extraction, ExtractionKind
from app.db.session import init_db, make_engine


@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(bind=engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _user(db, email="salma@test.ma"):
    return crud.create_user(db, email, password_hash="!")


def _doc(db, user, sha="a" * 64):
    return crud.create_document(
        db, user, "facture.pdf", "storage/x.pdf", "application/pdf", 1234, sha
    )


def _resultat():
    return ExtractionResult(
        "facture",
        "facture",
        {
            "numero_facture": FieldValue("INV-2024-1688", 0.7, "llm"),
            "total_ttc": FieldValue(3600.0, 1.0, "rules"),
            "client": FieldValue(None, 0.0, "none"),
        },
        warnings=["un avertissement"],
    )


def _analyse(db, doc, needs_review=True):
    return crud.save_analysis(
        db,
        doc,
        category="facture",
        subtype="facture",
        classification_confidence=0.99,
        text_source="ocr",
        ocr_text="texte",
        ocr_confidence=0.9,
        extraction=_resultat(),
        extractor_name="hybrid",
        overall_confidence=0.8,
        needs_review=needs_review,
    )


def test_document_cree_en_cours(db):
    doc = _doc(db, _user(db))
    assert doc.status == DocumentStatus.EN_COURS and doc.id is not None


def test_doublon_detecte_et_refuse(db):
    user = _user(db)
    _doc(db, user)
    assert crud.find_duplicate(db, user.id, "a" * 64) is not None
    with pytest.raises(
        IntegrityError
    ):  # la contrainte unique de la base refuse le doublon
        _doc(db, user)


def test_analyse_enregistre_la_version_automatique(db):
    doc = _doc(db, _user(db))
    auto = _analyse(db, doc)
    assert doc.status == DocumentStatus.A_VERIFIER and auto.kind == ExtractionKind.AUTO
    assert auto.fields == {
        "numero_facture": "INV-2024-1688",
        "total_ttc": 3600.0,
        "client": None,
    }
    assert auto.field_meta["numero_facture"]["source"] == "llm"
    assert auto.warnings == ["un avertissement"]


def test_sans_alerte_le_document_est_traite(db):
    doc = _doc(db, _user(db))
    _analyse(db, doc, needs_review=False)
    assert doc.status == DocumentStatus.TRAITE


def test_validation_cree_correction_et_garde_la_version_auto(db):
    user = _user(db)
    doc = _doc(db, user)
    _analyse(db, doc)
    corrections = crud.validate_document(
        db, doc, user, {"numero_facture": "INV-2024-1689", "total_ttc": 3600.0}
    )
    assert len(corrections) == 1  # seul le numéro a changé
    c = corrections[0]
    assert (c.field_name, c.old_value, c.new_value, c.source) == (
        "numero_facture",
        "INV-2024-1688",
        "INV-2024-1689",
        "llm",
    )
    assert (
        crud.auto_extraction(doc).fields["numero_facture"] == "INV-2024-1688"
    )  # jamais écrasée
    assert crud.current_extraction(doc).fields["numero_facture"] == "INV-2024-1689"
    assert doc.status == DocumentStatus.VALIDE and not doc.needs_review


def test_validation_sans_changement_zero_correction(db):
    user = _user(db)
    doc = _doc(db, user)
    _analyse(db, doc)
    assert (
        crud.validate_document(db, doc, user, {"total_ttc": 3600.004, "client": None})
        == []
    )


def test_champ_inconnu_refuse(db):
    user = _user(db)
    doc = _doc(db, user)
    _analyse(db, doc)
    with pytest.raises(ValueError):
        crud.validate_document(db, doc, user, {"champ_invente": "x"})


def test_un_utilisateur_ne_voit_que_ses_documents(db):
    salma, autre = _user(db), _user(db, "autre@test.ma")
    doc = _doc(db, salma)
    _doc(db, autre, sha="b" * 64)
    assert crud.get_document(db, autre.id, doc.id) is None  # comme s'il n'existait pas
    assert [d.id for d in crud.list_documents(db, salma.id)] == [doc.id]


def test_filtre_par_statut(db):
    user = _user(db)
    a, b = _doc(db, user), _doc(db, user, sha="b" * 64)
    _analyse(db, a, needs_review=False)
    _analyse(db, b, needs_review=True)
    assert [
        d.id for d in crud.list_documents(db, user.id, status=DocumentStatus.TRAITE)
    ] == [a.id]


def test_suppression_en_cascade(db):
    user = _user(db)
    doc = _doc(db, user)
    _analyse(db, doc)
    crud.validate_document(db, doc, user, {"total_ttc": 3700.0})
    crud.delete_document(db, doc)
    assert db.query(Extraction).count() == 0


def test_statistiques(db):
    user = _user(db)
    a, b = _doc(db, user), _doc(db, user, sha="b" * 64)
    _analyse(db, a)
    _analyse(db, b)
    crud.validate_document(db, a, user, {"numero_facture": "FA-1"})
    crud.validate_document(db, b, user, {})
    s = crud.stats(db, user.id)
    assert (
        s["documents"] == 2 and s["valides"] == 2 and s["valides_sans_correction"] == 1
    )
    assert s["corrections_par_champ"] == {"numero_facture": 1} and s[
        "corrections_par_source"
    ] == {"llm": 1}


# ----------------------------------------------------------------------------- stockage et chaîne complète
from app.services import pipeline, storage  # noqa: E402

PDF = b"%PDF-1.4 contenu"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_type_reconnu_par_la_signature_pas_par_le_nom():
    assert storage.inspect_bytes(PDF).mime_type == "application/pdf"
    assert storage.inspect_bytes(PNG).extension == ".png"
    with pytest.raises(storage.UnsupportedFile):
        storage.inspect_bytes(b"MZ programme windows renomme en .pdf")


def test_enregistrement_reste_dans_le_dossier_prevu(tmp_path):
    """Défense contre la traversée de répertoire : jamais d'écriture hors du dossier."""
    path = storage.save_bytes(PDF, ".pdf", tmp_path)
    assert path.parent == tmp_path.resolve() and path.read_bytes() == PDF
    for mauvaise in ("/../../evil.pdf", ".exe", "/x.py"):
        with pytest.raises(storage.UnsupportedFile):
            storage.save_bytes(PDF, mauvaise, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [
        path.name
    ]  # rien d'autre n'a été écrit


def test_fichier_trop_gros_ou_vide_refuse():
    with pytest.raises(storage.UnsupportedFile):
        storage.inspect_bytes(b"%PDF-" + b"0" * (2 * 1024 * 1024), max_mb=1)
    with pytest.raises(storage.UnsupportedFile):
        storage.inspect_bytes(b"")


def _fausse_analyse(category="facture", review=True):
    def _analyze(path, mime):
        return pipeline.Analysis(
            category=category,
            subtype="facture",
            classification_confidence=0.99,
            text_source="ocr",
            text="texte",
            ocr_confidence=0.9,
            extraction=_resultat(),
            extractor_name="hybrid",
            overall_confidence=0.8,
            needs_review=review,
            seconds=0.1,
        )

    return _analyze


def test_import_complet_puis_doublon(db, tmp_path, monkeypatch):
    monkeypatch.setattr(
        pipeline, "analyze_file", _fausse_analyse()
    )  # pas d'OCR ni de LLM dans ce test
    stock = tmp_path / "stockage"
    user = _user(db)
    doc, doublon = pipeline.ingest_file(
        db, user, "../../facture.pdf", PDF, storage_dir=stock
    )
    assert not doublon and doc.status == DocumentStatus.A_VERIFIER
    assert doc.filename == "facture.pdf"  # le chemin donné par l'utilisateur est ignoré
    assert len(list(stock.iterdir())) == 1  # rangé sous un nom aléatoire
    meme, doublon = pipeline.ingest_file(db, user, "copie.pdf", PDF, storage_dir=stock)
    assert doublon and meme.id == doc.id and len(list(stock.iterdir())) == 1


def test_erreur_d_analyse_enregistree(db, tmp_path, monkeypatch):
    def panne(path, mime):
        raise RuntimeError("image illisible")

    monkeypatch.setattr(pipeline, "analyze_file", panne)
    doc, _ = pipeline.ingest_file(
        db, _user(db), "scan.png", PNG, storage_dir=tmp_path / "stockage"
    )
    assert (
        doc.status == DocumentStatus.ERREUR and "image illisible" in doc.error_message
    )


def test_document_autre_toujours_verifie():
    assert pipeline.decide_review(ExtractionResult("autre", None, {}), "autre", 0.99)
