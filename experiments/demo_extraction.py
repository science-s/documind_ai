"""Démonstration : ce que l'extraction par règles produit sur UN document de test.

python -m experiments.demo_extraction                         # une facture au hasard
python -m experiments.demo_extraction attestation_scolarite_test_0295
python -m experiments.demo_extraction facture_facture_test_0271 --extractor hybrid   (ou llm)
"""

import argparse
import random
import time

from app.ai.extraction.hybrid import get_extractor  # noqa: E402
from app.ai.extraction.validators import validate  # noqa: E402
from experiments.common import load_docs, ocr_texts, values_match

docs = {d["id"]: d for d in load_docs("test") if d["category"] != "autre"}
ap = argparse.ArgumentParser()
ap.add_argument("doc_id", nargs="?")
ap.add_argument("--extractor", default="rules", choices=["rules", "llm", "hybrid"])
args = ap.parse_args()
doc_id = args.doc_id or random.choice(
    [k for k in docs if k.startswith("facture_facture")]
)
d = docs[doc_id]
text = ocr_texts([d])[doc_id]["text"]

print(
    f"=== {doc_id} ({d['category']} / {d['subtype']}, gabarit {d['template']}, image {d['degradation']['level']}) ===\n"
)
print("Texte lu par l'OCR :\n" + "-" * 60 + f"\n{text}\n" + "-" * 60)
t0 = time.perf_counter()
res = validate(get_extractor(args.extractor).extract(text, d["category"]), text)
print(f"\nExtracteur : {args.extractor} ({time.perf_counter() - t0:.1f} s)")
print(f"\n{'champ':18s} {'attendu':32s} {'extrait':32s} conf. source alertes")
for name, fv in res.fields.items():
    ok = "OK " if values_match(d["fields"].get(name), fv.value) else "ERR"
    print(
        f"{ok} {name:15s} {str(d['fields'].get(name)):32s} {str(fv.value):32s} "
        f"{fv.confidence:.2f}  {fv.source:6s} {', '.join(fv.flags)}"
    )
for w in res.warnings:
    print("Avertissement :", w)
