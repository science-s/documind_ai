"""Écran « Tableau de bord » (étape 9.5) : indicateurs, graphiques et export.

Tous les chiffres viennent de GET /api/stats, calculés par l'API à partir des documents et
des VRAIES corrections humaines. Le « taux de correction » est la mesure de qualité en
conditions réelles : la part des champs que l'humain a dû corriger.
"""
from datetime import date

import pandas as pd
import streamlit as st

import state
import ui
from api_client import ApiError


def _bar(title: str, counts: dict, labels=None) -> None:
    st.markdown(f"**{title}**")
    if not counts:
        st.caption("Pas encore de données.")
        return
    data = pd.DataFrame({"nombre": list(counts.values())},
                        index=[(labels(k) if labels else k) for k in counts])
    st.bar_chart(data, horizontal=True, height=max(120, 45 * len(counts)))


def render() -> None:
    st.title("Tableau de bord")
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
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Documents", k["documents"])
    c2.metric("À vérifier", k["a_verifier"])
    c3.metric("Validés", k["valides"], help=f"dont {ui.percent(k['sans_correction'])} sans aucune correction")
    c4.metric("Taux de correction", ui.percent(k["taux_correction"]),
              help="Part des champs que l'humain a dû corriger, sur les documents validés.")
    c5.metric("Confiance moyenne", ui.confidence_text(k["confiance_moyenne"]))

    if k["valides"]:
        st.caption(f"Sur {k['valides']} document(s) validé(s), {ui.percent(k['sans_correction'])} n'ont demandé "
                   f"aucune correction ; {stats['champs_verifies']} champs vérifiés au total.")

    left, right = st.columns(2, gap="large")
    with left:
        _bar("Documents par catégorie", stats["par_categorie"], ui.category_label)
        _bar("Documents par statut", stats["par_statut"], ui.status_label)
    with right:
        _bar("Corrections par champ (les plus corrigés en haut)", stats["corrections_par_champ"])
        _bar("Corrections selon la source d'origine", stats["corrections_par_source"],
             lambda s: ui.SOURCE_LABELS.get(s, s))

    st.divider()
    st.subheader("Exporter")
    st.caption("Tous vos documents, avec la version validée des champs si elle existe.")
    e1, e2 = st.columns(2)
    today = f"{date.today():%Y%m%d}"
    try:
        e1.download_button("⬇️ CSV (Excel)", client.export("csv"), file_name=f"documind_export_{today}.csv",
                           mime="text/csv", width="stretch")
        e2.download_button("⬇️ JSON", client.export("json"), file_name=f"documind_export_{today}.json",
                           mime="application/json", width="stretch")
    except ApiError as exc:
        st.error(exc.message)
