"""Démonstration de l'étape 7 : 5 documents de test traversent toute la chaîne et sont
enregistrés dans la base PostgreSQL (fichier .env).

    python -m scripts.demo_pipeline                    # 5 documents de test variés
    python -m scripts.demo_pipeline chemin/vers/un_fichier.pdf autre.png

Relancer la commande montre la détection des doublons : les fichiers ne sont pas retraités.
Les documents sont rattachés à un utilisateur de démonstration (demo@documind.local).
"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings  # noqa: E402
from app.db import crud  # noqa: E402
from app.db.session import init_db, session_scope  # noqa: E402
from app.services.pipeline import ingest_file  # noqa: E402
from app.services.storage import UnsupportedFile  # noqa: E402

DEMO_EMAIL = "demo@documind.local"


def default_files() -> list[Path]:
    """Un document par cas intéressant : scans (OCR) et PDF natifs, les 4 catégories."""
    test = ROOT / "data" / "synthetic" / "test"
    wanted = [
        "facture/facture_facture_test_0271.png",  # la facture « Réf. facture » de la démo
        "facture/facture_recu_*.pdf",  # un reçu, PDF natif (pas d'OCR)
        "attestation/attestation_*.png",  # une attestation scannée
        "formulaire/formulaire_conge_*.png",  # un formulaire scanné
        "autre/autre_*.pdf",
    ]  # un document « autre »
    files = []
    for pattern in wanted:
        found = sorted(test.glob(pattern))
        if found:
            files.append(found[0])
    if not files:
        sys.exit("Aucun document de test : lancez d'abord data/generator/generate.py")
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path)
    files = ap.parse_args().files or default_files()

    print(
        "Base :",
        settings.database_url.split("@")[-1],
        "| extracteur :",
        settings.extractor,
    )
    init_db()
    with session_scope() as db:
        if crud.get_user_by_email(db, DEMO_EMAIL) is None:
            # « ! » n'est le hachage d'aucun mot de passe : ce compte ne peut pas se connecter
            crud.create_user(
                db,
                DEMO_EMAIL,
                password_hash="!",
                full_name="Utilisateur de démonstration",
            )

    print(
        f"\n{'fichier':38s} {'résultat':10s} {'catégorie':12s} {'lecture':7s} {'confiance':9s} {'temps':>6s}"
    )
    for path in files:
        with session_scope() as db:  # une transaction par fichier
            user = crud.get_user_by_email(db, DEMO_EMAIL)
            t0 = time.perf_counter()
            try:
                doc, duplicate = ingest_file(db, user, path.name, path.read_bytes())
            except UnsupportedFile as exc:
                print(f"{path.name[:38]:38s} REFUSÉ     {exc}")
                continue
            if duplicate:
                print(
                    f"{path.name[:38]:38s} doublon    déjà importé, non retraité (document {str(doc.id)[:8]})"
                )
                continue
            ext = crud.current_extraction(doc)
            conf = (
                f"{doc.overall_confidence:.2f}"
                if doc.overall_confidence is not None
                else "-"
            )
            secs = time.perf_counter() - t0
            print(
                f"{path.name[:38]:38s} {doc.status.value:10s} {doc.category or '-':12s} "
                f"{doc.text_source or '-':7s} {conf:9s} {secs:5.1f}s"
            )
            if doc.error_message:
                print("    erreur :", doc.error_message)
            for name, value in (ext.fields.items() if ext else []):
                meta = ext.field_meta.get(name, {})
                flags = ", ".join(meta.get("flags", []))
                print(
                    f"    {name:18s} {str(value)[:40]:40s} {meta.get('source', ''):6s} {flags}"
                )

    with session_scope() as db:
        user = crud.get_user_by_email(db, DEMO_EMAIL)
        s = crud.stats(db, user.id)
    print(
        f"\nDans la base : {s['documents']} documents ; par statut : {s['par_statut']}"
    )
    print("Pour les voir dans pgAdmin (Tools > Query Tool sur la base documind) :")
    print(
        "  SELECT filename, status, category, round(overall_confidence::numeric, 2), needs_review FROM documents;"
    )
    print(
        "  SELECT d.filename, e.kind, e.fields FROM extractions e JOIN documents d ON d.id = e.document_id;"
    )


if __name__ == "__main__":
    main()
