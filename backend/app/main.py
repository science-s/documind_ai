"""Point d'entrée de l'API DocuMind AI (étape 8).

Lancer le serveur (depuis la racine du projet) :
    uvicorn app.main:app --reload --app-dir backend
puis ouvrir http://localhost:8000/docs : la documentation interactive, générée automatiquement
par FastAPI, où l'on peut essayer chaque route.

--reload : le serveur redémarre tout seul quand on modifie le code (développement seulement).
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api import auth, documents, health, integrations, reports
from app.db.session import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()          # au démarrage : crée les tables manquantes (sans toucher aux données)
    yield              # le serveur tourne ; rien à faire à l'arrêt


app = FastAPI(
    title="DocuMind AI",
    version="0.10.0",
    description="Numérisation, classification et extraction intelligente de documents "
                "(factures et reçus, attestations, formulaires), avec validation humaine.",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(reports.router)
app.include_router(integrations.router)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")
