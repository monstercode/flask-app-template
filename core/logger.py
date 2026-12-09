"""Logger único de la aplicación. Importarlo en todos lados con:

    from core.logger import logger

master_logger no configura handlers a propósito: el formato y la salida se
definen aquí. Logger es un singleton, así que este es el mismo objeto en todo el proceso.
"""
import logging
import os
import sys

from core.libs.master_logger import Logger

LOG_FORMAT = "[%(asctime)s][%(levelname)s]%(context_prefix)s %(message)s"

logger = Logger()

_std_logger = logger.logger
_std_logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
# Evita duplicar líneas si algún handler se configura en el root logger.
_std_logger.propagate = False
if not _std_logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter(LOG_FORMAT))
    _std_logger.addHandler(_handler)
