"""Servidor isolado, sem acesso ao histórico ou às rotinas dos analistas."""

import sys
from servidor import iniciar

if __name__ == "__main__":
    iniciar(None, abrir="--sem-navegador" not in sys.argv, somente_demo=True)
