"""Gera os arquivos que o site carrega (site/data/*.json) a partir de dados/.

- Usa os N últimos anos com dados finais (dados/normalizado/) — padrão: 3.
- Se houver coleta parcial de um ano sem dado final (ex.: SiSU 2027 em andamento),
  inclui a coleta mais recente desse ano e monta a série diária da nota de corte.
- Casa a mesma oferta entre anos por (instituição, campus, curso, grau, turno), pois o
  código da oferta muda todo ano.

Uso: python coletor/gerar_site.py [--anos 3]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sisu.armazenamento import NORMALIZADO, PARCIAL, SITE_DATA, ler_json_gz, salvar_json  # noqa: E402
from sisu.normalizar import CATEGORIAS, chave_curso, chave_curso_frouxa  # noqa: E402


def r2(x):
    return None if x is None else round(x, 2)


NOMES: list[str] = []  # nomes das ações afirmativas próprias, deduplicados
_NOME_IDX: dict[str, int] = {}


def idx_nome(nome: str) -> int:
    if nome not in _NOME_IDX:
        _NOME_IDX[nome] = len(NOMES)
        NOMES.append(nome)
    return _NOME_IDX[nome]


def resumo_ano(o: dict) -> dict:
    k, outras = {}, []
    for m in o["mods"]:
        item = [r2(m["corte"]), m["vagas"], r2(m["bonus"])]
        if m["cat"] != "OUTRA" and m["cat"] not in k:
            k[m["cat"]] = item
        else:
            outras.append([idx_nome(m["nome"]), *item])
    r = {
        "co": o["co"],
        "v": o["vagas"],
        "p": [r2(x) for x in o["pesos"]],
        "mn": [r2(x) for x in o["min"]],
        "mm": r2(o["media_min"]),
        "k": k,
        "o": outras,
    }
    if "pesos_de" in o:  # pesos copiados de outro ano (int) ou estimados (0)
        r["pe"] = o["pesos_de"] or 0
    return r


def carregar_anos(n_anos: int):
    finais = {int(p.name.split(".")[0]): p for p in NORMALIZADO.glob("*.json.gz")}
    parciais = {}
    for pasta in PARCIAL.glob("*"):
        arquivos = sorted(pasta.glob("*.json.gz"))
        if arquivos and pasta.name.isdigit() and int(pasta.name) not in finais:
            parciais[int(pasta.name)] = arquivos
    anos_finais = sorted(finais)[-n_anos:]
    ano_parcial = max(parciais) if parciais else None
    if ano_parcial is not None and anos_finais and ano_parcial < anos_finais[-1]:
        ano_parcial = None  # coleta parcial antiga, já superada
    return finais, anos_finais, ano_parcial, parciais.get(ano_parcial, [])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--anos", type=int, default=3, help="quantos anos de histórico final")
    args = ap.parse_args()

    finais, anos_finais, ano_parcial, arquivos_parciais = carregar_anos(args.anos)
    dados_ano: dict[int, dict] = {a: ler_json_gz(finais[a]) for a in anos_finais}
    if ano_parcial:
        dados_ano[ano_parcial] = ler_json_gz(arquivos_parciais[-1])
    anos = sorted(dados_ano)
    if not anos:
        sys.exit("Sem dados em dados/normalizado ou dados/parcial.")

    cursos: list[dict] = []
    por_chave: dict[str, int] = {}
    por_frouxa: dict[str, list[int]] = {}

    # Do ano mais novo para o mais antigo: a descrição do curso vem do ano mais recente.
    for ano in sorted(anos, reverse=True):
        for o in dados_ano[ano]["ofertas"]:
            ch, fr = chave_curso(o), chave_curso_frouxa(o)
            idx = por_chave.get(ch)
            if idx is not None and ano in cursos[idx]["a"]:
                idx = None  # duplicata no mesmo ano: trata como curso separado
            if idx is None:
                cand = [i for i in por_frouxa.get(fr, []) if ano not in cursos[i]["a"]]
                if len(cand) == 1:
                    idx = cand[0]
            if idx is None:
                idx = len(cursos)
                cursos.append({"meta": o, "a": {}})
                por_chave.setdefault(ch, idx)
                por_frouxa.setdefault(fr, []).append(idx)
            cursos[idx]["a"][ano] = resumo_ano(o)
            cursos[idx].setdefault("cos", {})[ano] = o["co"]

    ies_idx: dict[str, int] = {}
    ies_lista: list[list[str]] = []
    saida = []
    for c in cursos:
        m = c["meta"]
        chave_ies = f"{m['sg']}|{m['ies']}"
        if chave_ies not in ies_idx:
            ies_idx[chave_ies] = len(ies_lista)
            ies_lista.append([m["sg"], m["ies"]])
        saida.append(
            {
                "i": ies_idx[chave_ies],
                "uf": m["uf"],
                "mun": m["mun"],
                "cp": m["campus"],
                "n": m["curso"],
                "g": m["grau"],
                "t": m["turno"],
                "a": {str(a): v for a, v in sorted(c["a"].items())},
            }
        )

    meta = {
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "anos": anos,
        "tipos": {str(a): dados_ano[a]["tipo"] for a in anos},
        "atualizado": {str(a): dados_ano[a]["gerado_em"] for a in anos},
        "cats": CATEGORIAS,
        "ies": ies_lista,
        "nomes": NOMES,
    }
    salvar_json(SITE_DATA / "cursos.json", {**meta, "c": saida})
    print(f"{len(saida)} cursos, anos {anos} -> {SITE_DATA / 'cursos.json'}")

    # Série diária das notas de corte parciais (para o gráfico de evolução).
    serie_path = SITE_DATA / "serie.json"
    if ano_parcial:
        co_para_idx = {}
        for idx, c in enumerate(cursos):
            if ano_parcial in c.get("cos", {}):
                co_para_idx[c["cos"][ano_parcial]] = idx
        dias, s = [], {}
        for d, arq in enumerate(arquivos_parciais):
            dados = ler_json_gz(arq)
            dias.append(arq.name.split(".")[0])
            for o in dados["ofertas"]:
                idx = co_para_idx.get(o["co"])
                if idx is None:
                    continue
                por_cat = s.setdefault(str(idx), {})
                for m in o["mods"]:
                    if m["cat"] == "OUTRA":
                        continue
                    serie = por_cat.setdefault(m["cat"], [None] * len(arquivos_parciais))
                    if serie[d] is None:
                        serie[d] = r2(m["corte"])
        salvar_json(serie_path, {"ano": ano_parcial, "dias": dias, "s": s})
        print(f"série de {len(dias)} dias -> {serie_path}")
    else:
        salvar_json(serie_path, {"ano": None, "dias": [], "s": {}})


if __name__ == "__main__":
    main()
