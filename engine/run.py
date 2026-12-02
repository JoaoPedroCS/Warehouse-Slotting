"""Ponto de entrada a partir da raiz do repositório: `engine/.venv/bin/python engine/run.py ...`."""
import sys

from picking.cli import main

if __name__ == "__main__":
    sys.exit(main())
