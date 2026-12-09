"""Hace importable `app/` cuando un comando se ejecuta como script
(python app/commands/<comando>.py) o como módulo (cd app && python -m commands.<comando>)."""
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
