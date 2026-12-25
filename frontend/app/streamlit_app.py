"""Interface DocuSense (étape 9) — point d'entrée.

Lancer (depuis la racine du projet, l'API devant tourner dans un autre terminal) :
    streamlit run frontend/app/streamlit_app.py
puis ouvrir http://localhost:8501

Principe : l'interface ne parle QU'À L'API (api_client.py). Elle n'importe ni la base ni l'IA.
"""

import state
import streamlit as st
import theme
from api_client import ApiError
from views import dashboard, history, import_page, login, verification

st.set_page_config(page_title="DocuSense", page_icon="📄", layout="wide")
theme.inject()  # identité visuelle (theme.py)


@st.cache_data(
    ttl=30, show_spinner=False
)  # on ne redemande l'état que toutes les 30 secondes
def _health() -> dict | None:
    """État des composants (route /api/health). Il n'est PAS affiché en permanence : un utilisateur
    n'a pas à connaître l'OCR ou le LLM. On ne le prévient que si quelque chose l'empêche de travailler.
    """
    try:
        return state.client().health()
    except ApiError:
        return None


def sidebar() -> None:
    with st.sidebar:
        if state.is_logged_in():
            user = st.session_state.get("user", {})
            st.caption(f"Connecté·e : {user.get('full_name') or user.get('email', '')}")
            if st.button("Se déconnecter", width="stretch"):
                state.log_out()
                st.rerun()


def service_notice() -> None:
    """Un message clair, en haut de la page, seulement en cas de problème."""
    health = _health()
    if health is None:
        st.error(
            "Le service est momentanément indisponible. Réessayez dans quelques instants."
        )
    elif state.is_logged_in() and not health["composants"].get("ollama", {}).get(
        "ok", True
    ):
        st.info(
            "Analyse en mode simplifié : certaines informations pourraient ne pas être "
            "extraites automatiquement. Pensez à les vérifier."
        )


sidebar()
service_notice()

if not state.is_logged_in():
    page = st.navigation(
        [st.Page(login.render, title="Connexion", icon=":material/login:")]
    )
else:
    pages = {
        "importer": st.Page(
            import_page.render,
            title="Importer",
            icon=":material/upload_file:",
            url_path="importer",
            default=True,
        ),
        "verification": st.Page(
            verification.render,
            title="Vérification",
            icon=":material/fact_check:",
            url_path="verification",
        ),
        "historique": st.Page(
            history.render,
            title="Historique",
            icon=":material/history:",
            url_path="historique",
        ),
        "tableau_de_bord": st.Page(
            dashboard.render,
            title="Tableau de bord",
            icon=":material/monitoring:",
            url_path="tableau-de-bord",
        ),
    }
    # pour passer d'un écran à l'autre (state.open_document)
    st.session_state["pages"] = pages
    page = st.navigation(list(pages.values()))
page.run()
