# Journal des étapes

## Étape 0 — Environnement et structure du projet

**Objectif** : préparer les outils et organiser le code avant d'écrire la moindre ligne de logique.

**Ce qu'on a fait**
- Créé l'arborescence du projet (voir README).
- Ajouté `.gitignore` (secrets et données lourdes exclus du dépôt) et un `requirements.txt` vide qui grandira étape par étape.

**Pourquoi cette organisation**
- Séparer `backend/` (le serveur) et `frontend/` (l'interface) : ce sont deux programmes distincts
  qui communiquent par HTTP. On pourrait remplacer l'un sans toucher à l'autre.
- Dans le backend, un dossier par responsabilité (IA, routes, base, sécurité...) : quand le
  professeur demande « où est la classification ? », la réponse est évidente.
- Les fichiers `__init__.py` font de chaque dossier un *package* Python, ce qui permet d'écrire
  `from app.ai.ocr import ...`.

**Pourquoi un environnement virtuel (`.venv`)**
Chaque projet a ses propres versions de bibliothèques. L'environnement virtuel les isole :
installer FastAPI pour DocuSense ne casse pas vos autres projets.

**Environnement constaté (Windows)**

| Outil | État | Rôle |
|---|---|---|
| Python 3.13.8 | Installé | Langage du projet |
| PostgreSQL 18.3 (et 17) | Installé | Base de données (étape 7) |
| Docker 28.5 | Installé | Déploiement (étape 12) |
| Tesseract 5.5.3 | Installé (langues : eng, fra, osd) | Moteur OCR (étape 3) |

**Installation de Tesseract (ce qu'il faut retenir)**
- Installateur Windows de l'université de Mannheim ; seule la langue **French** a été ajoutée
  (98 Mo au lieu de 407 Mo pour toutes les langues). `osd` sert à détecter l'orientation de la page.
- Le dossier `C:\Program Files\Tesseract-OCR` a été ajouté au **Path** : c'est la liste des dossiers
  où Windows cherche un programme quand on tape son nom.
- Piège rencontré : VS Code transmet à ses terminaux le Path lu à son démarrage. Après une
  modification du Path, il faut fermer complètement VS Code (ou recharger le Path dans le terminal).

## Étape 1 — Catégories, champs et normalisation

**Objectif** : décider précisément CE QU'ON EXTRAIT, avant de savoir COMMENT l'extraire.

**Fichiers créés**
- `backend/app/schemas/fields.py` : catégories, sous-types et champs (source unique de vérité).
- `backend/app/ai/extraction/normalize.py` : mise au format standard des dates, montants, devises, ICE.
- `tests/test_etape1.py` : 27 tests automatiques (`python -m pytest tests -v`).

**Décisions et justifications**
- **4 catégories dont « autre »** : le système doit pouvoir dire « je ne reconnais pas ce
  document » plutôt que classer un CV comme facture. C'est une mesure de fiabilité.
- **Sous-types** : une facture et un reçu de caisse n'ont pas les mêmes champs (un reçu n'a
  ni numéro de facture, ni client, ni TVA détaillée). Le sous-type fixe la liste exacte.
- **Une source unique de vérité** : extraction, base, interface, export et évaluation lisent
  tous `fields.py`. Ajouter un champ = une seule ligne à écrire, aucun risque d'oubli.
- **Chaque champ a un type, un caractère obligatoire et une stratégie** (règles ou LLM).
- **Normalisation** : dates en AAAA-MM-JJ, montants en nombre, devise à part, `None` si absent.
  Sans elle, « 14/11/2026 » et « 14 novembre 2026 » compteraient comme une erreur en évaluation.
- **`canonical()`** : pour comparer deux réponses, on ignore majuscules, accents et espaces.

**Points techniques à savoir expliquer**
- Montant ambigu « 1,234 » : avec 3 chiffres après la virgule, c'est un séparateur de milliers ;
  avec 1 ou 2 chiffres (« 72,99 »), c'est une décimale. Si virgule ET point sont présents,
  le dernier des deux est le séparateur décimal.
- Une date impossible (31/02) renvoie `None` : on préfère « je ne sais pas » à une valeur fausse.
- Les tests paramétrés (`@pytest.mark.parametrize`) vérifient de nombreux cas avec un seul test.

## Étape 2 — Générateur de documents synthétiques

**Objectif** : disposer de documents avec leur **vérité terrain** (les bonnes réponses), sans
annoter à la main.

**Fichiers** : `data/generator/generate.py`, `tests/test_etape2.py`.

**Commande** : `python data/generator/generate.py --out data/synthetic --train 30 --test 12 --seed 42`
→ 378 documents (30 d'entraînement + 12 de test par sous-type, le double pour « autre »).

**Ce que produit chaque document**
- `<id>.pdf` : PDF « natif » (texte sélectionnable, comme une facture générée par un logiciel) ;
- `<id>.png` : la même page transformée en image dégradée, qui imite un scan ;
- `<id>.json` : la vérité terrain (catégorie, sous-type, champs normalisés, texte exact, dégradations).

**Pourquoi des données synthétiques**
- Aucun jeu public d'attestations, ni de factures françaises avec nos champs.
- Annoter à la main 300 documents prendrait des jours ; ici la vérité terrain est connue
  d'avance, puisque c'est nous qui avons écrit le document.
- Limite assumée : les résultats sur synthétique sont optimistes. Les jeux publics réels et
  les documents réels anonymisés serviront à le vérifier (étape 11).

**Choix de conception**
- **4 gabarits par sous-type** (libellés, police, format de date et de montant différents) :
  « Facture N° : » / « N° de facture : » / « Facture n° » / « Réf. facture : ».
- **Séparation entraînement / test PAR GABARIT** : gabarits 0 à 2 en entraînement, gabarit 3
  uniquement en test. Le test mesure la capacité à lire une mise en page JAMAIS VUE. Avec une
  séparation au hasard, le même gabarit serait des deux côtés et les scores seraient gonflés
  (une forme de fuite d'information).
- **3 niveaux de dégradation** (propre 30 %, moyen 50 %, difficile 20 %) : résolution, rotation,
  flou, bruit, compression JPEG. Le niveau est noté dans le JSON pour analyser les résultats par niveau.
- **Graine aléatoire (`--seed 42`)** : relancer donne exactement les mêmes documents.
  Les expériences sont donc reproductibles, ce qu'un jury peut demander.
- **Données marocaines réalistes** : noms, villes, écoles, ICE à 15 chiffres, dirhams.
- **Champs optionnels parfois absents** (ICE dans 80 % des factures, client dans 90 %) : la
  vérité terrain contient alors `null`, ce qui permet de mesurer si le système invente une valeur.

## Étape 3 — Lecture des documents et OCR

**Objectif** : transformer n'importe quel document (PDF ou image) en texte.

**Fichiers**
- `backend/app/config.py` : réglages (moteur, langues, prétraitement, chemin de Tesseract).
- `backend/app/ai/ocr/base.py` : `DocumentReader` (PDF natif ou OCR) et l'interface `OCREngine`.
- `backend/app/ai/ocr/tesseract.py` : le moteur Tesseract.
- `backend/app/ai/ocr/preprocess.py` : redressement, agrandissement, débruitage.
- `experiments/common.py`, `experiments/eval_ocr.py` : expérience 1 (CER / WER).
- `tests/test_etape3.py`.

**Décisions et justifications**
- **PDF natif lu directement (PyMuPDF), OCR seulement pour les scans** : un PDF produit par un
  logiciel contient déjà son texte ; le lire est instantané et exact. L'OCR ne sert que quand
  la page n'est qu'une image (moins de 40 caractères de texte natif).
- **Interface `OCREngine`** : chaque moteur respecte le même contrat (image → texte + confiance).
  On peut ajouter PaddleOCR sans toucher au reste : c'est ce qui rend les comparaisons simples.
- **`image_to_data`** plutôt que `image_to_string` : on obtient la confiance de chaque mot,
  qui servira à décider si un document doit être vérifié par un humain.
- **Chemin de Tesseract dans la configuration** : l'OCR marche même si le Path Windows ne l'est pas.
- **Prétraitement** : redressement par profil de projection, agrandissement si basse résolution,
  filtre médian si l'image est bruitée. Pas de binarisation brutale.

**Le profil de projection (à savoir expliquer)**
On compte les pixels noirs de chaque ligne horizontale. Texte droit : le profil alterne nettement
lignes pleines / interlignes vides. Texte penché : tout se mélange. On teste des angles de −8° à +8°
(par pas de 1°, puis 0,2° autour du meilleur) et on garde le plus contrasté.
Note : une méthode plus courante (`cv2.minAreaRect`) a été écartée : sur une page entière, elle
détectait jusqu'à 7° sur des pages droites et faisait passer le CER de 1 % à 22 %.

**Métriques**
- **CER** (Character Error Rate) = (substitutions + suppressions + insertions) / nombre de
  caractères attendus. 0 = parfait ; 0,05 = 5 caractères faux sur 100.
- **WER** : même calcul au niveau des mots (plus sévère : une lettre fausse rend le mot faux).
- Limite constatée : le CER compare des séquences, il pénalise un ordre de lecture différent
  (bloc des totaux lu après le pied de page) même si chaque mot est juste.

**Commande** : `python -m experiments.eval_ocr` → `experiments/results/exp1_ocr.csv`

**Résultats de l'expérience 1 (Tesseract 5.5.3, Windows, 108 images de test)**

| Niveau | n | CER sans → avec prétraitement | WER sans → avec | Temps/page sans → avec |
|---|---|---|---|---|
| Global | 108 | 6,84 % → 3,76 % | 8,94 % → 5,48 % | 1,30 s → 1,37 s |
| Propre | 34 | 1,31 % → 1,31 % | 2,41 % → 2,41 % | 1,21 s → 1,20 s |
| Moyen | 63 | 3,12 % → 2,92 % | 4,78 % → 3,55 % | 1,41 s → 1,45 s |
| Difficile | 11 | 45,21 % → 16,14 % | 52,96 % → 26,01 % | 0,97 s → 1,39 s |

**Analyse**
1. Le prétraitement divise l'erreur globale presque par deux (−45 %) pour +0,07 s par page.
2. Sur les images propres, résultat identique : la page est droite, l'angle estimé est sous 0,4°,
   donc aucune rotation. Le prétraitement ne dégrade pas ce qui est déjà bon (c'était le défaut
   de la méthode `minAreaRect`).
3. Le gain est concentré sur les images difficiles : CER divisé par 2,8. Sans redressement,
   Tesseract s'effondre au-delà de quelques degrés d'inclinaison.
4. Les images difficiles sont plus RAPIDES sans prétraitement (0,97 s) : Tesseract renonce à lire
   une partie de la page penchée. Plus rapide ne veut pas dire meilleur.
5. Il reste 16 % d'erreur sur les images difficiles : la rotation se corrige, mais le flou fort,
   la basse résolution (120 DPI) et la compression JPEG (qualité 35) détruisent de l'information
   qu'aucun prétraitement ne peut recréer.
6. Prudence statistique : le niveau difficile ne compte que 11 images ; l'ordre de grandeur est
   fiable, le chiffre exact l'est moins.

**Décision** : prétraitement activé par défaut (`OCR_PREPROCESS=true`).

## Étape 4 — Classification des documents

**Objectif** : reconnaître le type d'un document (facture, attestation, formulaire, autre) à partir de son texte.

**Fichiers**
- `backend/app/ai/classification/base.py` : contrat `Classifier`, nettoyage du texte, fabrique `get_classifier`.
- `backend/app/ai/classification/keywords.py` : méthode 1, repère de base par mots-clés.
- `backend/app/ai/classification/tfidf.py` : méthode 2, TF-IDF + régression logistique.
- `experiments/train_classifier.py` : entraînement (avec augmentation par bruit OCR simulé).
- `experiments/eval_classification.py` : expérience 2.
- `tests/test_etape4.py` : 7 tests.

**Commandes**
- `python -m experiments.train_classifier` → `backend/models/tfidf_classifier.joblib`
- `python -m experiments.eval_classification` → `experiments/results/exp2_classification.csv`

**Décisions et justifications**
- **Un repère de base (mots-clés)** : un modèle d'apprentissage n'a d'intérêt que s'il bat nettement
  la méthode la plus naïve.
- **TF-IDF + régression logistique** : peu de données (270 documents), pas de GPU, besoin d'un
  modèle rapide, explicable et qui donne des probabilités.
- **N-grammes de caractères (3 à 5)** en plus des mots : robustes aux mots abîmés par l'OCR.
- **Chiffres remplacés par 0** : on apprend la forme (« total ttc : 0 000,00 dh »), pas les valeurs.
- **Augmentation de données** : 2 copies bruitées par document d'entraînement (5 % et 12 % de
  caractères abîmés) → 810 textes ; le modèle s'habitue au texte OCR sans OCRiser l'entraînement.
- **Seuil de 0,6** : en dessous, le document est classé « autre » au lieu d'être forcé.
- **`class_weight="balanced"`** : les attestations (3 sous-types) ne dominent pas les autres catégories.

**Résultats de l'expérience 2 (108 documents de test)**

| Entrée | Classifieur | Accuracy | F1 macro | F1 facture | F1 autre | Confiance moyenne |
|---|---|---|---|---|---|---|
| Texte natif | Mots-clés | 91,7 % | 0,903 | 0,842 | 0,769 | 0,973 |
| Texte natif | TF-IDF | 100 % | 1,000 | 1,000 | 1,000 | 0,992 |
| OCR Tesseract | Mots-clés | 91,7 % | 0,903 | 0,842 | 0,769 | 0,970 |
| OCR Tesseract | TF-IDF | 100 % | 1,000 | 1,000 | 1,000 | 0,992 |

**Analyse**
1. Les 9 erreurs des mots-clés sont toutes du même type : des articles (« autre ») classés facture.
   Cause : le comptage cherche des morceaux de texte, pas des mots. « ice » est trouvé dans
   « pol**ice** » ou « just**ice** », « recu » dans « **recu**ler ». Corriger une règle en crée une autre :
   c'est la limite des règles écrites à la main.
2. Le TF-IDF bat le repère de 8,3 points d'accuracy (F1 « autre » de 0,769 à 1,000).
3. L'OCR ne dégrade rien (mêmes scores sur texte natif et OCR) : n-grammes de caractères et
   augmentation par bruit simulé rendent le modèle robuste à 3,76 % de CER.
4. Les mots qui pèsent pour « attestation » sont « le, que, est, au, la » : le modèle a appris
   qu'une attestation est rédigée en phrases, alors qu'une facture ou un formulaire est une suite
   de libellés et de nombres (« 000 00 », « prenom », « date de »). Indice valable mais fragile.
5. Le test « autre » ne contient que des articles, un type jamais vu à l'entraînement (lettres,
   CV, comptes rendus) : le modèle généralise, mais sur un seul type.
6. **100 % n'est pas une victoire à présenter tel quel** : les documents viennent tous du même
   générateur, au vocabulaire très typé. Ce score mesure surtout la cohérence de notre générateur.
   La vraie mesure viendra à l'étape 11 sur des documents réels (XFUND, SROIE, RVL-CDIP).

## Étape 5 — Extraction par règles et contrôles de cohérence

**Objectif** : trouver dans le texte la valeur de chaque champ défini dans `fields.py`, puis vérifier
que l'ensemble est cohérent.

**Fichiers**
- `backend/app/ai/extraction/base.py` : `FieldValue` (valeur, confiance, source, alertes), `ExtractionResult`, contrat `Extractor`.
- `backend/app/ai/extraction/rules.py` : l'extraction par règles (libellé puis valeur).
- `backend/app/ai/extraction/validators.py` : contrôles de cohérence, ancrage dans le texte, confiance globale.
- `experiments/common.py` : ajout de `values_match` et `FieldScorer` (précision, rappel, F1, Exact Match, invention).
- `experiments/eval_extraction.py` : expérience 3 ; `experiments/demo_extraction.py` : démonstration sur un document.
- `tests/test_etape5.py` : 10 tests.

**Commandes**
- `python -m experiments.eval_extraction`
- `python -m experiments.demo_extraction` (ou suivi d'un identifiant de document)

**Décisions et justifications**
- **Libellé puis valeur** : la plupart des champs suivent un libellé (« Total TTC : »). On cherche le
  libellé, puis la valeur au bon format sur la même ligne, sinon la ligne suivante.
- **Confiance selon la façon dont la valeur a été trouvée** : 0,9 derrière un libellé sur la même ligne,
  0,75 sur la ligne suivante, 0,5 en solution de repli (première date du texte, première ligne d'en-tête).
- **Ordre de priorité des dates** : « Fait à …, le » puis « délivrée le » puis « Date : », pour ne pas
  prendre la date de naissance ; pour les formulaires, on exclut naissance, début et fin de congé.
- **Texte aplati pour le bénéficiaire** : les retours à la ligne sont remplacés par des espaces,
  ce qui règle le nom coupé sur deux lignes découvert à l'étape 2.
- **Contrôles (validators.py)** : HT + TVA = TTC à 0,05 près ; un montant manquant est déduit des deux
  autres (alerte « calcule ») ; date future = avertissement seulement ; champ obligatoire manquant signalé.
- **Ancrage (`is_grounded`)** : préparé pour l'étape 6, il vérifiera qu'une valeur proposée par le LLM
  figure bien dans le texte.

**Résultats de l'expérience 3 (84 documents de test avec champs, catégorie fournie)**

| Entrée | Précision | Rappel | F1 micro | F1 macro | Exact Match | Taux d'invention |
|---|---|---|---|---|---|---|
| Texte natif | 1,000 | 0,930 | 0,964 | 0,905 | 58,3 % | 0 % |
| OCR Tesseract | 0,985 | 0,916 | 0,949 | 0,894 | 53,6 % | 0 % |

**Analyse : deux familles d'erreurs**
1. **Erreurs des règles (généralisation)** : `numero_facture` (0/12) et `reference` (0/23) à F1 = 0.
   Le gabarit 3, jamais vu, utilise d'autres libellés (« Réf. facture : », « N° : »). Les règles,
   écrites à partir des gabarits 0 à 2, ne les reconnaissent pas. Même cause sur le texte natif :
   ce n'est pas l'OCR, c'est la règle.
2. **Erreurs de l'OCR** : « Ilyas » lu « llyas », « Technotogie », « AI Andalous », 23 lu 28, 09 lu 05.
   La règle a trouvé le bon endroit, mais le texte lu était faux. Les chiffres confondus sont les plus
   dangereux : la date reste plausible et aucun contrôle ne peut la détecter.
3. **Les règles n'inventent jamais** (taux d'invention 0 %, précision ≈ 1) : quand elles ne trouvent
   pas, elles renvoient `None` et le champ est signalé « obligatoire manquant ».
4. **La confiance reflète l'incertitude** : sur le gabarit 3, la date et le fournisseur sont trouvés
   en repli (confiance 0,5) ; « Total hors taxes » n'est pas reconnu, mais le contrôle le **calcule**
   à partir du TTC et de la TVA.
5. **L'OCR coûte peu** : 1,5 point de F1 entre texte natif et OCR.

**Pourquoi ne pas simplement ajouter « Réf. facture » aux règles ?** Ce serait régler le système en
regardant le test : une fuite d'information. En production, les libellés inconnus sont, par
définition, inconnus. C'est la motivation de l'étape 6 : un LLM comprend que « Réf. facture » désigne
le numéro de facture sans qu'on le lui ait écrit.

## Étape 6 — LLM local et extraction hybride

**Objectif** : traiter ce que les règles ne savent pas faire (libellés inconnus, texte libre) avec un
LLM pré-entraîné, sans perdre leur fiabilité.

**Installation** : Ollama 0.40.16 (installateur Windows, qui ajoute lui-même son dossier au Path),
puis `ollama pull qwen2.5:3b` (1,9 Go). Premier test :
`ollama run qwen2.5:3b "Quel est le numéro de facture dans : Réf. facture : INV-2024-1688 ?"`
→ réponse « INV20241688 » : le modèle a compris la question, mais a **supprimé les tirets**.

**Fichiers**
- `backend/app/ai/llm_client.py` : appel HTTP au service Ollama (localhost:11434), schéma JSON, température 0, cache.
- `backend/app/ai/extraction/llm.py` : extraction de tous les champs par le LLM.
- `backend/app/ai/extraction/hybrid.py` : règles d'abord, LLM pour le texte libre et les champs manquants.
- `backend/app/ai/classification/llm.py` : classification « zero-shot » par le LLM.
- `experiments/eval_extraction.py`, `eval_classification.py`, `demo_extraction.py` : LLM et hybride ajoutés.
- `tests/test_etape6.py` : 8 tests avec un faux LLM (monkeypatch).

**Décisions et justifications**
- **LLM local (Ollama + Qwen 2.5 3B)** : les documents ne quittent pas la machine (données personnelles),
  gratuit, sans compte. Limite : lent sans carte graphique.
- **Schéma JSON** (`format` d'Ollama) : la réponse a toujours les bons champs et les bons types.
- **Température 0** : même question, même réponse ; indispensable pour évaluer.
- **Consigne « recopie caractère par caractère »** : réponse au défaut observé (tirets supprimés).
- **Hybride** : les règles gardent les dates et montants (précision ≈ 1) ; le LLM traite le texte libre
  et les champs que les règles n'ont pas trouvés ; un seul appel par document.
- **Garde-fous** : une valeur textuelle du LLM absente du texte reçoit l'alerte `non_trouve_dans_texte`
  et sa confiance est divisée par deux ; si Ollama est éteint, l'hybride se replie sur les règles.
- **Cache des réponses** dans les expériences : relancer une évaluation ne refait pas les appels.

**Premier essai de l'expérience 3 (12 documents, texte OCR) — hybride version 1**

| Extracteur | Précision | Rappel | F1 micro | Exact Match | Secondes par document |
|---|---|---|---|---|---|
| Règles | 0,969 | 0,886 | 0,925 | 33,3 % | 0,0 |
| LLM seul | 0,775 | 0,786 | 0,780 | 8,3 % | 15,8 |
| Hybride v1 | 0,803 | 0,814 | 0,809 | 8,3 % | 10,7 |

Démonstration sur `facture_facture_test_0271` : numéro « INV-2024-1688 » trouvé par le LLM, **avec ses
tirets** (la consigne « recopie caractère par caractère » a corrigé le défaut du premier test), 28,5 s.

**Ce que le LLM a bien fait** : `numero_facture` de 0 à 1,0 et `reference` de 0 à 0,909, les deux
champs à libellés inconnus. C'était l'objectif.

**Ce qu'il a abîmé** (alors que les règles avaient trouvé juste, avec une confiance de 0,9) :
- `periode` : « année universitaire 2024/2025 » réduit à « 2024/2025 » ;
- `objet` : le titre « DEMANDE D'AUTORISATION DE CONGÉ » pris pour le motif ;
- `beneficiaire` : civilité ajoutée (« M. Lucas BENNANI ») ; `marchand` : adresse ajoutée ;
- invention : « CERTIFICAT DE STAGE » donné comme référence absente. Le contrôle d'ancrage ne
  l'a pas détectée, car ces mots figurent bien dans le texte (limite du contrôle) ;
- LLM seul : dates fausses (21/02 lu 08/03) et nom déformé (« LEBREVR ») : on garde les règles pour les dates.

**Cause** : la v1 donnait toujours la priorité au LLM pour les champs de texte libre.
**Correction (hybride v2)** : le LLM ne traite que les champs non trouvés par les règles, et les
champs de texte libre trouvés en solution de repli (confiance < 0,75).
**Méthode** : ce choix est validé sur des documents d'entraînement (`--split train`), pas sur le test,
pour éviter la fuite d'information. Petit échantillon : 1 seul champ absent attendu, d'où un
« taux d'invention » de 100 % (1 sur 1) à interpréter avec prudence.

**Validation de l'hybride v2 (24 documents d'entraînement, texte OCR)**

| Extracteur | Précision | Rappel | F1 micro | Exact Match | Secondes par document |
|---|---|---|---|---|---|
| Règles | 0,964 | 0,937 | 0,950 | 70,8 % | 0,0 |
| LLM seul | 0,803 | 0,797 | 0,800 | 16,7 % | 15,8 |
| Hybride v2 | 0,917 | 0,923 | 0,920 | 62,5 % | 6,8 |

**Lecture**
- La v2 a réglé le problème de la v1 : `periode` revient à 1,0 (le LLM n'y touche plus).
- Biais de cette validation : ce sont des gabarits 0 à 2, ceux pour lesquels les règles ont été
  écrites (100 % sur texte natif). Le principal apport du LLM, les libellés inconnus, ne peut pas s'y voir.
- Quand les règles échouent ici, c'est presque toujours parce que l'OCR a abîmé le texte. Le LLM
  remplace alors un « rien » par une valeur fausse :
  - reçu : OCR « TOTAL A PAYER : / Espèces / 96.12 DH / 100.00 » → le LLM prend 100,00 (les espèces) ;
  - attestation : « CIN n° CC361805 » pris pour la référence ;
  - congé : OCR « Date : 1505/2026 » (15/05/2026 collé) pris pour le numéro de dossier ;
  - fournisseur, organisme, marchand trouvés en repli : le LLM ajoute l'adresse ;
  - bénéficiaire : le LLM ajoute la civilité (« M. MARTIN Zineb »).
- Bug trouvé : le LLM écrit parfois la chaîne "null" au lieu de la valeur null.

**Corrections (hybride v3)**
1. Une **consigne par champ** (`hint` dans `fields.py`) transmise au LLM : nom sans adresse,
   sans civilité, total ≠ espèces, référence ≠ CIN, dossier ≠ date, objet ≠ titre du formulaire,
   période recopiée en entier. Ces consignes sont aussi notre convention d'annotation.
2. Les réponses "null", "N/A", "inconnu"… sont traitées comme vides.

**Validation de l'hybride v3 (mêmes 24 documents)**

| Extracteur | F1 v2 → v3 | Exact Match v2 → v3 |
|---|---|---|
| Règles | 0,950 → 0,950 | 70,8 % → 70,8 % |
| LLM seul | 0,800 → **0,880** | 16,7 % → **41,7 %** |
| Hybride | 0,920 → 0,927 | 62,5 % → 66,7 % |

**Lecture**
- Les consignes par champ ont nettement aidé le LLM seul (+8 points de F1, Exact Match ×2,5) ;
  dans l'hybride, `total_ttc` passe à 1,0 (le total n'est plus confondu avec les espèces).
- Mais certaines formulations ont créé de nouvelles erreurs, typiques d'un petit modèle :
  - le LLM **recopie le format du prompt** : « Riad Fournitures » rendu « Fournitures — Riad »
    (le tiret « — » vient de notre mise en forme « champ : libellé — consigne ») ;
  - il **recopie la consigne** quand l'information manque : objet = « formation ou motif de congé »
    alors que la ligne « Motif » avait disparu à l'OCR ;
  - « prénom et nom » l'a poussé à **inverser** l'ordre (« KETTANI Camille », « Zineb MARTIN ») ;
  - quand l'information manque dans le texte OCR, il prend la valeur la plus proche (une date pour la
    référence ou le numéro de dossier) au lieu de répondre null.
- Corrections de formulation (v3.1) : mise en forme « champ (libellé). Description : … », règle
  « ne recopie jamais une description », consigne « dans l'ordre exact du document ».
- **Règle d'arrêt** : après v3.1, on cesse de régler le prompt. Chaque nouvelle consigne corrige
  quelques cas et en casse d'autres ; un modèle de 3 milliards de paramètres a ses limites.

**Résultat final de l'expérience 3 (TEST, 84 documents, gabarit jamais vu, texte OCR, hybride v3.1)**

| Extracteur | Précision | Rappel | F1 micro | Exact Match | Taux d'invention | Secondes par document |
|---|---|---|---|---|---|---|
| Règles | 0,985 | 0,916 | 0,949 | 53,6 % | 0 % | 0,0 |
| LLM seul | 0,928 | 0,930 | 0,929 | 57,1 % | 86,7 % | 15,7 |
| **Hybride** | 0,959 | **0,984** | **0,971** | **76,2 %** | 86,7 % | 6,7 |

**Analyse**
1. L'hybride est le meilleur : F1 de 0,949 à 0,971, et surtout Exact Match de 53,6 % à 76,2 %
   (+22,6 points). Trois documents sur quatre ne demandent plus aucune correction, contre un sur deux.
2. Le gain vient exactement d'où on l'attendait : `numero_facture` de 0 à 1,0 et `reference` de 0 à
   0,712, les deux champs à libellés inconnus du gabarit 3.
3. Le LLM seul fait moins bien que les règles (0,929) : il reformule la période (« du … au ce jour »),
   oublie des montants (HT et TVA à 0,737) et est 2,3 fois plus lent que l'hybride.
4. **Le prix à payer : les inventions.** Quand la référence est absente du document, le LLM en
   propose une quand même (« 2026/2027 », « 3 octobre 2026 »). La précision baisse un peu
   (0,985 → 0,959). Le contrôle d'ancrage ne les détecte pas, car ces valeurs figurent dans le texte
   (ce sont d'autres informations). Ces valeurs ont une confiance de 0,7 : elles seront marquées
   « à vérifier ». Perspective : un contrôle de format de la référence.
5. Les erreurs restantes des trois méthodes sont identiques et viennent de l'OCR (« llyas »,
   « Technotogie », 23 lu 28) : c'est le plancher fixé par la lecture, que seule la vérification
   humaine peut corriger.
6. Comparaison validation / test : en validation (gabarits connus), l'hybride était légèrement sous
   les règles (0,927 contre 0,950) ; sur le test (gabarit inconnu), il les dépasse nettement. Son
   intérêt dépend donc de la fréquence des mises en page inconnues, qui est élevée dans la réalité.

**Classification par LLM en zero-shot (expérience 2 complétée, 108 textes OCR de test)**

| Classifieur | Entraînement | Accuracy | F1 macro | Confiance moyenne | Vitesse |
|---|---|---|---|---|---|
| Mots-clés | aucun (règles écrites à la main) | 91,7 % | 0,903 | 0,970 | instantané |
| TF-IDF | 810 textes, quelques secondes | 100 % | 1,000 | 0,992 | quelques millisecondes |
| LLM zero-shot | aucun (modèle pré-entraîné) | 100 % | 1,000 | 0,941 | plusieurs secondes |

**Lecture**
- Le LLM atteint 100 % **sans aucun exemple d'entraînement** : la description des catégories lui suffit.
- Sur ces données synthétiques, TF-IDF et LLM sont à égalité : le jeu est trop facile pour les départager.
  Les documents réels (étape 11) le feront.
- La confiance du LLM est **déclarée** par le modèle lui-même (il écrit un nombre) ; celle du TF-IDF est une
  **probabilité calculée**. Seule la seconde est fiable pour fixer un seuil comme « en dessous de 0,6 → autre ».

**Décision** : le TF-IDF reste le classifieur de production (des milliers de fois plus rapide, probabilité
calculée, fonctionne même si Ollama est arrêté). Le LLM reste disponible par configuration (`CLASSIFIER=llm`).

**Incident d'environnement (à retenir)** : la commande `$env:Path = ...` **remplace** tout le Path du terminal
et avait désactivé `.venv` sans que l'affichage `(.venv)` change. Conséquences : `httpx` installé dans le
Python global, puis modèle enregistré avec scikit-learn 1.9.1 relu par la version 1.7.2 du Python global
(erreur `no attribute 'multi_class'`). Vérification : `python -c "import sys; print(sys.executable)"`.
Pour ajouter un dossier sans rien enlever : `$env:Path += ";<dossier>"`.

---

## Étape 6 (complément) — Lisibilité des résultats et contrôle des identifiants

**Problème** : en relisant les résultats comme le ferait le professeur, deux affichages paraissaient
bizarres, et une faiblesse réelle restait ouverte.

**1. Affichage des résultats** (`experiments/common.py`, `experiments/eval_extraction.py`)
- Le temps du LLM s'affichait 0,0 s quand les réponses venaient du cache. La colonne indique maintenant
  « cache ». Pour mesurer le vrai temps : `python -m experiments.eval_extraction --no-cache` (environ 30 min).
- Le taux d'invention (86,7 %) était affiché seul. Le tableau donne maintenant ses deux composantes :
  `champs_vides_attendus` (15 sur le test) et `inventions` (13). Les 15 champs vides étaient tous des
  `reference` d'attestations sans référence.

**2. Diagnostic sur le jeu de VALIDATION** (`--split train --limit 24`), pas sur le test
- `reference` → « 26 février 2026 » (une date) et « N° » (un libellé sans chiffre) ;
- `numero_dossier` → « 22/05/2026-4/06/2026-1505/2026 » (des dates collées).
Le contrôle d'ancrage ne pouvait rien : ces valeurs sont bien dans le texte, mais ce ne sont pas des identifiants.

**3. Règle ajoutée** (`validators.py`, 3 tests dans `test_etape6.py`, 67 tests au total)
Un identifiant (`numero_facture`, `reference`, `numero_dossier`) doit contenir au moins un chiffre et ne
doit pas contenir de date. Sinon : champ vidé, alerte `identifiant_refuse`, valeur refusée citée dans les
avertissements (la personne qui vérifie la voit). L'année scolaire « 2026/2027 », vue seulement sur le test,
n'est volontairement PAS traitée : ce serait régler le système sur le test.

**Résultats**

| Hybride (texte OCR) | F1 micro | Exact Match | Inventions |
|---|---|---|---|
| Validation, avant → après | 0,948 → 0,954 | 75,0 % → 79,2 % | 1/2 → 0/2 |
| **Test, avant → après (mesure finale)** | **0,971 → 0,982** | **76,2 % → 89,3 %** | **13/15 → 2/15** |

Résultat final sur le test (84 documents, gabarit jamais vu, texte OCR) :

| Extracteur | Précision | Rappel | F1 micro | Exact Match | Inventions |
|---|---|---|---|---|---|
| Règles | 0,985 | 0,916 | 0,949 | 53,6 % | 0/15 |
| LLM seul | 0,938 | 0,930 | 0,934 | 60,7 % | 8/15 |
| **Hybride** | **0,980** | **0,984** | **0,982** | **89,3 %** | 2/15 |

**Lecture honnête**
- Le gain est plus grand sur le test que sur la validation parce que le test contient beaucoup plus de
  références absentes (15 contre 2) : la règle y avait davantage d'erreurs à corriger.
- Il reste 2 inventions (les années scolaires « 2026/2027 » et « 2025/2026 ») et des erreurs que seul un
  humain peut corriger : erreurs d'OCR (« llyas », « Technotogie », un 3 lu comme un 8).
- Ces chiffres restent mesurés sur des données synthétiques ; l'étape 11 les vérifiera sur des documents réels.

---

## Étape 7 — Base de données PostgreSQL

**Objectif** : garder une trace de chaque document, de ce que la machine a extrait, de ce que
l'humain a corrigé, et relier pour la première fois toute la chaîne d'IA de bout en bout.

**7.1 Installation**
- Bibliothèques : `sqlalchemy` (tables en Python), `psycopg[binary]` (pilote PostgreSQL),
  `python-dotenv` (lecture du fichier `.env`).
- Base et utilisateur dédiés, créés dans `psql -U postgres` :
  `CREATE USER documind WITH PASSWORD '...'; CREATE DATABASE documind OWNER documind;`
  On n'utilise pas le compte `postgres`, qui a tous les droits sur toutes les bases.
- `.env` (jamais publié) contient `DATABASE_URL=postgresql+psycopg://documind:...@localhost:5432/documind` ;
  `.env.example` (publié) montre le format. Sans `.env`, le projet utilise un fichier SQLite local.
- Vérification : PostgreSQL 18.3 répond.

**7.2 Les tables** (`backend/app/db/models.py`)

| Table | Contenu | Pourquoi |
|---|---|---|
| `users` | comptes | chaque utilisateur ne voit que ses documents (connexion à l'étape 8) |
| `documents` | fichier (nom, type, empreinte SHA-256, chemin), statut, catégorie, confiances, texte lu | historique, filtres, doublons |
| `extractions` | champs en JSONB, version `auto` et version `validated` | la proposition de la machine n'est jamais écrasée |
| `corrections` | une ligne par champ corrigé : avant, après, source (règles / LLM) | vrais taux d'erreur par champ et par méthode |

Choix : identifiant UUID (impossible à deviner dans une adresse web) ; contrainte unique
(propriétaire, empreinte) contre les doublons ; champs en JSONB (une facture et une attestation
n'ont pas les mêmes champs) ; statut en liste fermée (`en_cours`, `a_verifier`, `traite`,
`valide`, `erreur`) ; fichier sur le disque, pas dans la base.

**7.3 Connexion** (`backend/app/db/session.py`, `scripts/init_db.py`)
- `engine` (connexions, `pool_pre_ping`), `SessionLocal`, et `session_scope()` : valide (commit)
  si tout va bien, annule TOUT (rollback) en cas d'erreur — une transaction.
- `python -m scripts.init_db` crée les 4 tables (vérifié dans pgAdmin et avec `psql ... -c "\dt"`).

**7.4 Opérations** (`backend/app/db/crud.py`)
- Créer un utilisateur, un document ; détecter un doublon ; enregistrer l'analyse ; lister
  (filtres statut / catégorie) ; lire un document SEULEMENT s'il appartient à l'utilisateur ;
  supprimer (cascade) ; statistiques.
- `validate_document` : compare chaque valeur validée à la proposition (même règle que
  l'évaluation), crée une ligne `corrections` par champ changé, puis une extraction `validated`.

**7.5 La chaîne complète** (`backend/app/services/storage.py`, `pipeline.py`, `scripts/demo_pipeline.py`)
- Stockage sûr : vrai type lu dans les premiers octets (signature), taille limitée à 10 Mo,
  nom aléatoire sur le disque, empreinte SHA-256.
- `analyze_file` : lecture → classification → extraction hybride → contrôles → confiance globale
  → décision « à vérifier » (catégorie autre, confiance < 0,7, alerte bloquante ou identifiant refusé).
  Le seuil 0,7 est PROVISOIRE : il sera calibré à l'étape 11.
- `ingest_file` : contrôle du fichier → doublon ? → stockage → document `en_cours` → analyse →
  enregistrement. Une erreur d'analyse donne le statut `erreur` avec le message, sans planter.

**Résultats**
- Tests : 16 nouveaux (`tests/test_etape7.py`, base SQLite temporaire) → **83 tests réussis**.
- `python -m scripts.demo_pipeline` sur 5 documents de test :

| Fichier | Lecture | Catégorie | Confiance | Statut |
|---|---|---|---|---|
| facture (scan, « Réf. facture ») | OCR | facture | 0,70 | traite |
| reçu (PDF natif) | natif | facture | 0,69 | a_verifier |
| attestation de scolarité (scan) | OCR | attestation | 0,82 | traite |
| demande de congé (scan) | OCR | formulaire | 0,86 | traite |
| document « autre » (PDF natif) | natif | autre | 0,99 | a_verifier |

- Deuxième lancement : les 5 fichiers sont reconnus comme doublons et ne sont pas retraités.
- Lecture : la facture du gabarit inconnu est complète grâce au LLM (numéro, fournisseur, total HT) ;
  le reçu passe en vérification car sa confiance globale (0,69) est juste sous le seuil ; le
  document « autre » part toujours en vérification, quelle que soit sa confiance.

---

## Étape 8 — API FastAPI

**Objectif** : faire de DocuSense un service web. L'interface (étape 9) et n8n (étape 10) passeront
par l'API ; aucun des deux ne touche directement à la base ou à l'IA.

**Lancer** : `uvicorn app.main:app --reload --app-dir backend`, puis http://localhost:8000/docs
(documentation interactive générée par FastAPI). Bibliothèques : `fastapi`, `uvicorn[standard]`,
`python-multipart`, `bcrypt`, `pyjwt`.

**Fichiers**
- `backend/app/main.py` : création de l'application, tables créées au démarrage, routes branchées.
- `backend/app/api/deps.py` : `get_db` (une session par requête : commit ou rollback),
  `get_current_user` (jeton obligatoire), `get_session_factory` et `get_storage_dir` (remplaçables en test).
- `backend/app/core/security.py` : bcrypt (hachage + sel, volontairement lent) ; jetons JWT signés
  HS256 avec `SECRET_KEY` (fichier `.env`), valables 8 heures.
- `backend/app/schemas/api.py` : formats Pydantic (vérification automatique des entrées → 422).
- `backend/app/api/health.py`, `auth.py`, `documents.py`, `reports.py` : les routes.
- `backend/app/services/export.py` : export CSV (Excel) et JSON.

**Routes**

| Méthode | Adresse | Rôle | Codes |
|---|---|---|---|
| GET | `/api/health` | état : base, Tesseract, classifieur, Ollama | 200 (ok / degrade / hors_service) |
| POST | `/api/auth/register` | créer un compte (admin s'il n'en existe aucun) | 201, 409, 422 |
| POST | `/api/auth/login` | connexion → jeton | 200, 401 |
| GET | `/api/auth/me` | mon compte | 200, 401 |
| POST | `/api/documents` | importer ; analyse en TÂCHE DE FOND | 202, 409 doublon, 413, 415, 401 |
| GET | `/api/documents` | historique (filtres statut, catégorie) | 200 |
| GET | `/api/documents/{id}` | détail : champs, libellé, confiance, source, alertes | 200, 404 |
| GET | `/api/documents/{id}/file` | fichier d'origine, affiché (inline) | 200, 404 |
| POST | `/api/documents/{id}/validate` | validation humaine (valeurs normalisées) | 200, 404, 409, 422 |
| POST | `/api/documents/{id}/reprocess` | relancer l'analyse (pas si validé) | 202, 404, 409 |
| DELETE | `/api/documents/{id}` | supprimer (base puis fichier) | 204, 404 |
| GET | `/api/stats` | indicateurs, dont le taux de correction réel | 200 |
| GET | `/api/export?format=csv\|json` | export | 200, 422 |

**Décisions et justifications**
- **Tâche de fond** : l'import répond tout de suite (202, `en_cours`) ; l'analyse (10 à 30 s avec le
  LLM) continue après la réponse, dans sa propre session de base.
- **Sécurité** : mots de passe hachés (bcrypt) ; même message et même durée de réponse pour un
  mauvais mot de passe et un email inconnu ; un document d'un autre utilisateur répond 404 comme
  un document inexistant ; lecture du fichier limitée à 10 Mo ; vrai type vérifié par signature.
- **Validation** : on n'envoie que les champs corrigés ; même normalisation qu'à l'étape 1
  (« 32 918,02 » = 32918.02, donc pas une correction) ; un document validé ne peut pas être relancé.
- **Export pour Excel en français** : séparateur `;`, virgule décimale, UTF-8 avec BOM, et
  protection contre l'injection de formule (texte commençant par = + - @ préfixé d'une apostrophe).
- **Indicateur clé** : `taux_correction` = corrections ÷ champs vérifiés, mesuré sur les vraies
  validations humaines, par champ et par source (règles / LLM).

**Correction en cours de route** : « le premier compte est administrateur » comptait le compte de
démonstration de l'étape 7 ; la règle est devenue « administrateur s'il n'en existe encore aucun ».

**Résultats**
- Tests : 27 tests d'API (`tests/test_etape8.py`, base SQLite temporaire, IA remplacée par une
  fausse analyse) → **110 tests réussis** au total.
- Essai réel dans /docs : import d'une facture scannée (202), analyse en arrière-plan → `traite`,
  confiance 0,70, 8 champs justes (montants, devise, client par les règles ; numéro, fournisseur,
  total HT par le LLM) ; ré-import → 409 ; validation d'une correction → 200, ligne `corrections`
  (source `llm`) ; relance d'un document validé → 409 ; stats : taux de correction 0,111 (1/9) ;
  export CSV ouvert correctement dans le tableur.

---

## Étape 9 — Interface Streamlit

**Objectif** : l'écran de l'utilisateur : importer, vérifier les champs à côté du document, corriger,
suivre l'historique, voir les indicateurs, exporter — sans jamais voir de JSON.

**Lancer** (deux terminaux, deux programmes) :
`uvicorn app.main:app --reload --app-dir backend` puis `streamlit run frontend/app/streamlit_app.py`
→ http://localhost:8501. Bibliothèque ajoutée : `streamlit` (≥ 1.46).

**Principe d'architecture** : l'interface ne parle QU'À L'API, par HTTP. Elle n'importe ni la base
ni l'IA : on pourrait la remplacer (application mobile, autre site) sans toucher au reste.

**Fichiers** (`frontend/app/`)
- `api_client.py` : TOUS les appels à l'API (une méthode par route), jeton ajouté automatiquement,
  erreurs transformées en messages lisibles (`ApiError` ; 401, 409 avec l'id du doublon, 422, API éteinte).
- `state.py` : la session (`st.session_state`) : jeton, compte, document ouvert. Streamlit
  réexécute le script à chaque clic ; rien n'est écrit sur le disque (rafraîchir = se reconnecter).
- `ui.py` : libellés, couleurs, formats et calculs PURS (sans Streamlit), donc testables.
- `streamlit_app.py` : point d'entrée ; sans connexion, seul l'écran Connexion existe ; barre
  latérale avec l'état du système (`/api/health`, mis en cache 30 s).
- `views/` : un fichier par écran.

| Écran | Rôle | Points techniques |
|---|---|---|
| Connexion | se connecter, créer un compte | `st.form` : envoi au clic seulement |
| Importer | déposer plusieurs fichiers, suivre l'analyse | réponse 202 puis interrogation toutes les 2 s (polling), délai max 4 min ; doublon « déjà importé » avec bouton Ouvrir |
| Vérification | document à gauche, champs à droite | couleurs 🟢 ≥ 0,85 · 🟠 0,6–0,85 ou alerte légère · 🔴 < 0,6 ou alerte grave ; source et confiance sous chaque champ ; seuls les champs MODIFIÉS sont envoyés ; aperçu PDF = 1re page convertie en image (PyMuPDF) ; ✅ pour un document validé |
| Historique | tableau filtrable, actions | filtres statut / catégorie par l'API, recherche par nom ; sélection d'une ligne → ouvrir, relancer, supprimer (avec confirmation) |
| Tableau de bord | indicateurs, graphiques, export | taux de correction réel, part des validés sans correction, corrections par champ et par source ; boutons CSV et JSON |

**Problèmes trouvés pendant les essais réels, et corrigés**
- **Ordre des champs mélangé** : PostgreSQL (JSONB) ne garde pas l'ordre des clés ; invisible dans
  les tests (SQLite). L'API remet l'ordre de `fields.py` (test renforcé).
- **Badge 🔴 sur un champ déjà validé** (date trouvée en repli, mais vérifiée par l'humain) : un
  document validé affiche ✅ avec la source et la confiance d'origine.
- `use_container_width` (déprécié) remplacé par `width="stretch"`.
- Date d'import de l'export au format `13/12/2026 22:01`, reconnu par le tableur.

**Tests** : `tests/test_etape9.py` (15 tests) — le client avec une fausse API (`httpx.MockTransport`),
l'écran de connexion avec `AppTest` (outil de test officiel de Streamlit), et les fonctions pures
(attente de l'analyse, couleurs, champs modifiés, aperçu PDF, historique, indicateurs) → **125 tests réussis**.

**Essai réel** : import de 3 fichiers (une facture déjà importée → « déjà importé » ; une attestation
et un formulaire → Traité, confiance 0,82 et 0,86) ; vérification et validation des trois ; historique
filtré ; tableau de bord : 3 validés, taux de correction 4,8 % (1 champ corrigé sur 21, source LLM),
66,7 % des documents validés sans correction ; export CSV ouvert dans le tableur.
Ces chiffres portent sur 3 documents : ils démontrent l'indicateur, ils n'ont pas de valeur statistique.

---

## Étape 10 — Automatisation avec n8n

**Objectif** : traiter des documents SANS ouvrir l'interface. On dépose un fichier dans un dossier ;
n8n l'envoie à l'API, range le fichier selon le résultat, prévient quand un humain doit vérifier,
et produit chaque soir un rapport. L'IA reste dans DocuSense : n8n ne fait qu'orchestrer.

**Installation** : n8n **2.49.9** dans Docker (commande complète dans `n8n/README.md`).
- Le dossier `n8n\depot` de Windows est monté dans le conteneur sous `/depot`.
- `N8N_RESTRICT_FILE_ACCESS_TO=/depot` : n8n ne peut lire et écrire QUE dans ce dossier.
- `NODES_EXCLUDE=[]` : réactive le bloc « Execute Command », désactivé par défaut depuis n8n 2.0.
- Le conteneur joint l'API par `http://host.docker.internal:8000` (le nom de l'ordinateur hôte vu
  depuis Docker) ; l'API doit donc écouter sur toutes les interfaces : `--host 0.0.0.0`.
- Un workflow ne se déclenche que s'il est **publié** (Publish).

**Côté API** : `backend/app/api/integrations.py`, deux routes réservées à n8n.

| Route | Rôle |
|---|---|
| `POST /api/integrations/n8n/documents` | reçoit un fichier, l'analyse et répond **avec le résultat** (statut, catégorie, confiance, champs, alertes, lien vers la vérification) |
| `GET /api/integrations/n8n/report` | chiffres du jour : documents reçus par statut, documents en attente, total, taux de correction, confiance moyenne |

Différences avec les routes de l'interface, et pourquoi :
- **Authentification par clé d'API** (en-tête `X-API-Key`) au lieu d'un compte et d'un jeton : n8n
  est une machine, pas une personne. La clé est dans `.env` (`N8N_API_KEY`), jamais dans le code ni
  dans les fichiers JSON des workflows ; dans n8n, elle est stockée chiffrée comme « identifiant »
  (*credential*) **Clé API DocuSense**. Comparaison en temps constant (`secrets.compare_digest`).
  Sans clé configurée, l'intégration est désactivée (503) ; clé fausse ou absente → 401.
- **Analyse synchrone** : l'interface reçoit 202 puis interroge l'API ; n8n, lui, a besoin du
  résultat pour décider où ranger le fichier, donc la réponse attend la fin de l'analyse.
- **Un doublon n'est pas une erreur** : le fichier est rangé, noté « doublon », sans être retraité.
- Les documents sont enregistrés au nom du compte `N8N_OWNER_EMAIL` : ils apparaissent dans
  l'Historique et la Vérification de l'interface comme ceux importés à la main.

**Workflow 1 — Dossier de dépôt** (`n8n/workflows/documind_depot.json`, 13 blocs, toutes les minutes)

```
Toutes les minutes → Préparer le lot → déplacer les PDF/PNG/JPEG de entrants/ vers en_traitement/<n° d'exécution>/
  → Y a-t-il des fichiers ? → Lire les fichiers → Analyser avec DocuSense (POST)
       ├─ succès → À vérifier ?
       │     ├─ oui → a_verifier/ + ligne dans ALERTES.txt + journal.csv
       │     └─ non → traites/ + journal.csv
       └─ erreur (API arrêtée, 500…) → erreurs/ + journal.csv
```
- **Lot isolé** : les fichiers sont d'abord déplacés dans un dossier propre à l'exécution ; deux
  exécutions qui se chevauchent ne traitent jamais le même fichier.
- « À vérifier » = statut `a_verifier` (confiance < seuil de 0,7) ou `erreur` d'analyse.
- `journal.csv` : `date;fichier;statut;catégorie;confiance;id du document` — trace de tout ce qui passe.
- **Sécurité des noms de fichiers** : le rangement passe par des commandes shell ; un nom comme
  `piege$(touch PIRATE).pdf` pourrait exécuter une commande. Chaque nom est mis entre apostrophes
  (fonction `q()`, apostrophes internes échappées), testé avec ce fichier piégé : rangé, rien exécuté.
- **Particularité de n8n découverte en test** : le bloc « Execute Command » ne s'exécute qu'une fois
  par lot ; chaque bloc Code produit donc UNE commande pour tout le lot (fichiers séparés par `;`,
  pour qu'un échec sur l'un n'empêche pas de ranger les autres).

**Workflow 2 — Rapport quotidien** (`n8n/workflows/documind_rapport.json`, chaque soir à 18 h)
`Chaque soir à 18h → Demander le rapport (GET) → Rédiger le rapport → Écrire le fichier`
→ `n8n/depot/rapports/rapport_AAAA-MM-JJ.txt`, en français (libellés lisibles, virgule décimale).
Limite connue : le « jour » est calculé en UTC par l'API (identique à l'heure du Maroc en ce moment).

**Tests** : `tests/test_etape10.py` (6 tests) — intégration désactivée sans clé (503), clé absente
ou fausse (401), compte propriétaire inexistant, analyse synchrone puis doublon, fichier refusé,
rapport du jour → **131 tests réussis**. Les workflows eux-mêmes ont été testés dans un vrai n8n
2.49.9 avec une fausse API : fichier traité, fichier à vérifier, erreur 500, nom piégé, fichier
`.txt` ignoré, rapport écrit.

**Essai réel** : `facture_recu_test_0283.png` déposée dans `entrants/` → exécution réussie en 29 s
(le premier appel charge l'OCR et le classifieur ; ils restent ensuite en mémoire) ; catégorie
facture, confiance 0,664 < 0,7 → rangée dans `a_verifier/`, alerte dans `ALERTES.txt` avec le lien
vers la page Vérification, et le document apparaît « À vérifier » dans l'Historique Streamlit.
Rapport du jour (exécuté à la main) : 1 document reçu, 1 en attente, 5 au total, taux de correction
4,8 %, confiance moyenne 0,754.

**Problèmes rencontrés**
- Fichier texte affiché « reÃ§us » dans PowerShell : le fichier est en UTF-8, c'est `Get-Content`
  (PowerShell 5) qui le lit mal → `Get-Content -Encoding UTF8 ...`.
- « Import from File » dans un workflow existant AJOUTE les blocs (renommés avec « 1 ») au lieu de
  les remplacer : il faut supprimer l'ancienne chaîne, sinon le rapport partirait deux fois.

---

## Étape 11 — Évaluation sur des documents réels, améliorations et design de l'interface

**Objectif** : jusqu'ici, tous les chiffres venaient de NOS documents synthétiques. Cette étape
mesure le système sur de **vrais documents, jamais vus**, pour savoir s'il généralise.
Règle suivie du début à la fin : aucun document de test ne sert à entraîner ou à régler quoi
que ce soit. Les améliorations sont décidées sur des documents d'entraînement ou de validation
distincts, puis mesurées UNE fois sur le test.

**Données** (`data/public/download.py`, sources figées et échantillons tirés avec une graine fixe ;
rien n'est publié sur GitHub, le script recrée tout à l'identique) :

| Jeu | Rôle | Contenu |
|---|---|---|
| SROIE (ICDAR 2019) | test | 60 vrais tickets de caisse (Malaisie, anglais) : texte exact + commerce, date, total |
| XFUND-fr (validation) | test | 50 vrais formulaires remplis, en français, avec le texte exact |
| RVL-CDIP (test, 25 par classe) | test | 400 documents administratifs scannés, 16 classes |
| SROIE (autres tickets) | entraînement / validation | 150 tickets pour le classifieur, 60 pour mettre au point les règles |
| XFUND-fr (entraînement) | entraînement | 149 formulaires |
| RVL-CDIP (entraînement) | entraînement | 800 documents (50 par classe) |

Correspondance des classes RVL-CDIP : invoice → facture ; form et questionnaire → formulaire ;
les 13 autres → autre. RVL-CDIP ne contient pas d'attestation.
Nouveaux scripts : `experiments/real_data.py` (chargement ; la vérité terrain est convertie par un
code indépendant de celui qu'on évalue), `experiments/eval_real.py` (4 expériences),
`experiments/prepare_real_training.py` (vérifie qu'aucun document d'entraînement n'est un document
de test, puis prépare les textes), `experiments/real_template.py` (fiches à remplir pour des
documents personnels).

### 11.2 OCR sur de vrais scans (`eval_real ocr`)

| Jeu | Prétraitement | CER | Mots retrouvés |
|---|---|---|---|
| SROIE | non / oui | 20,7 % / **18,9 %** | 71 % / **74 %** |
| XFUND-fr | non / oui | 28,9 % / **28,0 %** | 77 % / 77 % |

Rappel synthétique : CER 3,76 %. Sur de vrais scans (tickets délavés, froissés, formulaires à
cases), l'OCR fait 5 fois plus d'erreurs, et le prétraitement n'apporte presque plus rien.
Deux précautions de mesure : le CER est calculé sans tenir compte des majuscules (les annotateurs
de SROIE ont tout écrit en MAJUSCULES) ; « mots retrouvés » ne dépend pas de l'ordre de lecture,
que le CER pénalise sur les formulaires en colonnes.

### 11.3 Classification : diagnostic, puis réentraînement

**Première mesure** (TF-IDF entraîné sur le synthétique seul) : 4 % des vrais formulaires
reconnus, et presque tout RVL-CDIP classé « autre ». Son accuracy de 80 % sur RVL est trompeuse :
14 classes sur 16 sont « autre » ; le F1 macro (0,39) montre la réalité. C'est du surapprentissage :
le modèle a appris le vocabulaire de nos gabarits, pas ce qu'est un formulaire.

**Remède** : ajouter de vrais documents à l'entraînement (1 099 textes : SROIE, XFUND-fr, RVL-CDIP,
parties d'entraînement), en plus du synthétique ; même modèle, mêmes réglages.

| Jeu de test | Mots-clés | TF-IDF synthétique seul | **TF-IDF + réel** |
|---|---|---|---|
| SROIE (accuracy) | 98,3 % | 90,0 % | **98,3 %** |
| XFUND-fr (accuracy) | 76,0 % | 4,0 % | **98,0 %** |
| RVL-CDIP (F1 macro) | 0,31 | 0,39 | **0,58** |
| **Tous, 510 documents (F1 macro)** | 0,58 | 0,55 | **0,86** |
| Synthétique (test, étape 4) | 91,7 % | 100 % | **100 %** (aucune perte) |

Limites honnêtes : les formulaires XFUND d'entraînement et de test viennent de la même source ;
RVL-CDIP reste difficile (scans des années 1990 à basse résolution, environ 8 % d'étiquettes
erronées estimées dans la littérature) : beaucoup de factures et de formulaires y restent classés
« autre ». L'ancien modèle est gardé (`tfidf_classifier_synthetique.joblib`) pour la comparaison.

### 11.4 Extraction sur de vrais tickets (`eval_real extraction`)

**Amélioration des règles**, décidée en regardant UNIQUEMENT les 60 tickets de validation
(`sroie_dev`) : mois anglais abrégés (« 21 Mar 2018 ») ; libellés anglais du total (« Nett Total »,
« Total Incl. GST »…), en écartant sous-total, taxe seule, quantités ; nom de l'émetteur repéré par
sa forme juridique (« SDN BHD », « SARL »), sans le numéro d'immatriculation et jamais la ligne
du client. Règles seules, F1 : validation 0,44 → 0,65 ; **test 0,44 → 0,63** (mesuré une seule
fois, à la fin). Le test progresse comme la validation : pas de surapprentissage. Résultats sur
le synthétique : identiques au chiffre près.

**Mesure finale sur les 60 tickets de test** :

| Extracteur | F1 (texte de l'OCR) | Exact Match approché | Inventions | F1 (texte exact) |
|---|---|---|---|---|
| Règles | **0,659** | **46,7 %** | 0 | **0,836** |
| LLM (Qwen2.5 3B) | 0,636 | 31,7 % | 0 | 0,772 |
| Hybride | 0,642 | 38,3 % | 0 | 0,782 |

- **Zéro invention** pour les trois extracteurs : quand le système ne sait pas, il laisse vide.
- **Diagnostic « texte exact »** : en donnant aux extracteurs le texte recopié par les annotateurs
  au lieu de l'OCR, le F1 des règles passe de 0,66 à 0,84 (dates 0,81 → 0,975, commerce 0,52 → 0,85).
  **L'extraction fonctionne ; le maillon faible sur de vrais scans est l'OCR.**
- Sur ces tickets anglais, le LLM ne dépasse pas les règles (il garde parfois le nom du
  propriétaire ou le numéro d'immatriculation, et laisse souvent le total vide) ; il excelle sur
  les dates (0,99 sur texte exact). La stratégie de l'hybride n'a PAS été modifiée après avoir vu
  ces résultats de test : ce sera décidé sur des documents français (voir « Suite prévue »).

### 11.5 Calibration du seuil de revue (`eval_real calibration`)

Toute la chaîne (classification, extraction hybride, contrôles, confiance globale) sur les 60
tickets, coupés en deux moitiés. Règle fixée AVANT de regarder : le plus petit seuil qui envoie en
vérification au moins 90 % des documents faux (un document est « juste » si sa catégorie et tous
ses champs sont exacts, ou presque exacts pour un texte).
- Partie calibration (30 tickets, 19 faux) : seuil choisi **0,75**.
- Partie test (30 tickets, 18 faux) : avec 0,75, 94 % des documents faux partent en vérification
  (93 % de revue au total) ; avec 0,70, 94 % aussi (87 % de revue).

Sur ces tickets difficiles, 60 % des documents ont au moins une erreur : le système envoie donc
presque tout en vérification. Il sait qu'il n'est pas sûr de lui, et le dit. Avec 30 documents
par moitié, 0,70 et 0,75 ne diffèrent que de 2 documents : le seuil de `config.py` reste à 0,7
jusqu'à la calibration avec des documents français (voir « Suite prévue »).

### 11.6 Design de l'interface

Style sobre de logiciel professionnel (`frontend/app/theme.py` et `.streamlit/config.toml`) :
une seule couleur d'accent (bleu pétrole), fonds neutres, bordures fines, police IBM Plex Sans,
icônes Material de Streamlit au lieu des emoji. La couleur ne sert qu'à porter une information
(confiance verte / orange / rouge, statut, catégorie, palette vérifiée pour les daltonismes) et
n'est jamais seule : chaque pastille a son libellé, chaque barre sa valeur.
- **Frise « parcours de l'IA »** (page Vérification, et pendant l'analyse) : Lecture →
  Classification → Extraction → Contrôles → Décision, chaque étape avec son résultat ; on voit
  POURQUOI un document est « à vérifier ».
- Page de connexion qui présente la plateforme ; tableau de bord avec un bandeau de chiffres
  clés et des graphiques Altair ; limite de dépôt affichée à 10 Mo (comme l'API).
- Sécurité : tout texte venant de l'utilisateur (nom de fichier, valeur extraite) est échappé
  avant d'être inséré dans la page.

**Tests** : `tests/test_etape11.py` (12 tests : conversion des vérités terrain, ordre de lecture,
parties SROIE disjointes et test inchangé, seuil paramétrable, nouvelles règles) et 3 tests
ajoutés à `test_etape9.py` (couleurs de confiance, frise, échappement HTML) → **146 tests réussis**.

**Suite prévue** : 5 à 10 documents réels marocains et français anonymisés (facture d'opérateur,
ticket de supermarché, attestation de scolarité), rangés dans `data/real/<catégorie>/<sous-type>/`
et annotés avec `python -m experiments.real_template` ; puis relancer `eval_real extraction` et
`eval_real calibration`, et fixer alors le seuil définitif dans `config.py`.

---

## Étape 12 — Docker : tout le projet en une commande

**Objectif** : lancer DocuSense sur n'importe quel ordinateur avec Docker Desktop, sans installer
Python, Tesseract, PostgreSQL ni Ollama.

```powershell
docker compose up -d --build     # 1re fois : 5 à 15 min (image + modèle LLM de 1,9 Go)
docker compose ps                # « healthy » = prêt
docker compose down              # arrêter (les données restent dans les volumes)
```

**`Dockerfile`** : une seule image (Python 3.12, Tesseract français et anglais, bibliothèques, code)
pour l'API et l'interface ; bibliothèques installées avant de copier le code (cache Docker) ;
l'application tourne sans droits administrateur (`USER documind`). **`.dockerignore`** : `.env`,
`.venv`, données, stockage et tests n'entrent jamais dans l'image.

**`docker-compose.yml`** — six services :

| Service | Rôle | Point clé |
|---|---|---|
| `db` | PostgreSQL 17 | aucun port publié : seule l'API lui parle |
| `ollama` | serveur LLM | `OLLAMA_KEEP_ALIVE=-1` : le modèle reste en mémoire |
| `ollama-init` | télécharge le modèle, le charge, s'arrête | une seule fois |
| `api` | image DocuSense | attend la base (healthy) ET le modèle (`service_completed_successfully`) ; surveillé par `/api/health` |
| `ui` | même image, commande Streamlit | `API_URL=http://api:8000` (nom du service) |
| `n8n` | n8n 2.49.9 | réutilise le volume `n8n_data` de l'étape 10 |

Les secrets restent dans `.env` (`env_file`) ; les valeurs propres à Docker (`DATABASE_URL`,
`OLLAMA_URL`...) sont dans `environment` et remplacent celles de `.env`.

**Essai réel** : image construite en 7 minutes, 6 conteneurs démarrés, état « Opérationnel »
(postgresql, Tesseract 5.5.0 du conteneur). Une facture déposée dans `n8n\depot\entrants\` a suivi
tout le parcours n8n → API → PostgreSQL → rangement → journal.

**Problèmes rencontrés**

| Problème | Cause | Correction |
|---|---|---|
| `ui Error pull access denied for documind-ai` | Docker cherchait en ligne l'image locale du service `ui` | `pull_policy: never` |
| 1re facture analysée « règles seules » (0,49, numéro de facture manquant) | l'API avait démarré pendant le téléchargement du modèle | l'API attend `ollama-init`, qui charge aussi le modèle ; après relance : 0,72, « traité », 3 champs LLM, numéro trouvé |
| Port 5678 occupé | l'ancien conteneur n8n de l'étape 10 | `docker stop n8n` puis `docker rm n8n` (le volume est conservé) |

La base Docker est distincte de l'installation sans Docker : y créer un compte avec le même email
que `N8N_OWNER_EMAIL`.
