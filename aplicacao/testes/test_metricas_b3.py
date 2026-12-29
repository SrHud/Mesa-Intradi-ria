"""Exercita as métricas de B3 que rodam no navegador sobre registros sintéticos."""
from pathlib import Path
import shutil
import subprocess
import unittest


class MetricasB3(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js ausente")
    def test_recortes_e_comparacoes(self):
        suite = Path(__file__).parent / "navegador" / "metricas_b3.cjs"
        resultado = subprocess.run(
            ["node", "--test", str(suite)], capture_output=True, encoding="utf-8",
            errors="replace", timeout=30,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)
