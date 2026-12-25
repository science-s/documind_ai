"""Client minimal pour Ollama, le LLM qui tourne sur votre ordinateur.

Notre code ne lance pas la commande `ollama` : il envoie une requête HTTP au SERVICE Ollama,
qui écoute en permanence à l'adresse http://localhost:11434 (l'icône du lama près de l'horloge).
Les documents ne quittent donc jamais la machine.

Trois réglages rendent le LLM utilisable dans une application :
1. `format` = un SCHÉMA JSON : Ollama contraint la génération pour que la réponse respecte
   exactement ce schéma (les bons champs, les bons types). La réponse est toujours lisible
   par le programme, jamais une phrase libre ;
2. `temperature` = 0 : le modèle choisit toujours le mot le plus probable, donc la même
   question donne la même réponse. Indispensable pour évaluer de façon reproductible ;
3. un cache sur disque (pour les expériences) : une question déjà posée n'est pas reposée.
   Sur un ordinateur sans carte graphique, chaque appel prend plusieurs secondes.
"""

import hashlib
import json
import time
from pathlib import Path

import httpx

from app.config import settings


class LLMUnavailable(RuntimeError):
    """Ollama injoignable ou réponse inutilisable : l'appelant se replie sur les règles."""


_DISK_CACHE: dict | None = None
_CACHE_FILE: Path | None = None
STATS = {
    "calls": 0,
    "cached": 0,
    "seconds": 0.0,
}  # pour mesurer le temps dans les expériences


def enable_disk_cache(path: Path) -> None:
    """Active le cache (utilisé par les expériences, pas par l'application)."""
    global _DISK_CACHE, _CACHE_FILE
    _CACHE_FILE = Path(path)
    _DISK_CACHE = (
        json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        if _CACHE_FILE.exists()
        else {}
    )


def save_disk_cache() -> None:
    if _CACHE_FILE is not None and _DISK_CACHE is not None:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(
            json.dumps(_DISK_CACHE, ensure_ascii=False), encoding="utf-8"
        )


def chat_json(system: str, user: str, schema: dict, model: str | None = None) -> dict:
    """Pose une question au LLM et renvoie sa réponse sous forme de dictionnaire Python."""
    model = model or settings.ollama_model
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "format": schema,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_ctx": 4096,
        },  # num_ctx : taille max du texte lu (en tokens)
    }
    key = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    if _DISK_CACHE is not None and key in _DISK_CACHE:
        STATS["cached"] += 1
        return _DISK_CACHE[key]

    t0 = time.perf_counter()
    try:
        resp = httpx.post(
            f"{settings.ollama_url}/api/chat",
            json=payload,
            timeout=settings.llm_timeout_s,
        )
        resp.raise_for_status()
        answer = json.loads(resp.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, json.JSONDecodeError) as exc:
        raise LLMUnavailable(str(exc)) from exc
    STATS["calls"] += 1
    STATS["seconds"] += time.perf_counter() - t0

    if _DISK_CACHE is not None:
        _DISK_CACHE[key] = answer
        if STATS["calls"] % 10 == 0:
            save_disk_cache()
    return answer


def is_available() -> bool:
    """Le service Ollama répond-il, et le modèle est-il téléchargé ?"""
    try:
        resp = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3)
        names = [m.get("name", "") for m in resp.json().get("models", [])]
        return resp.status_code == 200 and any(
            n.startswith(settings.ollama_model) for n in names
        )
    except (httpx.HTTPError, ValueError):
        return False
