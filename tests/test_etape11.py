"""Étape 11 : outils de l'évaluation sur documents réels (sans réseau, sans OCR, sans LLM)."""

import json
from pathlib import Path

from app.ai.extraction.base import ExtractionResult, FieldValue
from app.services.pipeline import decide_review
from experiments import real_data
from experiments.eval_real import approx_match, comparable, word_recall
from experiments.real_data import RVL_TO_CATEGORY, _gt_amount, _gt_date, _reading_order

ROOT = Path(__file__).resolve().parent.parent


def test_dates_sroie_converties_a_notre_format():
    assert _gt_date("11/01/2019") == "2019-01-11"
    assert _gt_date("14-03-18") == "2018-03-14"
    assert _gt_date("05 MAR 2018") == "2018-03-05"
    assert _gt_date("30 DEC 17") == "2017-12-30"
    assert _gt_date("9/2/2017") == "2017-02-09"
    assert _gt_date("n'importe quoi") is None


def test_montants_sroie_sans_devise():
    assert _gt_amount("RM 3.90") == 3.9
    assert _gt_amount("$8.20") == 8.2
    assert _gt_amount("1,327.00") == 1327.0


def test_ordre_de_lecture_xfund():
    zones = [
        {"text": "droite", "box": [500, 100, 600, 130]},
        {"text": "bas", "box": [10, 300, 80, 330]},
        {"text": "gauche", "box": [10, 102, 90, 128]},
    ]
    assert _reading_order(zones) == "gauche droite\nbas"


def test_rvl_seules_trois_classes_correspondent():
    assert RVL_TO_CATEGORY["invoice"] == "facture"
    assert RVL_TO_CATEGORY["questionnaire"] == "formulaire"
    assert "letter" not in RVL_TO_CATEGORY  # -> « autre »


def test_mots_retrouves_ignore_ordre_et_casse():
    assert word_recall("Total 10.40 CASH", "cash TOTAL 10.40") == 1.0
    assert word_recall("un deux trois quatre", "un deux") == 0.5


def test_correspondance_approchee_des_textes_seulement():
    assert approx_match("MR. D.I.Y. (M) SDN BHD", "MR D.I.Y (M) SDN BHD")
    assert not approx_match("SOON HUAT MACHINERY", "tan chay yee")
    assert not approx_match(10.40, 10.45)  # un montant doit être exact (au centime)


def test_marchand_ou_fournisseur_comptent_pour_le_meme_champ():
    doc = {"fields": {"marchand": "AEON", "date": "2018-02-19", "total_ttc": 17.7}}
    pred = {
        "fournisseur": "AEON",
        "date": "2018-02-19",
        "total_ttc": 17.7,
        "client": None,
    }
    assert comparable(doc, pred) == {
        "marchand": "AEON",
        "date": "2018-02-19",
        "total_ttc": 17.7,
    }


def test_seuil_de_revue_parametrable():
    res = ExtractionResult(
        category="facture",
        subtype="recu",
        fields={"total_ttc": FieldValue(value=10.0, confidence=0.9, source="rules")},
    )
    assert decide_review(res, "facture", 0.6, threshold=0.7) is True
    assert decide_review(res, "facture", 0.6, threshold=0.5) is False
    assert (
        decide_review(res, "autre", 0.99, threshold=0.5) is True
    )  # « autre » : toujours revu


def test_document_reel_ignore_tant_que_non_complet(tmp_path, monkeypatch):
    monkeypatch.setattr(real_data, "REAL", tmp_path)
    folder = tmp_path / "facture" / "recu"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"x")
    (folder / "b.jpg").write_bytes(b"x")
    (folder / "a.json").write_text(
        json.dumps(
            {
                "category": "facture",
                "subtype": "recu",
                "complet": False,
                "fields": {"marchand": None},
            }
        ),
        encoding="utf-8",
    )
    (folder / "b.json").write_text(
        json.dumps(
            {
                "category": "facture",
                "subtype": "recu",
                "complet": True,
                "fields": {"marchand": "Marjane"},
            }
        ),
        encoding="utf-8",
    )
    docs = real_data.load_real()
    assert [d["id"] for d in docs] == ["reel_b"]
    assert docs[0]["fields"] == {"marchand": "Marjane"}


def test_parties_sroie_disjointes_et_test_inchange():
    """Ajouter des tickets d'entraînement ne doit ni toucher le test, ni le recouvrir."""
    import importlib.util
    import random

    spec = importlib.util.spec_from_file_location(
        "download", ROOT / "data" / "public" / "download.py"
    )
    download = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(download)
    parts = download.sroie_splits()
    assert parts["sroie"] == sorted(
        random.Random(42).sample(range(626), 60)
    )  # les 60 tickets de test d'origine
    test, train, dev = (set(parts[k]) for k in ("sroie", "sroie_train", "sroie_dev"))
    assert len(train) == 150 and len(dev) == 60
    assert not (test & train) and not (test & dev) and not (train & dev)


def test_regles_tickets_reels():
    """Améliorations des règles décidées sur les tickets de VALIDATION (sroie_dev)."""
    from app.ai.extraction.normalize import normalize_date
    from app.ai.extraction.rules import RulesExtractor

    assert normalize_date("21 Mar 2018") == "2018-03-21"  # mois anglais abrégé
    ticket = (
        "UNIHAKKA INTERNATIONAL SDN BHD (867388-U)\n21 Mar 2018 17:59\nTAX INVOICE\n"
        "Item Qty Total\nSub Total 8.70\nTotal GST: 0.49\nNett Total: $8.70\nCASH $10.00\n"
    )
    v = RulesExtractor().extract(ticket, "facture", "recu").values()
    assert (
        v["marchand"] == "UNIHAKKA INTERNATIONAL SDN BHD"
    )  # sans le n° d'immatriculation
    assert v["date"] == "2018-03-21"
    assert v["total_ttc"] == 8.70  # ni le sous-total, ni la taxe, ni l'espèce


def test_entreprise_cliente_jamais_prise_pour_l_emetteur():
    from app.ai.extraction.rules import _company_line

    assert (
        _company_line(
            ["Client : Argan Tech SARL", "Horizon BTP SARL", "Date : 14/11/2026"]
        )
        == "Horizon BTP SARL"
    )
