"""Tests de l'étape 8 : l'API FastAPI.

`TestClient` envoie de vraies requêtes HTTP à l'application, sans lancer de serveur.
La base est remplacée par une SQLite temporaire (dependency_overrides) : les tests ne
touchent jamais à la base PostgreSQL de développement.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.ai import llm_client
from app.api.deps import get_db, get_session_factory, get_storage_dir
from app.db.session import init_db, make_engine
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'api.db'}")
    init_db(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _get_test_db():
        db = TestSession()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_test_db
    app.dependency_overrides[get_session_factory] = lambda: TestSession     # tâches de fond
    app.dependency_overrides[get_storage_dir] = lambda: tmp_path / "stockage"
    monkeypatch.setattr(llm_client, "is_available", lambda: False)   # pas d'appel réel à Ollama
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


def test_health_repond(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body["composants"]) == {"base_de_donnees", "tesseract", "classifieur", "ollama"}
    assert body["composants"]["base_de_donnees"] == {"ok": True, "detail": "sqlite"}
    assert body["composants"]["ollama"]["ok"] is False
    assert body["status"] in ("degrade", "hors_service")       # Ollama « éteint » : pas « ok »


def test_documentation_generee(client):
    assert client.get("/openapi.json").json()["info"]["title"] == "DocuSense"
    assert client.get("/", follow_redirects=False).headers["location"] == "/docs"


# ----------------------------------------------------------------------------- 8.2 connexion
def _register(client, email="salma@exemple.ma", password="motdepasse123"):
    return client.post("/api/auth/register", json={"email": email, "password": password, "full_name": "Salma"})


def _login(client, email="salma@exemple.ma", password="motdepasse123"):
    return client.post("/api/auth/login", data={"username": email, "password": password})


def test_creer_un_compte(client):
    r = _register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "salma@exemple.ma" and body["is_admin"] is True   # premier compte
    assert "password" not in str(body)                       # jamais le mot de passe ni son hachage
    assert _register(client, "autre@exemple.ma").json()["is_admin"] is False


def test_compte_en_double_refuse(client):
    _register(client)
    assert _register(client).status_code == 409


def test_donnees_invalides_refusees(client):
    assert _register(client, password="court").status_code == 422        # moins de 8 caractères
    assert _register(client, email="pas-un-email").status_code == 422


def test_mot_de_passe_hache_en_base():
    from app.core import security
    h = security.hash_password("motdepasse123")
    assert h != "motdepasse123" and h.startswith("$2")                    # format bcrypt
    assert security.verify_password("motdepasse123", h) and not security.verify_password("autre", h)
    assert security.hash_password("motdepasse123") != h                   # sel aléatoire


def test_connexion_et_mon_compte(client):
    _register(client)
    r = _login(client)
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "salma@exemple.ma"


def test_mauvais_mot_de_passe_et_email_inconnu_meme_reponse(client):
    _register(client)
    a, b = _login(client, password="mauvais-mdp"), _login(client, email="inconnu@exemple.ma")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_sans_jeton_ou_jeton_falsifie_refuse(client):
    _register(client)
    token = _login(client).json()["access_token"]
    assert client.get("/api/auth/me").status_code == 401
    falsifie = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {falsifie}"}).status_code == 401


def test_jeton_expire_refuse():
    from datetime import datetime, timedelta, timezone

    import jwt

    from app.core import security
    expire = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                        security.SECRET_KEY, algorithm=security.ALGORITHM)
    assert security.decode_access_token(expire) is None



def test_premier_admin_meme_si_un_compte_demo_existe(client):
    from app.core import security  # noqa: F401
    _register(client, "demo@documind.local")                  # devient admin (aucun admin)
    assert _register(client, "salma2@exemple.ma").json()["is_admin"] is False


# ----------------------------------------------------------------------------- 8.3 documents
from app.ai.extraction.base import ExtractionResult, FieldValue  # noqa: E402
from app.services import pipeline  # noqa: E402

PDF = b"%PDF-1.4 facture de test"


def _auth(client, email="salma@exemple.ma"):
    _register(client, email)
    token = _login(client, email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def fausse_analyse(monkeypatch):
    """Remplace l'IA (OCR, classification, LLM) par une réponse fixe : on teste l'API, pas l'IA."""
    def _analyze(path, mime):
        res = ExtractionResult("facture", "facture", {          # ordre volontairement mélangé
            "total_ttc": FieldValue(3600.0, 1.0, "rules", []),
            "numero_facture": FieldValue("INV-2024-1688", 0.7, "llm"),
        }, warnings=["un avertissement"])
        return pipeline.Analysis(category="facture", subtype="facture", classification_confidence=0.99,
                                 text_source="ocr", text="texte lu", ocr_confidence=0.9, extraction=res,
                                 extractor_name="hybrid", overall_confidence=0.65, needs_review=True, seconds=0.1)
    monkeypatch.setattr(pipeline, "analyze_file", _analyze)


def _upload(client, headers, data=PDF, name="facture.pdf"):
    return client.post("/api/documents", headers=headers, files={"file": (name, data, "application/pdf")})


def test_import_puis_analyse_en_tache_de_fond(client, fausse_analyse):
    h = _auth(client)
    r = _upload(client, h)
    assert r.status_code == 202 and r.json()["status"] == "en_cours"   # réponse immédiate
    doc_id = r.json()["id"]
    d = client.get(f"/api/documents/{doc_id}", headers=h).json()         # la tâche de fond a tourné
    assert d["status"] == "a_verifier" and d["category"] == "facture" and d["version"] == "auto"
    champs = {f["name"]: f for f in d["fields"]}
    assert champs["numero_facture"]["value"] == "INV-2024-1688" and champs["numero_facture"]["source"] == "llm"
    assert champs["total_ttc"]["label"] == "Total TTC"                   # libellé tiré de fields.py
    assert [f["name"] for f in d["fields"]] == ["numero_facture", "total_ttc"]   # ordre de fields.py
    assert d["warnings"] == ["un avertissement"]


def test_import_sans_connexion_refuse(client):
    assert _upload(client, {}).status_code == 401


def test_doublon_409_avec_identifiant(client, fausse_analyse):
    h = _auth(client)
    doc_id = _upload(client, h).json()["id"]
    r = _upload(client, h, name="copie.pdf")
    assert r.status_code == 409 and r.json()["detail"]["document_id"] == doc_id


def test_type_refuse_415(client):
    h = _auth(client)
    assert _upload(client, h, data=b"MZ un programme", name="virus.pdf").status_code == 415


def test_historique_et_filtre(client, fausse_analyse):
    h = _auth(client)
    _upload(client, h)
    assert len(client.get("/api/documents", headers=h).json()) == 1
    assert client.get("/api/documents?status=traite", headers=h).json() == []
    assert len(client.get("/api/documents?status=a_verifier", headers=h).json()) == 1


def test_document_d_un_autre_utilisateur_404(client, fausse_analyse):
    h1 = _auth(client)
    doc_id = _upload(client, h1).json()["id"]
    h2 = _auth(client, "autre@exemple.ma")
    assert client.get(f"/api/documents/{doc_id}", headers=h2).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/file", headers=h2).status_code == 404
    assert client.get("/api/documents", headers=h2).json() == []
    assert client.get(f"/api/documents/{uuid.uuid4()}", headers=h1).status_code == 404   # inexistant : pareil


def test_fichier_d_origine(client, fausse_analyse):
    h = _auth(client)
    doc_id = _upload(client, h).json()["id"]
    r = client.get(f"/api/documents/{doc_id}/file", headers=h)
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")             # affiché, pas téléchargé



# ----------------------------------------------------------------------------- 8.4 valider, relancer, supprimer
def _doc(client):
    h = _auth(client)
    return h, _upload(client, h).json()["id"]


def test_valider_avec_une_correction(client, fausse_analyse):
    h, doc_id = _doc(client)
    r = client.post(f"/api/documents/{doc_id}/validate", headers=h,
                    json={"fields": {"numero_facture": "INV-2024-1689", "total_ttc": "3 600,00"}})
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "valide" and d["version"] == "validated" and d["needs_review"] is False
    champs = {f["name"]: f for f in d["fields"]}
    assert champs["numero_facture"]["value"] == "INV-2024-1689" and champs["numero_facture"]["source"] == "humain"
    assert champs["total_ttc"]["value"] == 3600.0                     # « 3 600,00 » normalisé, pas de correction
    assert [(c["field_name"], c["old_value"], c["new_value"], c["source"]) for c in d["corrections"]] == \
        [("numero_facture", "INV-2024-1688", "INV-2024-1689", "llm")]


def test_valeur_ou_champ_invalide_refuse(client, fausse_analyse):
    h, doc_id = _doc(client)
    assert client.post(f"/api/documents/{doc_id}/validate", headers=h,
                       json={"fields": {"champ_invente": "x"}}).status_code == 422
    assert client.post(f"/api/documents/{doc_id}/validate", headers=h,
                       json={"fields": {"total_ttc": "beaucoup"}}).status_code == 422


def test_relancer_puis_document_valide_non_relancable(client, fausse_analyse):
    h, doc_id = _doc(client)
    r = client.post(f"/api/documents/{doc_id}/reprocess", headers=h)
    assert r.status_code == 202 and r.json()["status"] == "en_cours"
    assert client.get(f"/api/documents/{doc_id}", headers=h).json()["status"] == "a_verifier"   # ré-analysé
    client.post(f"/api/documents/{doc_id}/validate", headers=h, json={"fields": {}})
    assert client.post(f"/api/documents/{doc_id}/reprocess", headers=h).status_code == 409


def test_supprimer_efface_la_ligne_et_le_fichier(client, fausse_analyse, tmp_path):
    h, doc_id = _doc(client)
    stock = tmp_path / "stockage"
    assert len(list(stock.iterdir())) == 1
    assert client.delete(f"/api/documents/{doc_id}", headers=h).status_code == 204
    assert client.get(f"/api/documents/{doc_id}", headers=h).status_code == 404
    assert list(stock.iterdir()) == []


def test_un_autre_utilisateur_ne_peut_ni_valider_ni_supprimer(client, fausse_analyse):
    h1, doc_id = _doc(client)
    h2 = _auth(client, "autre@exemple.ma")
    assert client.post(f"/api/documents/{doc_id}/validate", headers=h2, json={"fields": {}}).status_code == 404
    assert client.delete(f"/api/documents/{doc_id}", headers=h2).status_code == 404
    assert client.get(f"/api/documents/{doc_id}", headers=h1).status_code == 200      # toujours là


# ----------------------------------------------------------------------------- 8.5 statistiques et export
def test_statistiques_apres_validation(client, fausse_analyse):
    h, doc_id = _doc(client)
    client.post(f"/api/documents/{doc_id}/validate", headers=h, json={"fields": {"numero_facture": "FA-1"}})
    s = client.get("/api/stats", headers=h).json()
    assert s["documents"] == 1 and s["valides"] == 1 and s["valides_sans_correction"] == 0
    assert s["corrections_par_champ"] == {"numero_facture": 1} and s["corrections_par_source"] == {"llm": 1}
    assert s["champs_verifies"] == 2 and s["taux_correction"] == 0.5     # 1 champ corrigé sur 2


def test_export_csv_pour_excel(client, fausse_analyse):
    h, doc_id = _doc(client)
    r = client.get("/api/export?format=csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith("attachment")
    text = r.content.decode("utf-8")
    assert text.startswith("﻿")                                     # BOM : accents corrects dans Excel
    lignes = text.lstrip("﻿").strip().split("\r\n")
    entete, ligne = lignes[0].split(";"), lignes[1].split(";")
    assert "numero_facture" in entete and "total_ttc" in entete and "nom" not in entete   # champs présents seulement
    assert ligne[entete.index("total_ttc")] == "3600,00"                 # virgule décimale
    assert ligne[entete.index("numero_facture")] == "INV-2024-1688"


def test_export_protege_contre_les_formules(client, fausse_analyse):
    h, doc_id = _doc(client)
    client.post(f"/api/documents/{doc_id}/validate", headers=h,
                json={"fields": {"numero_facture": "=HYPERLINK(\"http://pirate\")"}})
    text = client.get("/api/export", headers=h).content.decode("utf-8")
    assert "'=HYPERLINK" in text                                         # reste du texte dans Excel


def test_export_json_et_isolement(client, fausse_analyse):
    h, doc_id = _doc(client)
    data = client.get("/api/export?format=json", headers=h).json()
    assert len(data) == 1 and data[0]["champs"]["total_ttc"] == 3600.0   # nombres conservés en JSON
    h2 = _auth(client, "autre@exemple.ma")
    assert client.get("/api/export?format=json", headers=h2).json() == []
    assert client.get("/api/export?format=xls", headers=h).status_code == 422


def test_export_par_type(client, fausse_analyse):
    h, doc_id = _doc(client)                                             # une facture
    r = client.get("/api/export?format=json&category=facture", headers=h)
    assert len(r.json()) == 1 and "export_facture_" in r.headers["content-disposition"]
    assert client.get("/api/export?format=json&category=formulaire", headers=h).json() == []
    tous = client.get("/api/export?format=json", headers=h)
    assert len(tous.json()) == 1 and "export_tous_" in tous.headers["content-disposition"]
    assert client.get("/api/export?category=inconnu", headers=h).status_code == 422
