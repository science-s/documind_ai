"""Identité visuelle de l'interface : un style sobre de logiciel professionnel.

Principes :
- une seule couleur d'accent (bleu pétrole), des fonds neutres, des bordures fines ;
- pas de dégradés ni d'effets lumineux : la couleur sert à porter une INFORMATION
  (confiance, statut, catégorie), jamais à décorer ;
- la couleur n'est jamais seule : chaque pastille a aussi un libellé, chaque barre sa valeur.

Deux niveaux :
1. le THÈME Streamlit (.streamlit/config.toml, à la racine du projet) : couleur principale,
   fonds, police, coins. Streamlit l'applique à tous ses composants ;
2. ce module : une courte feuille de style et de petits composants HTML (en-tête de page,
   pastilles, barres de confiance, bandeau de chiffres, frise du parcours de l'IA).

Sécurité : tout texte venant de l'utilisateur ou de l'API (nom de fichier, valeur extraite)
passe par html.escape avant d'être inséré dans du HTML. Sinon, un fichier nommé
« <script>...</script>.pdf » pourrait injecter du code dans la page.
"""

from html import escape
from pathlib import Path

import streamlit as st
import ui

# --------------------------------------------------------------------------- palette
ACCENT, ACCENT_DARK, ACCENT_SOFT = "#0F5E6E", "#0B3F4A", "#E6F0F2"
INK, MUTED, LINE, SURFACE = "#18212B", "#5B6672", "#E3E7EB", "#FFFFFF"

# Catégories : couleurs d'identité, ordre fixe, palette vérifiée pour les daltonismes.
# « autre » reste gris volontairement : c'est la catégorie « non reconnu ».
CATEGORY_COLORS = {
    "facture": "#2F6FB3",
    "attestation": "#14896B",
    "formulaire": "#7A52C7",
    "autre": "#8A94A0",
}
# États : couleurs réservées aux statuts et aux niveaux de confiance
STATUS_COLORS = {
    "valide": "#1E7B47",
    "traite": "#2F6FB3",
    "a_verifier": "#B7791F",
    "erreur": "#B42318",
    "en_cours": "#8A94A0",
}
LEVEL_COLORS = {
    "ok": "#1E7B47",
    "warn": "#C27A12",
    "bad": "#B42318",
    "neutral": "#9AA4AE",
}

ASSETS = Path(__file__).resolve().parent / "assets"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

/* Police sur le corps de page seulement : les icônes de Streamlit gardent la leur. */
html, body, .stApp {{ font-family: 'IBM Plex Sans', system-ui, -apple-system, 'Segoe UI', sans-serif; }}
input, textarea, button {{ font-family: inherit; }}
.stApp {{ background: #F5F6F8; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stMainBlockContainer"] {{ padding-top: 2rem; max-width: 1240px; }}
h1, h2, h3 {{ color: {INK}; letter-spacing: -0.01em; }}
h2 {{ font-size: 1.15rem !important; font-weight: 600 !important; }}
h3 {{ font-size: 1.02rem !important; font-weight: 600 !important; }}

/* Barre latérale claire, séparée par une bordure */
[data-testid="stSidebar"] {{ background: {SURFACE}; border-right: 1px solid {LINE}; }}
[data-testid="stSidebarNav"] a {{ border-radius: 6px; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {ACCENT_SOFT}; box-shadow: inset 3px 0 0 {ACCENT}; }}

/* Boutons : plats, sans effet */
.stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button {{
  border-radius: 6px; font-weight: 500; box-shadow: none;
}}

/* Conteneurs : blanc, bordure fine, ombre presque invisible */
[data-testid="stForm"], [data-testid="stExpander"] details {{
  background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
}}
[data-testid="stFileUploader"] section {{ background: {SURFACE}; border: 1px dashed #B8C2CC; border-radius: 8px; }}
[data-testid="stDataFrame"] {{ border: 1px solid {LINE}; border-radius: 8px; overflow: hidden; }}

/* ------------------------------------------------ composants DocuSense (classes dm-) */
.dm-head {{ border-bottom: 1px solid {LINE}; padding-bottom: .9rem; margin-bottom: 1.3rem; }}
.dm-head .eyebrow {{ font-size: .75rem; font-weight: 600; color: {ACCENT};
  text-transform: uppercase; letter-spacing: .08em; }}
.dm-head .title {{ font-size: 1.6rem; font-weight: 600; color: {INK}; margin: .15rem 0 .2rem;
  letter-spacing: -.015em; }}
.dm-head .sub {{ color: {MUTED}; font-size: .95rem; }}

.dm-card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
  padding: .9rem 1.1rem; margin-bottom: .6rem; }}
.dm-row {{ display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; }}
.dm-muted {{ color: {MUTED}; font-size: .85rem; }}
.dm-label {{ color: {MUTED}; font-size: .75rem; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; }}
.dm-file {{ font-weight: 600; color: {INK}; word-break: break-all; }}

.dm-badge {{
  display: inline-flex; align-items: center; gap: .4rem; padding: .14rem .55rem; border-radius: 4px;
  font-size: .8rem; font-weight: 500; color: {INK}; background: #F1F3F5; border: 1px solid {LINE}; white-space: nowrap;
}}
.dm-dot {{ width: .5rem; height: .5rem; border-radius: 50%; display: inline-block; flex-shrink: 0; }}

.dm-bar {{ display: flex; align-items: center; gap: .55rem; }}
.dm-bar .track {{ flex: 1; height: 4px; background: #E9EDF0; border-radius: 2px; overflow: hidden; }}
.dm-bar .fill {{ height: 100%; }}
.dm-bar .num {{ font-variant-numeric: tabular-nums; font-size: .85rem; font-weight: 600;
  color: {INK}; min-width: 2.2rem; text-align: right; }}

/* Bandeau de chiffres clés : une seule carte, colonnes séparées par un filet */
.dm-stats {{ display: grid; background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
  margin-bottom: 1.2rem; }}
.dm-stat {{ padding: .9rem 1.1rem; border-left: 1px solid {LINE}; }}
.dm-stat:first-child {{ border-left: none; }}
.dm-stat .v {{ font-size: 1.55rem; font-weight: 600; color: {INK};
  font-variant-numeric: tabular-nums; margin: .2rem 0 .1rem; }}
.dm-stat .x {{ font-size: .8rem; color: {MUTED}; }}

/* Frise « parcours de l'IA » : étapes numérotées reliées par un trait */
.dm-steps {{ display: flex; background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px;
  padding: 1rem 1.1rem; margin: .3rem 0 1.2rem; }}
.dm-step {{ flex: 1; position: relative; padding-right: .8rem; }}
.dm-step:not(:last-child)::after {{
  content: ""; position: absolute; top: 13px; left: 34px; right: 8px; height: 1px; background: {LINE};
}}
.dm-step .c {{
  width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; font-size: .78rem;
  font-weight: 600; color: white; position: relative; z-index: 1;
}}
.dm-step .h {{ font-weight: 600; color: {INK}; font-size: .9rem; margin-top: .45rem; }}
.dm-step .d {{ font-size: .8rem; color: {MUTED}; line-height: 1.35; margin-top: .1rem; }}
.dm-step.live .c {{ animation: dm-blink 1.2s ease-in-out infinite; }}
@keyframes dm-blink {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: .35; }} }}
@media (max-width: 900px) {{ .dm-steps {{ flex-wrap: wrap; gap: .8rem; }} .dm-step::after {{ display: none; }} }}

/* Page de connexion */
/* ---- page de connexion */
.dm-intro {{ background-color: {ACCENT_DARK}; color: #E8F1F3; border-radius: 10px; padding: 2.1rem 2.2rem 1.6rem;
  background-image: radial-gradient(rgba(255,255,255,.07) 1px, transparent 1px); background-size: 18px 18px; }}
.dm-intro .brand {{ display: flex; align-items: center; gap: .55rem; font-size: .78rem; font-weight: 600;
  letter-spacing: .12em; text-transform: uppercase; color: #9CC7CF; }}
.dm-intro .lead {{ font-size: 1.7rem; font-weight: 600; color: white; line-height: 1.22; margin: .9rem 0 .6rem; }}
.dm-intro .p {{ color: #C9DDE1; font-size: .95rem; margin-bottom: 1.4rem; max-width: 34rem; }}
.dm-preview {{ display: grid; grid-template-columns: 0.8fr 1.2fr; gap: .9rem; background: rgba(255,255,255,.06);
  border: 1px solid rgba(255,255,255,.14); border-radius: 10px; padding: .9rem; margin-bottom: 1.5rem; }}
.dm-paper {{ background: #FBFCFC; border-radius: 6px; padding: .8rem .75rem; position: relative; min-height: 150px; }}
.dm-paper .l {{ height: 6px; border-radius: 3px; background: #D5DCE1; margin: 0 0 .45rem; }}
.dm-paper .hl {{ outline: 2px solid #4FA3B3; outline-offset: 2px; background: #B9D3D9; }}
.dm-paper .scan {{ position: absolute; left: 6px; right: 6px; top: 58%; height: 2px; background: #4FA3B3; opacity: .8;
  box-shadow: 0 0 0 3px rgba(79,163,179,.18); }}
.dm-fields {{ display: flex; flex-direction: column; gap: .4rem; font-size: .8rem; }}
.dm-fields .top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: .1rem; }}
.dm-fields .chip {{ background: rgba(255,255,255,.12); border-radius: 999px;
  padding: .12rem .55rem; font-size: .72rem; color: white; }}
.dm-fields .row {{ display: flex; justify-content: space-between; gap: .6rem; background: rgba(0,0,0,.16);
  border-radius: 6px; padding: .38rem .55rem; }}
.dm-fields .row span:first-child {{ color: #9CC7CF; }}
.dm-fields .row b {{ color: white; font-weight: 600; display: flex; align-items: center; gap: .35rem; }}
.dm-fields .dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
.dm-feat {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem 1.4rem; }}
.dm-feat div {{ display: flex; gap: .7rem; align-items: flex-start; font-size: .86rem;
  color: #C9DDE1; line-height: 1.4; }}
.dm-feat svg {{ flex: none; width: 30px; height: 30px; padding: 6px; border-radius: 7px;
  background: rgba(255,255,255,.1); }}
.dm-feat b {{ display: block; color: white; font-weight: 600; font-size: .92rem; }}
.dm-intro .foot {{ display: flex; align-items: center; gap: .45rem; margin-top: 1.5rem; padding-top: 1rem;
  border-top: 1px solid rgba(255,255,255,.12); font-size: .8rem; color: #9CC7CF; }}
.dm-welcome {{ padding-top: 1.6rem; }}
.dm-welcome .eyebrow {{ font-size: .75rem; font-weight: 600; color: {ACCENT};
  text-transform: uppercase; letter-spacing: .1em; }}
.dm-trust {{ display: flex; gap: 1.2rem; flex-wrap: wrap; margin-top: .9rem; font-size: .78rem; color: {MUTED}; }}
.dm-trust span {{ display: flex; align-items: center; gap: .35rem; }}
.dm-health {{ display: flex; align-items: center; gap: .45rem; font-size: .82rem; color: {INK}; margin: .2rem 0; }}
</style>
"""


def inject() -> None:
    """À appeler une fois en haut de l'application : feuille de style et logo de la barre latérale."""
    st.html(CSS)
    st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")


def html(fragment: str) -> None:
    st.markdown(fragment, unsafe_allow_html=True)


# --------------------------------------------------------------------------- composants
def page_header(title: str, subtitle: str, eyebrow: str = "DocuSense") -> None:
    html(
        f'<div class="dm-head"><div class="eyebrow">{escape(eyebrow)}</div>'
        f'<div class="title">{escape(title)}</div><div class="sub">{escape(subtitle)}</div></div>'
    )


def badge(text: str, color: str) -> str:
    """Étiquette neutre avec un point de couleur : le libellé porte l'information, la couleur la renforce."""
    return f'<span class="dm-badge"><span class="dm-dot" style="background:{color}"></span>{escape(text)}</span>'


def status_badge(status: str | None) -> str:
    return badge(
        ui.status_label(status),
        STATUS_COLORS.get(status or "", LEVEL_COLORS["neutral"]),
    )


def category_badge(category: str | None) -> str:
    return badge(
        ui.category_label(category),
        CATEGORY_COLORS.get(category or "autre", LEVEL_COLORS["neutral"]),
    )


def confidence_bar(value: float | None) -> str:
    if value is None:
        return '<span class="dm-muted">—</span>'
    color = LEVEL_COLORS[ui.confidence_level(value)]
    return (
        f'<div class="dm-bar"><div class="track"><div class="fill" style="width:{max(2, value * 100):.0f}%;'
        f'background:{color}"></div></div><div class="num">{value:.2f}</div></div>'
    )


def stats(items: list[tuple[str, str, str]]) -> str:
    """Bandeau de chiffres clés : [(libellé, valeur, précision), ...]."""
    cells = "".join(
        f'<div class="dm-stat"><div class="dm-label">{escape(label)}</div><div class="v">{escape(v)}</div>'
        f'<div class="x">{escape(x)}</div></div>'
        for label, v, x in items
    )
    return f'<div class="dm-stats" style="grid-template-columns:repeat({len(items)},1fr)">{cells}</div>'


def steps(items: list[dict], live_index: int | None = None) -> str:
    """Frise « parcours de l'IA » : un cercle par étape (✓, !, ×, ou son numéro), puis son résultat."""
    mark = {"ok": "✓", "warn": "!", "bad": "×"}
    cells = []
    for i, s in enumerate(items):
        live = " live" if live_index == i else ""
        color = ACCENT if live else LEVEL_COLORS[s["state"]]
        cells.append(
            f'<div class="dm-step{live}"><div class="c" style="background:{color}">{mark.get(s["state"], i + 1)}</div>'
            f'<div class="h">{escape(s["title"])}</div><div class="d">{escape(s["detail"])}</div></div>'
        )
    return f'<div class="dm-steps">{"".join(cells)}</div>'
