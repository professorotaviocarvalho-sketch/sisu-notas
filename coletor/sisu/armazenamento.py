"""Leitura/escrita dos arquivos normalizados (JSON compactado com gzip)."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DADOS = Path(os.environ.get("SISU_DADOS_DIR") or RAIZ / "dados")
NORMALIZADO = DADOS / "normalizado"
PARCIAL = DADOS / "parcial"
SITE_DATA = Path(os.environ.get("SISU_SITE_DATA_DIR") or RAIZ / "site" / "data")


def salvar_json_gz(caminho: Path, payload) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    bruto = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    # mtime=0 deixa o arquivo determinístico: sem mudança nos dados, sem commit novo.
    with open(caminho, "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, compresslevel=9) as gz:
            gz.write(bruto.encode("utf-8"))


def ler_json_gz(caminho: Path):
    with gzip.open(caminho, "rt", encoding="utf-8") as f:
        return json.load(f)


def salvar_json(caminho: Path, payload) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
