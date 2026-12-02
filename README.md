# Minha Nota no SiSU

O aluno digita as notas do Enem e vê, para **todos os cursos do SiSU**, a própria média
(calculada com os pesos de cada curso) comparada com as notas de corte das edições anteriores
do SiSU (2024, 2025 e 2026; por padrão 2025 e 2026 aparecem marcadas) e com a **nota de corte
parcial do SiSU em andamento**, atualizada todo dia.

**Três edições do Enem:** desde o SiSU 2026 o candidato concorre com a melhor média ponderada
entre as três últimas edições do Enem (sem misturar notas de anos diferentes; no empate vale a
mais recente; não valem notas de treineiro). O site pede as notas das três edições aceitas no
próximo SiSU (para o SiSU 2027: Enem 2024, 2025 e 2026) e, em cada curso, usa a melhor média
entre as edições que atendem às notas mínimas daquele curso.

- Site estático (HTML + JS puro, sem servidor nem banco de dados). Pode ser hospedado de graça no GitHub Pages.
- Coletor em Python (só biblioteca padrão), rodado todo dia pelo GitHub Actions durante janeiro.

## Em que formato o SiSU publica os dados

O SiSU **não tem API pública documentada**. O site oficial (`sisu.mec.gov.br`) é um app
JavaScript que consome uma API JSON interna, e é ela que o coletor usa:

| Endpoint | Retorna |
|---|---|
| `GET https://sisu-api.sisu.mec.gov.br/api/v1/oferta/instituicoes` | lista de instituições (`co_ies`) |
| `GET .../oferta/instituicao/{co_ies}` | ofertas da instituição: curso, grau, turno, campus, vagas, `co_oferta` |
| `GET .../oferta/{co_oferta}/modalidades` | pesos e notas mínimas (`nu_peso_*`, `nu_nmin_*`) + cada modalidade de cota com `nu_nota_corte`, `qt_vagas`, `qt_bonus_perc`, `dt_nota_corte` |

Os números vêm como texto (`"541.83"`, `".00"`). Durante as inscrições, `nu_nota_corte` é a
**nota de corte parcial**, recalculada pelo MEC uma vez por dia (de madrugada).

Cuidados:
- **O endereço já mudou** (2020: `sisu-api.apps.mec.gov.br`; 2021–2023: `sisu-api-pcr.apps.mec.gov.br`; 2024–2026: `sisu-api.sisu.mec.gov.br`). O coletor testa todos e aceita `SISU_API_BASE` para um novo.
- O **código da oferta muda todo ano**; o site casa o mesmo curso entre anos por instituição + campus + curso + grau + turno (~92% casam; o resto são cursos novos, extintos ou que mudaram de turno).
- O texto das modalidades de cota muda entre anos; o coletor classifica cada uma numa categoria fixa (ampla, escola pública + renda + PPI, etc.). Ações afirmativas próprias de cada universidade aparecem nos detalhes do curso.

## Estrutura

```
coletor/
  coletar.py                 # API do SiSU -> dados/parcial/{ano}/{dia}.json.gz ou dados/normalizado/{ano}.json.gz
  importar_csv_historico.py  # CSVs históricos (formato sisu-data) -> dados/normalizado/
  importar_csv_mec.py        # CSV de notas de corte no formato do MEC -> dados/normalizado/
  gerar_site.py              # dados/ -> site/data/cursos.json e serie.json
  sisu/                      # cliente da API, normalização, leitura/escrita
dados/
  historico_csv/             # 2024 e 2025 (github.com/maiakanegae/sisu-data, licença MIT)
                             # 2026: CSV de notas de corte do MEC (via github.com/gabrielhenriquekkj/ingressouniteste)
  normalizado/               # um arquivo por ano com as notas finais
  parcial/2027/              # um arquivo por dia de inscrição
site/                        # o site (index.html, app.js, styles.css, data/)
testes/                      # testes + servidor que imita a API do SiSU
.github/workflows/site.yml   # agendamento diário + publicação no GitHub Pages
```

## Como colocar no ar (uma vez)

1. Crie um repositório no GitHub e envie este projeto para a branch `main`.
2. Em **Settings → Pages**, em *Source*, escolha **GitHub Actions**.
3. Em **Settings → Actions → General → Workflow permissions**, marque **Read and write permissions**.
4. Em **Actions → Atualizar SiSU e publicar site → Run workflow**, rode com `coletar` desmarcado para publicar a primeira versão.

## Calendário de operação

| Quando | O que fazer |
|---|---|
| **18/01/2027** | Saem as notas do Enem 2026: os alunos já podem preenchê-las no site. |
| **Janeiro/2027 (inscrições a partir de ~25/01)** | Automático: roda 2x por dia, de 1º/01 a 10/02. Antes de abrir o SiSU 2027 ele percebe que a API ainda mostra 2026 e não grava nada. Durante as inscrições grava um arquivo por dia e o site mostra a parcial + gráfico de evolução. |
| **Após o resultado da chamada regular** | Rodar manualmente com `ano = 2027`, `modo = final`. A partir daí o site oferece 2025, 2026 e 2027 para comparação (ajuste `--anos` em `gerar_site.py` para manter mais anos). |

Para testar localmente:

```bash
python3 -m unittest discover -s testes -v      # testes (usam uma API falsa)
python3 coletor/gerar_site.py                  # regera site/data
cd site && python3 -m http.server 8000         # abre http://localhost:8000
```

## Riscos e limitações

- **API não oficial**: o MEC pode mudar o endereço ou o formato sem aviso. O coletor guarda as respostas brutas como *artifact* do GitHub Actions (30 dias) para facilitar o ajuste, e se mais de 5% das ofertas falharem ele não grava nada.
- **Bloqueio de IPs estrangeiros**: se a API do MEC recusar os servidores do GitHub (que ficam nos EUA), rode o coletor num computador ou servidor no Brasil (ex.: `cron` diário com `python3 coletor/coletar.py && python3 coletor/gerar_site.py && git commit ... && git push`) ou use um *self-hosted runner*.
- **Nota de corte parcial não é garantia**: ela muda até o último dia de inscrição. O site avisa isso no rodapé.
- **Bônus regionais** (`qt_bonus_perc`) são aplicados à média quando a modalidade os tem, mas regras específicas de cada instituição (ex.: bônus só para quem estudou na região) não são verificadas.
- Os dados de 2024 e 2025 correspondem à nota de corte do fim das inscrições (coletada da mesma API).
- **SiSU 2026:** o arquivo do MEC traz as notas de corte de todas as modalidades, mas **não traz
  os pesos nem as notas mínimas**. Eles foram copiados do mesmo curso em 2025 (87% dos cursos);
  os demais usam peso 1 em todas as provas. O site avisa isso nos detalhes de cada curso. Em
  dezembro/2026 a API do SiSU já não exibia a edição 2026 completa (só 532 ofertas).
- Para importar um arquivo do MEC no mesmo formato (ex.: o SiSU 2027 final):
  `python3 coletor/importar_csv_mec.py ARQUIVO.csv 2027`.
