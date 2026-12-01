"""Normalização dos dados do SiSU.

Formato normalizado de uma oferta (igual para dados históricos e coletados da API):

    {
      "co": "338485",                 # código da oferta no SiSU (muda todo ano)
      "ies": "UNIVERSIDADE FEDERAL DO ACRE", "sg": "UFAC",
      "uf": "AC", "mun": "Cruzeiro do Sul", "campus": "...",
      "curso": "CIÊNCIAS BIOLÓGICAS", "grau": "Bacharelado", "turno": "Integral",
      "vagas": 50,
      "pesos": [lc, ch, cn, mt, red],   # ordem do boletim do ENEM
      "min":   [lc, ch, cn, mt, red],   # nota mínima por prova
      "media_min": 0.0,
      "mods": [{"cat": "AC", "nome": "...", "vagas": 22, "corte": 541.83,
                "bonus": 0.0, "dt": "2025-01-22T02:49:13"}]
    }
"""
from __future__ import annotations

import re
import unicodedata

# Categorias canônicas das modalidades da Lei de Cotas (Lei 12.711/2012, atualizada
# pela Lei 14.723/2023). O texto oficial muda levemente de um ano para outro, por isso
# classificamos pelo conteúdo e não pelo texto exato.
CATEGORIAS = {
    "AC": "Ampla concorrência",
    "EP_R": "Escola pública + renda ≤ 1 SM",
    "EP_R_PPI": "Escola pública + renda ≤ 1 SM + pretos, pardos ou indígenas",
    "EP_R_PP": "Escola pública + renda ≤ 1 SM + pretos ou pardos",
    "EP_R_I": "Escola pública + renda ≤ 1 SM + indígenas",
    "EP_R_Q": "Escola pública + renda ≤ 1 SM + quilombolas",
    "EP_R_PCD": "Escola pública + renda ≤ 1 SM + pessoa com deficiência",
    "EP": "Escola pública (qualquer renda)",
    "EP_PPI": "Escola pública + pretos, pardos ou indígenas",
    "EP_PP": "Escola pública + pretos ou pardos",
    "EP_I": "Escola pública + indígenas",
    "EP_Q": "Escola pública + quilombolas",
    "EP_PCD": "Escola pública + pessoa com deficiência",
    "OUTRA": "Ação afirmativa própria da instituição",
}

# Ordem das provas usada em todo o projeto.
PROVAS = ["lc", "ch", "cn", "mt", "red"]


def sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def classificar_modalidade(nome: str) -> str:
    t = sem_acento(nome)
    t = re.sub(r"\s+", " ", t).strip()
    if t.startswith("ampla concorrencia") or t == "ampla concorrencia" or t == "ac":
        return "AC"
    if "12.711" not in t and "14.723" not in t:
        return "OUTRA"
    if not ("escola" in t and "public" in t):
        return "OUTRA"
    if "independentemente da renda" in t:
        renda = False
    elif re.search(r"inferior a 1(,5)? salario", t):
        renda = True
    else:
        return "OUTRA"
    if "deficiencia" in t:
        grupo = "PCD"
    elif "quilombola" in t:
        grupo = "Q"
    elif "pretos, pardos ou indigenas" in t or "pretos, pardos e indigenas" in t:
        grupo = "PPI"
    elif "pretos ou pardos" in t:
        grupo = "PP"
    elif "indigena" in t:
        grupo = "I"
    else:
        grupo = ""
    cat = "EP_R" if renda else "EP"
    return f"{cat}_{grupo}" if grupo else cat


def numero(valor) -> float | None:
    """Converte '541.83', '.00', 541.83, '', None em float/None."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def inteiro(valor) -> int:
    n = numero(valor)
    return int(n) if n is not None else 0


def limpar(texto) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def chave_curso(o: dict) -> str:
    """Chave estável para casar a mesma oferta entre anos (o código muda todo ano)."""
    partes = [o["sg"], o["campus"], o["curso"], o["grau"], o["turno"]]
    return "|".join(re.sub(r"[^a-z0-9]+", " ", sem_acento(p)).strip() for p in partes)


def chave_curso_frouxa(o: dict) -> str:
    """Chave alternativa (sem o nome do campus, que às vezes é renomeado)."""
    partes = [o["sg"], o["mun"], o["curso"], o["grau"], o["turno"]]
    return "|".join(re.sub(r"[^a-z0-9]+", " ", sem_acento(p)).strip() for p in partes)


def modalidade(nome, vagas, corte, bonus, dt) -> dict:
    c = numero(corte)
    return {
        "cat": classificar_modalidade(nome),
        "nome": limpar(nome),
        "vagas": inteiro(vagas),
        # 0 ou vazio = ainda sem nota de corte (nenhum inscrito / não divulgada)
        "corte": c if c and c > 0 else None,
        "bonus": numero(bonus) or 0.0,
        "dt": limpar(dt) or None,
    }
