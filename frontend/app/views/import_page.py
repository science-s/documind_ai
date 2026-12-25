"""Écran « Importer » (étape 9.2) : déposer des fichiers et suivre leur analyse en direct.

1. on envoie chaque fichier à l'API (POST /api/documents) : elle répond tout de suite (202) ;
2. l'analyse continue sur le serveur, en tâche de fond ;
3. l'écran interroge l'API toutes les 2 secondes (GET /api/documents/{id}) jusqu'à ce que
   le statut ne soit plus « en_cours » : c'est le « polling ».
"""

import time

import state
import streamlit as st
import theme
import ui
from api_client import ApiError

MAX_WAIT_S = 240  # au-delà, on arrête d'attendre (l'analyse continue sur le serveur)


def wait_until_done(
    client,
    document_ids: list[str],
    timeout: float = MAX_WAIT_S,
    interval: float = 2.0,
    on_progress=None,
    sleep=time.sleep,
) -> dict[str, dict]:
    """Interroge l'API jusqu'à ce que chaque document ait fini son analyse (ou délai dépassé).

    Renvoie {id: dernier état connu}. `on_progress(fini, total)` permet d'afficher l'avancement.
    """
    results, pending = {}, list(document_ids)
    start = time.monotonic()
    while pending:
        for doc_id in list(pending):
            doc = client.get_document(doc_id)
            results[doc_id] = doc
            if doc["status"] != "en_cours":
                pending.remove(doc_id)
        if on_progress:
            on_progress(len(document_ids) - len(pending), len(document_ids))
        if not pending or time.monotonic() - start > timeout:
            break
        sleep(interval)
    return results


def _send(client, files) -> tuple[list[str], list[dict]]:
    """Envoie les fichiers. Renvoie (ids à suivre, lignes de compte rendu pour les refus et doublons)."""
    to_follow, report = [], []
    for f in files:
        try:
            doc = client.upload(
                f.name, f.getvalue(), f.type or "application/octet-stream"
            )
            to_follow.append(doc["id"])
        except ApiError as exc:
            row = {
                "fichier": f.name,
                "statut": "Refusé",
                "détail": exc.message,
                "id": None,
            }
            if exc.status == 409 and isinstance(
                exc.payload, dict
            ):  # doublon : on peut l'ouvrir
                row.update(statut="Déjà importé", id=exc.payload.get("document_id"))
            report.append(row)
    return to_follow, report


def render() -> None:
    theme.page_header(
        "Importer des documents",
        "Factures, reçus, attestations et formulaires — PDF, PNG ou JPEG, 10 Mo maximum par fichier.",
    )

    files = st.file_uploader(
        "Déposez un ou plusieurs fichiers",
        type=["pdf", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )
    if st.button(
        "Analyser", type="primary", icon=":material/play_arrow:", disabled=not files
    ):
        client = state.client()
        try:
            ids, report = _send(client, files)
            if ids:
                frise = st.empty()  # la frise s'anime pendant que le serveur travaille
                bar = st.progress(0.0, text="Analyse en cours…")
                tick = {"i": 0}

                def progress(n, t):
                    frise.markdown(
                        theme.steps(ui.WAITING_STEPS, live_index=tick["i"] % 5),
                        unsafe_allow_html=True,
                    )
                    tick["i"] += 1
                    bar.progress(n / t, text=f"{n} / {t} document(s) analysé(s)")

                progress(0, len(ids))
                done = wait_until_done(client, ids, on_progress=progress)
                frise.empty()
                bar.empty()
                for doc in done.values():
                    report.append(
                        {
                            "fichier": doc["filename"],
                            "statut": ui.status_label(doc["status"]),
                            "status": doc["status"],
                            "category": doc["category"],
                            "confiance": doc["overall_confidence"],
                            "détail": doc.get("error_message") or "",
                            "id": doc["id"],
                        }
                    )
            st.session_state["last_import"] = report
        except ApiError as exc:
            st.error(exc.message)

    report = st.session_state.get("last_import")
    if report:
        st.subheader("Résultat du dernier import")
        for i, row in enumerate(report):
            c1, c2 = st.columns([6, 1], vertical_alignment="center")
            if "status" in row:  # document analysé
                right = (
                    f'<div class="dm-row">{theme.category_badge(row["category"])} {theme.status_badge(row["status"])}'
                    f'<div style="width:170px;margin-left:.6rem">{theme.confidence_bar(row["confiance"])}</div></div>'
                )
            else:  # refusé ou doublon
                right = f'<div class="dm-row">{theme.badge(row["statut"], theme.LEVEL_COLORS["neutral"])}</div>'
            detail = (
                f'<div class="dm-muted" style="margin-top:.3rem">{theme.escape(row["détail"])}</div>'
                if row.get("détail")
                else ""
            )
            c1.markdown(
                f'<div class="dm-card"><div class="dm-row" style="justify-content:space-between">'
                f'<div class="dm-file">{theme.escape(row["fichier"])}</div>{right}</div>{detail}</div>',
                unsafe_allow_html=True,
            )
            if row["id"] and c2.button(
                "Ouvrir", key=f"open_{i}_{row['id']}", width="stretch"
            ):
                state.open_document(row["id"])
        st.caption(
            "Les documents « À vérifier » attendent votre relecture dans l'écran Vérification."
        )
