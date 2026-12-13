"""Écran « Importer » (étape 9.2) : déposer des fichiers et suivre leur analyse en direct.

1. on envoie chaque fichier à l'API (POST /api/documents) : elle répond tout de suite (202) ;
2. l'analyse continue sur le serveur, en tâche de fond ;
3. l'écran interroge l'API toutes les 2 secondes (GET /api/documents/{id}) jusqu'à ce que
   le statut ne soit plus « en_cours » : c'est le « polling ».
"""
import time

import streamlit as st

import state
import ui
from api_client import ApiError

MAX_WAIT_S = 240     # au-delà, on arrête d'attendre (l'analyse continue sur le serveur)


def wait_until_done(client, document_ids: list[str], timeout: float = MAX_WAIT_S, interval: float = 2.0,
                    on_progress=None, sleep=time.sleep) -> dict[str, dict]:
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
            doc = client.upload(f.name, f.getvalue(), f.type or "application/octet-stream")
            to_follow.append(doc["id"])
        except ApiError as exc:
            row = {"fichier": f.name, "statut": "⚠️ Refusé", "détail": exc.message, "id": None}
            if exc.status == 409 and isinstance(exc.payload, dict):          # doublon : on peut l'ouvrir
                row.update(statut="♻️ Déjà importé", id=exc.payload.get("document_id"))
            report.append(row)
    return to_follow, report


def render() -> None:
    st.title("Importer des documents")
    st.caption("Factures, reçus, attestations, formulaires — PDF, PNG ou JPEG, 10 Mo maximum par fichier.")

    files = st.file_uploader("Déposez un ou plusieurs fichiers", type=["pdf", "png", "jpg", "jpeg"],
                             accept_multiple_files=True)
    if st.button("Analyser", type="primary", disabled=not files):
        client = state.client()
        try:
            ids, report = _send(client, files)
            if ids:
                bar = st.progress(0.0, text="Analyse en cours…")
                with st.status(f"Analyse de {len(ids)} document(s) : lecture, classification, extraction…",
                               expanded=False) as box:
                    done = wait_until_done(client, ids, on_progress=lambda n, t: bar.progress(
                        n / t, text=f"{n} / {t} document(s) analysé(s)"))
                    box.update(label="Analyse terminée", state="complete")
                for doc in done.values():
                    report.append({"fichier": doc["filename"], "statut": ui.status_label(doc["status"]),
                                   "détail": f"{ui.category_label(doc['category'])} — confiance "
                                             f"{ui.confidence_text(doc['overall_confidence'])}"
                                             + (f" — {doc['error_message']}" if doc.get("error_message") else ""),
                                   "id": doc["id"]})
            st.session_state["last_import"] = report
        except ApiError as exc:
            st.error(exc.message)

    report = st.session_state.get("last_import")
    if report:
        st.subheader("Résultat du dernier import")
        for i, row in enumerate(report):
            c1, c2, c3, c4 = st.columns([3, 2, 5, 2])
            c1.write(row["fichier"])
            c2.write(row["statut"])
            c3.caption(row["détail"])
            if row["id"] and c4.button("Ouvrir", key=f"open_{i}_{row['id']}"):
                state.open_document(row["id"])
        st.info("Les documents « À vérifier » attendent votre relecture dans l'écran **Vérification**.")
