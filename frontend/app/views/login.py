"""Écran de connexion et de création de compte (étape 9.1, habillage de l'étape 11)."""

import state
import streamlit as st
import theme
from api_client import ApiError

# Petites icônes au trait (SVG en ligne) : pas de dépendance, nettes à toutes les tailles
_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">{d}</svg>'
)
ICONS = {
    "import": '<path d="M12 15V4m0 0L8 8m4-4 4 4"/><path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/>',
    "find": '<circle cx="11" cy="11" r="6"/><path d="m20 20-4.2-4.2"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "export": '<path d="M4 5h16v14H4z"/><path d="M4 10h16M10 10v9"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
}


def icon(name: str, color: str = "#9CC7CF") -> str:
    return _SVG.format(c=color, d=ICONS[name])


FEATURES = [
    (
        "import",
        "Importez",
        "Factures, reçus, attestations et formulaires, en PDF, photo ou scan.",
    ),
    ("find", "Retrouvez", "Dates, montants, références et noms extraits pour vous."),
    ("check", "Vérifiez", "Chaque information porte son indicateur de fiabilité."),
    ("export", "Exportez", "Vers Excel ou JSON, tout ou par type de document."),
]

# Aperçu illustratif (données d'exemple fictives) : montre en une image ce que fait DocuSense
PREVIEW_FIELDS = [
    ("Fournisseur", "Atlas Fournitures", "ok"),
    ("Date", "14/12/2026", "ok"),
    ("N° facture", "FA-2026-0412", "ok"),
    ("Total TTC", "1 284,00 DH", "warn"),
]


def _connect(email: str, password: str) -> None:
    c = state.client()
    token = c.login(email, password)  # POST /api/auth/login -> jeton JWT
    state.log_in(token, c.me())  # GET /api/auth/me : qui suis-je ?
    st.rerun()  # on relance le script : le menu complet apparaît


def _preview() -> str:
    head = (
        '<div style="display:flex;justify-content:space-between;margin-bottom:.7rem">'
        '<div style="width:34%;height:12px;border-radius:3px;background:#0F5E6E"></div>'
        '<div style="width:22%;height:6px;border-radius:3px;background:#D5DCE1;margin-top:3px"></div></div>'
    )
    total = (
        '<div style="display:flex;justify-content:flex-end;margin-top:.7rem">'
        '<div class="l hl" style="width:38%;height:9px;margin:0"></div></div>'
    )
    lines = (
        head
        + "".join(
            f'<div class="l{" hl" if i in (1, 6) else ""}" style="width:{w}%"></div>'
            for i, w in enumerate([55, 80, 40, 90, 70, 85, 45])
        )
        + total
    )
    rows = "".join(
        f'<div class="row"><span>{k}</span><b>{v}'
        f'<i class="dot" style="background:{theme.LEVEL_COLORS[lvl]}"></i></b></div>'
        for k, v, lvl in PREVIEW_FIELDS
    )
    return (
        f'<div class="dm-preview"><div class="dm-paper">{lines}<div class="scan"></div></div>'
        f'<div class="dm-fields"><div class="top"><span class="chip">Facture / reçu</span>'
        f'<span style="font-size:.72rem;color:#9CC7CF">fiabilité 0,92</span></div>{rows}</div></div>'
    )


def _presentation() -> None:
    feats = "".join(
        f"<div>{icon(i)}<span><b>{t}</b>{d}</span></div>" for i, t, d in FEATURES
    )
    theme.html(
        f'<div class="dm-intro">'
        f'<div class="brand">DocuSense</div>'
        f'<div class="lead">Vos documents administratifs, lus et classés en quelques secondes</div>'
        f'<div class="p">Déposez un document : DocuSense le reconnaît et en extrait l\'essentiel. '
        f"Vous gardez la main, rien n'est validé sans vous.</div>"
        f'{_preview()}<div class="dm-feat">{feats}</div>'
        f'<div class="foot">{icon("lock").replace("<svg ", "<svg width=16 height=16 ")}'
        f"Vos documents restent sur votre ordinateur.</div></div>"
    )


def _trust() -> None:
    def small(name: str) -> str:
        return icon(name, theme.MUTED).replace("<svg ", "<svg width=14 height=14 ")

    theme.html(
        f'<div class="dm-trust"><span>{small("lock")}Mot de passe chiffré</span>'
        f'<span>{small("clock")}Session de 8 heures</span></div>'
    )


def render() -> None:
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        _presentation()
    with right:
        theme.html(
            '<div class="dm-welcome"><div class="eyebrow">Espace personnel</div></div>'
        )
        st.title("DocuSense")
        st.caption("Bienvenue. Connectez-vous pour retrouver vos documents.")
        tab_login, tab_register = st.tabs(["Se connecter", "Créer un compte"])

        with tab_login:
            with st.form("login"):
                email = st.text_input("Email", placeholder="vous@exemple.ma")
                password = st.text_input("Mot de passe", type="password")
                if st.form_submit_button(
                    "Se connecter", type="primary", width="stretch"
                ):
                    try:
                        _connect(email, password)
                    except ApiError as exc:
                        st.error(exc.message)
            _trust()

        with tab_register:
            with st.form("register"):
                full_name = st.text_input("Nom complet")
                email = st.text_input(
                    "Email ", key="reg_email", placeholder="vous@exemple.ma"
                )
                password = st.text_input(
                    "Mot de passe (8 caractères minimum)",
                    type="password",
                    key="reg_pwd",
                )
                if st.form_submit_button(
                    "Créer le compte", type="primary", width="stretch"
                ):
                    try:
                        state.client().register(email, password, full_name)
                        _connect(
                            email, password
                        )  # connexion automatique après la création
                    except ApiError as exc:
                        st.error(exc.message)
