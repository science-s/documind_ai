# DocuSense

Numérisation, classification et extraction intelligente de documents.
Projet construit étape par étape ; le journal des étapes est dans `docs/ETAPES.md`.

Le projet s'appelait d'abord « DocuMind AI ». Le nom technique `documind` est conservé là où le
changer casserait une installation existante : dossier du dépôt, base et utilisateur PostgreSQL,
image Docker, noms des fichiers de workflows n8n.

## Organisation des dossiers

| Dossier | Rôle |
|---|---|
| `backend/app/` | Le serveur : API FastAPI et toute la logique métier |
| `backend/app/ai/` | Les modules d'intelligence artificielle : `ocr/`, `classification/`, `extraction/` |
| `backend/app/api/` | Les routes HTTP (ce que l'interface et n8n appellent) |
| `backend/app/core/` | Sécurité : mots de passe, jetons d'accès |
| `backend/app/db/` | Base de données PostgreSQL (tables et connexion) |
| `backend/app/schemas/` | Définition des champs à extraire et format des échanges |
| `backend/app/services/` | Enchaînement des traitements, stockage des fichiers, export |
| `backend/models/` | Modèles entraînés (classifieur) |
| `frontend/app/` | L'interface Streamlit |
| `data/` | Générateur de données synthétiques, jeux publics, documents réels |
| `experiments/` | Scripts d'évaluation et résultats |
| `tests/` | Tests automatiques |
| `n8n/` | Automatisation : workflows exportés (`workflows/`) et dossier de dépôt (`depot/`, non publié) |
| `scripts/` | Commandes d'administration : créer les tables, démonstration de la chaîne complète |
| `docs/` | Documentation et journal des étapes |

## Avancement

Étapes 0 à 12 terminées : environnement, définition des champs, générateur de données
synthétiques, OCR avec prétraitement, classification (TF-IDF), extraction hybride (règles + LLM local),
base PostgreSQL et chaîne complète, API FastAPI (connexion, import, validation, statistiques, export), interface Streamlit,
automatisation n8n (dossier de dépôt surveillé, alertes, rapport quotidien), évaluation sur 510 documents
réels (SROIE, XFUND-fr, RVL-CDIP) avec réentraînement du classifieur, et design de l'interface.
Étape 12 : Docker (tout le projet en une commande).
Le détail de chaque étape et de ses résultats est dans `docs/ETAPES.md`.

## Installation (Windows)

Prérequis : Python 3.11 ou plus récent, Git,
[Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) avec la langue française
(installé dans `C:\Program Files\Tesseract-OCR`), et [Ollama](https://ollama.com) pour l'étape 6.

```powershell
git clone <adresse du dépôt>
cd documind_ai
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Les documents de test ne sont pas dans le dépôt : on les régénère (identiques grâce à la graine)
python data/generator/generate.py --out data/synthetic --train 30 --test 12 --seed 42

# Modèle de langage local (une seule fois, 1,9 Go)
ollama pull qwen2.5:3b
```

## Vérifier que tout fonctionne

```powershell
python -m pytest tests -v                              # 146 tests
python -m experiments.eval_ocr                         # OCR (CER, WER)
python -m experiments.eval_classification --no-llm     # classification
python -m experiments.demo_extraction --extractor hybrid
python -m experiments.eval_extraction                  # règles, LLM, hybride
```

Le classifieur entraîné est fourni (`backend/models/tfidf_classifier.joblib`) ;
pour le réentraîner : `python -m experiments.train_classifier`.

## Base de données (étape 7)

```powershell
# 1. Dans psql -U postgres : créer l'utilisateur et la base
#    CREATE USER documind WITH PASSWORD 'mot_de_passe';  CREATE DATABASE documind OWNER documind;
# 2. Copier .env.example en .env et y mettre le mot de passe
copy .env.example .env
# 3. Créer les tables, puis traiter 5 documents de test de bout en bout
python -m scripts.init_db
python -m scripts.demo_pipeline
```

Sans fichier `.env`, le projet utilise une base SQLite locale (`documind.db`) : tout fonctionne aussi.

## API (étape 8)

Ajoutez au fichier `.env` une clé secrète pour signer les jetons de connexion :
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"     # copier le résultat dans SECRET_KEY=
uvicorn app.main:app --reload --app-dir backend
```
Documentation interactive : http://localhost:8000/docs (créer un compte, puis « Authorize »).

## Interface (étape 9)

Deux terminaux, avec l'environnement virtuel activé dans chacun :
```powershell
uvicorn app.main:app --reload --app-dir backend          # terminal 1 : l'API
streamlit run frontend/app/streamlit_app.py              # terminal 2 : l'interface
```
Interface : http://localhost:8501 (créer un compte, puis Importer → Vérification → Historique → Tableau de bord).

## Automatisation n8n (étape 10)

L'API doit être joignable depuis Docker, donc lancée avec `--host 0.0.0.0` :
```powershell
uvicorn app.main:app --reload --app-dir backend --host 0.0.0.0
```
Ajouter au `.env` `N8N_API_KEY` (même commande `secrets.token_urlsafe(32)`) et `N8N_OWNER_EMAIL`
(le compte DocuSense qui recevra les documents). Installation de n8n dans Docker et import des
workflows : voir `n8n/README.md`. Ensuite, il suffit de copier un document dans `n8n\depot\entrants\`.

## Évaluation sur documents réels (étape 11)

```powershell
python data/public/download.py                           # jeux publics (test + entraînement), environ 5 min
python -m experiments.eval_real ocr                      # OCR sur de vrais scans
python -m experiments.eval_real classification           # avant / après réentraînement
python -m experiments.eval_real extraction               # règles, LLM, hybride (long la première fois)
python -m experiments.eval_real extraction --texte-exact # diagnostic : sans les erreurs de l'OCR
python -m experiments.eval_real calibration              # seuil de revue
```
Pour réentraîner le classifieur avec les documents réels d'entraînement :
`python -m experiments.prepare_real_training`, puis `python -m experiments.train_classifier`.
Résultats dans `experiments/results/exp4_*.csv` ; analyse dans `docs/ETAPES.md`.

## Lancer tout le projet avec Docker (étape 12)

Prérequis : Docker Desktop lancé. Aucune autre installation (ni Python, ni Tesseract, ni PostgreSQL).

```powershell
copy .env.example .env          # puis y mettre SECRET_KEY, N8N_API_KEY, N8N_OWNER_EMAIL
docker compose up -d --build    # 1re fois : 5 à 15 min (construction + modèle LLM de 1,9 Go)
docker compose ps               # attendre que « api » soit « healthy »
```

| Service | Adresse | Rôle |
|---|---|---|
| ui | http://localhost:8501 | interface Streamlit |
| api | http://localhost:8000/docs | API FastAPI (OCR Tesseract inclus) |
| n8n | http://localhost:5678 | automatisation (dossier `n8n/depot/`) |
| db | réseau interne | PostgreSQL 17 |
| ollama | réseau interne | LLM local (qwen2.5:3b, téléchargé automatiquement) |

Arrêter : `docker compose down` (les données restent dans les volumes Docker).
La base Docker est distincte de l'installation sans Docker : créez-y un compte depuis l'interface.
