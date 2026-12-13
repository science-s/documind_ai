"""Écran de connexion et de création de compte (étape 9.1)."""
import streamlit as st

import state
from api_client import ApiError


def _connect(email: str, password: str) -> None:
    c = state.client()
    token = c.login(email, password)           # POST /api/auth/login -> jeton JWT
    state.log_in(token, c.me())                 # GET /api/auth/me : qui suis-je ?
    st.rerun()                                  # on relance le script : le menu complet apparaît


def render() -> None:
    st.title("DocuMind AI")
    st.caption("Numérisation, classification et extraction intelligente de documents.")
    tab_login, tab_register = st.tabs(["Se connecter", "Créer un compte"])

    with tab_login:
        with st.form("login"):
            email = st.text_input("Email")
            password = st.text_input("Mot de passe", type="password")
            if st.form_submit_button("Se connecter", type="primary"):
                try:
                    _connect(email, password)
                except ApiError as exc:
                    st.error(exc.message)

    with tab_register:
        with st.form("register"):
            full_name = st.text_input("Nom complet")
            email = st.text_input("Email ", key="reg_email")
            password = st.text_input("Mot de passe (8 caractères minimum)", type="password", key="reg_pwd")
            if st.form_submit_button("Créer le compte", type="primary"):
                try:
                    state.client().register(email, password, full_name)
                    _connect(email, password)   # connexion automatique après la création
                except ApiError as exc:
                    st.error(exc.message)
