"""Prépare les fichiers de vérité terrain des documents réels (étape 11).

1. Rangez chaque document ANONYMISÉ dans un dossier qui dit ce qu'il est :
       data/real/<catégorie>/<sous-type>/<nom>.(pdf|png|jpg|jpeg)
   par exemple  data/real/facture/recu/ticket_marjane.jpg
                data/real/attestation/scolarite/attestation_2025.pdf
                data/real/autre/lettre_banque.png          (« autre » : pas de sous-type, pas de champs)
2. Lancez :   python -m experiments.real_template
   Pour chaque document sans fichier .json, il crée <nom>.json avec la catégorie, le sous-type
   et la liste des champs à remplir (valeur null).
3. Ouvrez chaque .json et remplacez null par la valeur EXACTE lue sur le document, au format :
       dates     "2025-10-14"       (AAAA-MM-JJ)
       montants  249.9              (nombre, point décimal, sans devise)
       texte     tel qu'écrit sur le document ; null si l'information n'y figure pas.
   Puis mettez  "complet": true  : un fichier encore à false est ignoré par l'évaluation.
   Remplissez en regardant LE DOCUMENT, jamais le résultat de DocuSense : sinon la vérité
   terrain recopierait les erreurs du système et la mesure serait faussée.

Ces fichiers ne vont pas sur GitHub (.gitignore) : ils contiennent des informations personnelles.
"""

import json
import sys

from app.schemas.fields import CATEGORIES, SUBTYPES, get_specs  # noqa: E402
from experiments.real_data import REAL

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}


def main() -> None:
    files = [p for p in sorted(REAL.rglob("*")) if p.suffix.lower() in EXTENSIONS]
    if not files:
        sys.exit(
            f"Aucun document dans {REAL}. Rangez-les d'abord : data/real/<catégorie>/<sous-type>/<nom>.jpg"
        )
    created, problems = 0, []
    for path in files:
        parts = path.relative_to(REAL).parts[:-1]
        category = parts[0] if parts else None
        subtype = parts[1] if len(parts) > 1 else None
        if category not in CATEGORIES or (
            category != "autre" and subtype not in SUBTYPES[category]
        ):
            problems.append(
                f"{path.relative_to(REAL)} : dossier attendu <catégorie>/<sous-type>, "
                f"catégories {CATEGORIES}, sous-types {SUBTYPES}"
            )
            continue
        js = path.with_suffix(".json")
        if js.exists():
            continue
        fields = {s.name: None for s in get_specs(category, subtype)}
        js.write_text(
            json.dumps(
                {
                    "category": category,
                    "subtype": subtype,
                    "complet": False,
                    "fields": fields,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        created += 1
    print(f"{len(files)} documents, {created} fichiers .json créés (à remplir).")
    for p in problems:
        print("  À ranger :", p)


if __name__ == "__main__":
    main()
