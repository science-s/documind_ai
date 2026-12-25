"""Tests de l'étape 9 : l'interface Streamlit.

1. Le client de l'API, testé SANS serveur : httpx.MockTransport simule les réponses de l'API.
2. L'application elle-même, avec AppTest (outil de test officiel de Streamlit) : on « exécute »
   l'écran comme le ferait un navigateur et on vérifie ce qui s'affiche.
"""

import sys
from pathlib import Path

import httpx
import pytest

FRONT = Path(__file__).resolve().parent.parent / "frontend" / "app"
sys.path.insert(0, str(FRONT))

from api_client import ApiClient, ApiError  # noqa: E402


def _client(handler, token=None):
    return ApiClient(
        token=token, base_url="http://api.test", transport=httpx.MockTransport(handler)
    )


def test_login_garde_le_jeton_et_l_envoie_ensuite():
    seen = {}

    def handler(request: httpx.Request):
        if request.url.path == "/api/auth/login":
            assert (
                b"username=salma%40exemple.ma" in request.content
            )  # formulaire OAuth2
            return httpx.Response(
                200, json={"access_token": "JETON", "token_type": "bearer"}
            )
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"email": "salma@exemple.ma"})

    c = _client(handler)
    assert c.login("salma@exemple.ma", "motdepasse123") == "JETON"
    c.me()
    assert seen["auth"] == "Bearer JETON"


@pytest.mark.parametrize(
    "status, body, attendu",
    [
        (
            401,
            {"detail": "Email ou mot de passe incorrect."},
            "Email ou mot de passe incorrect.",
        ),
        (
            409,
            {
                "detail": {
                    "message": "Ce document a déjà été importé.",
                    "document_id": "abc",
                }
            },
            "Ce document a déjà été importé.",
        ),
        (
            422,
            {"detail": [{"loc": ["body", "password"], "msg": "trop court"}]},
            "password : trop court",
        ),
    ],
)
def test_messages_d_erreur_lisibles(status, body, attendu):
    c = _client(lambda request: httpx.Response(status, json=body))
    with pytest.raises(ApiError) as err:
        c.me()
    assert err.value.status == status and err.value.message == attendu


def test_doublon_garde_l_identifiant_du_document():
    c = _client(
        lambda r: httpx.Response(
            409, json={"detail": {"message": "déjà importé", "document_id": "abc"}}
        )
    )
    with pytest.raises(ApiError) as err:
        c.upload("f.pdf", b"%PDF-", "application/pdf")
    assert err.value.payload["document_id"] == "abc"


def test_api_injoignable():
    def handler(request):
        raise httpx.ConnectError("refusé")

    with pytest.raises(ApiError) as err:
        _client(handler).health()
    assert err.value.status == 0 and "uvicorn" in err.value.message


def test_ecran_de_connexion_s_affiche_sans_erreur():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(FRONT / "streamlit_app.py"), default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value == "DocuSense"
    assert [t.label for t in at.tabs] == ["Se connecter", "Créer un compte"]


# ----------------------------------------------------------------------------- 9.2 importer
class FauxClient:
    """Simule l'API : chaque document reste « en_cours » pendant quelques interrogations."""

    def __init__(self, tours):
        self.tours = dict(tours)

    def get_document(self, doc_id):
        self.tours[doc_id] -= 1
        statut = "en_cours" if self.tours[doc_id] > 0 else "traite"
        return {"id": doc_id, "status": statut}


def test_attente_jusqu_a_la_fin_de_l_analyse():
    from views.import_page import wait_until_done

    avancement = []
    res = wait_until_done(
        FauxClient({"a": 1, "b": 3}),
        ["a", "b"],
        sleep=lambda s: None,
        on_progress=lambda n, t: avancement.append(n),
    )
    assert res["a"]["status"] == res["b"]["status"] == "traite"
    assert avancement == [1, 1, 2]  # a fini au 1er tour, b au 3e


def test_attente_limitee_dans_le_temps():
    from views.import_page import wait_until_done

    res = wait_until_done(
        FauxClient({"a": 10**6}), ["a"], timeout=0, sleep=lambda s: None
    )
    assert (
        res["a"]["status"] == "en_cours"
    )  # on rend la main, l'analyse continue sur le serveur


def test_libelles():
    import ui

    assert (
        ui.status_label("a_verifier") == "À vérifier"
        and ui.confidence_text(None) == "—"
    )


# ----------------------------------------------------------------------------- 9.3 vérification
def test_couleurs_de_confiance():
    import ui

    assert ui.confidence_badge(0.9, []) == "ok"
    assert ui.confidence_badge(0.7, []) == "warn"  # LLM : à regarder
    assert ui.confidence_badge(0.95, ["calcule"]) == "warn"  # alerte légère
    assert ui.confidence_badge(0.95, ["incoherence_montants"]) == "bad"  # alerte grave
    assert ui.confidence_badge(0.5, []) == "bad"


def test_seuls_les_champs_modifies_sont_envoyes():
    import ui

    champs = [
        {"name": "total_ttc", "value": 32918.02},
        {"name": "numero_facture", "value": "INV-1"},
        {"name": "client", "value": None},
    ]
    saisis = {"total_ttc": "32918.02", "numero_facture": "INV-2 ", "client": ""}
    assert ui.changed_fields(champs, saisis) == {"numero_facture": "INV-2"}


def test_apercu_d_un_pdf_converti_en_image():
    import pymupdf
    from views.verification import preview_image

    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Facture test")
    image = preview_image(pdf.tobytes(), "application/pdf")
    assert image and image.startswith(b"\x89PNG")  # la 1re page devient une image PNG
    assert preview_image(b"abc", "image/png") == b"abc"


# ----------------------------------------------------------------------------- 9.4 historique
def test_lignes_de_l_historique_et_recherche():
    import ui

    docs = [
        {
            "id": "1",
            "filename": "facture_A.pdf",
            "status": "a_verifier",
            "category": "facture",
            "overall_confidence": 0.69,
            "created_at": "2026-12-13T21:08:58Z",
        },
        {
            "id": "2",
            "filename": "attestation.png",
            "status": "valide",
            "category": "attestation",
            "overall_confidence": 0.82,
            "created_at": "2026-12-13T21:10:00Z",
        },
    ]
    lignes = ui.history_rows(docs, search="FACT")
    assert (
        len(lignes) == 1
        and lignes[0]["Statut"] == "À vérifier"
        and lignes[0]["Catégorie"] == "Facture / reçu"
    )
    assert len(ui.history_rows(docs)) == 2
    assert (
        ui.format_date(None) == "—"
        and ui.format_date("2026-12-13T21:08:58Z").count("/") == 2
    )


# ----------------------------------------------------------------------------- 9.5 tableau de bord
def test_indicateurs_du_tableau_de_bord():
    import ui

    stats = {
        "documents": 5,
        "par_statut": {"valide": 3, "a_verifier": 2},
        "par_categorie": {},
        "valides": 3,
        "valides_sans_correction": 2,
        "corrections_par_champ": {},
        "corrections_par_source": {},
        "champs_verifies": 21,
        "taux_correction": 1 / 21,
        "confiance_moyenne": 0.79,
    }
    k = ui.dashboard_kpis(stats)
    assert k["a_verifier"] == 2 and ui.percent(k["sans_correction"]) == "66,7 %"
    assert ui.percent(k["taux_correction"]) == "4,8 %"
    assert (
        ui.dashboard_kpis({**stats, "valides": 0})["sans_correction"] is None
    )  # pas de division par zéro


# ----------------------------------------------------------------------------- design (étape 11)
def test_niveaux_de_confiance_en_couleur():
    import ui

    assert [ui.confidence_level(v) for v in (0.9, 0.7, 0.4, None)] == [
        "ok",
        "warn",
        "bad",
        "neutral",
    ]


def test_parcours_de_l_ia_explique_la_decision():
    import ui

    doc = {
        "text_source": "ocr",
        "ocr_confidence": 0.92,
        "category": "facture",
        "classification_confidence": 0.99,
        "status": "a_verifier",
        "overall_confidence": 0.6,
        "fields": [
            {"value": "Marjane", "source": "llm", "flags": []},
            {"value": 6.5, "source": "rules", "flags": ["incoherence_montants"]},
            {"value": None, "source": "none", "flags": []},
        ],
    }
    steps = ui.pipeline_steps(doc)
    assert [s["title"] for s in steps] == [
        "Lecture",
        "Classification",
        "Extraction",
        "Contrôles",
        "Décision",
    ]
    assert (
        steps[2]["detail"] == "2/3 champs · 1 règles, 1 llm"
        and steps[2]["state"] == "warn"
    )
    assert steps[3]["state"] == "bad"  # alerte grave : HT + TVA ≠ TTC
    assert steps[4]["state"] == "warn"


def test_noms_de_fichiers_echappes_dans_le_html():
    """Un nom de fichier piégé ne doit jamais devenir du code dans la page."""
    import theme

    out = theme.badge("<script>alert(1)</script>.pdf", "#2F6FB3")
    assert "<script>" not in out and "&lt;script&gt;" in out
