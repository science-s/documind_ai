"""Tests de l'étape 4 : classification."""

import random

import pytest

from app.ai.classification.base import clean_for_classification, get_classifier
from app.ai.classification.keywords import KeywordClassifier
from app.ai.classification.tfidf import TfidfClassifier, train
from experiments.train_classifier import ocr_noise

TEXTES = {
    "facture": [
        "FACTURE N° FA-2026-0042 Total HT 3 000,00 TVA 20% 600,00 Total TTC 3 600,00 DH",
        "Facture n° INV-12 Date : 01/02/2026 Montant HT 100,00 TVA 20,00 Net à payer 120,00",
        "TICKET DE CAISSE 2 x Pain 3,00 TOTAL : 6,00 DH Espèces : 10,00 Rendu : 4,00",
    ],
    "attestation": [
        "ATTESTATION DE SCOLARITÉ Le Directeur atteste que Mme Salma BENNANI est inscrite",
        "Nous attestons que M. Omar ALAOUI est employé en qualité d'ingénieur depuis 2020",
        "La société atteste que Mme Hiba TAZI a effectué un stage du 01/03 au 30/06",
    ],
    "formulaire": [
        "FICHE D'INSCRIPTION Nom : ALAOUI Prénom : Omar Date de naissance : 01/01/2000",
        "DEMANDE DE CONGÉ Nom : TAZI Prénom : Hiba Matricule : M123 Motif : repos",
        "Formulaire d'inscription Nom : BERRADA Prénom : Sara Code Massar : D123456",
    ],
    "autre": [
        "Madame, Monsieur, je vous écris pour une demande de rendez-vous concernant mon dossier",
        "COMPTE RENDU DE RÉUNION Participants : Omar, Sara. Points abordés : planning, budget",
        "Curriculum vitae Expérience professionnelle Formation Compétences Python, SQL",
    ],
}


@pytest.fixture(scope="module")
def petit_modele():
    texts = [t for ts in TEXTES.values() for t in ts] * 3
    labels = [c for c, ts in TEXTES.items() for _ in ts] * 3
    return TfidfClassifier(pipeline=train(texts, labels), threshold=0.4)


def test_nettoyage_remplace_chiffres_et_accents():
    assert (
        clean_for_classification("Total TTC : 3 600,00 DH — Été")
        == "total ttc : 0 000,00 dh — ete"
    )


def test_mots_cles_facture_et_autre():
    kw = KeywordClassifier()
    assert kw.classify(TEXTES["facture"][0]).category == "facture"
    assert kw.classify("Le chat dort sur le canapé.").category == "autre"


def test_tfidf_probabilites_sommees_a_un(petit_modele):
    res = petit_modele.classify(TEXTES["attestation"][0])
    assert res.category == "attestation"
    assert abs(sum(res.scores.values()) - 1) < 1e-3


def test_tfidf_resiste_au_bruit_ocr(petit_modele):
    bruite = ocr_noise(TEXTES["formulaire"][0], 0.12, random.Random(1))
    assert petit_modele.classify(bruite).category == "formulaire"


def test_seuil_renvoie_autre():
    texts = [t for ts in TEXTES.values() for t in ts] * 3
    labels = [c for c, ts in TEXTES.items() for _ in ts] * 3
    tres_exigeant = TfidfClassifier(pipeline=train(texts, labels), threshold=0.99)
    assert tres_exigeant.classify("bonjour").category == "autre"


def test_fabrique_retombe_sur_mots_cles_sans_modele(tmp_path):
    clf = get_classifier("tfidf", tmp_path / "absent.joblib")
    assert clf.name == "keywords"


def test_sauvegarde_et_rechargement(petit_modele, tmp_path):
    path = tmp_path / "m.joblib"
    petit_modele.save(path)
    recharge = TfidfClassifier(path, threshold=0.4)
    assert recharge.classify(TEXTES["facture"][1]).category == "facture"
