"""Interface DocuMind AI (étape 9) — point d'entrée.

Lancer (depuis la racine du projet, l'API devant tourner dans un autre terminal) :
    streamlit run frontend/app/streamlit_app.py
puis ouvrir http://localhost:8501

Principe : l'interface ne parle QU'À L'API (api_client.py). Elle n'importe ni la base ni l'IA.
"""
import streamlit as st

import state
import theme
from api_client import ApiError
from views import dashboard, history, import_page, login, verification

st.set_page_config(page_title="DocuMind AI", page_icon="📄", layout="wide")
theme.inject()                                   # feuille de style « moderne et coloré » (theme.py)

STATUS_COLORS = {"ok": "ok", "degrade": "warn", "hors_service": "bad"}
STATUS_TEXT = {"ok": "Opérationnel", "degrade": "Dégradé", "hors_service": "Hors service"}
COMPONENT_NAMES = {"base_de_donnees": "Base de données", "tesseract": "OCR (Tesseract)",
                   "classifieur": "Classifieur", "ollama": "LLM (Ollama)"}


@st.cache_data(ttl=30, show_spinner=False)          # on ne redemande l'état que toutes les 30 secondes
def _health() -> dict | None:
    try:
        return state.client().health()
    except ApiError:
        return None


def sidebar() -> None:
    with st.sidebar:
        if state.is_logged_in():
            user = st.session_state.get("user", {})
            st.caption(f"Connectée : {user.get('full_name') or user.get('email', '')}")
            if st.button("Se déconnecter", width="stretch"):
                state.log_out()
                st.rerun()
        st.divider()
        health = _health()
        if health is None:
            st.error("API injoignable. Lancez :\n\n`uvicorn app.main:app --reload --app-dir backend`")
            return
        color = theme.LEVEL_COLORS[STATUS_COLORS.get(health["status"], "neutral")]
        theme.html(f'<div class="dm-label" style="margin-bottom:.35rem">État du système</div>'
                   f'<div class="dm-health"><span class="dm-dot" style="background:{color}"></span>'
                   f'<b>{STATUS_TEXT.get(health["status"], health["status"])}</b></div>')
        for key, comp in health["composants"].items():
            color = theme.LEVEL_COLORS["ok" if comp["ok"] else "bad"]
            theme.html(f'<div class="dm-health"><span class="dm-dot" style="background:{color}"></span>'
                       f'{COMPONENT_NAMES.get(key, key)}<span style="opacity:.6">· {theme.escape(str(comp["detail"]))}</span></div>')
        if not health["composants"]["ollama"]["ok"]:
            st.warning("LLM indisponible : l'extraction se fait avec les règles seules.")


sidebar()

if not state.is_logged_in():
    page = st.navigation([st.Page(login.render, title="Connexion", icon=":material/login:")])
else:
    pages = {
        "importer": st.Page(import_page.render, title="Importer", icon=":material/upload_file:", url_path="importer", default=True),
        "verification": st.Page(verification.render, title="Vérification", icon=":material/fact_check:", url_path="verification"),
        "historique": st.Page(history.render, title="Historique", icon=":material/history:", url_path="historique"),
        "tableau_de_bord": st.Page(dashboard.render, title="Tableau de bord", icon=":material/monitoring:", url_path="tableau-de-bord"),
    }
    st.session_state["pages"] = pages          # pour passer d'un écran à l'autre (state.open_document)
    page = st.navigation(list(pages.values()))
page.run()
