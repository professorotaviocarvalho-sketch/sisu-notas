"""Coleta as ofertas e notas de corte direto da API do SiSU.

Modos:
  parcial  -> dados/parcial/{ano}/{AAAA-MM-DD}.json.gz  (rodar 1x/dia durante as inscrições)
  final    -> dados/normalizado/{ano}.json.gz           (rodar após o fim das inscrições,
              ou agora, para guardar a edição anterior enquanto a API ainda a exibe)

Proteção: o script confere o ano das datas das notas de corte (dt_nota_corte). Se a API
ainda estiver mostrando a edição anterior (ex.: dias antes de abrir o SiSU 2027), nada é
gravado e o script sai com código 0 — o agendamento diário não falha à toa.

Exemplos:
  python coletor/coletar.py --ano 2027 --modo parcial
  python coletor/coletar.py --ano 2026 --modo final
  SISU_API_BASE=http://localhost:8765/api/v1/oferta python coletor/coletar.py --ano 2027 --limite 20
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sisu.api import ClienteSisu, ErroAPI  # noqa: E402
from sisu.armazenamento import DADOS, NORMALIZADO, PARCIAL, salvar_json_gz  # noqa: E402
from sisu.normalizar import inteiro, limpar, modalidade, numero  # noqa: E402

BRASILIA = timezone(timedelta(hours=-3))


def converter(oferta: dict, resp: dict) -> dict:
    """Junta o item da listagem da instituição com a resposta de /modalidades."""
    o = {**oferta, **(resp.get("oferta") or {})}

    def p(campo):
        return numero(o.get(campo)) or 0.0

    vagas = inteiro(o.get("qt_vagas_sem1")) + inteiro(o.get("qt_vagas_sem2"))
    if not vagas:
        vagas = inteiro(o.get("qt_vagas_ofertadas") or o.get("qt_vagas"))
    return {
        "co": limpar(o.get("co_oferta")),
        "curso": limpar(o.get("no_curso")),
        "grau": limpar(o.get("no_grau")),
        "turno": limpar(o.get("no_turno")),
        "vagas": vagas,
        "campus": limpar(o.get("no_campus")),
        "mun": limpar(o.get("no_municipio_campus")),
        "uf": limpar(o.get("sg_uf_campus")),
        "ies": limpar(o.get("no_ies")),
        "sg": limpar(o.get("sg_ies")),
        "pesos": [p("nu_peso_l"), p("nu_peso_ch"), p("nu_peso_cn"), p("nu_peso_m"), p("nu_peso_r")],
        "min": [p("nu_nmin_l"), p("nu_nmin_ch"), p("nu_nmin_cn"), p("nu_nmin_m"), p("nu_nmin_r")],
        "media_min": p("nu_media_minima"),
        "mods": [
            modalidade(
                m.get("no_concorrencia"),
                m.get("qt_vagas"),
                m.get("nu_nota_corte"),
                m.get("qt_bonus_perc"),
                m.get("dt_nota_corte"),
            )
            for m in resp.get("modalidades") or []
            if inteiro(m.get("qt_vagas")) > 0
        ],
    }


def ano_das_notas(ofertas: list[dict]) -> tuple[int | None, int]:
    """Ano predominante em dt_nota_corte e quantas modalidades já têm nota de corte."""
    anos = collections.Counter()
    com_corte = 0
    for o in ofertas:
        for m in o["mods"]:
            if m["corte"]:
                com_corte += 1
            if m["dt"] and m["dt"][:4].isdigit():
                anos[int(m["dt"][:4])] += 1
    return (anos.most_common(1)[0][0] if anos else None), com_corte


def main() -> int:
    agora = datetime.now(BRASILIA)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ano", type=int, default=agora.year, help="edição do SiSU (padrão: ano atual)")
    ap.add_argument("--modo", choices=["parcial", "final"], default="parcial")
    ap.add_argument("--base", help="URL base da API (padrão: detecta automaticamente)")
    ap.add_argument("--workers", type=int, default=8, help="requisições simultâneas")
    ap.add_argument("--limite", type=int, help="coletar só N ofertas (para testes)")
    ap.add_argument("--forcar", action="store_true", help="grava mesmo se o ano não conferir")
    ap.add_argument("--data", help="data da coleta AAAA-MM-DD (padrão: hoje, horário de Brasília)")
    args = ap.parse_args()
    if args.data:
        agora = datetime.fromisoformat(args.data).replace(hour=12, tzinfo=BRASILIA)

    cliente = ClienteSisu(args.base)
    try:
        base = cliente.descobrir_base()
    except ErroAPI as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    print(f"API: {base}")

    ies = cliente.instituicoes()
    print(f"{len(ies)} instituições")

    listagem: list[dict] = []
    with ThreadPoolExecutor(args.workers) as ex:
        for fut in as_completed([ex.submit(cliente.ofertas_da_instituicao, i) for i in ies]):
            listagem.extend(fut.result())
    listagem.sort(key=lambda o: str(o["co_oferta"]))
    if args.limite:
        listagem = listagem[: args.limite]
    print(f"{len(listagem)} ofertas; buscando modalidades e notas de corte...")

    brutos: dict[str, dict] = {}
    ofertas: list[dict] = []
    falhas: list[str] = []
    with ThreadPoolExecutor(args.workers) as ex:
        futuros = {ex.submit(cliente.modalidades, str(o["co_oferta"])): o for o in listagem}
        for n, fut in enumerate(as_completed(futuros), 1):
            o = futuros[fut]
            try:
                resp = fut.result()
                brutos[str(o["co_oferta"])] = resp
                ofertas.append(converter(o, resp))
            except ErroAPI as e:
                falhas.append(f"{o['co_oferta']}: {e}")
            if n % 500 == 0:
                print(f"  {n}/{len(futuros)}")
    ofertas.sort(key=lambda o: (o["uf"], o["sg"], o["curso"], o["co"]))

    # Respostas brutas: úteis para depurar se o formato da API mudar (não vão para o git).
    carimbo = agora.strftime("%Y-%m-%dT%H%M")
    bruto_path = DADOS / "bruto" / str(args.ano) / f"{carimbo}.json.gz"
    bruto_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(bruto_path, "wt", encoding="utf-8") as f:
        json.dump({"base": base, "listagem": listagem, "modalidades": brutos}, f, ensure_ascii=False)

    if falhas:
        print(f"AVISO: {len(falhas)} ofertas falharam (ex.: {falhas[:3]})", file=sys.stderr)
    if len(falhas) > 0.05 * max(1, len(listagem)):
        print("ERRO: mais de 5% das ofertas falharam; nada foi gravado.", file=sys.stderr)
        return 3

    ano_api, com_corte = ano_das_notas(ofertas)
    print(f"Ano das notas na API: {ano_api}; modalidades com nota de corte: {com_corte}")
    # Diagnóstico: ajuda a entender o que a API está mostrando (sai no log do Actions).
    datas = collections.Counter(m["dt"][:10] for o in ofertas for m in o["mods"] if m["dt"])
    print(f"Datas das notas de corte (mais comuns): {datas.most_common(8)}")
    por_ies = collections.Counter(o["sg"] for o in ofertas)
    print(f"Instituições ({len(por_ies)}): {sorted(por_ies.items())}")
    if ano_api != args.ano and not args.forcar:
        print(
            f"A API ainda mostra a edição {ano_api}, não {args.ano}. Nada gravado "
            "(use --forcar se tiver certeza)."
        )
        return 0

    if args.modo == "final" and not args.forcar:
        anteriores = sorted(p for p in NORMALIZADO.glob("*.json.gz") if p.name != f"{args.ano}.json.gz")
        if anteriores:
            from sisu.armazenamento import ler_json_gz

            n_ant = len(ler_json_gz(anteriores[-1])["ofertas"])
            if len(ofertas) < 0.5 * n_ant:
                print(
                    f"A API devolveu só {len(ofertas)} ofertas (o ano anterior tem {n_ant}). "
                    "Provavelmente a edição não está mais completa na API. Nada gravado "
                    "(use --forcar para gravar mesmo assim)."
                )
                return 0

    payload = {
        "ano": args.ano,
        "tipo": args.modo,
        "fonte": base,
        "gerado_em": agora.isoformat(timespec="seconds"),
        "ofertas": ofertas,
    }
    if args.modo == "final":
        destino = NORMALIZADO / f"{args.ano}.json.gz"
    else:
        destino = PARCIAL / str(args.ano) / f"{agora:%Y-%m-%d}.json.gz"
    salvar_json_gz(destino, payload)
    print(f"{len(ofertas)} ofertas -> {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
