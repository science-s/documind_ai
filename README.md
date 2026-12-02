# DocuMind AI

Numérisation, classification et extraction intelligente de documents.
Projet construit étape par étape ; le journal des étapes est dans `docs/ETAPES.md`.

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
| `n8n/workflows/` | Workflow d'automatisation exporté |
| `docs/` | Documentation et journal des étapes |

## Avancement

Étapes 0 à 6 terminées : environnement, définition des champs, générateur de données
synthétiques, OCR avec prétraitement, classification (TF-IDF), extraction hybride (règles + LLM local).
À venir : PostgreSQL, API FastAPI, interface Streamlit, n8n, évaluation sur données réelles, Docker.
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
python -m pytest tests -v                              # 64 tests
python -m experiments.eval_ocr                         # OCR (CER, WER)
python -m experiments.eval_classification --no-llm     # classification
python -m experiments.demo_extraction --extractor hybrid
python -m experiments.eval_extraction                  # règles, LLM, hybride
```

Le classifieur entraîné est fourni (`backend/models/tfidf_classifier.joblib`) ;
pour le réentraîner : `python -m experiments.train_classifier`.
