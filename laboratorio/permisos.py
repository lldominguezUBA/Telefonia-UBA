"""Comparte las comprobaciones de permisos con el backend."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.privacidad import privado, proteger_prueba
