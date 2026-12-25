"""Tests de l'étape 2 : le générateur produit des documents cohérents avec leur vérité terrain."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data" / "generator"))
import generate  # noqa: E402

from app.schemas.fields import get_specs  # noqa: E402


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    generate.build(out, n_train=3, n_test=1, seed=1)
    return out, [
        json.loads(p.read_text(encoding="utf-8")) for p in out.glob("*/*/*.json")
    ]


def test_chaque_document_a_ses_trois_fichiers(dataset):
    out, docs = dataset
    for d in docs:
        folder = out / d["split"] / d["category"]
        assert (folder / f"{d['id']}.pdf").exists() and (
            folder / f"{d['id']}.png"
        ).exists()


def test_separation_par_gabarit(dataset):
    _, docs = dataset
    assert {d["template"] for d in docs if d["split"] == "train"} <= {0, 1, 2}
    assert {d["template"] for d in docs if d["split"] == "test"} == {3}


def test_champs_conformes_a_fields_py(dataset):
    _, docs = dataset
    for d in docs:
        attendus = {s.name for s in get_specs(d["category"], d["subtype"])}
        assert set(d["fields"]) == attendus, d["id"]


def test_montants_coherents(dataset):
    _, docs = dataset
    for d in docs:
        f = d["fields"]
        if d["subtype"] == "facture":
            assert abs(f["total_ht"] + f["tva"] - f["total_ttc"]) <= 0.01


def test_valeurs_presentes_dans_le_texte(dataset):
    """La vérité terrain doit être lisible sur le document (sinon l'évaluation serait injuste)."""
    _, docs = dataset
    for d in docs:
        # Un paragraphe long passe à la ligne : un nom peut être coupé en deux lignes
        # (« Nada EL » / « AMRANI »). On compare donc avec les espaces normalisés.
        texte = " ".join(d["text"].split())
        for name in ("numero_facture", "fournisseur", "beneficiaire", "nom", "prenom"):
            v = d["fields"].get(name)
            if v:
                assert v in texte, (d["id"], name, v)
