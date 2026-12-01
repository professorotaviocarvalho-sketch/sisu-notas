"""Servidor que imita a API do SiSU, para testar o coletor sem depender do MEC.

Reproduz o formato observado na API real (valores numéricos como string, ex. ".00";
a resposta de /instituicao/{id} é um objeto com chaves "0", "1", ... e mais uma chave extra).
Os dados vêm de dados/normalizado/2025.json.gz, com as datas trocadas para MOCK_ANO e
as notas de corte deslocadas por MOCK_DESLOC (para simular a variação diária).

Uso: MOCK_ANO=2027 MOCK_DESLOC=3.5 python testes/servidor_mock.py 8765
"""
from __future__ import annotations

import json
import os
import random
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "coletor"))
from sisu.armazenamento import ler_json_gz  # noqa: E402

ANO = os.environ.get("MOCK_ANO", "2027")
DESLOC = float(os.environ.get("MOCK_DESLOC", "0"))
TAXA_ERRO = float(os.environ.get("MOCK_TAXA_ERRO", "0.03"))
LIMITE_IES = int(os.environ.get("MOCK_LIMITE_IES", "5"))

dados = ler_json_gz(RAIZ / "dados" / "normalizado" / "2025.json.gz")["ofertas"]
ies_codigo: dict[str, str] = {}
por_ies: dict[str, list] = {}
por_oferta: dict[str, dict] = {}
for o in dados:
    co_ies = ies_codigo.setdefault(o["sg"], str(len(ies_codigo) + 1))
    if int(co_ies) > LIMITE_IES:
        continue
    por_ies.setdefault(co_ies, []).append(o)
    por_oferta[o["co"]] = o


def s(x):
    return f"{x:.2f}".lstrip("0") if x is not None and 0 <= x < 1 else f"{x or 0:.2f}"


def item_listagem(o, co_ies):
    return {
        "co_oferta": o["co"], "co_ies": co_ies, "no_ies": o["ies"], "sg_ies": o["sg"],
        "no_campus": o["campus"], "no_municipio_campus": o["mun"], "sg_uf_campus": o["uf"],
        "no_curso": o["curso"], "no_grau": o["grau"], "no_turno": o["turno"],
        "qt_vagas_sem1": str(o["vagas"]), "qt_vagas_sem2": "0", "co_termo_adesao": "99999",
    }


def resp_modalidades(o):
    lc, ch, cn, mt, red = o["pesos"]
    mlc, mch, mcn, mmt, mred = o["min"]
    return {
        "oferta": {
            "co_oferta": o["co"], "nu_peso_l": s(lc), "nu_peso_ch": s(ch), "nu_peso_cn": s(cn),
            "nu_peso_m": s(mt), "nu_peso_r": s(red), "nu_nmin_l": s(mlc), "nu_nmin_ch": s(mch),
            "nu_nmin_cn": s(mcn), "nu_nmin_m": s(mmt), "nu_nmin_r": s(mred),
            "nu_media_minima": s(o["media_min"]),
        },
        "modalidades": [
            {
                "no_concorrencia": m["nome"], "qt_vagas": str(m["vagas"]),
                "nu_nota_corte": s((m["corte"] or 0) + DESLOC) if m["corte"] else ".00",
                "qt_bonus_perc": s(m["bonus"]),
                "dt_nota_corte": f"{ANO}-01-20T03:00:00",
            }
            for m in o["mods"]
        ] + [{"no_concorrencia": "Modalidade sem vagas", "qt_vagas": "0",
              "nu_nota_corte": ".00", "qt_bonus_perc": ".00", "dt_nota_corte": None}],
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, codigo, corpo):
        b = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        partes = self.path.strip("/").split("/")  # api v1 oferta ...
        if partes[:3] != ["api", "v1", "oferta"]:
            return self.responder(404, {"erro": "rota"})
        resto = partes[3:]
        if resto != ["instituicoes"] and random.random() < TAXA_ERRO:
            return self.responder(503, {"erro": "instável"})
        if resto == ["instituicoes"]:
            return self.responder(200, [{"co_ies": c, "no_ies": "x"} for c in por_ies])
        if len(resto) == 2 and resto[0] == "instituicao" and resto[1] in por_ies:
            corpo = {str(i): item_listagem(o, resto[1]) for i, o in enumerate(por_ies[resto[1]])}
            corpo["search_rule"] = "extra"
            return self.responder(200, corpo)
        if len(resto) == 2 and resto[1] == "modalidades" and resto[0] in por_oferta:
            return self.responder(200, resp_modalidades(por_oferta[resto[0]]))
        return self.responder(404, {"erro": "não encontrado"})


if __name__ == "__main__":
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", porta), Handler).serve_forever()
