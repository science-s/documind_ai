"""Catégories de documents et champs à extraire : la « source unique de vérité » du projet.

Tout le reste du projet lit ce fichier : l'extraction (quels champs chercher), la base de
données (quoi enregistrer), l'interface (quels champs afficher), l'export (quelles colonnes)
et l'évaluation (quoi comparer). Pour ajouter un champ, on le déclare ici, une seule fois.

Chaque champ déclare :
- son type      : dit comment normaliser la valeur (date, montant, texte...) ;
- obligatoire   : un champ obligatoire manquant fera baisser la confiance du résultat ;
- stratégie     : « rules » pour les formats stricts (dates, montants, numéros),
                  « llm » pour le texte libre (noms, organismes). Utilisée à l'étape 6 ;
- consigne      : (optionnelle, ajoutée à l'étape 6) ce que le champ contient exactement.
                  Elle est transmise au LLM, et c'est aussi notre convention d'annotation.
"""

from dataclasses import dataclass

# Les quatre catégories. « autre » permet de dire « je ne reconnais pas ce document »
# au lieu de forcer un CV ou une lettre dans une mauvaise catégorie.
CATEGORIES = ["facture", "attestation", "formulaire", "autre"]

# Sous-types : ils fixent précisément les champs attendus.
# Une facture fournisseur et un reçu de caisse n'ont pas les mêmes informations.
SUBTYPES = {
    "facture": ["facture", "recu"],
    "attestation": ["scolarite", "travail", "stage"],
    "formulaire": ["inscription", "conge"],
    "autre": [],
}

CATEGORY_LABELS = {
    "facture": "Facture / reçu",
    "attestation": "Attestation",
    "formulaire": "Formulaire",
    "autre": "Autre (non reconnu)",
}

SUBTYPE_LABELS = {
    "facture": "Facture fournisseur",
    "recu": "Reçu de caisse",
    "scolarite": "Attestation de scolarité",
    "travail": "Attestation de travail",
    "stage": "Attestation de stage",
    "inscription": "Fiche d'inscription",
    "conge": "Demande de congé",
}


@dataclass(frozen=True)
class FieldSpec:
    """Description d'un champ. frozen=True : la définition ne peut pas être modifiée par erreur."""

    name: str  # nom technique (clé JSON, colonne d'export)
    label: str  # libellé affiché à l'utilisateur
    type: str  # text | date | amount | currency | ice | enum
    required: bool
    strategy: str  # rules | llm
    choices: tuple = ()  # valeurs possibles pour le type « enum »
    # consigne pour le LLM : ce que le champ contient, et ce qu'il ne contient pas
    hint: str = ""


FACTURE_FIELDS = [
    FieldSpec(
        "numero_facture",
        "Numéro de facture",
        "text",
        True,
        "rules",
        hint="le numéro de la facture, recopié avec ses tirets et barres obliques",
    ),
    FieldSpec("date", "Date", "date", True, "rules"),
    FieldSpec(
        "fournisseur",
        "Fournisseur",
        "text",
        True,
        "llm",
        hint=(
            "le nom de l'entreprise qui émet la facture, "
            "en général la première ligne du document, sans adresse ni téléphone"
        ),
    ),
    FieldSpec(
        "client",
        "Client",
        "text",
        False,
        "llm",
        hint="le nom du client seulement, sans adresse",
    ),
    FieldSpec("total_ht", "Total HT", "amount", False, "rules"),
    FieldSpec("tva", "TVA", "amount", False, "rules"),
    FieldSpec(
        "total_ttc",
        "Total TTC",
        "amount",
        True,
        "rules",
        hint="le total à payer, toutes taxes comprises",
    ),
    FieldSpec(
        "devise",
        "Devise",
        "currency",
        False,
        "rules",
        hint="code à 3 lettres : MAD pour DH, Dhs ou dirhams ; EUR pour euros",
    ),
    FieldSpec("ice_fournisseur", "ICE du fournisseur", "ice", False, "rules"),
]

# Un reçu de caisse est plus simple : pas de numéro de facture, de client, de HT ni de TVA.
RECU_FIELDS = [
    FieldSpec(
        "marchand",
        "Marchand",
        "text",
        True,
        "llm",
        hint="le nom du commerce seulement, sans adresse",
    ),
    FieldSpec("date", "Date", "date", True, "rules"),
    FieldSpec(
        "total_ttc",
        "Total",
        "amount",
        True,
        "rules",
        hint="le total à payer, jamais le montant donné en espèces ni la monnaie rendue",
    ),
    FieldSpec(
        "devise",
        "Devise",
        "currency",
        False,
        "rules",
        hint="code à 3 lettres : MAD pour DH, Dhs ou dirhams ; EUR pour euros",
    ),
]

ATTESTATION_FIELDS = [
    FieldSpec(
        "type_attestation",
        "Type d'attestation",
        "enum",
        True,
        "rules",
        tuple(SUBTYPES["attestation"]),
    ),
    FieldSpec(
        "beneficiaire",
        "Nom et prénom du bénéficiaire",
        "text",
        True,
        "llm",
        hint=(
            "le nom de la personne, recopié dans l'ordre exact du document, "
            "sans civilité (pas de M., Mme, Monsieur, Madame)"
        ),
    ),
    FieldSpec(
        "organisme",
        "Organisme émetteur",
        "text",
        True,
        "llm",
        hint="le nom de l'établissement ou de l'entreprise qui délivre l'attestation, sans adresse",
    ),
    FieldSpec("date_delivrance", "Date de délivrance", "date", True, "rules"),
    FieldSpec(
        "reference",
        "Référence",
        "text",
        False,
        "rules",
        hint="la référence du document, écrite après Réf, Référence ou N° ; jamais un numéro de CIN",
    ),
    FieldSpec(
        "periode",
        "Période concernée",
        "text",
        False,
        "llm",
        hint=(
            "l'expression complète telle qu'écrite, par exemple « du ... au ... », "
            "« depuis le ... » ou « année universitaire ... »"
        ),
    ),
]

FORMULAIRE_FIELDS = [
    FieldSpec(
        "type_formulaire",
        "Type de formulaire",
        "enum",
        True,
        "rules",
        tuple(SUBTYPES["formulaire"]),
    ),
    FieldSpec("nom", "Nom", "text", True, "rules"),
    FieldSpec("prenom", "Prénom", "text", True, "rules"),
    FieldSpec("date", "Date", "date", True, "rules"),
    FieldSpec(
        "numero_dossier",
        "Numéro de dossier / identifiant",
        "text",
        False,
        "rules",
        hint="le numéro de dossier, le matricule ou le code Massar ; jamais une date",
    ),
    FieldSpec(
        "objet",
        "Objet de la demande",
        "text",
        False,
        "llm",
        hint="ce qui est écrit après les mots Motif, Objet ou Filière demandée ; jamais le titre du formulaire",
    ),
]

# Table de correspondance (catégorie, sous-type) -> liste des champs
FIELD_SPECS = {
    ("facture", "facture"): FACTURE_FIELDS,
    ("facture", "recu"): RECU_FIELDS,
    ("attestation", "scolarite"): ATTESTATION_FIELDS,
    ("attestation", "travail"): ATTESTATION_FIELDS,
    ("attestation", "stage"): ATTESTATION_FIELDS,
    ("formulaire", "inscription"): FORMULAIRE_FIELDS,
    ("formulaire", "conge"): FORMULAIRE_FIELDS,
}


def get_specs(category: str, subtype: str | None = None) -> list[FieldSpec]:
    """Champs attendus pour un document. Liste vide pour « autre » (rien à extraire)."""
    if category == "autre":
        return []
    if category not in SUBTYPES:
        raise ValueError(f"Catégorie inconnue : {category}")
    subtype = (
        subtype or SUBTYPES[category][0]
    )  # sous-type par défaut : le premier de la liste
    return FIELD_SPECS.get(
        (category, subtype), FIELD_SPECS[(category, SUBTYPES[category][0])]
    )
