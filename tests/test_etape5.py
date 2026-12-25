"""Tests de l'étape 5 : extraction par règles et contrôles de cohérence."""

from datetime import date

from app.ai.extraction.rules import RulesExtractor, detect_subtype
from app.ai.extraction.validators import has_blocking_flags, is_grounded, validate

FACTURE = """Atlas Digital SARL
12, rue Ibn Toumert, Marrakech
ICE : 001234567000089
FACTURE
Facture N° : FA-2026-0042
Date : 14/11/2026
Client : Nova Systèmes SARL
Désignation | Qté | P.U. | Montant
Licence logicielle annuelle | 2 | 1 500,00 | 3 000,00
Total HT : 3 000,00 DH
TVA 20% : 600,00 DH
Total TTC : 3 600,00 DH"""

ATTESTATION = """École Nationale des Sciences Appliquées de Marrakech
Réf : ATT/2026/123
ATTESTATION DE SCOLARITÉ
Le Directeur de l'établissement atteste que Mme Salma BENNANI, née le 04/02/2002 à Fès,
est régulièrement inscrite en 5ème année, filière Génie Informatique, au titre de
l'année universitaire 2026/2027.
Fait à Marrakech, le 10/11/2026"""

FORMULAIRE = """Atlas Digital SARL
DEMANDE DE CONGÉ
Nom : ALAOUI      Prénom : Omar
Date de naissance : 01/01/1990
Matricule : M12345
Date de début : 01/12/2026
Date de fin : 10/12/2026
Motif : Congé annuel
Date de la demande : 14/11/2026"""


def test_facture():
    res = RulesExtractor().extract(FACTURE, "facture")
    v = res.values()
    assert res.subtype == "facture"
    assert v["numero_facture"] == "FA-2026-0042"
    assert v["date"] == "2026-11-14"
    assert v["fournisseur"] == "Atlas Digital SARL"
    assert v["client"] == "Nova Systèmes SARL"
    assert (v["total_ht"], v["tva"], v["total_ttc"]) == (3000.0, 600.0, 3600.0)
    assert v["devise"] == "MAD"
    assert v["ice_fournisseur"] == "001234567000089"


def test_attestation_ignore_la_date_de_naissance():
    v = RulesExtractor().extract(ATTESTATION, "attestation").values()
    assert v["type_attestation"] == "scolarite"
    assert v["beneficiaire"] == "Salma BENNANI"
    assert v["date_delivrance"] == "2026-11-10"  # et non le 04/02/2002
    assert v["reference"] == "ATT/2026/123"
    assert "2026/2027" in v["periode"]


def test_nom_coupe_sur_deux_lignes():
    """Le cas découvert à l'étape 2 : « Nada EL » / « AMRANI »."""
    texte = ATTESTATION.replace("Mme Salma BENNANI, née", "Mme Nada EL\nAMRANI, née")
    assert (
        RulesExtractor().extract(texte, "attestation").values()["beneficiaire"]
        == "Nada EL AMRANI"
    )


def test_formulaire_nom_et_prenom_sur_la_meme_ligne():
    v = RulesExtractor().extract(FORMULAIRE, "formulaire").values()
    assert detect_subtype(FORMULAIRE, "formulaire") == "conge"
    assert (v["nom"], v["prenom"]) == ("ALAOUI", "Omar")
    assert v["date"] == "2026-11-14"  # ni naissance, ni début, ni fin
    assert v["numero_dossier"] == "M12345"
    assert v["objet"] == "Congé annuel"


def test_incoherence_des_montants_signalee():
    texte = FACTURE.replace("Total TTC : 3 600,00", "Total TTC : 3 900,00")
    res = validate(RulesExtractor().extract(texte, "facture"), texte)
    assert "incoherence_montants" in res.fields["total_ttc"].flags
    assert has_blocking_flags(res)


def test_tolerance_d_arrondi():
    texte = FACTURE.replace("Total TTC : 3 600,00", "Total TTC : 3 600,04")
    res = validate(RulesExtractor().extract(texte, "facture"), texte)
    assert "incoherence_montants" not in res.fields["total_ttc"].flags


def test_montant_manquant_deduit():
    texte = FACTURE.replace("TVA 20% : 600,00 DH\n", "")
    res = validate(RulesExtractor().extract(texte, "facture"), texte)
    assert res.fields["tva"].value == 600.0 and "calcule" in res.fields["tva"].flags


def test_date_future_simple_avertissement():
    res = validate(
        RulesExtractor().extract(FACTURE, "facture"), FACTURE, today=date(2026, 1, 1)
    )
    assert "date_future" in res.fields["date"].flags
    assert not has_blocking_flags(res)


def test_champ_obligatoire_manquant():
    texte = FACTURE.replace("Facture N° : FA-2026-0042\n", "")
    res = validate(RulesExtractor().extract(texte, "facture"), texte)
    assert res.fields["numero_facture"].value is None
    assert "obligatoire_manquant" in res.fields["numero_facture"].flags


def test_valeur_ancree_dans_le_texte():
    assert is_grounded("Atlas Digital SARL", FACTURE)
    assert is_grounded("Atlas Digita1 SARL", FACTURE)  # petite erreur d'OCR tolérée
    assert not is_grounded("Maghreb Logistique SA", FACTURE)
