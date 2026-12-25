"""Prétraitement d'image avant OCR : aider Tesseract sur les scans abîmés.

Trois opérations, dans cet ordre :
1. redressement : un scan est souvent légèrement penché ; Tesseract s'effondre au-delà
   de quelques degrés d'inclinaison ;
2. agrandissement des images en basse résolution (Tesseract lit mal les petites lettres) ;
3. débruitage léger (filtre médian), seulement si l'image est bruitée.
On reste en niveaux de gris : une binarisation brutale (noir/blanc) abîme souvent les scans.

Comment on mesure l'inclinaison : la méthode du PROFIL DE PROJECTION.
On additionne les pixels noirs de chaque ligne horizontale de l'image. Quand le texte est
bien droit, ce profil alterne nettement entre lignes de texte (beaucoup de noir) et
interlignes (blanc). Quand il est penché, tout se mélange et le profil s'aplatit.
On essaie donc plusieurs angles et on garde celui qui donne le profil le plus contrasté.
"""

import cv2
import numpy as np

MAX_ANGLE = 8.0  # inclinaison maximale recherchée, en degrés


def rotate(image: np.ndarray, angle: float) -> np.ndarray:
    """Tourne l'image autour de son centre (angle positif = sens inverse des aiguilles d'une montre)."""
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(
        image, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def _profile_score(binary: np.ndarray, angle: float) -> float:
    """Netteté du profil de projection après rotation (grand = lignes de texte bien horizontales)."""
    h, w = binary.shape
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rotated = cv2.warpAffine(
        binary, matrix, (w, h), flags=cv2.INTER_NEAREST, borderValue=0
    )
    rows = rotated.sum(axis=1, dtype=np.float64)  # nombre de pixels de texte par ligne
    return float(np.sum(np.diff(rows) ** 2))  # fortes différences entre lignes voisines


def estimate_skew(gray: np.ndarray) -> float:
    """Angle (en degrés) à appliquer avec `rotate` pour remettre le texte à l'horizontale."""
    scale = 1000 / max(gray.shape)  # on travaille sur une version réduite : plus rapide
    small = (
        cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if scale < 1
        else gray
    )
    # Otsu choisit automatiquement le seuil noir/blanc ; INV : le texte vaut 1, le fond 0
    _, binary = cv2.threshold(small, 0, 1, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if binary.sum() < 200:  # page presque vide : rien à redresser
        return 0.0
    # Recherche en deux temps : grossière (pas de 1°), puis fine (pas de 0,2°) autour du meilleur
    coarse = max(
        np.arange(-MAX_ANGLE, MAX_ANGLE + 0.01, 1.0),
        key=lambda a: _profile_score(binary, a),
    )
    fine = max(
        np.arange(coarse - 1, coarse + 1.01, 0.2),
        key=lambda a: _profile_score(binary, a),
    )
    return round(float(fine), 2)


def noise_level(gray: np.ndarray) -> float:
    """Écart moyen entre l'image et sa version filtrée : élevé = image bruitée."""
    return float(np.mean(cv2.absdiff(gray, cv2.medianBlur(gray, 3))))


def preprocess_image(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image
    angle = estimate_skew(gray)
    if abs(angle) >= 0.4:  # sous 0,4° : inutile de tourner
        gray = rotate(gray, angle)
    if max(gray.shape) < 1800:  # basse résolution : on agrandit
        factor = 1800 / max(gray.shape)
        gray = cv2.resize(
            gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC
        )
    if noise_level(gray) > 6:
        gray = cv2.medianBlur(gray, 3)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
