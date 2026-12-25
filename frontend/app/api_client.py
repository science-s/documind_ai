"""Client de l'API DocuSense (étape 9) : TOUS les appels de l'interface passent par ici.

L'interface ne connaît ni la base de données ni l'IA : elle envoie des requêtes HTTP à l'API
FastAPI, exactement comme le ferait une application mobile ou n8n. Les écrans (dossier views/)
ne contiennent que de l'affichage ; ce fichier contient tout le dialogue avec l'API.

Adresse de l'API : variable d'environnement API_URL (par défaut http://localhost:8000).
"""

import os

import httpx

API_URL = os.getenv("API_URL", "http://localhost:8000")


class ApiError(Exception):
    """Erreur renvoyée par l'API (ou API injoignable : status = 0), avec un message lisible."""

    def __init__(self, status: int, message: str, payload=None):
        super().__init__(message)
        self.status, self.message, self.payload = status, message, payload


def error_message(response: httpx.Response) -> str:
    """Le message d'erreur de l'API, quelle que soit sa forme (texte, objet ou liste d'erreurs 422)."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        return response.text or f"Erreur {response.status_code}"
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        return detail.get("message", str(detail))
    if isinstance(detail, list):  # erreurs de validation Pydantic (422)
        return " ; ".join(
            f"{'.'.join(str(x) for x in e.get('loc', [])[1:])} : {e.get('msg')}"
            for e in detail
        )
    return f"Erreur {response.status_code}"


class ApiClient:
    def __init__(
        self,
        token: str | None = None,
        base_url: str = API_URL,
        transport: httpx.BaseTransport | None = None,
    ):
        self.token = token
        # transport : permet aux tests de simuler l'API sans serveur
        self._http = httpx.Client(base_url=base_url, timeout=60, transport=transport)

    # ------------------------------------------------------------------ outil commun
    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers = kwargs.pop("headers", {})
        if self.token:
            # le jeton JWT de l'étape 8
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = self._http.request(method, path, headers=headers, **kwargs)
        except httpx.TransportError:
            raise ApiError(
                0,
                f"API injoignable à {self._http.base_url}. Lancez-la avec : "
                "uvicorn app.main:app --reload --app-dir backend",
            )
        if response.status_code >= 400:
            payload = None
            try:
                payload = response.json().get("detail")
            except ValueError:
                pass
            raise ApiError(response.status_code, error_message(response), payload)
        return response

    # ------------------------------------------------------------------ système et connexion
    def health(self) -> dict:
        return self._request("GET", "/api/health").json()

    def register(self, email: str, password: str, full_name: str | None = None) -> dict:
        return self._request(
            "POST",
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": full_name or None},
        ).json()

    def login(self, email: str, password: str) -> str:
        """Connexion (formulaire OAuth2 : username = email). Garde le jeton pour les appels suivants."""
        token = self._request(
            "POST", "/api/auth/login", data={"username": email, "password": password}
        ).json()["access_token"]
        self.token = token
        return token

    def me(self) -> dict:
        return self._request("GET", "/api/auth/me").json()

    # ------------------------------------------------------------------ documents
    def upload(self, filename: str, data: bytes, mime_type: str) -> dict:
        return self._request(
            "POST", "/api/documents", files={"file": (filename, data, mime_type)}
        ).json()

    def list_documents(
        self, status: str | None = None, category: str | None = None, limit: int = 200
    ) -> list[dict]:
        params = {
            k: v
            for k, v in {"status": status, "category": category, "limit": limit}.items()
            if v
        }
        return self._request("GET", "/api/documents", params=params).json()

    def get_document(self, document_id: str) -> dict:
        return self._request("GET", f"/api/documents/{document_id}").json()

    def get_file(self, document_id: str) -> tuple[bytes, str]:
        r = self._request("GET", f"/api/documents/{document_id}/file")
        return r.content, r.headers.get("content-type", "")

    def validate(self, document_id: str, fields: dict) -> dict:
        return self._request(
            "POST", f"/api/documents/{document_id}/validate", json={"fields": fields}
        ).json()

    def reprocess(self, document_id: str) -> dict:
        return self._request("POST", f"/api/documents/{document_id}/reprocess").json()

    def delete(self, document_id: str) -> None:
        self._request("DELETE", f"/api/documents/{document_id}")

    # ------------------------------------------------------------------ statistiques et export
    def stats(self) -> dict:
        return self._request("GET", "/api/stats").json()

    def export(self, fmt: str = "csv", category: str | None = None) -> bytes:
        params = {"format": fmt}
        if category:  # None = tous les documents
            params["category"] = category
        return self._request("GET", "/api/export", params=params).content
