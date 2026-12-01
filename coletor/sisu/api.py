"""Cliente da API (não documentada) usada pelo site oficial do SiSU.

Endpoints conhecidos (o domínio já mudou em 2021 e em 2024):
    GET {base}/instituicoes                  -> [{"co_ies": "1", ...}, ...]
    GET {base}/instituicao/{co_ies}          -> {"0": {oferta}, "1": {oferta}, ...}
    GET {base}/{co_oferta}/modalidades       -> {"oferta": {pesos, mínimos},
                                                 "modalidades": [{no_concorrencia, qt_vagas,
                                                   nu_nota_corte, qt_bonus_perc, dt_nota_corte}]}
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request

BASES_CONHECIDAS = [
    "https://sisu-api.sisu.mec.gov.br/api/v1/oferta",   # 2024-2026
    "https://sisu-api-pcr.apps.mec.gov.br/api/v1/oferta",  # 2021-2023
    "https://sisu-api.apps.mec.gov.br/api/v1/oferta",   # 2020
]

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)


class ErroAPI(RuntimeError):
    pass


class ClienteSisu:
    def __init__(self, base: str | None = None, tentativas: int = 6, timeout: int = 30):
        self.base = (base or os.environ.get("SISU_API_BASE") or "").rstrip("/") or None
        self.tentativas = tentativas
        self.timeout = timeout

    def _get(self, url: str):
        ultimo_erro = None
        for tentativa in range(self.tentativas):
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                ultimo_erro = e
                if e.code == 404:
                    raise ErroAPI(f"404 em {url}") from e
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
                ultimo_erro = e
            # backoff exponencial com jitter
            time.sleep(min(60, (2 ** tentativa) + random.random()))
        raise ErroAPI(f"Falha após {self.tentativas} tentativas em {url}: {ultimo_erro}")

    def descobrir_base(self) -> str:
        """Usa a base configurada ou testa as conhecidas até uma responder."""
        candidatas = [self.base] if self.base else BASES_CONHECIDAS
        erros = []
        for base in candidatas:
            try:
                dados = ClienteSisu(base, tentativas=2, timeout=self.timeout)._get(
                    f"{base}/instituicoes"
                )
                if isinstance(dados, list) and dados:
                    self.base = base
                    return base
                erros.append(f"{base}: resposta inesperada")
            except ErroAPI as e:
                erros.append(str(e))
        raise ErroAPI("Nenhuma base da API respondeu:\n  " + "\n  ".join(erros))

    def instituicoes(self) -> list[str]:
        dados = self._get(f"{self.base}/instituicoes")
        return [str(i["co_ies"]) for i in dados if isinstance(i, dict) and "co_ies" in i]

    def ofertas_da_instituicao(self, co_ies: str) -> list[dict]:
        dados = self._get(f"{self.base}/instituicao/{co_ies}")
        valores = dados.values() if isinstance(dados, dict) else dados
        return [v for v in valores if isinstance(v, dict) and "co_oferta" in v]

    def modalidades(self, co_oferta: str) -> dict:
        return self._get(f"{self.base}/{co_oferta}/modalidades")
