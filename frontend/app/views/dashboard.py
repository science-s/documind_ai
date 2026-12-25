"""Écran « Tableau de bord » (étape 9.5, habillage de l'étape 11) : indicateurs, graphiques et export.

Tous les chiffres viennent de GET /api/stats, calculés par l'API à partir des documents et
des VRAIES corrections humaines. Le « taux de correction » est la mesure de qualité en
conditions réelles : la part des champs que l'humain a dû corriger.

Graphiques : Altair (installé avec Streamlit). Une couleur par catégorie et par statut, la
même partout dans l'interface ; chaque barre porte aussi son libellé et sa valeur, pour que
la couleur ne soit jamais la seule information (lisible aussi par les daltoniens).
"""

from datetime import date

import altair as alt
import pandas as pd
import state
import streamlit as st
import theme
import ui
from api_client import ApiError


def _bar(title: str, counts: dict, labels=None, colors: dict | None = None) -> None:
    st.markdown(f"**{title}**")
    if not counts:
        st.caption("Pas encore de données.")
        return
    keys = sorted(counts, key=counts.get, reverse=True)
    data = pd.DataFrame(
        {
            "cle": keys,
            "libelle": [labels(k) if labels else k for k in keys],
            "nombre": [counts[k] for k in keys],
            "couleur": [(colors or {}).get(k, theme.ACCENT) for k in keys],
        }
    )
    base = alt.Chart(data).encode(
        y=alt.Y(
            "libelle:N",
            sort=None,
            title=None,
            axis=alt.Axis(labelLimit=220, labelFontSize=12),
        ),
        x=alt.X(
            "nombre:Q",
            title=None,
            axis=alt.Axis(tickMinStep=1, grid=True, gridOpacity=0.35),
        ),
        tooltip=[
            alt.Tooltip("libelle:N", title=title),
            alt.Tooltip("nombre:Q", title="Nombre"),
        ],
    )
    bars = base.mark_bar(cornerRadiusEnd=3, height=16).encode(
        color=alt.Color("couleur:N", scale=None)
    )
    values = base.mark_text(align="left", dx=6, fontWeight=700, color=theme.INK).encode(
        text="nombre:Q"
    )
    st.altair_chart(
        (bars + values)
        .properties(height=max(110, 42 * len(keys)))
        .configure_view(stroke=None),
        width="stretch",
    )


def render() -> None:
    theme.page_header(
        "Tableau de bord",
        "La qualité du système mesurée sur vos documents et vos corrections.",
    )
    client = state.client()
    try:
        stats = client.stats()
    except ApiError as exc:
        st.error(exc.message)
        return
    if stats["documents"] == 0:
        st.info("Aucun document pour l'instant : commencez par l'écran **Importer**.")
        return

    k = ui.dashboard_kpis(stats)
    theme.html(
        theme.stats(
            [
                ("Documents", str(k["documents"]), "importés au total"),
                ("À vérifier", str(k["a_verifier"]), "en attente de relecture"),
                (
                    "Validés",
                    str(k["valides"]),
                    f"dont {ui.percent(k['sans_correction'])} sans correction",
                ),
                (
                    "Taux de correction",
                    ui.percent(k["taux_correction"]),
                    "des champs vérifiés",
                ),
                (
                    "Confiance moyenne",
                    ui.confidence_text(k["confiance_moyenne"]),
                    "sur tous les documents",
                ),
            ]
        )
    )

    if k["valides"]:
        st.caption(
            f"Sur {k['valides']} document(s) validé(s), {ui.percent(k['sans_correction'])} n'ont demandé "
            f"aucune correction ; {stats['champs_verifies']} champs vérifiés au total."
        )

    left, right = st.columns(2, gap="large")
    with left:
        _bar(
            "Documents par catégorie",
            stats["par_categorie"],
            ui.category_label,
            theme.CATEGORY_COLORS,
        )
        _bar(
            "Documents par statut",
            stats["par_statut"],
            ui.status_label,
            theme.STATUS_COLORS,
        )
    with right:
        _bar(
            "Corrections par champ (les plus corrigés en haut)",
            stats["corrections_par_champ"],
        )
        _bar(
            "Corrections selon la source d'origine",
            stats["corrections_par_source"],
            lambda s: ui.SOURCE_LABELS.get(s, s),
        )

    st.divider()
    st.subheader("Exporter")
    counts = stats["par_categorie"]
    options = [None] + [
        c for c in ui.CATEGORY_LABELS if counts.get(c)
    ]  # « Tous » puis les types présents
    category = st.selectbox(
        "Documents à exporter",
        options,
        format_func=lambda c: (
            f"Tous les documents ({stats['documents']})"
            if c is None
            else f"{ui.category_label(c)} ({counts[c]})"
        ),
    )
    st.caption(
        "Avec la version validée des champs si elle existe. Pour un seul type, le fichier ne "
        "contient que les colonnes de ce type (par exemple numéro, date et montants pour les factures)."
    )
    e1, e2 = st.columns(2)
    name = f"docusense_export_{category or 'tous'}_{date.today():%Y%m%d}"
    try:
        e1.download_button(
            "Exporter en CSV (Excel)",
            client.export("csv", category),
            file_name=f"{name}.csv",
            mime="text/csv",
            icon=":material/download:",
            width="stretch",
        )
        e2.download_button(
            "Exporter en JSON",
            client.export("json", category),
            file_name=f"{name}.json",
            mime="application/json",
            icon=":material/download:",
            width="stretch",
        )
    except ApiError as exc:
        st.error(exc.message)
