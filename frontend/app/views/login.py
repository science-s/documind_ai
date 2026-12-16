"""Écran de connexion et de création de compte (étape 9.1, habillage de l'étape 11)."""
import streamlit as st

import state
import theme
from api_client import ApiError

FEATURES = [
    ("Import", "PDF, photos et scans : factures, reçus, attestations, formulaires."),
    ("Analyse", "Lecture OCR, classification, extraction des champs par règles et LLM local."),
    ("Vérification", "Chaque champ affiche sa source et sa confiance ; vous corrigez et validez."),
    ("Suivi", "Tableau de bord, export CSV et JSON, automatisation avec n8n."),
]


def _connect(email: str, password: str) -> None:
    c = state.client()
    token = c.login(email, password)           # POST /api/auth/login -> jeton JWT
    state.log_in(token, c.me())                 # GET /api/auth/me : qui suis-je ?
    st.rerun()                                  # on relance le script : le menu complet apparaît


def _presentation() -> None:
    items = "".join(f"<li><b>{t}</b> — {d}</li>" for t, d in FEATURES)
    theme.html(f'<div class="dm-intro"><div class="name">DocuMind AI</div>'
               f'<div class="lead">Numérisation et extraction intelligente de documents administratifs</div>'
               f'<div class="p">Le traitement se fait entièrement en local : aucun document ne quitte votre ordinateur.</div>'
               f'<ul>{items}</ul><div class="foot">FastAPI · PostgreSQL · Tesseract · Ollama · n8n</div></div>')


def render() -> None:
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        _presentation()
    with right:
        st.title("DocuMind AI")
        st.caption("Connectez-vous à votre espace de travail.")
        tab_login, tab_register = st.tabs(["Se connecter", "Créer un compte"])

        with tab_login:
            with st.form("login"):
                email = st.text_input("Email", placeholder="vous@exemple.ma")
                password = st.text_input("Mot de passe", type="password")
                if st.form_submit_button("Se connecter", type="primary", width="stretch"):
                    try:
                        _connect(email, password)
                    except ApiError as exc:
                        st.error(exc.message)

        with tab_register:
            with st.form("register"):
                full_name = st.text_input("Nom complet")
                email = st.text_input("Email ", key="reg_email", placeholder="vous@exemple.ma")
                password = st.text_input("Mot de passe (8 caractères minimum)", type="password", key="reg_pwd")
                if st.form_submit_button("Créer le compte", type="primary", width="stretch"):
                    try:
                        state.client().register(email, password, full_name)
                        _connect(email, password)   # connexion automatique après la création
                    except ApiError as exc:
                        st.error(exc.message)
