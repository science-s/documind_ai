"""Extraction par règles (expressions régulières guidées par les libellés).

Principe : la plupart des champs suivent un libellé (« Total TTC : », « Nom : »). On cherche
le libellé, puis la valeur au bon format sur la même ligne, ou à défaut sur la ligne suivante.
Points forts : rapide, gratuit, n'invente jamais. Limite : fragile sur une mise en page nouvelle
et faible sur les noms propres sans libellé — d'où l'hybride avec le LLM.
"""

import re

from app.ai.extraction.base import ExtractionResult, Extractor, FieldValue
from app.ai.extraction.normalize import (
    DATE_ISO,
    DATE_NUMERIC,
    DATE_TEXT,
    detect_currency,
    normalize_amount,
    normalize_date,
    normalize_ice,
    normalize_text,
    strip_accents,
)
from app.schemas.fields import get_specs

LABELED, NEXT_LINE, FALLBACK = (
    0.9,
    0.75,
    0.5,
)  # confiance selon la façon dont la valeur a été trouvée
COMPANY = 0.6  # nom repéré grâce à sa forme juridique (« SARL », « SDN BHD »)

AMOUNT_TOKEN = re.compile(
    r"(?<![\d%])(\d{1,3}(?:[ . ']\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}|\d+)(?![\d%])(?!\s*%)"
)


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _fold(s: str) -> str:
    return strip_accents(s).lower()


# --------------------------------------------------------------------------- sous-type
def detect_subtype(text: str, category: str) -> str | None:
    low = _fold(text)
    if category == "facture":
        return "facture" if re.search(r"\b(facture|invoice)\b", low) else "recu"
    if category == "attestation":
        if re.search(r"\bstag(e|iaire)\b", low):
            return "stage"
        if re.search(
            r"\b(employee?|salariee?|emploi|attestation de travail|en qualite de)\b",
            low,
        ):
            return "travail"
        return "scolarite"
    if category == "formulaire":
        return "conge" if re.search(r"\bconges?\b", low) else "inscription"
    return None


# --------------------------------------------------------------------------- outils génériques
def _after_label(
    lines: list[str], label_re: str, exclude_re: str | None = None
) -> tuple[str | None, float]:
    """Texte qui suit un libellé, sur la même ligne ou la ligne suivante."""
    pattern = re.compile(label_re, re.IGNORECASE)
    for i, line in enumerate(lines):
        folded = _fold(line)
        m = pattern.search(folded)
        if not m or (exclude_re and re.search(exclude_re, folded)):
            continue
        rest = line[m.end() :].lstrip(" :.-\t")
        if rest:
            return rest, LABELED
        if i + 1 < len(lines):
            return lines[i + 1], NEXT_LINE
    return None, 0.0


def _cut_at_next_label(value: str) -> str:
    """« ALAOUI   Prénom : Salma » -> « ALAOUI »."""
    value = re.split(
        r"\s{3,}|\s(?=(?:pr[ée]nom|date|n[°o]|cin|t[ée]l|email|adresse)\b\s*:?)",
        value,
        flags=re.I,
    )[0]
    return value.strip(" :")


def _dates_in(text: str) -> list[str]:
    found = []
    for regex in (DATE_ISO, DATE_NUMERIC):
        for m in regex.finditer(text):
            if d := normalize_date(m.group(0)):
                found.append((m.start(), d))
    for m in DATE_TEXT.finditer(strip_accents(text)):
        if d := normalize_date(m.group(0)):
            found.append((m.start(), d))
    return [d for _, d in sorted(found)]


def _labeled_date(lines, labels, exclude=None) -> tuple[str | None, float]:
    pattern = re.compile(labels, re.I)
    for i, line in enumerate(lines):
        folded = _fold(line)
        m = pattern.search(folded)
        if not m or (exclude and re.search(exclude, folded)):
            continue
        dates = _dates_in(line[m.start() :])
        if dates:
            return dates[0], LABELED
        if i + 1 < len(lines) and (dates := _dates_in(lines[i + 1])):
            return dates[0], NEXT_LINE
    return None, 0.0


def _amounts_in(line: str) -> list[float]:
    values = []
    for m in AMOUNT_TOKEN.finditer(line):
        token = m.group(1)
        v = normalize_amount(token)
        if v is not None:
            values.append((("," in token or "." in token), v))
    decimals = [v for has_dec, v in values if has_dec]
    return decimals or [v for _, v in values]


def _labeled_amount(lines, labels, exclude=None) -> tuple[float | None, float]:
    """Dernier montant de la ligne qui porte le libellé (la valeur est en général à droite)."""
    pattern = re.compile(labels, re.I)
    for i, line in enumerate(lines):
        folded = _fold(line)
        m = pattern.search(folded)
        if not m or (exclude and re.search(exclude, folded)):
            continue
        amounts = _amounts_in(line[m.end() :])
        if amounts:
            return amounts[-1], LABELED
        if i + 1 < len(lines) and (amounts := _amounts_in(lines[i + 1])):
            return amounts[-1], NEXT_LINE
    return None, 0.0


# Total à payer : libellés sans ambiguïté, du plus sûr au moins sûr. Les libellés anglais ont été
# ajoutés à l'étape 11 en étudiant des tickets réels de VALIDATION (sroie_dev), jamais ceux du test.
TOTAL_LABELS = (
    r"(total\s*t\.?t\.?c|net\s*a\s*payer|montant\s*t\.?t\.?c|total\s*a\s*payer"
    r"|nett?\s*total|grand\s*total|total[^:\d]{0,20}?\bincl|incl(usive)?\.?\s*(of\s*)?gst"
    r"|total\s*after\s*rounding|rounded\s*total|total\s*(amt\s*|amount\s*)?(due|payable)|amount\s*due)"
)
# Lignes « total » qui ne sont PAS le total à payer : hors taxe, sous-total, quantités, taxe seule...
TOTAL_EXCLUDE = (
    r"\bh\.?t\b|sous|tva|qty|quantite|rounding|arrondi|\bsub\b|sub\s*total|excl|"
    r"^(?!.*incl).*\bgst\b|discount|remise|\bitems?\b|summary"
)

# Formes juridiques d'entreprise : la ligne qui en contient une est en général le nom de l'émetteur
COMPANY_FORM = (
    r"\b(sdn\.?\s*bhd|bhd|s/b|sarl|s\.a\.r\.l|s\.a\.?|ste|societe|ltd|limited|inc|llc|gmbh"
    r"|enterprise|trading|co\.)(?=\W|$)"
)


def _company_line(lines: list[str]) -> str | None:
    """Ligne d'en-tête qui porte une forme juridique (« SDN BHD », « SARL »), sans le numéro
    d'immatriculation entre parenthèses qui la suit souvent (« (728515-M) »)."""
    for line in lines[:10]:
        folded = _fold(line)
        if re.match(r"(client|destinataire|factur|bill|ship|livr|sold\s*to)", folded):
            continue  # c'est l'entreprise CLIENTE, pas l'émetteur
        if re.search(COMPANY_FORM, folded):
            cleaned = re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", line).strip(" .,:;")
            return normalize_text(cleaned)
    return None


def _fv(value, conf) -> FieldValue:
    return FieldValue(
        value,
        conf if value is not None else 0.0,
        "rules" if value is not None else "none",
    )


def _header_name(lines: list[str]) -> str | None:
    """Premier libellé « d'en-tête » : souvent le nom de l'émetteur."""
    skip = (
        r"^(facture|invoice|recu|ticket|attestation|certificat|formulaire|fiche|demande"
        r"|page|date|tel|t[ée]l|adresse|ice|rc|if)\b"
    )
    for line in lines[:6]:
        f = _fold(line)
        if (
            len(line) >= 3
            and not re.search(skip, f)
            and not re.fullmatch(r"[\d\s/.:,-]+", line)
        ):
            return normalize_text(line)
    return None


# --------------------------------------------------------------------------- par catégorie
def _facture(lines, text, subtype) -> dict[str, FieldValue]:
    out: dict[str, FieldValue] = {}
    date, c = _labeled_date(lines, r"\bdate\b", exclude=r"echeance|naissance|livraison")
    if date is None and (dates := _dates_in(text)):
        date, c = dates[0], FALLBACK
    out["date"] = _fv(date, c)

    ttc, c = _labeled_amount(lines, TOTAL_LABELS)
    if ttc is None:
        ttc, c = _labeled_amount(
            lines, r"\b(total|montant|amount)\b", exclude=TOTAL_EXCLUDE
        )
        c = min(c, NEXT_LINE)
    out["total_ttc"] = _fv(ttc, c)

    currency = detect_currency(text)
    out["devise"] = _fv(currency, LABELED if currency else 0)

    company = _company_line(lines)
    if subtype == "recu":
        # Forme juridique trouvée : un peu plus sûr que la première ligne, mais toujours sous 0,75,
        # donc l'hybride demande quand même l'avis du LLM (nom propre = stratégie « llm »).
        out["marchand"] = (
            _fv(company, COMPANY) if company else _fv(_header_name(lines), FALLBACK)
        )
        return out

    num, c = _after_label(
        lines,
        r"(facture|invoice)\s*(n[°o]\.?|num(e|é)ro|no\.?|#)|n[°o]\s*(de\s*)?facture|ref(erence)?\s*facture",
    )
    if num:
        m = re.search(r"[A-Z0-9][A-Z0-9\-/_.]{2,}", num, re.I)
        num = m.group(0).rstrip(".") if m else None
    out["numero_facture"] = _fv(num, c)

    supplier, c = _after_label(lines, r"^(fournisseur|emetteur|vendeur|societe)\s*:")
    if not supplier and company:
        supplier, c = company, COMPANY
    if not supplier:
        supplier, c = _header_name(lines), FALLBACK
    out["fournisseur"] = _fv(
        normalize_text(_cut_at_next_label(supplier)) if supplier else None, c
    )

    client, c = _after_label(
        lines, r"^(client|facture a|factur[ée] a|destinataire|bill to)\s*:?"
    )
    out["client"] = _fv(
        normalize_text(_cut_at_next_label(client)) if client else None, c
    )

    ht, c = _labeled_amount(lines, r"(total\s*h\.?t|montant\s*h\.?t|sous[\s-]*total)")
    out["total_ht"] = _fv(ht, c)
    tva, c = _labeled_amount(
        lines,
        r"\b(t\.?v\.?a|tva)\b",
        exclude=r"total\s*t\.?t\.?c|h\.?t\.?\s*$|n[°o]\s*tva|identifiant",
    )
    out["tva"] = _fv(tva, c)

    ice = None
    if m := re.search(r"\bICE\b\s*[:N°o.]*\s*([\d\s]{15,22})", text, re.I):
        ice = normalize_ice(m.group(1))
    out["ice_fournisseur"] = _fv(ice, LABELED)
    return out


def _attestation(lines, text, subtype) -> dict[str, FieldValue]:
    out = {"type_attestation": _fv(subtype, LABELED)}
    flat = re.sub(r"\s+", " ", text)

    m = re.search(
        r"(?:atteste|attestons|certifie|certifions)\s+(?:par la pr[ée]sente\s+)?que\s+"
        r"(?:M\.|Mme|Mlle|Monsieur|Madame|Mademoiselle|l'[ée]tudiante?|le stagiaire|la stagiaire)?\s*"
        r"([A-ZÀ-Ý][\w\-' ]{2,60}?)(?=\s*(?:,|\(|né|née|titulaire|est |a effectu|inscrit|demeurant|CIN|matricule))",
        flat,
        re.I,
    )
    out["beneficiaire"] = _fv(
        normalize_text(m.group(1)) if m else None, LABELED if m else 0
    )

    org, c = _after_label(
        lines, r"^(etablissement|organisme|societe|entreprise|universite)\s*:"
    )
    if not org:
        org, c = _header_name(lines), FALLBACK
    out["organisme"] = _fv(normalize_text(org) if org else None, c)

    # Ordre de priorité : « Fait à X, le ... » puis « délivrée le » puis « Date : » ;
    # on évite ainsi de prendre la date de naissance qui apparaît plus haut dans le texte.
    date, c = None, 0.0
    for label in (r"fait\s+a\b", r"delivree?\s+le", r"date\s*(de\s+delivrance)?\s*:"):
        date, c = _labeled_date(lines, label, exclude=r"naissance|\bnee?\s+le")
        if date:
            break
    if date is None and (dates := _dates_in(text)):
        date, c = dates[-1], FALLBACK
    out["date_delivrance"] = _fv(date, c)

    ref, c = _after_label(
        lines, r"^(ref(erence)?\.?|n[°o]\s*(de\s*)?(reference|attestation))\s*:?"
    )
    if ref:
        m2 = re.search(r"[A-Z0-9][A-Z0-9\-/_.]{2,}", ref, re.I)
        ref = m2.group(0).rstrip(".") if m2 else None
    out["reference"] = _fv(ref, c)

    per = None
    if m := re.search(
        r"(du\s+\d{1,2}[/\-. ][\w./\- ]{3,20}?\d{4}\s+au\s+\d{1,2}[/\-. ][\w./\- ]{3,20}?\d{4})",
        flat,
        re.I,
    ):
        per = m.group(1)
    elif m := re.search(
        r"(ann[ée]e\s+(universitaire|scolaire)\s+\d{4}\s*[/\-]\s*\d{4})", flat, re.I
    ):
        per = m.group(1)
    elif m := re.search(
        r"(depuis\s+le\s+\d{1,2}[/\-. ][\w./\- ]{3,20}?\d{4})", flat, re.I
    ):
        per = m.group(1)
    out["periode"] = _fv(normalize_text(per), LABELED if per else 0)
    return out


def _formulaire(lines, text, subtype) -> dict[str, FieldValue]:
    out = {"type_formulaire": _fv(subtype, LABELED)}
    nom, c = _after_label(
        lines, r"^nom(\s+de\s+famille)?\s*:", exclude_re=r"prenom\s*:?\s*$"
    )
    out["nom"] = _fv(normalize_text(_cut_at_next_label(nom)) if nom else None, c)
    pre, c = _after_label(lines, r"\bprenoms?\s*:")
    out["prenom"] = _fv(normalize_text(_cut_at_next_label(pre)) if pre else None, c)

    date, c = _labeled_date(
        lines,
        r"(date\s+de\s+la\s+demande|date\s*:|fait\s+(a\s+[\w\s-]+,?\s*)?le)",
        exclude=r"naissance|debut|fin|depart|retour|reprise",
    )
    if date is None and (dates := _dates_in(text)):
        date, c = dates[-1], FALLBACK
    out["date"] = _fv(date, c)

    num, c = _after_label(
        lines,
        r"(n[°o]\s*(de\s*)?(dossier|matricule|etudiant|cin)|matricule|code\s+massar|identifiant)\s*:",
    )
    if num:
        m = re.search(r"[A-Z0-9][A-Z0-9\-/_.]{2,}", num, re.I)
        num = m.group(0) if m else None
    out["numero_dossier"] = _fv(num, c)

    obj, c = _after_label(
        lines,
        r"^(objet|motif|filiere\s+demandee|formation\s+demandee)\s*(de\s+la\s+demande)?\s*:",
    )
    out["objet"] = _fv(normalize_text(obj) if obj else None, c)
    return out


class RulesExtractor(Extractor):
    name = "rules"

    def extract(
        self, text: str, category: str, subtype: str | None = None
    ) -> ExtractionResult:
        subtype = subtype or detect_subtype(text, category)
        if category == "autre":
            return ExtractionResult(category, None, {})
        lines = _lines(text)
        handler = {
            "facture": _facture,
            "attestation": _attestation,
            "formulaire": _formulaire,
        }[category]
        found = handler(lines, text, subtype)
        fields = {
            s.name: found.get(s.name, FieldValue(None, 0.0, "none"))
            for s in get_specs(category, subtype)
        }
        return ExtractionResult(category, subtype, fields)
