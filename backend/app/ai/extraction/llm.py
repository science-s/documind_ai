"""Extraction par LLM, avec une sortie contrainte par un schéma JSON.

Le LLM lit le texte comme un humain : il comprend que « Réf. facture » ou « N° de pièce »
désignent le numéro de facture, même si personne ne lui a appris ces libellés.

Ses deux défauts, et les parades :
- il peut RÉÉCRIRE une valeur (test de l'étape 6 : « INV-2024-1688 » rendu « INV20241688 ») ;
  -> consigne explicite de recopier caractère par caractère, schéma JSON, température 0 ;
- il peut INVENTER une valeur absente du document (hallucination) ;
  -> consigne de répondre null, puis vérification que la valeur figure dans le texte
     (`validators.is_grounded`) : sinon, alerte et confiance divisée par deux.
"""

from app.ai.extraction.base import ExtractionResult, Extractor, FieldValue
from app.ai.extraction.normalize import normalize_value
from app.ai.extraction.rules import detect_subtype
from app.ai.llm_client import chat_json
from app.schemas.fields import SUBTYPE_LABELS, FieldSpec, get_specs

SYSTEM = """Tu extrais des informations d'un document administratif français à partir de son texte OCR.
Règles strictes :
- Recopie chaque valeur EXACTEMENT comme elle est écrite dans le texte, caractère par caractère :
  garde les tirets, les barres obliques, les points, les espaces et les majuscules des numéros et références.
- N'invente rien et ne déduis rien. Si une information n'est pas écrite dans le texte, mets null.
- Les descriptions des champs t'expliquent quoi chercher : ne recopie JAMAIS une description comme valeur.
- Dates : la date du document (jamais une date de naissance, de début ou de fin de congé).
- Montants : nombre décimal sans devise ni séparateur de milliers (exemple : 1234.56).
Réponds uniquement avec l'objet JSON demandé."""

LLM_CONFIDENCE = 0.7  # confiance par défaut d'une valeur proposée par le LLM

# Réponses qui veulent dire « rien » : le LLM écrit parfois "null" en toutes lettres
# au lieu de la valeur JSON null (constaté pendant la validation de l'étape 6).
EMPTY_ANSWERS = {
    "",
    "null",
    "none",
    "n/a",
    "na",
    "non trouvé",
    "non trouve",
    "inconnu",
    "-",
}


def json_schema_for(specs: list[FieldSpec]) -> dict:
    """Schéma JSON passé à Ollama : un champ par FieldSpec, avec le bon type, null autorisé."""
    props = {}
    for s in specs:
        if s.type == "amount":
            props[s.name] = {"type": ["number", "null"]}
        elif s.type == "enum":
            props[s.name] = {
                "type": ["string", "null"],
                "enum": list(s.choices) + [None],
            }
        else:
            props[s.name] = {"type": ["string", "null"]}
    return {"type": "object", "properties": props, "required": [s.name for s in specs]}


def build_prompt(text: str, specs: list[FieldSpec], subtype: str | None) -> str:
    lines = []
    for s in specs:
        line = f"- {s.name} ({s.label})"
        if s.hint:
            line += f". Description : {s.hint}"
        if s.choices:
            line += f" (valeurs possibles : {', '.join(s.choices)})"
        lines.append(line)
    fields = "\n".join(lines)
    kind = SUBTYPE_LABELS.get(subtype or "", "document")
    return f'Type de document : {kind}\nChamps à extraire :\n{fields}\n\nTexte du document :\n"""\n{text[:3500]}\n"""'


def llm_extract_fields(
    text: str, specs: list[FieldSpec], subtype: str | None
) -> dict[str, FieldValue]:
    """Un seul appel au LLM pour tous les champs demandés, puis normalisation (étape 1)."""
    raw = chat_json(SYSTEM, build_prompt(text, specs, subtype), json_schema_for(specs))
    out = {}
    for s in specs:
        answer = raw.get(s.name)
        if isinstance(answer, str) and answer.strip().lower() in EMPTY_ANSWERS:
            answer = None
        value = normalize_value(s.type, answer)
        out[s.name] = FieldValue(
            value,
            LLM_CONFIDENCE if value is not None else 0.0,
            "llm" if value is not None else "none",
        )
    return out


class LLMExtractor(Extractor):
    """Tous les champs par le LLM (variante comparée dans l'expérience 3)."""

    name = "llm"

    def extract(
        self, text: str, category: str, subtype: str | None = None
    ) -> ExtractionResult:
        subtype = subtype or detect_subtype(text, category)
        specs = get_specs(category, subtype)
        if not specs:
            return ExtractionResult(category, None, {})
        return ExtractionResult(
            category, subtype, llm_extract_fields(text, specs, subtype)
        )
