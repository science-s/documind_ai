"""Éléments d'affichage partagés par les écrans (étape 9) : libellés, couleurs, formats."""

from datetime import datetime

STATUS_LABELS = {
    "en_cours": "En cours",
    "a_verifier": "À vérifier",
    "traite": "Traité",
    "valide": "Validé",
    "erreur": "Erreur",
}
CATEGORY_LABELS = {
    "facture": "Facture / reçu",
    "attestation": "Attestation",
    "formulaire": "Formulaire",
    "autre": "Autre (non reconnu)",
}
SOURCE_LABELS = {
    "rules": "Règles",
    "llm": "LLM",
    "calcul": "Calcul",
    "humain": "Humain",
    "none": "—",
}


def status_label(status: str | None) -> str:
    return STATUS_LABELS.get(status or "", status or "—")


def category_label(category: str | None) -> str:
    return CATEGORY_LABELS.get(category or "", "—")


def confidence_text(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


# ----------------------------------------------------------------------------- couleurs de confiance (9.3)
# Alertes graves : le champ est forcément à vérifier (rouge)
SERIOUS_FLAGS = {
    "non_trouve_dans_texte",
    "incoherence_montants",
    "obligatoire_manquant",
    "identifiant_refuse",
}
FLAG_LABELS = {
    "non_trouve_dans_texte": "valeur introuvable dans le texte",
    "incoherence_montants": "HT + TVA ≠ TTC",
    "obligatoire_manquant": "champ obligatoire manquant",
    "identifiant_refuse": "identifiant refusé",
    "calcule": "calculé à partir des autres montants",
    "date_future": "date dans le futur",
}


def confidence_badge(confidence: float, flags: list[str]) -> str:
    """Niveau d'un champ : « ok » sûr (≥ 0,85, sans alerte) · « warn » à regarder (0,6 à 0,85,
    ou alerte légère) · « bad » à vérifier (confiance faible ou alerte grave)."""
    if any(f in SERIOUS_FLAGS for f in flags) or confidence < 0.6:
        return "bad"
    if confidence < 0.85 or flags:
        return "warn"
    return "ok"


# Point de couleur devant le nom d'un champ (syntaxe Markdown de Streamlit pour colorer un texte)
LEVEL_MARKDOWN = {
    "ok": ":green[●]",
    "warn": ":orange[●]",
    "bad": ":red[●]",
    "valide": ":green[✓]",
}


def value_to_text(value) -> str:
    """Valeur affichée dans un champ de saisie : montants à 2 décimales, vide pour « aucune valeur »."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def changed_fields(fields: list[dict], typed: dict[str, str]) -> dict[str, str]:
    """Seulement les champs que l'utilisateur a modifiés (l'API normalise et compte les corrections)."""
    return {
        f["name"]: typed[f["name"]].strip()
        for f in fields
        if f["name"] in typed
        and typed[f["name"]].strip() != value_to_text(f["value"]).strip()
    }


# ----------------------------------------------------------------------------- historique (9.4)
def format_date(iso: str | None) -> str:
    """« 2026-12-13T21:08:58Z » -> « 13/12/2026 21:08 » (heure locale de l'ordinateur)."""
    if not iso:
        return "—"
    return (
        datetime.fromisoformat(iso.replace("Z", "+00:00"))
        .astimezone()
        .strftime("%d/%m/%Y %H:%M")
    )


def history_rows(docs: list[dict], search: str = "") -> list[dict]:
    """Lignes du tableau de l'historique, filtrées par un texte cherché dans le nom du fichier."""
    search = search.strip().lower()
    return [
        {
            "id": d["id"],
            "Fichier": d["filename"],
            "Statut": status_label(d["status"]),
            "Catégorie": category_label(d["category"]),
            "Confiance": d["overall_confidence"],
            "Importé le": format_date(d["created_at"]),
        }
        for d in docs
        if search in d["filename"].lower()
    ]


# ----------------------------------------------------------------------------- tableau de bord (9.5)
def dashboard_kpis(stats: dict) -> dict:
    """Indicateurs principaux, à partir de GET /api/stats."""
    valides = stats["valides"]
    return {
        "documents": stats["documents"],
        "a_verifier": stats["par_statut"].get("a_verifier", 0),
        "valides": valides,
        "sans_correction": (
            (stats["valides_sans_correction"] / valides) if valides else None
        ),
        "taux_correction": stats["taux_correction"],
        "confiance_moyenne": stats["confiance_moyenne"],
    }


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f} %".replace(".", ",")


# ----------------------------------------------------------------------------- design (étape 11)
def confidence_level(value: float | None) -> str:
    """Couleur d'une confiance : vert (≥ 0,85), orange (0,6 à 0,85), rouge (< 0,6)."""
    if value is None:
        return "neutral"
    return "ok" if value >= 0.85 else "warn" if value >= 0.6 else "bad"


def pipeline_steps(doc: dict) -> list[dict]:
    """Les 5 étapes du « parcours de l'IA » pour un document, avec ce que chacune a produit.

    C'est la chaîne réelle du serveur (services/pipeline.py) : lecture -> classification ->
    extraction -> contrôles -> décision. On la montre pour que l'utilisateur comprenne POURQUOI
    un document est « à vérifier ».
    """
    native = doc.get("text_source") == "native"
    ocr = doc.get("ocr_confidence")
    lecture = {
        "icon": "👁️",
        "title": "Lecture",
        "detail": (
            "Texte natif du PDF"
            if native
            else f"OCR Tesseract · confiance {confidence_text(ocr)}"
        ),
        "state": "ok" if native else confidence_level(ocr),
    }

    cat, cconf = doc.get("category"), doc.get("classification_confidence")
    classif = {
        "icon": "🧭",
        "title": "Classification",
        "detail": f"{category_label(cat)} · confiance {confidence_text(cconf)}",
        "state": "warn" if cat == "autre" else confidence_level(cconf),
    }

    fields = doc.get("fields", [])
    found = [f for f in fields if f.get("value") not in (None, "")]
    by_source = {
        s: sum(f.get("source") == s for f in found)
        for s in ("rules", "llm", "calcul", "humain")
    }
    parts = [f"{n} {SOURCE_LABELS[s].lower()}" for s, n in by_source.items() if n]
    extraction = {
        "icon": "🔎",
        "title": "Extraction",
        "detail": (
            (
                f"{len(found)}/{len(fields)} champs"
                + (f" · {', '.join(parts)}" if parts else "")
            )
            if fields
            else "Aucun champ à extraire"
        ),
        "state": (
            "neutral" if not fields else "ok" if len(found) == len(fields) else "warn"
        ),
    }

    flags = [x for f in fields for x in f.get("flags", [])]
    serious = [x for x in flags if x in SERIOUS_FLAGS]
    controles = {
        "icon": "🛡️",
        "title": "Contrôles",
        "detail": (
            "Aucune alerte"
            if not flags
            else f"{len(flags)} alerte(s)"
            + (f" dont {len(serious)} grave(s)" if serious else "")
        ),
        "state": "bad" if serious else "warn" if flags else "ok",
    }

    status = doc.get("status")
    decision = {
        "icon": "⚖️",
        "title": "Décision",
        "detail": f"{status_label(status)} · confiance globale {confidence_text(doc.get('overall_confidence'))}",
        "state": {
            "valide": "ok",
            "traite": "ok",
            "a_verifier": "warn",
            "erreur": "bad",
        }.get(status, "neutral"),
    }
    return [lecture, classif, extraction, controles, decision]


WAITING_STEPS = [
    {
        "icon": "👁️",
        "title": "Lecture",
        "detail": "Texte natif ou OCR",
        "state": "neutral",
    },
    {
        "icon": "🧭",
        "title": "Classification",
        "detail": "Facture, attestation, formulaire…",
        "state": "neutral",
    },
    {
        "icon": "🔎",
        "title": "Extraction",
        "detail": "Règles + LLM local",
        "state": "neutral",
    },
    {
        "icon": "🛡️",
        "title": "Contrôles",
        "detail": "Cohérence des montants, dates…",
        "state": "neutral",
    },
    {
        "icon": "⚖️",
        "title": "Décision",
        "detail": "Traité ou à vérifier",
        "state": "neutral",
    },
]
