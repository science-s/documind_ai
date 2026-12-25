"""Crée les tables de DocuSense dans la base configurée (fichier .env).

python -m scripts.init_db            # crée les tables manquantes
python -m scripts.init_db --reset    # SUPPRIME tout puis recrée (développement seulement)
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import inspect  # noqa: E402

from app.config import settings  # noqa: E402
from app.db.session import drop_db, engine, init_db  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--reset",
        action="store_true",
        help="supprime toutes les tables et leurs données",
    )
    args = ap.parse_args()

    print("Base :", settings.database_url.split("@")[-1])  # jamais le mot de passe
    if args.reset:
        if (
            input("Supprimer TOUTES les tables et leurs données ? Tapez oui : ")
            .strip()
            .lower()
            != "oui"
        ):
            sys.exit("Annulé.")
        drop_db()
        print("Tables supprimées.")
    init_db()

    inspector = inspect(engine)
    for table in inspector.get_table_names():
        cols = [c["name"] for c in inspector.get_columns(table)]
        print(f"  {table:12s} {len(cols):2d} colonnes : {', '.join(cols)}")


if __name__ == "__main__":
    main()
