"""Générateur de documents synthétiques français avec vérité terrain.

Pour chaque document on produit :
  <id>.pdf   PDF « natif » (texte sélectionnable)
  <id>.png   image dégradée (rotation, flou, bruit, compression) qui simule un scan
  <id>.json  vérité terrain : catégorie, sous-type, champs normalisés, texte exact, dégradations

Séparation entraînement / test PAR GABARIT : chaque sous-type a 4 gabarits (mise en page,
libellés, police) ; les gabarits 0 à 2 vont en entraînement, le gabarit 3 uniquement en test.
Le test mesure donc la généralisation à une mise en page jamais vue, pas la mémorisation.

Usage (depuis la racine du projet) :
    python data/generator/generate.py --out data/synthetic --train 30 --test 12 --seed 42
"""

import argparse
import io
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from faker import Faker
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

fake = Faker("fr_FR")

FIRST = [
    "Salma",
    "Yassine",
    "Imane",
    "Omar",
    "Khadija",
    "Mehdi",
    "Fatima Zahra",
    "Ayoub",
    "Hiba",
    "Anas",
    "Meryem",
    "Hamza",
    "Nada",
    "Othmane",
    "Sara",
    "Reda",
    "Chaimae",
    "Ilyas",
    "Camille",
    "Lucas",
    "Léa",
    "Hugo",
    "Manon",
    "Thomas",
    "Inès",
    "Karim",
    "Amine",
    "Zineb",
    "Soufiane",
    "Nour",
]
LAST = [
    "Alaoui",
    "Bennani",
    "El Idrissi",
    "Tazi",
    "Berrada",
    "Chraibi",
    "El Amrani",
    "Benjelloun",
    "Fassi",
    "Ouazzani",
    "Lahlou",
    "Benkirane",
    "Sqalli",
    "Kettani",
    "Ziani",
    "Haddad",
    "Martin",
    "Bernard",
    "Dubois",
    "Moreau",
    "Laurent",
    "Lefebvre",
    "Mansouri",
    "Rachidi",
    "Belhaj",
    "El Fassi",
]
CITIES = [
    "Marrakech",
    "Casablanca",
    "Rabat",
    "Fès",
    "Tanger",
    "Agadir",
    "Meknès",
    "Oujda",
    "Kénitra",
    "Tétouan",
]
SCHOOLS = [
    "École Nationale des Sciences Appliquées de Marrakech",
    "Faculté des Sciences Semlalia",
    "École Supérieure de Technologie de Casablanca",
    "Université Cadi Ayyad",
    "Institut Supérieur d'Informatique Appliquée",
    "École Marocaine des Sciences de l'Ingénieur",
    "Faculté des Sciences et Techniques de Fès",
    "Université Mohammed V de Rabat",
]
COMPANIES = [
    "Atlas Digital SARL",
    "Maghreb Logistique SA",
    "Sahara Consulting",
    "Nova Systèmes SARL",
    "Oasis Distribution",
    "Médina Services",
    "Argan Tech SARL",
    "Kasbah Imprimerie",
    "Horizon BTP SA",
    "Al Andalous Informatique",
    "Riad Fournitures",
    "Souss Agro SARL",
]
SHOPS = [
    "Supermarché Al Baraka",
    "Pharmacie Ibn Sina",
    "Café Les Palmiers",
    "Librairie Al Kitab",
    "Marjane Market",
    "Boulangerie Atlas",
    "Station Afriquia Gueliz",
    "Électro Plus",
]
PRODUCTS = [
    ("Ordinateur portable", 4500, 9000),
    ("Licence logicielle annuelle", 800, 3000),
    ("Ramette papier A4", 40, 70),
    ("Cartouche d'encre", 150, 450),
    ("Prestation de conseil (jour)", 2000, 5000),
    ("Maintenance réseau", 600, 2500),
    ("Écran 24 pouces", 1200, 2200),
    ("Formation Python (jour)", 1500, 4000),
    ("Clavier sans fil", 150, 400),
    ("Câble HDMI", 50, 120),
    ("Hébergement web (an)", 500, 1500),
]
SHOP_ITEMS = [
    ("Pain", 1.2, 3),
    ("Lait 1L", 7, 10),
    ("Café", 10, 20),
    ("Thé à la menthe", 8, 15),
    ("Eau 1,5L", 5, 7),
    ("Doliprane", 15, 30),
    ("Cahier", 8, 25),
    ("Stylo", 3, 10),
    ("Jus d'orange", 12, 25),
    ("Gasoil (L)", 11, 14),
]
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
FILIERES = [
    "Génie Informatique",
    "Intelligence Artificielle et Data Science",
    "Génie Civil",
    "Génie Industriel",
    "Réseaux et Télécommunications",
    "Génie Électrique",
]
MOTIFS = [
    "Congé annuel",
    "Raisons familiales",
    "Événement familial (mariage)",
    "Repos",
    "Voyage personnel",
]


# ----------------------------------------------------------------------------- utilitaires
def person() -> tuple[str, str]:
    return random.choice(FIRST), random.choice(LAST)


def rand_date(start_year=2024, end_year=2026) -> date:
    start = date(start_year, 1, 1)
    return start + timedelta(
        days=random.randint(0, (date(end_year, 11, 10) - start).days)
    )


def fmt_date(d: date, style: int) -> str:
    return [
        f"{d:%d/%m/%Y}",
        f"{d.day} {MONTHS[d.month - 1]} {d.year}",
        f"{d:%d-%m-%Y}",
        f"{d:%d.%m.%Y}",
    ][style]


def fmt_amount(x: float, style: int) -> str:
    if style == 0:  # 1 234,56
        return f"{x:,.2f}".replace(",", " ").replace(".", ",")
    if style == 1:  # 1234.56
        return f"{x:.2f}"
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")  # 1.234,56


def ice() -> str:
    return "".join(random.choice("0123456789") for _ in range(15))


@dataclass
class Doc:
    category: str
    subtype: str | None
    template: int
    lines: list = field(default_factory=list)  # (texte, style)
    fields: dict = field(default_factory=dict)

    def add(self, text: str, style: str = "normal"):
        self.lines.append((text, style))


# ----------------------------------------------------------------------------- générateurs
def gen_facture(t: int) -> Doc:
    d = Doc("facture", "facture", t)
    supplier, client = random.choice(COMPANIES), random.choice(
        [c for c in COMPANIES] + [" ".join(person())]
    )
    while client == supplier:
        client = random.choice(COMPANIES)
    city = random.choice(CITIES)
    dt = rand_date()
    num = (
        random.choice(["FA", "F", "FAC", "INV"])
        + f"-{dt.year}-{random.randint(1, 9999):04d}"
    )
    cur, cur_txt = random.choice(
        [("MAD", "DH"), ("MAD", "MAD"), ("MAD", "Dhs"), ("EUR", "€")]
    )
    rate = random.choice([0.20, 0.20, 0.10, 0.14])
    amt_style, date_style = t % 3, [0, 1, 2, 3][t]
    has_ice, has_client = random.random() < 0.8, random.random() < 0.9

    items, ht = [], 0.0
    for _ in range(random.randint(1, 4)):
        name, lo, hi = random.choice(PRODUCTS)
        q, pu = random.randint(1, 5), round(random.uniform(lo, hi), 2)
        items.append((name, q, pu, round(q * pu, 2)))
        ht += q * pu
    ht = round(ht, 2)
    tva = round(ht * rate, 2)
    ttc = round(ht + tva, 2)

    labels = [  # gabarits : libellés différents (le gabarit 3 n'est vu qu'en test)
        dict(
            title="FACTURE",
            num="Facture N° :",
            date="Date :",
            client="Client :",
            ht="Total HT",
            tva=f"TVA {int(rate*100)}%",
            ttc="Total TTC",
        ),
        dict(
            title="Facture",
            num="N° de facture :",
            date="Date de facturation :",
            client="Facturé à :",
            ht="Montant HT",
            tva=f"T.V.A ({int(rate*100)} %)",
            ttc="Net à payer TTC",
        ),
        dict(
            title="FACTURE",
            num="Facture n°",
            date="Date d'émission :",
            client="Destinataire :",
            ht="Sous-total HT",
            tva=f"TVA ({int(rate*100)}%)",
            ttc="TOTAL TTC",
        ),
        dict(
            title="FACTURE COMMERCIALE",
            num="Réf. facture :",
            date="Émise le",
            client="Client :",
            ht="Total hors taxes",
            tva="Montant TVA",
            ttc="Montant TTC",
        ),
    ][t]

    d.add(supplier, "header")
    d.add(f"{fake.street_address()}, {city}", "small")
    d.add(
        f"Tél : 05{random.randint(20, 39)} {random.randint(10, 99)} {random.randint(10, 99)} {random.randint(10, 99)}",
        "small",
    )
    if has_ice:
        d.add(f"ICE : {(i := ice())}", "small")
    d.add(labels["title"], "title")
    d.add(f"{labels['num']} {num}")
    d.add(f"{labels['date']} {fmt_date(dt, date_style)}")
    if has_client:
        d.add(f"{labels['client']} {client}")
    d.add("Désignation | Qté | P.U. | Montant", "bold")
    for name, q, pu, tot in items:
        d.add(
            f"{name} | {q} | {fmt_amount(pu, amt_style)} | {fmt_amount(tot, amt_style)}",
            "table",
        )
    d.add(f"{labels['ht']} : {fmt_amount(ht, amt_style)} {cur_txt}", "right")
    d.add(f"{labels['tva']} : {fmt_amount(tva, amt_style)} {cur_txt}", "right")
    d.add(f"{labels['ttc']} : {fmt_amount(ttc, amt_style)} {cur_txt}", "rightbold")
    d.add(
        f"Arrêtée la présente facture à la somme de {fmt_amount(ttc, 0)} {cur_txt}.",
        "small",
    )
    d.fields = dict(
        numero_facture=num,
        date=dt.isoformat(),
        fournisseur=supplier,
        client=client if has_client else None,
        total_ht=ht,
        tva=tva,
        total_ttc=ttc,
        devise=cur,
        ice_fournisseur=i if has_ice else None,
    )
    return d


def gen_recu(t: int) -> Doc:
    d = Doc("facture", "recu", t)
    shop, city, dt = random.choice(SHOPS), random.choice(CITIES), rand_date()
    amt_style = [1, 0, 1, 0][t]
    total = 0.0
    items = []
    for _ in range(random.randint(1, 6)):
        name, lo, hi = random.choice(SHOP_ITEMS)
        q, pu = random.randint(1, 3), round(random.uniform(lo, hi), 2)
        items.append((name, q, round(q * pu, 2)))
        total += q * pu
    total = round(total, 2)
    cash = float(int(total // 50 + 1) * 50)
    head = ["TICKET DE CAISSE", "Reçu", "*** TICKET ***", "REÇU DE PAIEMENT"][t]
    tot_label = ["TOTAL", "Montant total", "TOTAL A PAYER", "Net à payer"][t]
    d.add(shop, "header")
    d.add(f"{fake.street_address()} - {city}", "small")
    d.add(head, "title")
    d.add(
        f"Ticket n° {random.randint(1000, 99999)}   {fmt_date(dt, [0, 2, 0, 3][t])} "
        f"{random.randint(8, 21)}:{random.randint(0, 59):02d}"
    )
    for name, q, p in items:
        d.add(f"{q} x {name}  {fmt_amount(p, amt_style)}", "table")
    d.add(f"{tot_label} : {fmt_amount(total, amt_style)} DH", "rightbold")
    d.add(f"Espèces : {fmt_amount(cash, amt_style)}", "right")
    d.add(f"Rendu : {fmt_amount(cash - total, amt_style)}", "right")
    d.add("Merci de votre visite !", "small")
    d.fields = dict(marchand=shop, date=dt.isoformat(), total_ttc=total, devise="MAD")
    return d


def gen_attestation(sub: str, t: int) -> Doc:
    d = Doc("attestation", sub, t)
    first, last = person()
    female = random.random() < 0.5
    civ = (
        ("Mme" if female else "M.") if t != 2 else ("Madame" if female else "Monsieur")
    )
    name = f"{first} {last.upper()}" if t in (0, 3) else f"{last.upper()} {first}"
    city = random.choice(CITIES)
    birth = rand_date(1995, 2005)
    issued = rand_date(2025, 2026)
    org = (
        random.choice(SCHOOLS)
        if sub in ("scolarite", "stage")
        else random.choice(COMPANIES)
    )
    host = random.choice(COMPANIES) if sub == "stage" else org
    ref = (
        random.choice(["ATT", "REF", "AS", "RH"])
        + f"/{issued.year}/{random.randint(1, 999):03d}"
        if random.random() < 0.7
        else None
    )
    ne = "née" if female else "né"
    inscrit = "inscrite" if female else "inscrit"
    signer = [
        "Le Directeur",
        "Le Directeur des Ressources Humaines",
        "Le Responsable",
        "Le Directeur Général",
    ][t]

    if sub == "scolarite":
        y = issued.year if issued.month >= 9 else issued.year - 1
        periode = f"année universitaire {y}/{y + 1}"
        body = (
            f"{signer} de l'établissement {org} atteste que {civ} {name}, {ne} le {fmt_date(birth, 0)} à "
            f"{random.choice(CITIES)}, est régulièrement {inscrit} en "
            f"{random.choice(['1ère', '2ème', '3ème', '4ème', '5ème'])} "
            f"année, filière {random.choice(FILIERES)}, au titre de l'{periode}."
        )
        title = [
            "ATTESTATION DE SCOLARITÉ",
            "Attestation d'inscription",
            "ATTESTATION DE SCOLARITE",
            "CERTIFICAT DE SCOLARITÉ",
        ][t]
        verb_body = body
    elif sub == "travail":
        start = rand_date(2015, 2024)
        periode = f"depuis le {fmt_date(start, 0)}"
        verb = "certifions" if t == 3 else "attestons"
        # liste fixe (aucun tirage ici : l'ordre des tirages aléatoires, donc les données, ne change pas)
        postes = [
            "Ingénieure" if female else "Ingénieur",
            "Comptable",
            "Technicien",
            "Chef de projet",
            "Assistante" if female else "Assistant",
        ]
        verb_body = (
            f"Nous soussignés, {org}, {verb} par la présente que {civ} {name}, titulaire de la CIN n° "
            f"{random.choice('ABCDEFGHJK')}{random.choice('ABCDEFGHJK')}{random.randint(100000, 999999)}, "
            f"est employé{'e' if female else ''} au sein de notre société en qualité de "
            f"{random.choice(postes)} "
            f"{periode} à ce jour."
        )
        title = [
            "ATTESTATION DE TRAVAIL",
            "Attestation de travail",
            "ATTESTATION D'EMPLOI",
            "CERTIFICAT DE TRAVAIL",
        ][t]
    else:
        s = rand_date(2025, 2026)
        e = s + timedelta(days=random.choice([30, 45, 60, 90, 120]))
        periode = f"du {fmt_date(s, 0)} au {fmt_date(e, 0)}"
        services = ["département informatique", "service data", "direction technique"]
        verb_body = (
            f"La société {host} atteste que {civ} {name}, étudiant{'e' if female else ''} à {org}, "
            f"a effectué un stage au sein de notre {random.choice(services)} "
            f"{periode}."
        )
        title = [
            "ATTESTATION DE STAGE",
            "Attestation de stage",
            "ATTESTATION DE FIN DE STAGE",
            "CERTIFICAT DE STAGE",
        ][t]
        org = host  # l'organisme émetteur d'une attestation de stage est l'entreprise d'accueil

    d.add(org, "header")
    d.add(f"{fake.street_address()}, {city}", "small")
    if ref:
        d.add(f"{['Réf :', 'Référence :', 'Réf.', 'N° :'][t]} {ref}", "small")
    d.add(title, "title")
    d.add(verb_body, "para")
    d.add(
        "La présente attestation est délivrée à l'intéressé"
        + ("e" if female else "")
        + " pour servir et valoir ce que de droit.",
        "para",
    )
    d.add(f"Fait à {city}, le {fmt_date(issued, [0, 1, 0, 1][t])}", "right")
    d.add(signer, "right")
    d.fields = dict(
        type_attestation=sub,
        beneficiaire=name,
        organisme=org,
        date_delivrance=issued.isoformat(),
        reference=ref,
        periode=periode,
    )
    return d


def gen_formulaire(sub: str, t: int) -> Doc:
    d = Doc("formulaire", sub, t)
    first, last = person()
    city, dt = random.choice(CITIES), rand_date(2025, 2026)
    same_line = t in (1, 3)  # « Nom : X   Prénom : Y » sur une seule ligne
    nom_label = ["Nom :", "Nom :", "Nom de famille :", "NOM :"][t]
    pre_label = ["Prénom :", "Prénom :", "Prénom :", "PRÉNOM :"][t]
    if sub == "inscription":
        org = random.choice(SCHOOLS)
        dossier = random.choice(
            ["Code Massar", "N° dossier", "N° étudiant", "Code Massar"][t : t + 1]
        )
        num = (
            (random.choice("DGHJKMNR") + str(random.randint(100000000, 199999999)))
            if "Massar" in dossier
            else f"INS-{dt.year}-{random.randint(1, 9999):04d}"
        )
        objet = random.choice(FILIERES)
        d.add(org, "header")
        d.add(
            [
                "FICHE D'INSCRIPTION",
                "Fiche d'inscription",
                "FORMULAIRE D'INSCRIPTION",
                "DEMANDE D'INSCRIPTION",
            ][t],
            "title",
        )
        d.add(f"Année universitaire {dt.year}/{dt.year + 1}", "small")
    else:
        org = random.choice(COMPANIES)
        dossier = ["Matricule", "Matricule", "N° matricule", "Matricule"][t]
        num = f"M{random.randint(1000, 99999)}"
        objet = random.choice(MOTIFS)
        d.add(org, "header")
        d.add(
            [
                "DEMANDE DE CONGÉ",
                "Demande de congé",
                "FORMULAIRE DE DEMANDE DE CONGÉ",
                "DEMANDE D'AUTORISATION DE CONGÉ",
            ][t],
            "title",
        )
    if same_line:
        d.add(f"{nom_label} {last.upper()}      {pre_label} {first}", "field")
    else:
        d.add(f"{nom_label} {last.upper()}", "field")
        d.add(f"{pre_label} {first}", "field")
    d.add(f"Date de naissance : {fmt_date(rand_date(1970, 2006), 0)}", "field")
    d.add(f"{dossier} : {num}", "field")
    if sub == "inscription":
        d.add(
            f"{['Filière demandée :', 'Filière demandée :', 'Formation demandée :', 'Filière demandée :'][t]} {objet}",
            "field",
        )
        d.add(
            f"Email : {first.lower().replace(' ', '')}.{last.lower().replace(' ', '')}@gmail.com",
            "field",
        )
    else:
        s = dt + timedelta(days=random.randint(5, 30))
        d.add(
            f"Service : {random.choice(['Informatique', 'Comptabilité', 'Ressources humaines', 'Logistique'])}",
            "field",
        )
        d.add(f"Date de début : {fmt_date(s, 0)}", "field")
        d.add(
            f"Date de fin : {fmt_date(s + timedelta(days=random.randint(3, 20)), 0)}",
            "field",
        )
        d.add(
            f"{['Motif :', 'Motif :', 'Objet de la demande :', 'Motif :'][t]} {objet}",
            "field",
        )
    if t in (0, 2):
        d.add(f"Fait à {city}, le {fmt_date(dt, 0)}", "right")
    else:
        d.add(
            f"{['', 'Date :', '', 'Date de la demande :'][t]} {fmt_date(dt, 0)}",
            "field",
        )
    d.add("Signature :", "right")
    d.fields = dict(
        type_formulaire=sub,
        nom=last.upper(),
        prenom=first,
        date=dt.isoformat(),
        numero_dossier=num,
        objet=objet,
    )
    return d


def gen_autre(t: int) -> Doc:
    """Documents hors catégories : lettre, CV, compte rendu, article (pour la classe « autre »)."""
    d = Doc("autre", None, t)
    first, last = person()
    if t == 0:
        d.add(f"{first} {last}", "header")
        d.add(f"{fake.street_address()}, {random.choice(CITIES)}", "small")
        objets = [
            "Demande de rendez-vous",
            "Réclamation",
            "Candidature spontanée",
            "Résiliation",
        ]
        d.add(
            f"Objet : {random.choice(objets)}",
            "bold",
        )
        d.add("Madame, Monsieur,", "normal")
        for _ in range(3):
            d.add(fake.paragraph(nb_sentences=4), "para")
        d.add(
            "Veuillez agréer, Madame, Monsieur, l'expression de mes salutations distinguées.",
            "para",
        )
    elif t == 1:
        d.add(f"{first} {last.upper()}", "title")
        d.add(f"{fake.job()} - {random.choice(CITIES)}", "small")
        for sec in ["EXPÉRIENCE PROFESSIONNELLE", "FORMATION", "COMPÉTENCES"]:
            d.add(sec, "bold")
            for _ in range(2):
                d.add(
                    f"{random.randint(2015, 2025)} - {fake.sentence(nb_words=8)}",
                    "normal",
                )
    elif t == 2:
        d.add("COMPTE RENDU DE RÉUNION", "title")
        d.add(
            f"Participants : {', '.join(' '.join(person()) for _ in range(3))}",
            "normal",
        )
        for _ in range(4):
            d.add("- " + fake.sentence(nb_words=12), "normal")
    else:
        d.add(fake.sentence(nb_words=6).rstrip("."), "title")
        for _ in range(5):
            d.add(fake.paragraph(nb_sentences=5), "para")
    return d


# ----------------------------------------------------------------------------- rendu
FONTS = [
    ("Helvetica", "Helvetica-Bold"),
    ("Times-Roman", "Times-Bold"),
    ("Courier", "Courier-Bold"),
    ("Helvetica", "Helvetica-Bold"),
]


def render_pdf(doc: Doc) -> tuple[bytes, str]:
    """Dessine le document ; renvoie le PDF et le texte exact dessiné (vérité terrain OCR)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    regular, bold = FONTS[doc.template % len(FONTS)]
    size = random.choice([10, 11, 12])
    margin = random.choice([50, 60, 70])
    y = height - margin
    drawn = []

    def line(text, font, fs, align="left"):
        nonlocal y
        if y < margin + 20:
            return
        c.setFont(font, fs)
        if align == "center":
            c.drawCentredString(width / 2, y, text)
        elif align == "right":
            c.drawRightString(width - margin, y, text)
        else:
            c.drawString(margin, y, text)
        drawn.append(text)
        y -= fs * 1.6

    for text, style in doc.lines:
        if style == "title":
            y -= 10
            line(text, bold, size + 6, "center")
            y -= 8
        elif style == "header":
            line(text, bold, size + 3)
        elif style == "small":
            line(text, regular, size - 1)
        elif style == "bold":
            line(text, bold, size)
        elif style in ("right", "rightbold"):
            line(text, bold if style == "rightbold" else regular, size, "right")
        elif style == "para":
            for part in simpleSplit(text, regular, size, width - 2 * margin):
                line(part, regular, size)
            y -= 6
        elif style == "field":
            line(text, regular, size + 1)
            y -= 4
        else:
            line(text, regular, size)
    c.showPage()
    c.save()
    return buf.getvalue(), "\n".join(drawn)


def degrade(pdf_bytes: bytes, level: str) -> tuple[Image.Image, dict]:
    """Simule un scan : résolution, rotation, flou, bruit, contraste, compression JPEG."""
    import pymupdf

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        dpi = {"clean": 200, "medium": 150, "hard": 120}[level]
        pix = pdf[0].get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
    params = {"level": level, "dpi": dpi}
    if level != "clean":
        angle = random.uniform(-3, 3) if level == "medium" else random.uniform(-6, 6)
        img = img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255)
        blur = (
            random.uniform(0.3, 0.8) if level == "medium" else random.uniform(0.8, 1.3)
        )
        img = img.filter(ImageFilter.GaussianBlur(blur))
        arr = np.asarray(img).astype(np.float32)
        noise = 8 if level == "medium" else 18
        arr = (
            arr * random.uniform(0.85, 1.0)
            + random.uniform(0, 25)
            + np.random.normal(0, noise, arr.shape)
        )
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        q = 60 if level == "medium" else 35
        b = io.BytesIO()
        img.save(b, "JPEG", quality=q)
        img = Image.open(io.BytesIO(b.getvalue())).convert("L")
        params.update(
            angle=round(angle, 2), blur=round(blur, 2), noise=noise, jpeg_quality=q
        )
    return img, params


def build(out: Path, n_train: int, n_test: int, seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    Faker.seed(seed)
    makers = {
        ("facture", "facture"): lambda t: gen_facture(t),
        ("facture", "recu"): lambda t: gen_recu(t),
        **{
            ("attestation", s): (lambda s: lambda t: gen_attestation(s, t))(s)
            for s in ("scolarite", "travail", "stage")
        },
        **{
            ("formulaire", s): (lambda s: lambda t: gen_formulaire(s, t))(s)
            for s in ("inscription", "conge")
        },
        ("autre", None): lambda t: gen_autre(t),
    }
    counter = 0
    for split, n, templates in (("train", n_train, [0, 1, 2]), ("test", n_test, [3])):
        for (cat, sub), maker in makers.items():
            count = (
                n * 2 if cat == "autre" else n
            )  # un peu plus d'exemples « autre », plus variés
            for k in range(count):
                t = templates[k % len(templates)]
                doc = maker(t)
                counter += 1
                doc_id = f"{cat}_{sub or 'x'}_{split}_{counter:04d}"
                folder = out / split / cat
                folder.mkdir(parents=True, exist_ok=True)
                pdf_bytes, text = render_pdf(doc)
                (folder / f"{doc_id}.pdf").write_bytes(pdf_bytes)
                level = random.choices(["clean", "medium", "hard"], weights=[3, 5, 2])[
                    0
                ]
                img, params = degrade(pdf_bytes, level)
                img.save(folder / f"{doc_id}.png")
                (folder / f"{doc_id}.json").write_text(
                    json.dumps(
                        {
                            "id": doc_id,
                            "split": split,
                            "category": cat,
                            "subtype": sub,
                            "template": t,
                            "fields": doc.fields,
                            "text": text,
                            "degradation": params,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
    print(f"{counter} documents générés dans {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data/synthetic"))
    ap.add_argument(
        "--train", type=int, default=30, help="documents d'entraînement par sous-type"
    )
    ap.add_argument(
        "--test", type=int, default=12, help="documents de test par sous-type"
    )
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    build(args.out, args.train, args.test, args.seed)
