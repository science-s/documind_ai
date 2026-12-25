"""Tests de l'étape 6 : LLM, extraction hybride, garde-fous.

Ces tests n'utilisent PAS le vrai LLM : on remplace `chat_json` par une fausse fonction qui
renvoie une réponse choisie (technique du « monkeypatch »). Les tests restent rapides,
reproductibles, et passent même si Ollama est éteint.
"""

import pytest

from app.ai.classification import llm as llm_classif
from app.ai.extraction import llm as llm_extr
from app.ai.extraction.hybrid import HybridExtractor
from app.ai.extraction.llm import LLMExtractor, json_schema_for
from app.ai.extraction.validators import is_valid_identifier, validate
from app.ai.llm_client import LLMUnavailable
from app.schemas.fields import get_specs

# Facture au libellé inconnu des règles (comme le gabarit 3)
FACTURE = """Souss Agro SARL
FACTURE COMMERCIALE
Réf. facture : INV-2024-1688
Émise le 07.12.2024
Client : Maghreb Logistique SA
Total hors taxes : 27 431,68 DH
Montant TVA : 5 486,34 DH
Montant TTC : 32 918,02 DH"""


def faux_llm(reponse):
    """Fabrique une fausse fonction chat_json qui renvoie toujours `reponse`."""

    def _chat_json(system, user, schema, model=None):
        return {k: reponse.get(k) for k in schema["properties"]}

    return _chat_json


def test_schema_json_autorise_null_et_liste_fermee():
    schema = json_schema_for(get_specs("attestation", "stage"))
    assert schema["properties"]["date_delivrance"]["type"] == ["string", "null"]
    assert None in schema["properties"]["type_attestation"]["enum"]


def test_llm_normalise_ses_reponses(monkeypatch):
    monkeypatch.setattr(
        llm_extr,
        "chat_json",
        faux_llm(
            {
                "numero_facture": "INV-2024-1688",
                "date": "7 décembre 2024",
                "total_ttc": "32 918,02",
            }
        ),
    )
    v = LLMExtractor().extract(FACTURE, "facture").values()
    assert v["numero_facture"] == "INV-2024-1688"
    assert v["date"] == "2024-12-07"  # normalisé comme à l'étape 1
    assert v["total_ttc"] == 32918.02


def test_hybride_complete_le_libelle_inconnu(monkeypatch):
    monkeypatch.setattr(
        llm_extr,
        "chat_json",
        faux_llm(
            {
                "numero_facture": "INV-2024-1688",
                "fournisseur": "Souss Agro SARL",
                "client": "Maghreb Logistique SA",
            }
        ),
    )
    res = HybridExtractor().extract(FACTURE, "facture")
    assert res.fields["numero_facture"].value == "INV-2024-1688"
    assert (
        res.fields["numero_facture"].source == "llm"
    )  # trouvé par le LLM, pas par les règles


def test_hybride_garde_les_regles_pour_les_montants(monkeypatch):
    monkeypatch.setattr(
        llm_extr, "chat_json", faux_llm({"total_ttc": 99999.0, "tva": 1.0})
    )
    res = HybridExtractor().extract(FACTURE, "facture")
    assert (
        res.fields["total_ttc"].value == 32918.02
        and res.fields["total_ttc"].source == "rules"
    )


def test_hybride_sans_ollama_garde_les_regles(monkeypatch):
    def panne(*a, **k):
        raise LLMUnavailable("Ollama éteint")

    monkeypatch.setattr(llm_extr, "chat_json", panne)
    res = HybridExtractor().extract(FACTURE, "facture")
    assert res.fields["total_ttc"].value == 32918.02
    assert any("LLM indisponible" in w for w in res.warnings)


def test_invention_du_llm_signalee(monkeypatch):
    monkeypatch.setattr(
        llm_extr, "chat_json", faux_llm({"fournisseur": "Atlas Digital SARL"})
    )  # absent du texte
    res = validate(LLMExtractor().extract(FACTURE, "facture"), FACTURE)
    fv = res.fields["fournisseur"]
    assert "non_trouve_dans_texte" in fv.flags and fv.confidence == pytest.approx(0.35)


def test_reecriture_du_numero_detectee(monkeypatch):
    """Le cas observé avec Ollama : « INV-2024-1688 » rendu « INV20241688 »."""
    monkeypatch.setattr(
        llm_extr, "chat_json", faux_llm({"numero_facture": "INV20241688"})
    )
    res = LLMExtractor().extract(FACTURE, "facture")
    assert (
        res.values()["numero_facture"] == "INV20241688"
    )  # le LLM l'a réécrit : ce sera compté faux


def test_classification_llm(monkeypatch):
    monkeypatch.setattr(
        llm_classif,
        "chat_json",
        lambda *a, **k: {"category": "facture", "confidence": 0.9},
    )
    res = llm_classif.LLMClassifier().classify(FACTURE)
    assert res.category == "facture" and res.confidence == 0.9


def test_hybride_ne_remplace_pas_une_regle_sure(monkeypatch):
    """Leçon de l'expérience 3 : le client est trouvé derrière « Client : » (confiance 0,9),
    le LLM ne doit pas le remplacer ; le fournisseur, trouvé en repli (0,5), peut l'être.
    """
    monkeypatch.setattr(
        llm_extr,
        "chat_json",
        faux_llm(
            {
                "client": "Autre Client SA",
                "fournisseur": "Souss Agro SARL",
                "numero_facture": "INV-2024-1688",
            }
        ),
    )
    res = HybridExtractor().extract(FACTURE, "facture")
    assert (
        res.fields["client"].value == "Maghreb Logistique SA"
        and res.fields["client"].source == "rules"
    )
    assert res.fields["fournisseur"].source == "llm"


def test_null_ecrit_en_toutes_lettres(monkeypatch):
    """Constaté en validation : le LLM répond parfois la chaîne "null" au lieu de null."""
    monkeypatch.setattr(
        llm_extr, "chat_json", faux_llm({"numero_facture": "null", "client": "N/A"})
    )
    v = LLMExtractor().extract(FACTURE, "facture").values()
    assert v["numero_facture"] is None and v["client"] is None


def test_consignes_par_champ_dans_le_prompt():
    from app.ai.extraction.llm import build_prompt

    prompt = build_prompt("texte", get_specs("attestation", "travail"), "travail")
    assert "sans civilité" in prompt and "jamais un numéro de CIN" in prompt


def test_identifiants_valides_conserves():
    for ref in (
        "INV-2024-1688",
        "FA-2026-0042",
        "ATT/2026/123",
        "RH/2025/465",
        "M12345",
    ):
        assert is_valid_identifier(ref), ref


def test_identifiant_refuse_si_date_ou_sans_chiffre():
    """Cas observés sur le jeu de VALIDATION (pas sur le test)."""
    for faux in ("26 février 2026", "N°", "22/05/2026-4/06/2026-1505/2026"):
        assert not is_valid_identifier(faux), faux


def test_reference_inventee_refusee(monkeypatch):
    monkeypatch.setattr(
        llm_extr, "chat_json", faux_llm({"numero_facture": "14/11/2026"})
    )
    res = validate(LLMExtractor().extract(FACTURE, "facture"), FACTURE)
    fv = res.fields["numero_facture"]
    assert fv.value is None and "identifiant_refuse" in fv.flags
    assert "obligatoire_manquant" in fv.flags  # le champ est obligatoire : à vérifier
    assert any(
        "14/11/2026" in w for w in res.warnings
    )  # la valeur refusée reste visible
