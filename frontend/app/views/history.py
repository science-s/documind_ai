"""Écran « Historique » (étape 9.4) : tous les documents, filtrables, avec des actions.

Les filtres de statut et de catégorie sont appliqués par l'API (GET /api/documents?status=...),
la recherche par nom de fichier directement dans l'écran. On sélectionne une ligne du tableau
pour l'ouvrir dans Vérification, relancer son analyse ou la supprimer.
"""

from collections import Counter

import state
import streamlit as st
import theme
import ui
from api_client import ApiError

ALL = "Tous"


def render() -> None:
    theme.page_header(
        "Historique", "Tous vos documents : filtrez, ouvrez, relancez ou supprimez."
    )
    if msg := st.session_state.pop("flash", None):
        st.success(msg)
    client = state.client()

    c1, c2, c3, c4 = st.columns([2, 2, 3, 1.3])
    status = c1.selectbox(
        "Statut",
        [ALL] + list(ui.STATUS_LABELS),
        format_func=lambda s: s if s == ALL else ui.status_label(s),
    )
    category = c2.selectbox(
        "Catégorie",
        [ALL] + list(ui.CATEGORY_LABELS),
        format_func=lambda c: c if c == ALL else ui.category_label(c),
    )
    search = c3.text_input("Rechercher un fichier", placeholder="ex. facture")
    c4.write("")
    if c4.button("Actualiser", icon=":material/refresh:", width="stretch"):
        st.rerun()

    try:
        docs = client.list_documents(
            status=None if status == ALL else status,
            category=None if category == ALL else category,
        )
    except ApiError as exc:
        st.error(exc.message)
        return

    counts = Counter(d["status"] for d in docs)
    if counts:
        theme.html(
            '<div class="dm-row" style="margin:.2rem 0 .8rem">'
            + " ".join(
                theme.badge(
                    f"{ui.status_label(s)} : {n}", theme.STATUS_COLORS.get(s, "#8A94A0")
                )
                for s, n in counts.items()
            )
            + "</div>"
        )
    else:
        st.caption("Aucun document.")
    rows = ui.history_rows(docs, search)
    if not rows:
        st.info("Aucun document ne correspond à ces critères.")
        return

    table = st.dataframe(
        [{k: v for k, v in r.items() if k != "id"} for r in rows],
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "Confiance": st.column_config.ProgressColumn(
                "Confiance", min_value=0, max_value=1, format="%.2f"
            )
        },
    )
    selected = table.selection.rows
    if not selected:
        st.caption(
            "Sélectionnez une ligne (case à gauche) pour l'ouvrir, la relancer ou la supprimer."
        )
        return

    row = rows[selected[0]]
    st.markdown(f"**{row['Fichier']}** — {row['Statut']}")
    a1, a2, a3 = st.columns(3)
    if a1.button("Ouvrir dans Vérification", type="primary", width="stretch"):
        state.open_document(row["id"])
    if a2.button("Relancer l'analyse", icon=":material/autorenew:", width="stretch"):
        try:
            client.reprocess(row["id"])
            st.session_state["flash"] = (
                "Analyse relancée : actualisez dans quelques secondes."
            )
            st.rerun()
        except ApiError as exc:
            st.error(exc.message)
    with a3.popover("Supprimer", icon=":material/delete:", width="stretch"):
        st.write("Supprimer définitivement ce document et son fichier ?")
        if st.button("Oui, supprimer", type="primary"):
            try:
                client.delete(row["id"])
                st.session_state["flash"] = f"« {row['Fichier']} » supprimé."
                st.rerun()
            except ApiError as exc:
                st.error(exc.message)
