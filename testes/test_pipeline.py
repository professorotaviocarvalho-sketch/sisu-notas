"""Testes: python -m unittest discover -s testes -v"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "coletor"))
from sisu.normalizar import classificar_modalidade  # noqa: E402


class TestModalidades(unittest.TestCase):
    CASOS = {
        "Ampla concorrência": "AC",
        "Candidatos autodeclarados pretos, pardos ou indígenas, com renda familiar bruta per capita "
        "igual ou inferior a 1 salário mínimo e que tenham cursado integralmente o ensino médio em "
        "escolas públicas (Lei nº 12.711/2012).": "EP_R_PPI",
        "Candidatos que, independentemente da renda, tenham cursado integralmente o ensino médio em "
        "escolas públicas ou em escolas comunitárias que atuam no âmbito da educação do campo "
        "conveniadas com o poder público (Lei nº 12.711/2012).": "EP",
        "Candidatos com deficiência, independentemente da renda, que tenham cursado integralmente o "
        "ensino médio em escolas públicas (Lei nº 12.711/2012).": "EP_PCD",
        "Candidatos autodeclarados quilombolas, com renda familiar bruta per capita igual ou inferior "
        "a 1 salário mínimo e que tenham cursado integralmente o ensino médio em escolas públicas "
        "(Lei nº 12.711/2012).": "EP_R_Q",
        "Candidatos autodeclarados indígenas, independentemente da renda, que tenham cursado "
        "integralmente o ensino médio em escolas públicas (Lei nº 12.711/2012).": "EP_I",
        "autodeclarados negros que tenham cursado todo o 2º ciclo do ensino fundamental em escola "
        "pública": "OUTRA",
    }

    def test_classificacao(self):
        for nome, esperado in self.CASOS.items():
            self.assertEqual(classificar_modalidade(nome), esperado, nome[:60])


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestPipelineComApiFalsa(unittest.TestCase):
    """Simula: fim de 2026 (guarda SiSU 2026) e 3 dias de inscrição do SiSU 2027."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "dados" / "normalizado").mkdir(parents=True)
        for ano in (2024, 2025):
            shutil.copy(RAIZ / f"dados/normalizado/{ano}.json.gz", self.tmp / "dados/normalizado")
        self.env = {
            **os.environ,
            "SISU_DADOS_DIR": str(self.tmp / "dados"),
            "SISU_SITE_DATA_DIR": str(self.tmp / "site"),
        }
        self.servidor = None

    def tearDown(self):
        self.parar()
        shutil.rmtree(self.tmp)

    def subir(self, ano: int, desloc: float):
        self.parar()
        porta = porta_livre()
        env = {**self.env, "MOCK_ANO": str(ano), "MOCK_DESLOC": str(desloc)}
        self.servidor = subprocess.Popen(
            [sys.executable, str(RAIZ / "testes/servidor_mock.py"), str(porta)], env=env
        )
        self.env["SISU_API_BASE"] = f"http://127.0.0.1:{porta}/api/v1/oferta"
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", porta), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("mock não subiu")

    def parar(self):
        if self.servidor:
            self.servidor.terminate()
            self.servidor.wait()
            self.servidor = None

    def rodar(self, *args):
        r = subprocess.run(
            [sys.executable, *args], env=self.env, capture_output=True, text=True, cwd=RAIZ
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_fluxo_completo(self):
        # 1) Dezembro/2026: a API ainda mostra 2026 -> guardar como final.
        self.subir(2026, 0)
        out = self.rodar("coletor/coletar.py", "--ano", "2027", "--modo", "parcial")
        self.assertIn("Nada gravado", out)  # proteção: não confunde 2026 com 2027
        # A API falsa serve poucas instituições: sem --forcar, a coleta "final" é recusada.
        out = self.rodar("coletor/coletar.py", "--ano", "2026", "--modo", "final")
        self.assertIn("devolveu só", out)
        self.assertFalse((self.tmp / "dados/normalizado/2026.json.gz").exists())
        self.rodar("coletor/coletar.py", "--ano", "2026", "--modo", "final", "--forcar")
        self.assertTrue((self.tmp / "dados/normalizado/2026.json.gz").exists())

        # 2) Janeiro/2027: três dias de notas parciais.
        for dia, desloc in (("2027-01-19", 0), ("2027-01-20", 5), ("2027-01-21", 8)):
            self.subir(2027, desloc)
            self.rodar("coletor/coletar.py", "--ano", "2027", "--data", dia)
        parciais = sorted(p.name for p in (self.tmp / "dados/parcial/2027").iterdir())
        self.assertEqual(parciais, [f"2027-01-{d}.json.gz" for d in (19, 20, 21)])

        # 3) Gerar os dados do site.
        self.rodar("coletor/gerar_site.py")
        cursos = json.loads((self.tmp / "site/cursos.json").read_text())
        self.assertEqual(cursos["anos"], [2024, 2025, 2026, 2027])
        self.assertEqual(cursos["tipos"]["2027"], "parcial")
        com_4_anos = [c for c in cursos["c"] if len(c["a"]) == 4]
        self.assertGreater(len(com_4_anos), 50)

        c = com_4_anos[0]
        ac26, ac27 = c["a"]["2026"]["k"]["AC"][0], c["a"]["2027"]["k"]["AC"][0]
        self.assertAlmostEqual(ac27 - ac26, 8, places=1)  # último dia = desloc 8
        self.assertEqual(c["a"]["2026"]["p"], c["a"]["2025"]["p"])  # pesos preservados

        serie = json.loads((self.tmp / "site/serie.json").read_text())
        self.assertEqual(serie["dias"], ["2027-01-19", "2027-01-20", "2027-01-21"])
        idx = str(cursos["c"].index(c))
        v = serie["s"][idx]["AC"]
        self.assertAlmostEqual(v[1] - v[0], 5, places=1)
        self.assertAlmostEqual(v[2] - v[0], 8, places=1)


if __name__ == "__main__":
    unittest.main()
