"""Ponto de entrada a partir da raiz do repositório: `motor/.venv/bin/python motor/run.py ...`."""
import sys

from picking.cli import main

if __name__ == "__main__":
    sys.exit(main())
