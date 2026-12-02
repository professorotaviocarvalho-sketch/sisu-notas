"""Importa o CSV de notas de corte no formato publicado pelo MEC (relatório do SiSU).

Colunas (separador ';', codificação latin1, decimais com vírgula):
  EDICAO;CO_IES;NO_IES;SG_IES;DS_ORGANIZACAO_ACADEMICA;DS_CATEGORIA_ADM;NO_CAMPUS;
  NO_MUNICIPIO_CAMPUS;SG_UF_CAMPUS;DS_REGIAO_CAMPUS;CO_IES_CURSO;NO_CURSO;DS_GRAU;DS_TURNO;
  TP_MOD_CONCORRENCIA;TIPO_CONCORRENCIA;DS_MOD_CONCORRENCIA;NU_PERCENTUAL_BONUS;
  QT_VAGAS_CONCORRENCIA;NU_NOTACORTE;QT_INSCRICAO

Uma linha por modalidade. O arquivo NÃO traz pesos nem notas mínimas: eles são copiados
do mesmo curso no ano anterior (dados/normalizado/{ano-1}.json.gz). Cursos sem
correspondência ficam com peso 1 em todas as provas. Cada oferta registra a origem dos
pesos no campo "pesos_de" (ano copiado, ou null quando estimado).

Uso: python coletor/importar_csv_mec.py ARQUIVO.csv[.gz] 2026 [--fonte "descrição"]
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sisu.armazenamento import NORMALIZADO, ler_json_gz, salvar_json_gz  # noqa: E402
from sisu.normalizar import chave_curso, chave_curso_frouxa, limpar, modalidade  # noqa: E402


def ler_csv(caminho: Path) -> list[dict]:
    bruto = caminho.read_bytes()
    if caminho.suffix == ".gz":
        import gzip

        bruto = gzip.decompress(bruto)
    try:
        texto = bruto.decode("utf-8")
    except UnicodeDecodeError:
        texto = bruto.decode("latin1")
    return list(csv.DictReader(texto.splitlines(), delimiter=";"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivo", type=Path)
    ap.add_argument("ano", type=int)
    ap.add_argument("--fonte", default="CSV de notas de corte publicado pelo MEC")
    args = ap.parse_args()

    ofertas: dict[str, dict] = {}
    for r in ler_csv(args.arquivo):
        # CO_IES_CURSO é compartilhado entre turnos/campi do mesmo curso: a oferta é a
        # combinação código + campus + grau + turno.
        co = limpar(r["CO_IES_CURSO"]).replace(".", "")
        grupo = "|".join([co, limpar(r["NO_CAMPUS"]), limpar(r["DS_GRAU"]), limpar(r["DS_TURNO"])])
        o = ofertas.get(grupo)
        if o is None:
            o = ofertas[grupo] = {
                "co": f"{co}-{len(ofertas) + 1}",
                "curso": limpar(r["NO_CURSO"]),
                "grau": limpar(r["DS_GRAU"]),
                "turno": limpar(r["DS_TURNO"]),
                "vagas": 0,
                "campus": limpar(r["NO_CAMPUS"]),
                "mun": limpar(r["NO_MUNICIPIO_CAMPUS"]),
                "uf": limpar(r["SG_UF_CAMPUS"]),
                "ies": limpar(r["NO_IES"]),
                "sg": limpar(r["SG_IES"]),
                "pesos": [1.0] * 5,
                "min": [0.0] * 5,
                "media_min": 0.0,
                "pesos_de": None,
                "mods": [],
            }
        m = modalidade(
            r["DS_MOD_CONCORRENCIA"],
            r["QT_VAGAS_CONCORRENCIA"],
            r["NU_NOTACORTE"],
            r["NU_PERCENTUAL_BONUS"],
            None,
        )
        if m["vagas"] > 0:
            o["mods"].append(m)
            o["vagas"] += m["vagas"]

    # Pesos e mínimos: copiados do mesmo curso no ano anterior.
    anterior = NORMALIZADO / f"{args.ano - 1}.json.gz"
    copiados = 0
    if anterior.exists():
        ant = ler_json_gz(anterior)["ofertas"]
        por_chave = {chave_curso(a): a for a in ant}
        por_frouxa: dict[str, list] = {}
        for a in ant:
            por_frouxa.setdefault(chave_curso_frouxa(a), []).append(a)
        for o in ofertas.values():
            a = por_chave.get(chave_curso(o))
            if a is None:
                cand = por_frouxa.get(chave_curso_frouxa(o), [])
                a = cand[0] if len(cand) == 1 else None
            if a is not None:
                o["pesos"], o["min"], o["media_min"] = a["pesos"], a["min"], a["media_min"]
                o["pesos_de"] = args.ano - 1
                copiados += 1

    lista = sorted(ofertas.values(), key=lambda o: (o["uf"], o["sg"], o["curso"], o["co"]))
    payload = {
        "ano": args.ano,
        "tipo": "final",
        "fonte": args.fonte,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ofertas": lista,
    }
    destino = NORMALIZADO / f"{args.ano}.json.gz"
    salvar_json_gz(destino, payload)
    print(f"{len(lista)} ofertas -> {destino}")
    print(f"pesos copiados de {args.ano - 1}: {copiados}; sem correspondência (peso 1): {len(lista) - copiados}")


if __name__ == "__main__":
    main()
