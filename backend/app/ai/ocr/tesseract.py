"""Moteur OCR Tesseract 5, piloté depuis Python par la bibliothèque pytesseract.

pytesseract ne fait pas l'OCR lui-même : il lance le programme tesseract.exe installé à
l'étape 0 et récupère son résultat.

On utilise `image_to_data` (et non `image_to_string`) car il renvoie, pour chaque mot, sa
position ET sa confiance. On reconstruit les lignes et on calcule la confiance moyenne en un
seul passage. Cette confiance servira à décider si un document doit être vérifié.
"""
import os
import platform

import numpy as np
import pytesseract
from pytesseract import Output

from app.ai.ocr.base import OCREngine
from app.config import settings

WINDOWS_DEFAULT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Si un chemin est configuré, ou si on est sous Windows avec l'installation par défaut,
# on donne le chemin complet : l'OCR fonctionne même si le Path n'est pas à jour.
if settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
elif platform.system() == "Windows" and os.path.exists(WINDOWS_DEFAULT):
    pytesseract.pytesseract.tesseract_cmd = WINDOWS_DEFAULT


class TesseractEngine(OCREngine):
    name = "tesseract"

    def __init__(self, lang: str = "fra+eng", psm: int = 3):
        self.lang = lang
        # --oem 1 : moteur à réseau de neurones LSTM (le plus précis de Tesseract 5)
        # --psm 3 : segmentation automatique de la page (blocs, paragraphes, lignes)
        self.config = f"--oem 1 --psm {psm}"

    def image_to_text(self, image: np.ndarray) -> tuple[str, float | None]:
        data = pytesseract.image_to_data(image, lang=self.lang, config=self.config,
                                         output_type=Output.DICT)
        lines: dict[tuple, list[str]] = {}
        confs = []
        for i, word in enumerate(data["text"]):
            word = word.strip()
            if not word:
                continue
            # Un mot appartient à (bloc, paragraphe, ligne) : on regroupe par ligne
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(word)
            conf = float(data["conf"][i])
            if conf >= 0:                  # -1 = pas de confiance pour cet élément
                confs.append(conf / 100)   # Tesseract donne 0..100, on ramène à 0..1
        text = "\n".join(" ".join(words) for _, words in sorted(lines.items()))
        return text, (sum(confs) / len(confs)) if confs else None
