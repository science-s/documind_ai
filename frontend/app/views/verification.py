"""Écran « Vérification » (étape 9.3) : le document à gauche, ses champs à droite.

C'est l'écran où l'humain contrôle le travail de l'IA :
- chaque champ montre sa valeur, sa SOURCE (règles, LLM, calcul) et sa CONFIANCE, avec une
  couleur : 🟢 sûr, 🟠 à regarder, 🔴 à vérifier (confiance faible ou alerte) ;
- l'utilisateur corrige directement dans les cases, puis clique sur « Valider » ;
- seuls les champs MODIFIÉS sont envoyés à l'API, qui les normalise et enregistre une ligne
  « corrections » par champ changé (étape 8.4).
"""
import streamlit as st

import state
import ui
from api_client import ApiError


def preview_image(data: bytes, mime_type: str) -> bytes | None:
    """Image à afficher : l'image elle-même, ou la 1re page d'un PDF convertie en image (PyMuPDF)."""
    if mime_type.startswith("image/"):
        return data
    if "pdf" in mime_type:
        try:
            import pymupdf
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                return pdf[0].get_pixmap(dpi=110).tobytes("png")
        except Exception:
            return None
    return None


def _choose_document(client) -> str | None:
    """Le document ouvert (depuis Importer ou Historique), sinon une liste à choisir."""
    try:
        docs = client.list_documents()
    except ApiError as exc:
        st.error(exc.message)
        return None
    if not docs:
        st.info("Aucun document pour l'instant : commencez par l'écran **Importer**.")
        return None
    order = {"a_verifier": 0, "erreur": 1, "en_cours": 2, "traite": 3, "valide": 4}
    docs.sort(key=lambda d: order.get(d["status"], 9))             # « à vérifier » en premier
    to_check = sum(d["status"] == "a_verifier" for d in docs)
    st.caption(f"{to_check} document(s) à vérifier sur {len(docs)}.")
    ids = [d["id"] for d in docs]
    current = st.session_state.get("selected_doc")
    index = ids.index(current) if current in ids else 0
    names = {d["id"]: f"{ui.status_label(d['status'])} — {d['filename']}" for d in docs}
    chosen = st.selectbox("Document", ids, index=index, format_func=names.get)
    st.session_state["selected_doc"] = chosen
    return chosen


def _header(doc: dict) -> None:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Statut", ui.status_label(doc["status"]))
    c2.metric("Catégorie", ui.category_label(doc["category"]), help=f"Sous-type : {doc.get('subtype') or '—'}")
    c3.metric("Confiance globale", ui.confidence_text(doc["overall_confidence"]))
    lecture = "Texte natif" if doc.get("text_source") == "native" else f"OCR ({ui.confidence_text(doc.get('ocr_confidence'))})"
    c4.metric("Lecture", lecture)
    for warning in doc.get("warnings", []):
        st.warning(warning)
    if doc.get("error_message"):
        st.error(doc["error_message"])


def _fields_form(client, doc: dict) -> None:
    fields = doc["fields"]
    if doc["category"] == "autre":
        st.info("Document **non reconnu** : aucune donnée à extraire. Vérifiez qu'il ne s'agit pas d'une "
                "facture, d'une attestation ou d'un formulaire, puis confirmez.")
    validated = doc.get("version") == "validated"
    if validated:
        st.caption("✅ Champs vérifiés par un humain — la source et la confiance d'origine restent affichées.")
    else:
        st.caption("🟢 sûr · 🟠 à regarder · 🔴 à vérifier — corrigez directement dans les cases.")
    typed = {}
    with st.form(f"fields_{doc['id']}"):
        for f in fields:
            badge = "✅" if validated else ui.confidence_badge(f["confidence"], f["flags"])
            typed[f["name"]] = st.text_input(f"{badge} {f['label']}", value=ui.value_to_text(f["value"]),
                                             key=f"{doc['id']}_{f['name']}")
            origin = "Vérifié · source d'origine" if validated and f["source"] != "humain" else "Source"
            details = f"{origin} : {ui.SOURCE_LABELS.get(f['source'], f['source'])} · confiance {f['confidence']:.2f}"
            if f["flags"]:
                details += " · ⚠️ " + ", ".join(ui.FLAG_LABELS.get(x, x) for x in f["flags"])
            st.caption(details)
        label = "Valider à nouveau" if doc["status"] == "valide" else "✅ Valider"
        submitted = st.form_submit_button(label, type="primary")
    if submitted:
        changes = ui.changed_fields(fields, typed)
        try:
            result = client.validate(doc["id"], changes)
            new = len(result["corrections"]) - len(doc["corrections"])
            st.session_state["flash"] = f"Document validé — {new} correction(s) enregistrée(s)."
            st.rerun()
        except ApiError as exc:
            st.error(exc.message)


def _actions(client, doc: dict) -> None:
    c1, c2 = st.columns(2)
    if doc["status"] not in ("valide", "en_cours") and c1.button("🔄 Relancer l'analyse", width="stretch"):
        try:
            client.reprocess(doc["id"])
            st.session_state["flash"] = "Analyse relancée : actualisez dans quelques secondes."
            st.rerun()
        except ApiError as exc:
            st.error(exc.message)
    with c2.popover("🗑️ Supprimer", width="stretch"):
        st.write("Supprimer définitivement ce document et son fichier ?")
        if st.button("Oui, supprimer", type="primary"):
            try:
                client.delete(doc["id"])
                st.session_state.pop("selected_doc", None)
                st.session_state["flash"] = "Document supprimé."
                st.rerun()
            except ApiError as exc:
                st.error(exc.message)


def render() -> None:
    st.title("Vérification")
    if msg := st.session_state.pop("flash", None):
        st.success(msg)
    client = state.client()
    doc_id = _choose_document(client)
    if doc_id is None:
        return
    try:
        doc = client.get_document(doc_id)
    except ApiError as exc:
        st.error(exc.message)
        return

    _header(doc)
    if doc["status"] == "en_cours":
        st.info("Analyse en cours sur le serveur…")
        if st.button("Actualiser"):
            st.rerun()
        return

    left, right = st.columns([1, 1], gap="large")
    with left:
        st.subheader(doc["filename"])
        try:
            data, mime = client.get_file(doc_id)
            image = preview_image(data, mime)
            if image:
                st.image(image, width="stretch")
            else:
                st.info("Aperçu indisponible pour ce fichier.")
        except ApiError as exc:
            st.error(exc.message)
        with st.expander("Texte lu (natif ou OCR)"):
            st.text(doc.get("ocr_text") or "")
    with right:
        st.subheader("Champs extraits" + (" — version validée" if doc.get("version") == "validated" else ""))
        _fields_form(client, doc)
        if doc["corrections"]:
            st.markdown("**Corrections enregistrées**")
            st.dataframe([{"champ": c["field_name"], "avant": c["old_value"], "après": c["new_value"],
                           "source corrigée": ui.SOURCE_LABELS.get(c["source"], c["source"])}
                          for c in doc["corrections"]], hide_index=True, width="stretch")
        _actions(client, doc)
