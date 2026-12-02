"""Configuration commune des tests : rend importables le package `app` (dans backend/)
et le package `experiments` (à la racine du projet)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
