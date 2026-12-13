"""État de la session de l'utilisateur dans l'interface (étape 9).

Streamlit RÉEXÉCUTE tout le script à chaque clic. Ce qui doit survivre d'un clic à l'autre
(le jeton de connexion, l'utilisateur connecté, le document ouvert) est rangé dans
`st.session_state` : un dictionnaire propre à chaque onglet du navigateur, gardé en mémoire
tant que l'onglet est ouvert. Rien n'est écrit sur le disque : rafraîchir la page déconnecte.
"""
import streamlit as st

from api_client import ApiClient


def client() -> ApiClient:
    """Un client de l'API qui porte le jeton de l'utilisateur connecté (s'il y en a un)."""
    return ApiClient(token=st.session_state.get("token"))


def is_logged_in() -> bool:
    return bool(st.session_state.get("token"))


def log_in(token: str, user: dict) -> None:
    st.session_state["token"] = token
    st.session_state["user"] = user


def log_out() -> None:
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def open_document(document_id: str) -> None:
    """Ouvre un document dans l'écran Vérification."""
    st.session_state["selected_doc"] = document_id
    st.switch_page(st.session_state["pages"]["verification"])
