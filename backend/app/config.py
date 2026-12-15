"""Configuration centrale de DocuMind AI.

Toutes les valeurs se règlent par variables d'environnement (plus tard dans un fichier .env),
sans toucher au code. Ce fichier grandira à chaque étape (OCR à l'étape 3, classification à l'étape 4...).

Exemple (PowerShell) :  $env:OCR_PREPROCESS="false"; python -m experiments.eval_ocr
"""
import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # dossier backend/
PROJECT_DIR = BASE_DIR.parent                      # racine du projet

# Étape 7 : les secrets (mot de passe de la base) sont dans le fichier .env, à la racine.
# Ce fichier n'est JAMAIS publié sur GitHub (.gitignore) ; .env.example montre son format.
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_DIR / ".env")
except ImportError:   # python-dotenv pas encore installé : on garde les variables d'environnement
    pass


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    # --- OCR (étape 3) ---
    ocr_engine: str = _env("OCR_ENGINE", "tesseract")
    ocr_lang: str = _env("OCR_LANG", "fra+eng")          # français + anglais
    ocr_preprocess: bool = _env("OCR_PREPROCESS", "true").lower() == "true"
    # Chemin complet de tesseract.exe : sécurité si le Path Windows n'est pas à jour
    # (ex. ordinateur de la salle de soutenance). Vide = on compte sur le Path.
    tesseract_cmd: str = _env("TESSERACT_CMD", "")

    # --- Classification (étape 4) ---
    classifier: str = _env("CLASSIFIER", "tfidf")        # tfidf | keywords | llm
    classifier_model_path: Path = Path(_env("CLASSIFIER_MODEL_PATH",
                                            str(BASE_DIR / "models" / "tfidf_classifier.joblib")))
    classifier_threshold: float = float(_env("CLASSIFIER_THRESHOLD", "0.6"))

    # --- LLM local et extraction (étapes 5 et 6) ---
    extractor: str = _env("EXTRACTOR", "hybrid")                 # rules | llm | hybrid
    ollama_url: str = _env("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = _env("OLLAMA_MODEL", "qwen2.5:3b")
    llm_timeout_s: float = float(_env("LLM_TIMEOUT_S", "180"))

    # --- Base de données (étape 7) ---
    # Adresse de connexion : dialecte+pilote://utilisateur:motdepasse@machine:port/base
    # Sans .env, on retombe sur un petit fichier SQLite local : le projet reste utilisable.
    database_url: str = _env("DATABASE_URL", f"sqlite:///{(PROJECT_DIR / 'documind.db').as_posix()}")
    storage_dir: Path = Path(_env("STORAGE_DIR", str(BASE_DIR / "storage")))   # fichiers importés
    max_upload_mb: int = int(_env("MAX_UPLOAD_MB", "10"))                       # taille maximale d'un fichier
    # Sous cette confiance globale, le document part en vérification humaine.
    # Valeur PROVISOIRE : elle sera calibrée à l'étape 11 sur un jeu de validation.
    review_threshold: float = float(_env("REVIEW_THRESHOLD", "0.7"))

    # --- Sécurité de l'API (étape 8) ---
    # Clé secrète qui SIGNE les jetons de connexion : qui la connaît peut fabriquer un jeton.
    # Elle doit être dans .env ; sans elle, une clé aléatoire est tirée à chaque démarrage
    # (les jetons deviennent alors invalides à chaque redémarrage du serveur).
    secret_key: str = _env("SECRET_KEY", "")
    access_token_minutes: int = int(_env("ACCESS_TOKEN_MINUTES", "480"))   # durée de validité : 8 heures

    # --- Intégration n8n (étape 10) ---
    # n8n s'identifie avec une CLÉ D'API (en-tête X-API-Key), pas avec un compte : c'est l'usage
    # entre machines. Vide = intégration désactivée. Les documents reçus par n8n sont rattachés
    # au compte N8N_OWNER_EMAIL (ils apparaissent dans son interface).
    n8n_api_key: str = _env("N8N_API_KEY", "")
    n8n_owner_email: str = _env("N8N_OWNER_EMAIL", "")
    frontend_url: str = _env("FRONTEND_URL", "http://localhost:8501")


settings = Settings()
