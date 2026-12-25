"""Normalisation des valeurs extraites : une seule écriture pour chaque information.

Pourquoi : un même document peut écrire une date « 14/11/2026 », « 14-11-2026 » ou
« 14 novembre 2026 », et un montant « 1 234,56 » ou « 1.234,56 DH ». Si on comparait ces
textes tels quels, l'évaluation compterait une erreur alors que l'extraction est juste.
Règles fixées à l'étape 2 de la conception :
- dates   -> AAAA-MM-JJ (format ISO 8601, triable et sans ambiguïté jour/mois) ;
- montants -> nombre décimal (float), la devise est stockée à part (MAD, EUR...) ;
- valeur introuvable ou illisible -> None (jamais une valeur inventée).
"""

import re
import unicodedata
from datetime import date

MONTHS = {
    "janvier": 1,
    "janv": 1,
    "fevrier": 2,
    "fevr": 2,
    "fev": 2,
    "mars": 3,
    "avril": 4,
    "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "juil": 7,
    "aout": 8,
    "septembre": 9,
    "sept": 9,
    "octobre": 10,
    "oct": 10,
    "novembre": 11,
    "nov": 11,
    "decembre": 12,
    "dec": 12,
    # anglais : pour le jeu public SROIE (reçus en anglais)
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    # abréviations anglaises (étape 11 : « 21 Mar 2018 » sur les tickets réels)
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
}

# (expression régulière, code ISO de la devise)
CURRENCIES = [
    (r"\b(mad|dhs?|dirhams?)\b", "MAD"),
    (r"(€|\beur\b|\beuros?\b)", "EUR"),
    (r"(\$|\busd\b|\bdollars?\b)", "USD"),
]


def strip_accents(text: str) -> str:
    """« Février » -> « Fevrier ». On décompose chaque lettre accentuée et on retire l'accent."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )


# ------------------------------------------------------------------------------ dates
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")  # 2026-11-14
DATE_NUMERIC = re.compile(
    r"\b(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{2,4})\b"
)  # 14/11/2026
DATE_TEXT = re.compile(
    r"\b(\d{1,2})(?:er)?\s+([a-zA-Z]{3,10})\.?\s+(\d{4})\b"
)  # 14 novembre 2026


def _make_date(year: int, month: int, day: int) -> str | None:
    """Construit la date si elle existe vraiment (le 31/02 est refusé)."""
    if year < 100:  # année sur 2 chiffres : 26 -> 2026
        year += 2000 if year < 70 else 1900
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def normalize_date(value) -> str | None:
    if value is None:
        return None
    text = strip_accents(str(value).strip())
    if m := DATE_ISO.search(text):
        return _make_date(int(m[1]), int(m[2]), int(m[3]))
    if m := DATE_NUMERIC.search(text):
        # Convention française : jour / mois / année
        return _make_date(int(m[3]), int(m[2]), int(m[1]))
    if m := DATE_TEXT.search(text):
        month = MONTHS.get(m[2].lower())
        if month:
            return _make_date(int(m[3]), month, int(m[1]))
    return None


# ------------------------------------------------------------------------------ montants
AMOUNT_RE = re.compile(r"-?\d[\d\s.,']*\d|-?\d")


def normalize_amount(value) -> float | None:
    """« 1 234,56 », « 1.234,56 », « 1,234.56 » ou « 1234.5 DH » -> 1234.56."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    text = str(value).replace(" ", " ").replace(" ", " ")  # espaces insécables
    m = AMOUNT_RE.search(text)
    if not m:
        return None
    s = m.group(0).replace(" ", "").replace("'", "")
    if "," in s and "." in s:
        # Les deux séparateurs sont présents : le DERNIER est le séparateur décimal.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")  # 1.234,56 (style français)
        else:
            s = s.replace(",", "")  # 1,234.56 (style anglais)
    elif "," in s:
        # Une seule virgule : décimale si suivie de 1 ou 2 chiffres (12,5 ou 72,99),
        # sinon séparateur de milliers (1,234).
        s = (
            s.replace(",", ".")
            if len(s.split(",")[-1]) in (1, 2)
            else s.replace(",", "")
        )
    elif s.count(".") > 1:
        s = s.replace(".", "")  # 1.234.567
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def detect_currency(text: str | None) -> str | None:
    if not text:
        return None
    low = strip_accents(text.lower())
    for pattern, code in CURRENCIES:
        if re.search(pattern, low):
            return code
    return None


# ------------------------------------------------------------------------------ autres types
def normalize_text(value) -> str | None:
    """Espaces multiples réduits, ponctuation parasite retirée aux extrémités."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip(" :;,-\t")
    return text or None


def normalize_ice(value) -> str | None:
    """ICE (Identifiant Commun de l'Entreprise, Maroc) : exactement 15 chiffres."""
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    return digits if len(digits) == 15 else None


def normalize_value(type_: str, value):
    """Point d'entrée unique : normalise une valeur selon le type déclaré dans fields.py."""
    if type_ == "date":
        return normalize_date(value)
    if type_ == "amount":
        return normalize_amount(value)
    if type_ == "currency":
        if not value:
            return None
        return (
            str(value).upper() if len(str(value)) == 3 else detect_currency(str(value))
        )
    if type_ == "ice":
        return normalize_ice(value)
    if type_ == "enum":
        return strip_accents(str(value)).lower().strip() if value else None
    return normalize_text(value)


def canonical(value) -> str:
    """Forme de COMPARAISON (évaluation) : casse, accents et espaces ignorés.

    « Hiba ALAOUI » et « hiba alaoui » sont la même réponse ; on ne veut pas compter
    une erreur pour une majuscule.
    """
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return re.sub(r"\s+", " ", strip_accents(str(value)).lower()).strip(" .,:;")
