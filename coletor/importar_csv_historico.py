"""Converte os CSVs históricos (formato do projeto maiakanegae/sisu-data, licença MIT)
para o formato normalizado em dados/normalizado/{ano}.json.gz.

Layout de cada linha do grades.csv (separador ';'):
  0 codigo, 1 curso, 2 grau, 3 turno, 4 vagas, 5 campus, 6 municipio, 7 uf, 8 ies, 9 sigla,
  10-14 pesos (cn, ch, l, m, r), 15-19 mínimos (cn, ch, l, m, r), 20 média mínima,
  21+ blocos de 5: modalidade, vagas, nota de corte, bônus %, data da nota de corte

Uso: python coletor/importar_csv_historico.py dados/historico_csv/grades_2025.csv.gz 2025
"""
from __future__ import annotations

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sisu.armazenamento import NORMALIZADO, salvar_json_gz  # noqa: E402
from sisu.normalizar import inteiro, limpar, modalidade, numero  # noqa: E402


def linha_para_oferta(row: list[str]) -> dict:
    cn, ch, l, m, r = (numero(x) or 0.0 for x in row[10:15])
    mcn, mch, ml, mm, mr = (numero(x) or 0.0 for x in row[15:20])
    mods = []
    resto = row[21:]
    for i in range(0, len(resto) - 4, 5):
        mods.append(modalidade(*resto[i : i + 5]))
    return {
        "co": limpar(row[0]),
        "curso": limpar(row[1]),
        "grau": limpar(row[2]),
        "turno": limpar(row[3]),
        "vagas": inteiro(row[4]),
        "campus": limpar(row[5]),
        "mun": limpar(row[6]),
        "uf": limpar(row[7]),
        "ies": limpar(row[8]),
        "sg": limpar(row[9]),
        "pesos": [l, ch, cn, m, r],
        "min": [ml, mch, mcn, mm, mr],
        "media_min": numero(row[20]) or 0.0,
        "mods": mods,
    }


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    caminho, ano = Path(sys.argv[1]), int(sys.argv[2])
    import gzip

    abrir = gzip.open if caminho.suffix == ".gz" else open
    with abrir(caminho, "rt", encoding="utf-8") as f:
        ofertas = [linha_para_oferta(row) for row in csv.reader(f, delimiter=";") if row]
    payload = {
        "ano": ano,
        "tipo": "final",
        "fonte": "github.com/maiakanegae/sisu-data (coletado da API do SiSU; licença MIT)",
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ofertas": ofertas,
    }
    destino = NORMALIZADO / f"{ano}.json.gz"
    salvar_json_gz(destino, payload)
    print(f"{len(ofertas)} ofertas -> {destino}")


if __name__ == "__main__":
    main()
