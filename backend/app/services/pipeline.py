"""La chaîne complète d'analyse d'un document (étape 7) : ce qui relie l'IA à la base.

    fichier -> lecture (texte natif ou OCR) -> classification -> extraction -> contrôles
            -> confiance globale -> « à vérifier » ou non -> enregistrement dans la base

Deux niveaux :
- `analyze_file` : l'analyse seule, SANS base de données (utile pour tester et pour n8n) ;
- `ingest_file`  : tout le parcours d'un fichier importé : contrôle du fichier, doublon,
                   stockage, analyse, enregistrement. C'est ce que l'API appellera à l'étape 8.
Une erreur pendant l'analyse ne fait pas planter : le document passe au statut « erreur »
avec le message, et l'utilisateur le voit dans son historique.
"""
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

from app.ai.extraction.base import ExtractionResult
from app.ai.extraction.validators import has_blocking_flags, overall_confidence, validate
from app.config import settings
from app.db import crud
from app.db.models import Document, User
from app.services import storage


class EmptyDocument(ValueError):
    """Aucun texte n'a pu être lu (page blanche, image illisible)."""


@dataclass
class Analysis:
    category: str
    subtype: str | None
    classification_confidence: float
    text_source: str                 # native | ocr
    text: str
    ocr_confidence: float | None
    extraction: ExtractionResult
    extractor_name: str
    overall_confidence: float
    needs_review: bool
    seconds: float


@lru_cache(maxsize=1)
def _components():
    """Lecteur, classifieur et extracteur, créés UNE fois (charger le modèle TF-IDF prend du temps)."""
    from app.ai.classification.base import get_classifier
    from app.ai.extraction.hybrid import get_extractor
    from app.ai.ocr.base import DocumentReader, get_ocr_engine
    reader = DocumentReader(get_ocr_engine(settings.ocr_engine, settings.ocr_lang), preprocess=settings.ocr_preprocess)
    classifier = get_classifier(settings.classifier, settings.classifier_model_path, settings.classifier_threshold)
    return reader, classifier, get_extractor(settings.extractor)


def decide_review(result: ExtractionResult, category: str, overall: float, threshold: float | None = None) -> bool:
    """Faut-il qu'un humain vérifie ce document ?

    `threshold` ne sert qu'à l'étape 11, pour essayer plusieurs seuils ; sinon, celui de la configuration.
    """
    threshold = settings.review_threshold if threshold is None else threshold
    if category == "autre":                      # non reconnu : un humain confirme
        return True
    if overall < threshold:                      # confiance globale trop faible
        return True
    if has_blocking_flags(result):               # champ obligatoire manquant, montants incohérents...
        return True
    return any("identifiant_refuse" in fv.flags for fv in result.fields.values())


def analyze_file(path: Path, mime_type: str) -> Analysis:
    t0 = time.perf_counter()
    reader, classifier, extractor = _components()
    read = reader.read(Path(path), mime_type)                     # étape 3
    if not read.text.strip():
        raise EmptyDocument("Aucun texte lisible dans ce document.")
    cls = classifier.classify(read.text)                           # étape 4
    result = extractor.extract(read.text, cls.category)            # étapes 5 et 6
    result = validate(result, read.text)                           # contrôles
    overall = overall_confidence(result, cls.confidence, read.confidence)
    return Analysis(category=cls.category, subtype=result.subtype, classification_confidence=cls.confidence,
                    text_source=read.source, text=read.text, ocr_confidence=read.confidence,
                    extraction=result, extractor_name=settings.extractor, overall_confidence=overall,
                    needs_review=decide_review(result, cls.category, overall),
                    seconds=round(time.perf_counter() - t0, 2))


def process_document(db: Session, doc: Document) -> Document:
    """Analyse un document déjà enregistré et stocke le résultat (ou l'erreur)."""
    try:
        a = analyze_file(Path(doc.stored_path), doc.mime_type)
    except Exception as exc:                     # on garde la trace au lieu de planter
        crud.mark_error(db, doc, f"{type(exc).__name__} : {exc}")
        return doc
    crud.save_analysis(db, doc, category=a.category, subtype=a.subtype,
                       classification_confidence=a.classification_confidence, text_source=a.text_source,
                       ocr_text=a.text, ocr_confidence=a.ocr_confidence, extraction=a.extraction,
                       extractor_name=a.extractor_name, overall_confidence=a.overall_confidence,
                       needs_review=a.needs_review)
    return doc


def register_upload(db: Session, owner: User, filename: str, data: bytes,
                    storage_dir: Path | None = None) -> tuple[Document, bool]:
    """Contrôle, doublon, stockage et document « en_cours », SANS analyse.

    Renvoie (document, est_un_doublon). Lève storage.UnsupportedFile si le fichier est refusé.
    L'API répond aussitôt, puis lance l'analyse en tâche de fond (process_document_by_id).
    """
    info = storage.inspect_bytes(data)                                 # 1. vrai type, taille, empreinte
    if (existing := crud.find_duplicate(db, owner.id, info.sha256)) is not None:
        return existing, True                                          # 2. déjà importé : on ne refait rien
    path = storage.save_bytes(data, info.extension, storage_dir)       # 3. rangé sous un nom aléatoire
    doc = crud.create_document(db, owner, filename=Path(filename).name[:255] or "document",
                               stored_path=str(path), mime_type=info.mime_type,
                               size_bytes=info.size_bytes, sha256=info.sha256)
    return doc, False


def ingest_file(db: Session, owner: User, filename: str, data: bytes,
                storage_dir: Path | None = None) -> tuple[Document, bool]:
    """Parcours complet en une fois (scripts, n8n) : enregistrement PUIS analyse."""
    doc, duplicate = register_upload(db, owner, filename, data, storage_dir)
    if not duplicate:
        process_document(db, doc)                                      # 4. analyse + enregistrement
    return doc, duplicate


def process_document_by_id(document_id, session_factory) -> None:
    """Analyse en TÂCHE DE FOND : ouvre sa propre session (la requête HTTP est déjà terminée)."""
    db = session_factory()
    try:
        doc = db.get(Document, document_id)
        if doc is not None:
            process_document(db, doc)
            db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
