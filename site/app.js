"use strict";

const PROVAS = ["lc", "ch", "cn", "mt", "red"];
const NOMES_PROVAS = ["Linguagens", "Humanas", "Natureza", "Matemática", "Redação"];
const ABREV_PROVAS = ["LC", "CH", "CN", "MT", "Red."];
const MARGEM = 15; // até 15 pontos abaixo do corte = "perto"
const POR_PAGINA = 60;
// Data de divulgação das notas, mostrada enquanto a edição mais recente ainda não saiu.
const DIVULGACAO_ENEM = { 2026: "18/01/2027" };

const $ = (s) => document.querySelector(s);
const fmt = (x) => (x == null ? "—" : x.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const vagasTxt = (v) => `${v} ${v === 1 ? "vaga" : "vagas"}`;
const fmtDif = (d) => (d == null ? "" : (d >= 0 ? "+" : "−") + fmt(Math.abs(d)));
const semAcento = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let D = null; // cursos.json
let SERIE = null; // serie.json
let EDICOES = []; // edições do Enem aceitas, da mais recente para a mais antiga
let resultados = [];
let mostrando = POR_PAGINA;

function guardar(chave, valor) { try { localStorage.setItem(chave, JSON.stringify(valor)); } catch (_) {} }
function ler(chave) { try { return JSON.parse(localStorage.getItem(chave)); } catch (_) { return null; } }

/** Edição do SiSU para a qual o aluno está se preparando: a parcial em andamento ou a próxima. */
function sisuAlvo() {
  const ult = D.anos[D.anos.length - 1];
  return D.tipos[ult] === "parcial" ? ult : ult + 1;
}

/** Conjuntos de notas completos que o aluno digitou: [{ed: 2025, n: [lc, ch, cn, mt, red]}]. */
function conjuntos() {
  const f = $("#form-notas");
  const lista = [];
  for (const ed of EDICOES) {
    const n = PROVAS.map((p) => {
      const v = parseFloat(String(f.elements[`${ed}-${p}`].value).replace(",", "."));
      return Number.isFinite(v) ? v : null;
    });
    if (n.every((x) => x != null)) lista.push({ ed, n });
  }
  return lista;
}

function notasDigitadas() {
  const f = $("#form-notas"), out = {};
  for (const ed of EDICOES) out[ed] = PROVAS.map((p) => f.elements[`${ed}-${p}`].value);
  return out;
}

function mediaPonderada(n, pesos) {
  let soma = 0, sp = 0;
  for (let i = 0; i < 5; i++) { soma += n[i] * pesos[i]; sp += pesos[i]; }
  return sp ? soma / sp : null;
}

/** Motivos pelos quais um conjunto de notas não atende às notas mínimas do curso. */
function minimosNaoAtendidos(n, dadosAno, media) {
  const motivos = [];
  dadosAno.mn.forEach((m, i) => { if (m > 0.01 && n[i] < m) motivos.push(`${NOMES_PROVAS[i]} mínima ${fmt(m)}`); });
  if (dadosAno.mm > 0.01 && media < dadosAno.mm) motivos.push(`média mínima ${fmt(dadosAno.mm)}`);
  return motivos;
}

/**
 * Regra do SiSU (desde 2026): para cada curso vale a edição do Enem com a MELHOR média
 * ponderada entre as três últimas; as notas de edições diferentes não se misturam e, no
 * empate, vale a mais recente. Edições que não atingem as notas mínimas do curso são
 * descartadas; se nenhuma atinge, devolve a melhor com os motivos.
 */
function avaliar(sets, dadosAno, bonus = 0) {
  if (!sets.length || !dadosAno) return null;
  const todas = sets.map(({ ed, n }) => {
    const bruta = mediaPonderada(n, dadosAno.p);
    return { ed, media: bruta * (1 + bonus / 100), minimos: minimosNaoAtendidos(n, dadosAno, bruta) };
  }).sort((a, b) => b.media - a.media || b.ed - a.ed);
  return todas.find((x) => !x.minimos.length) || todas[0];
}

function corteDe(dadosAno, cat) {
  const k = dadosAno && dadosAno.k[cat];
  return k ? { corte: k[0], vagas: k[1], bonus: k[2] || 0 } : null;
}

function classe(dif) {
  if (dif == null) return "nd";
  if (dif >= 0) return "ok";
  return dif >= -MARGEM ? "warn" : "bad";
}

function rotuloAno(ano) {
  return D.tipos[ano] === "parcial" ? `${ano} parcial` : String(ano);
}

function anosSelecionados() {
  return [...document.querySelectorAll("#f-anos input:checked")].map((i) => +i.value).sort();
}

function calcular() {
  const sets = conjuntos();
  guardar("sisu-notas-v2", notasDigitadas());
  const cat = $("#f-cat").value;
  const busca = semAcento($("#f-busca").value.trim());
  const uf = $("#f-uf").value, grau = $("#f-grau").value, turno = $("#f-turno").value;
  const soPassa = $("#f-passa").checked;
  const anos = anosSelecionados();
  guardar("sisu-filtros", { cat, uf, grau, turno, ordem: $("#f-ordem").value, anos });

  resultados = [];
  if (anos.length) {
    for (const c of D.c) {
      if (uf && c.uf !== uf) continue;
      if (grau && c.g !== grau) continue;
      if (turno && c.t !== turno) continue;
      if (busca && !c._busca.includes(busca)) continue;
      // referência: o ano selecionado mais recente em que o curso tem nota de corte
      let ref = null;
      const porAno = anos.map((ano) => {
        const a = c.a[ano];
        const k = corteDe(a, cat);
        if (!a || !k) return { ano, a, k: null };
        const av = avaliar(sets, a, k.bonus);
        const dif = av && k.corte != null ? av.media - k.corte : null;
        const r = { ano, a, k, av, dif };
        if (k.corte != null) ref = r;
        return r;
      });
      if (!porAno.some((r) => r.k)) continue; // curso não oferece essa modalidade
      const atual = c.a[anos[anos.length - 1]] || (ref && ref.a);
      const av = avaliar(sets, atual);
      const minimos = av ? av.minimos : [];
      if (soPassa && !(ref && ref.dif != null && ref.dif >= 0 && minimos.length === 0)) continue;
      resultados.push({ c, porAno, ref, av, minimos });
    }
  }

  const ordem = $("#f-ordem").value;
  const corteRef = (r) => (r.ref ? r.ref.k.corte : null);
  const porNum = (f, dir) => (x, y) => {
    const a = f(x), b = f(y);
    if (a == null && b == null) return 0;
    if (a == null) return 1;
    if (b == null) return -1;
    return dir * (a - b);
  };
  if (ordem === "folga") resultados.sort(sets.length ? porNum((r) => (r.ref ? r.ref.dif : null), -1) : porNum(corteRef, -1));
  else if (ordem === "corte-desc") resultados.sort(porNum(corteRef, -1));
  else if (ordem === "corte-asc") resultados.sort(porNum(corteRef, 1));
  else resultados.sort((x, y) => x.c.n.localeCompare(y.c.n, "pt-BR") || x.c.uf.localeCompare(y.c.uf));
  // Em "mais próximos", começa pelos cursos onde a nota passa por pouco.
  if (ordem === "folga" && sets.length) {
    const passa = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif >= 0).reverse();
    const resto = resultados.filter((r) => !(r.ref && r.ref.dif != null && r.ref.dif >= 0));
    resultados = passa.concat(resto);
  }

  mostrando = POR_PAGINA;
  desenharResumo(sets, cat, anos);
  desenharLista(anos);
}

function desenharResumo(sets, cat, anos) {
  const total = resultados.length;
  const nomeCat = D.cats[cat];
  if (!anos.length) {
    $("#resumo").textContent = "Marque pelo menos uma edição do SiSU para comparar.";
  } else if (!sets.length) {
    $("#resumo").innerHTML = `<strong>${total.toLocaleString("pt-BR")}</strong> cursos com vagas para <em>${esc(nomeCat)}</em>. Preencha as 5 notas de pelo menos uma edição do Enem para ver sua média em cada curso.`;
  } else {
    const passa = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif >= 0 && !r.minimos.length).length;
    const perto = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif < 0 && r.ref.dif >= -MARGEM).length;
    const eds = sets.length > 1 ? ` Para cada curso vale a sua melhor média entre os Enem ${sets.map((s) => s.ed).sort().join(", ")}.` : "";
    $("#resumo").innerHTML = `Com suas notas, você ficaria <strong>acima do corte em ${passa.toLocaleString("pt-BR")}</strong> e a até ${MARGEM} pontos em mais <strong>${perto.toLocaleString("pt-BR")}</strong> de ${total.toLocaleString("pt-BR")} cursos (<em>${esc(nomeCat)}</em>, comparando com a edição mais recente marcada).${eds}`;
  }
  $("#legenda").innerHTML = `<span class="l-ok">acima do corte</span><span class="l-warn">até ${MARGEM} pontos abaixo</span><span class="l-bad">mais de ${MARGEM} abaixo</span>`;
}

function desenharLista(anos) {
  const ul = $("#lista");
  ul.innerHTML = resultados.slice(0, mostrando).map((r, i) => {
    const c = r.c;
    const ies = D.ies[c.i];
    const blocos = r.porAno.map((p) => {
      const parcial = D.tipos[p.ano] === "parcial" ? " parcial" : "";
      if (!p.k || p.k.corte == null) {
        return `<div class="ano nd${parcial}"><span class="rot">SiSU ${rotuloAno(p.ano)}</span><span class="corte">${p.a ? "sem corte" : "não ofertado"}</span></div>`;
      }
      return `<div class="ano ${classe(p.dif)}${parcial}"><span class="rot">SiSU ${rotuloAno(p.ano)}</span><span class="corte">${fmt(p.k.corte)}</span><span class="dif">${fmtDif(p.dif)}</span></div>`;
    }).join("");
    const alerta = r.minimos.length ? `<div class="alerta">Não atende: ${esc(r.minimos.join("; "))}</div>` : "";
    const ed = r.av && EDICOES.length > 1 ? `<small>Enem ${r.av.ed}</small>` : "";
    return `<li class="curso" tabindex="0" data-i="${i}">
      <div><h3>${esc(c.n)} <small class="meta">· ${esc(c.g)} · ${esc(c.t)}</small></h3>
      <div class="meta">${esc(ies[0])} — ${esc(c.cp)} · ${esc(c.mun)}/${esc(c.uf)}</div></div>
      <div class="media">sua média<b>${fmt(r.av && r.av.media)}</b>${ed}</div>
      <div class="anos" style="--n:${anos.length}">${blocos}</div>${alerta}</li>`;
  }).join("");
  $("#mais").hidden = mostrando >= resultados.length;
}

function grafico(valores, dias, media) {
  const pts = valores.map((v, i) => [i, v]).filter((p) => p[1] != null);
  if (pts.length < 2) return "";
  const W = 640, H = 200, m = { l: 48, r: 22, t: 12, b: 28 };
  const ys = pts.map((p) => p[1]).concat(media != null ? [media] : []);
  let min = Math.min(...ys), max = Math.max(...ys);
  if (max - min < 10) { min -= 5; max += 5; }
  const x = (i) => m.l + (i / Math.max(1, dias.length - 1)) * (W - m.l - m.r);
  const y = (v) => m.t + (1 - (v - min) / (max - min)) * (H - m.t - m.b);
  const caminho = pts.map((p, k) => `${k ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const rotX = dias.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="${i === dias.length - 1 ? "end" : i === 0 ? "start" : "middle"}">${d.slice(8, 10)}/${d.slice(5, 7)}</text>`).join("");
  const sua = media != null ? `<line class="sua" x1="${m.l}" x2="${W - m.r}" y1="${y(media)}" y2="${y(media)}"/><text x="${W - m.r}" y="${y(media) - 4}" text-anchor="end">sua média ${fmt(media)}</text>` : "";
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Evolução diária da nota de corte parcial">
    <line class="eixo" x1="${m.l}" x2="${W - m.r}" y1="${H - m.b}" y2="${H - m.b}"/>
    <text x="${m.l - 6}" y="${y(max) + 4}" text-anchor="end">${Math.round(max)}</text>
    <text x="${m.l - 6}" y="${y(min) + 4}" text-anchor="end">${Math.round(min)}</text>
    ${sua}<path class="linha" d="${caminho}"/>
    ${pts.map((p) => `<circle class="ponto" cx="${x(p[0])}" cy="${y(p[1])}" r="3.5"><title>${dias[p[0]]}: ${fmt(p[1])}</title></circle>`).join("")}
    ${rotX}</svg>`;
}

function notaPesos(anoDados, ano) {
  if (anoDados.pe == null) return "";
  if (anoDados.pe === 0) return `<p class="nota">O arquivo do MEC de ${ano} não traz os pesos e este curso não foi encontrado no ano anterior: a média usa peso 1 em todas as provas. Confira os pesos no edital da instituição.</p>`;
  return `<p class="nota">Pesos e notas mínimas de ${anoDados.pe}: o arquivo do MEC de ${ano} não traz os pesos. Eles raramente mudam, mas confira no edital da instituição.</p>`;
}

async function abrirDetalhe(r) {
  const c = r.c, ies = D.ies[c.i], cat = $("#f-cat").value, sets = conjuntos();
  const anos = D.anos.filter((a) => c.a[a]);
  const anoAtual = anos[anos.length - 1];
  const atual = c.a[anoAtual];
  const pesos = `<table><tr><th>Prova</th>${NOMES_PROVAS.map((p) => `<th>${p}</th>`).join("")}</tr>
    <tr><td>Peso</td>${atual.p.map((x) => `<td>${fmt(x)}</td>`).join("")}</tr>
    <tr><td>Nota mínima</td>${atual.mn.map((x) => `<td>${x > 0.01 ? fmt(x) : "—"}</td>`).join("")}</tr></table>`;

  let porEdicao = "";
  if (sets.length) {
    const melhor = avaliar(sets, atual);
    const linhas = sets.map(({ ed, n }) => {
      const m = mediaPonderada(n, atual.p);
      const falta = minimosNaoAtendidos(n, atual, m);
      const usada = melhor && melhor.ed === ed;
      return `<tr class="${usada ? "sel" : ""}"><td>Enem ${ed}${usada ? " (usada)" : ""}</td><td>${fmt(m)}</td><td>${falta.length ? esc(falta.join("; ")) : "atende"}</td></tr>`;
    }).join("");
    porEdicao = `<h4>Sua média neste curso, por edição do Enem</h4><div class="tabela-wrap"><table><tr><th>Edição</th><th>Média ponderada</th><th>Notas mínimas</th></tr>${linhas}</table></div>`;
  }

  const cats = Object.keys(D.cats).filter((k) => k !== "OUTRA" && anos.some((a) => c.a[a].k[k]));
  const linhas = cats.map((k) => `<tr class="${k === cat ? "sel" : ""}"><td>${esc(D.cats[k])}</td>${anos.map((a) => {
    const x = corteDe(c.a[a], k);
    if (!x) return "<td>—</td>";
    const corte = x.corte == null ? "sem corte" : fmt(x.corte);
    return `<td>${corte}<br><small>${vagasTxt(x.vagas)}${x.bonus ? ` · bônus ${fmt(x.bonus)}%` : ""}</small></td>`;
  }).join("")}</tr>`);
  const outras = [];
  anos.forEach((a, j) => c.a[a].o.forEach(([ni, corte, vagas]) => {
    outras.push(`<tr><td>${esc(D.nomes[ni])}</td>${anos.map((_, jj) => (jj === j ? `<td>${fmt(corte)}<br><small>${vagasTxt(vagas)}</small></td>` : "<td></td>")).join("")}</tr>`);
  }));
  const tabela = `<table><tr><th>Modalidade</th>${anos.map((a) => `<th>SiSU ${rotuloAno(a)}</th>`).join("")}</tr>${linhas.join("")}${outras.join("")}</table>`;

  let blocoSerie = "";
  if (D.tipos[D.anos[D.anos.length - 1]] === "parcial") {
    if (!SERIE) { try { SERIE = await (await fetch("data/serie.json")).json(); } catch (_) { SERIE = { dias: [], s: {} }; } }
    const s = SERIE.s[c._idx] && SERIE.s[c._idx][cat];
    const ap = c.a[SERIE.ano];
    const k = corteDe(ap, cat);
    const av = ap ? avaliar(sets, ap, k ? k.bonus : 0) : null;
    if (s) blocoSerie = `<h4>Nota de corte parcial dia a dia — SiSU ${SERIE.ano} (${esc(D.cats[cat])})</h4><div class="grafico">${grafico(s, SERIE.dias, av && av.media)}</div>`;
  }

  $("#detalhe-corpo").innerHTML = `<h3>${esc(c.n)} — ${esc(c.g)} · ${esc(c.t)}</h3>
    <div class="meta">${esc(ies[1])} (${esc(ies[0])}) — ${esc(c.cp)} · ${esc(c.mun)}/${esc(c.uf)}</div>
    ${porEdicao}
    <h4>Pesos e notas mínimas (SiSU ${rotuloAno(anoAtual)})</h4><div class="tabela-wrap">${pesos}</div>${notaPesos(atual, anoAtual)}
    ${blocoSerie}
    <h4>Notas de corte por modalidade e edição do SiSU</h4><div class="tabela-wrap">${tabela}</div>`;
  $("#detalhe").showModal();
}

function preencherSelect(sel, valores) {
  sel.insertAdjacentHTML("beforeend", valores.map((v) => `<option>${esc(v)}</option>`).join(""));
}

function statusDados() {
  const ult = D.anos[D.anos.length - 1];
  const quando = new Date(D.atualizado[ult]);
  const dataTxt = quando.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" });
  const historico = D.anos.filter((a) => D.tipos[a] === "final");
  let txt = `Notas de corte do SiSU ${historico.join(", ")}`;
  if (D.tipos[ult] === "parcial") txt = `Parcial do SiSU ${ult} atualizada em ${dataTxt} · ` + txt;
  $("#status-dados").textContent = txt;
}

function montarFormularioNotas(salvas) {
  const alvo = sisuAlvo();
  EDICOES = [alvo - 1, alvo - 2, alvo - 3];
  $("#t-notas-sub").textContent = `No SiSU ${alvo} valem as notas do Enem ${EDICOES.slice().reverse().join(", ")}. Preencha as edições que você fez: para cada curso o site usa a sua melhor média, como o SiSU. Notas de quando você fez o Enem como treineiro não valem.`;
  const cab = `<div class="notas-cab"><span></span>${NOMES_PROVAS.map((p, i) => `<span><span class="longo">${p}</span><span class="curto">${ABREV_PROVAS[i]}</span></span>`).join("")}</div>`;
  const linhas = EDICOES.map((ed) => {
    const aviso = DIVULGACAO_ENEM[ed] ? `<small>resultado em ${DIVULGACAO_ENEM[ed]}</small>` : "";
    const campos = PROVAS.map((p, i) => {
      const v = salvas && salvas[ed] ? esc(salvas[ed][i] ?? "") : "";
      return `<input type="number" name="${ed}-${p}" min="0" max="1000" step="0.1" inputmode="decimal" placeholder="${ABREV_PROVAS[i]}" aria-label="Enem ${ed} – ${NOMES_PROVAS[i]}" value="${v}">`;
    }).join("");
    return `<div class="ed-linha"><span class="ed-rot">Enem ${ed}${aviso}</span>${campos}</div>`;
  }).join("");
  $("#form-notas").innerHTML = cab + linhas;
}

function montarAnos(salvos) {
  const finais = D.anos.filter((a) => D.tipos[a] === "final");
  // padrão: as duas edições finais mais recentes + a parcial em andamento
  const padrao = new Set([...finais.slice(-2), ...D.anos.filter((a) => D.tipos[a] === "parcial")]);
  const marcados = Array.isArray(salvos) && salvos.some((a) => D.anos.includes(a)) ? new Set(salvos) : padrao;
  $("#f-anos").insertAdjacentHTML("beforeend", D.anos.slice().reverse().map((a) =>
    `<label class="chip"><input type="checkbox" value="${a}"${marcados.has(a) ? " checked" : ""}> SiSU ${rotuloAno(a)}</label>`).join(""));
}

async function iniciar() {
  try {
    D = await (await fetch("data/cursos.json")).json();
  } catch (e) {
    $("#status-dados").textContent = "Não foi possível carregar os dados.";
    return;
  }
  D.c.forEach((c, i) => {
    c._idx = String(i);
    c._busca = semAcento(`${c.n} ${D.ies[c.i][0]} ${D.ies[c.i][1]} ${c.mun} ${c.cp}`);
  });
  statusDados();
  montarFormularioNotas(ler("sisu-notas-v2"));

  const cat = $("#f-cat");
  cat.innerHTML = Object.entries(D.cats).filter(([k]) => k !== "OUTRA").map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  const uniq = (f) => [...new Set(D.c.map(f))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  preencherSelect($("#f-uf"), uniq((c) => c.uf));
  preencherSelect($("#f-grau"), uniq((c) => c.g));
  preencherSelect($("#f-turno"), uniq((c) => c.t));

  const f = ler("sisu-filtros") || {};
  for (const [id, v] of [["#f-cat", f.cat], ["#f-uf", f.uf], ["#f-grau", f.grau], ["#f-turno", f.turno], ["#f-ordem", f.ordem]]) {
    if (v != null && [...$(id).options].some((o) => o.value === v)) $(id).value = v;
  }
  montarAnos(f.anos);

  let t = null;
  const agendar = () => { clearTimeout(t); t = setTimeout(calcular, 150); };
  $("#form-notas").addEventListener("input", agendar);
  $("#f-busca").addEventListener("input", agendar);
  $("#f-anos").addEventListener("change", calcular);
  for (const id of ["#f-cat", "#f-uf", "#f-grau", "#f-turno", "#f-ordem", "#f-passa"]) $(id).addEventListener("change", calcular);
  $("#mais").addEventListener("click", () => { mostrando += POR_PAGINA; desenharLista(anosSelecionados()); });
  const abrir = (ev) => {
    const li = ev.target.closest(".curso");
    if (li) abrirDetalhe(resultados[+li.dataset.i]);
  };
  $("#lista").addEventListener("click", abrir);
  $("#lista").addEventListener("keydown", (ev) => { if (ev.key === "Enter") abrir(ev); });
  calcular();
}

iniciar();
