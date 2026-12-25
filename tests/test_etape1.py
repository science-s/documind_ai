"""Tests de l'étape 1 : définition des champs et normalisation.

Lancer depuis la racine du projet :  python -m pytest tests -v
"""

import pytest

from app.ai.extraction.normalize import (
    canonical,
    detect_currency,
    normalize_amount,
    normalize_date,
    normalize_ice,
    normalize_value,
)
from app.schemas.fields import CATEGORIES, get_specs


# ----------------------------------------------------------------- définition des champs
def test_quatre_categories_dont_autre():
    assert CATEGORIES == ["facture", "attestation", "formulaire", "autre"]


def test_recu_a_moins_de_champs_que_facture():
    facture = {s.name for s in get_specs("facture", "facture")}
    recu = {s.name for s in get_specs("facture", "recu")}
    assert "numero_facture" in facture and "numero_facture" not in recu
    assert recu == {"marchand", "date", "total_ttc", "devise"}


def test_autre_na_aucun_champ():
    assert get_specs("autre") == []


def test_categorie_inconnue_refusee():
    with pytest.raises(ValueError):
        get_specs("contrat")


# ----------------------------------------------------------------- dates
@pytest.mark.parametrize(
    "brut, attendu",
    [
        ("14/11/2026", "2026-11-14"),
        ("14-11-2026", "2026-11-14"),
        ("14.11.2026", "2026-11-14"),
        ("2026-11-14", "2026-11-14"),
        ("14 novembre 2026", "2026-11-14"),
        ("1er mars 2025", "2025-03-01"),
        ("3 février 2026", "2026-02-03"),
        ("Fait à Rabat, le 05/01/26", "2026-01-05"),
        ("31/02/2026", None),  # date impossible
        ("pas de date ici", None),
    ],
)
def test_dates(brut, attendu):
    assert normalize_date(brut) == attendu


# ----------------------------------------------------------------- montants
@pytest.mark.parametrize(
    "brut, attendu",
    [
        ("1 234,56", 1234.56),  # style français
        ("1.234,56", 1234.56),  # style français avec points
        ("1,234.56", 1234.56),  # style anglais
        ("1234.5 DH", 1234.5),
        ("3 600,00 MAD", 3600.0),
        ("72,99", 72.99),
        ("12 000", 12000.0),
        (1500, 1500.0),
        ("aucun montant", None),
    ],
)
def test_montants(brut, attendu):
    assert normalize_amount(brut) == attendu


def test_devises():
    assert detect_currency("Total : 300 DH") == "MAD"
    assert detect_currency("Total 12,00 Dhs") == "MAD"
    assert detect_currency("Montant 12,00 €") == "EUR"
    assert detect_currency("sans devise") is None


def test_ice_15_chiffres():
    assert normalize_ice("001 234 567 000 089") == "001234567000089"
    assert normalize_ice("12345") is None


def test_normalize_value_selon_le_type():
    assert normalize_value("date", "14 novembre 2026") == "2026-11-14"
    assert normalize_value("amount", "3 600,00") == 3600.0
    assert normalize_value("enum", "Scolarité") == "scolarite"
    assert normalize_value("text", "  Atlas   Digital  SARL : ") == "Atlas Digital SARL"


def test_comparaison_ignore_casse_accents_espaces():
    assert canonical("  Hiba  ALAOUI ") == canonical("hiba alaoui")
    assert canonical("Génie Électrique") == canonical("genie electrique")
