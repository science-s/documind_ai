"""Tests de l'étape 10 : les routes de l'intégration n8n.

On réutilise le client de test et la fausse analyse de l'étape 8 (base SQLite temporaire,
IA remplacée) ; on règle la clé d'API et le compte propriétaire pour chaque test.
"""

from dataclasses import replace

import pytest
from test_etape8 import (
    PDF,
    _register,
)  # les fixtures client et fausse_analyse sont dans conftest.py

from app.api import integrations

CLE = "cle-de-test-n8n"


@pytest.fixture
def n8n(monkeypatch):
    monkeypatch.setattr(
        integrations,
        "settings",
        replace(
            integrations.settings, n8n_api_key=CLE, n8n_owner_email="salma@exemple.ma"
        ),
    )


def _send(client, key=CLE, data=PDF, name="scan_bureau.pdf"):
    headers = {"X-API-Key": key} if key else {}
    return client.post(
        "/api/integrations/n8n/documents",
        headers=headers,
        files={"file": (name, data, "application/pdf")},
    )


def test_integration_desactivee_sans_cle(client, monkeypatch):
    # Le test fixe lui-même la situation (pas de clé) : il ne dépend pas du .env de la machine
    monkeypatch.setattr(
        integrations, "settings", replace(integrations.settings, n8n_api_key="")
    )
    assert _send(client).status_code == 503


def test_cle_absente_ou_fausse_refusee(client, n8n):
    assert _send(client, key=None).status_code == 401
    assert _send(client, key="mauvaise-cle").status_code == 401


def test_compte_proprietaire_inexistant(client, n8n):
    r = _send(client)  # aucun compte salma@exemple.ma créé
    assert r.status_code == 503 and "N8N_OWNER_EMAIL" in r.json()["detail"]


def test_analyse_synchrone_puis_doublon(client, n8n, fausse_analyse):
    _register(client)
    r = _send(client)
    assert r.status_code == 200
    body = r.json()
    assert (
        body["statut"] == "a_verifier"
        and body["a_verifier"] is True
        and body["doublon"] is False
    )
    assert body["champs"]["numero_facture"] == "INV-2024-1688" and body[
        "lien"
    ].endswith("/verification")
    again = _send(client, name="copie.pdf").json()
    assert again["doublon"] is True and again["document_id"] == body["document_id"]


def test_fichier_refuse(client, n8n):
    _register(client)
    assert _send(client, data=b"MZ programme").status_code == 415


def test_rapport_du_jour(client, n8n, fausse_analyse):
    _register(client)
    _send(client)
    r = client.get("/api/integrations/n8n/report", headers={"X-API-Key": CLE}).json()
    assert r["documents_du_jour"] == 1 and r["du_jour_par_statut"] == {"a_verifier": 1}
    assert r["a_verifier_en_attente"] == 1 and r["total_documents"] == 1
    assert client.get("/api/integrations/n8n/report").status_code == 401
