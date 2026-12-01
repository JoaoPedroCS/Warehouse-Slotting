"""Fixtures compartilhadas dos testes de `motor/`."""
from pathlib import Path

RAIZ_MOTOR = Path(__file__).resolve().parents[1]
RAIZ_PROJETO = RAIZ_MOTOR.parent
REFERENCIA = RAIZ_MOTOR / "tests" / "referencia"
