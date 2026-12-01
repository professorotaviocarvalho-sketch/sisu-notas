"use strict";

const PROVAS = ["lc", "ch", "cn", "mt", "red"];
const NOMES_PROVAS = ["Linguagens", "Humanas", "Natureza", "Matemática", "Redação"];
const MARGEM = 15; // até 15 pontos abaixo do corte = "perto"
const POR_PAGINA = 60;

const $ = (s) => document.querySelector(s);
const fmt = (x) => (x == null ? "—" : x.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const vagasTxt = (v) => `${v} ${v === 1 ? "vaga" : "vagas"}`;
const fmtDif = (d) => (d == null ? "" : (d >= 0 ? "+" : "−") + fmt(Math.abs(d)));
const semAcento = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let D = null; // cursos.json
let SERIE = null; // serie.json
let resultados = [];
let mostrando = POR_PAGINA;

function guardar(chave, valor) { try { localStorage.setItem(chave, JSON.stringify(valor)); } catch (_) {} }
function ler(chave) { try { return JSON.parse(localStorage.getItem(chave)); } catch (_) { return null; } }

function notas() {
  const f = $("#form-notas");
  return PROVAS.map((p) => {
    const v = parseFloat(String(f.elements[p].value).replace(",", "."));
    return Number.isFinite(v) ? v : null;
  });
}

function mediaPonderada(n, pesos) {
  if (n.some((x) => x == null)) return null;
  let soma = 0, sp = 0;
  for (let i = 0; i < 5; i++) { soma += n[i] * pesos[i]; sp += pesos[i]; }
  return sp ? soma / sp : null;
}

/** Retorna motivos pelos quais o aluno não atende às notas mínimas do curso. */
function minimosNaoAtendidos(n, dadosAno, media) {
  const motivos = [];
  if (n.some((x) => x == null)) return motivos;
  dadosAno.mn.forEach((m, i) => { if (m > 0.01 && n[i] < m) motivos.push(`${NOMES_PROVAS[i]} mínima ${fmt(m)}`); });
  if (dadosAno.mm > 0.01 && media < dadosAno.mm) motivos.push(`média mínima ${fmt(dadosAno.mm)}`);
  return motivos;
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

function calcular() {
  const n = notas();
  guardar("sisu-notas", n);
  const cat = $("#f-cat").value;
  const busca = semAcento($("#f-busca").value.trim());
  const uf = $("#f-uf").value, grau = $("#f-grau").value, turno = $("#f-turno").value;
  const soPassa = $("#f-passa").checked;
  const anos = D.anos;
  const anoRef = anos[anos.length - 1];
  guardar("sisu-filtros", { cat, uf, grau, turno, ordem: $("#f-ordem").value });

  resultados = [];
  for (const c of D.c) {
    if (uf && c.uf !== uf) continue;
    if (grau && c.g !== grau) continue;
    if (turno && c.t !== turno) continue;
    if (busca && !c._busca.includes(busca)) continue;
    // ano de referência: o mais recente em que o curso tem nota de corte nessa modalidade
    let ref = null;
    const porAno = anos.map((ano) => {
      const a = c.a[ano];
      const k = corteDe(a, cat);
      if (!a || !k) return { ano, a, k: null };
      let media = mediaPonderada(n, a.p);
      if (media != null && k.bonus) media *= 1 + k.bonus / 100;
      const dif = media != null && k.corte != null ? media - k.corte : null;
      const r = { ano, a, k, media, dif };
      if (k.corte != null) ref = r;
      return r;
    });
    if (!porAno.some((r) => r.k)) continue; // curso não oferece essa modalidade
    const atual = c.a[anoRef] || (ref && ref.a);
    const media = atual ? mediaPonderada(n, atual.p) : null;
    const minimos = atual && media != null ? minimosNaoAtendidos(n, atual, media) : [];
    if (soPassa && !(ref && ref.dif != null && ref.dif >= 0 && minimos.length === 0)) continue;
    resultados.push({ c, porAno, ref, media, minimos });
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
  if (ordem === "folga") resultados.sort(n.some((x) => x == null) ? porNum(corteRef, -1) : porNum((r) => (r.ref ? r.ref.dif : null), -1));
  else if (ordem === "corte-desc") resultados.sort(porNum(corteRef, -1));
  else if (ordem === "corte-asc") resultados.sort(porNum(corteRef, 1));
  else resultados.sort((x, y) => x.c.n.localeCompare(y.c.n, "pt-BR") || x.c.uf.localeCompare(y.c.uf));
  // Na ordem "maior folga", começa pelos cursos onde a nota passa por pouco (mais interessantes)
  if (ordem === "folga" && !n.some((x) => x == null)) {
    const passa = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif >= 0).reverse();
    const resto = resultados.filter((r) => !(r.ref && r.ref.dif != null && r.ref.dif >= 0));
    resultados = passa.concat(resto);
  }

  mostrando = POR_PAGINA;
  desenharResumo(n, cat, anoRef);
  desenharLista();
}

function desenharResumo(n, cat, anoRef) {
  const total = resultados.length;
  const incompleto = n.some((x) => x == null);
  const nomeCat = D.cats[cat];
  if (incompleto) {
    $("#resumo").innerHTML = `<strong>${total.toLocaleString("pt-BR")}</strong> cursos com vagas para <em>${esc(nomeCat)}</em>. Preencha as 5 notas para ver sua média em cada curso.`;
  } else {
    const passa = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif >= 0 && !r.minimos.length).length;
    const perto = resultados.filter((r) => r.ref && r.ref.dif != null && r.ref.dif < 0 && r.ref.dif >= -MARGEM).length;
    $("#resumo").innerHTML = `Com suas notas, você ficaria <strong>acima do corte em ${passa.toLocaleString("pt-BR")}</strong> e a até ${MARGEM} pontos em mais <strong>${perto.toLocaleString("pt-BR")}</strong> de ${total.toLocaleString("pt-BR")} cursos (<em>${esc(nomeCat)}</em>, comparando com a nota de corte mais recente de cada curso).`;
  }
  $("#legenda").innerHTML = `<span class="l-ok">acima do corte</span><span class="l-warn">até ${MARGEM} pontos abaixo</span><span class="l-bad">mais de ${MARGEM} abaixo</span>`;
}

function desenharLista() {
  const ul = $("#lista");
  const n = D.anos.length;
  ul.innerHTML = resultados.slice(0, mostrando).map((r, i) => {
    const c = r.c;
    const ies = D.ies[c.i];
    const anos = r.porAno.map((p) => {
      const parcial = D.tipos[p.ano] === "parcial" ? " parcial" : "";
      if (!p.k || p.k.corte == null) {
        return `<div class="ano nd${parcial}"><span class="rot">${rotuloAno(p.ano)}</span><span class="corte">${p.a ? "sem corte" : "não ofertado"}</span></div>`;
      }
      return `<div class="ano ${classe(p.dif)}${parcial}"><span class="rot">${rotuloAno(p.ano)}</span><span class="corte">${fmt(p.k.corte)}</span><span class="dif">${fmtDif(p.dif)}</span></div>`;
    }).join("");
    const alerta = r.minimos.length ? `<div class="alerta">Não atende: ${esc(r.minimos.join("; "))}</div>` : "";
    return `<li class="curso" tabindex="0" data-i="${i}">
      <div><h3>${esc(c.n)} <small class="meta">· ${esc(c.g)} · ${esc(c.t)}</small></h3>
      <div class="meta">${esc(ies[0])} — ${esc(c.cp)} · ${esc(c.mun)}/${esc(c.uf)}</div></div>
      <div class="media">sua média<b>${fmt(r.media)}</b></div>
      <div class="anos" style="--n:${n}">${anos}</div>${alerta}</li>`;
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

async function abrirDetalhe(r) {
  const c = r.c, ies = D.ies[c.i], cat = $("#f-cat").value, n = notas();
  const anos = D.anos.filter((a) => c.a[a]);
  const atual = c.a[anos[anos.length - 1]];
  const pesos = `<table><tr><th>Prova</th>${NOMES_PROVAS.map((p) => `<th>${p}</th>`).join("")}</tr>
    <tr><td>Peso</td>${atual.p.map((x) => `<td>${fmt(x)}</td>`).join("")}</tr>
    <tr><td>Nota mínima</td>${atual.mn.map((x) => `<td>${x > 0.01 ? fmt(x) : "—"}</td>`).join("")}</tr></table>`;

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
  const tabela = `<table><tr><th>Modalidade</th>${anos.map((a) => `<th>${rotuloAno(a)}</th>`).join("")}</tr>${linhas.join("")}${outras.join("")}</table>`;

  let blocoSerie = "";
  if (D.tipos[D.anos[D.anos.length - 1]] === "parcial") {
    if (!SERIE) { try { SERIE = await (await fetch("data/serie.json")).json(); } catch (_) { SERIE = { dias: [], s: {} }; } }
    const s = SERIE.s[c._idx] && SERIE.s[c._idx][cat];
    const ap = c.a[SERIE.ano];
    let media = ap ? mediaPonderada(n, ap.p) : null;
    const k = corteDe(ap, cat);
    if (media != null && k && k.bonus) media *= 1 + k.bonus / 100;
    if (s) blocoSerie = `<h4>Nota de corte parcial dia a dia — SiSU ${SERIE.ano} (${esc(D.cats[cat])})</h4><div class="grafico">${grafico(s, SERIE.dias, media)}</div>`;
  }

  $("#detalhe-corpo").innerHTML = `<h3>${esc(c.n)} — ${esc(c.g)} · ${esc(c.t)}</h3>
    <div class="meta">${esc(ies[1])} (${esc(ies[0])}) — ${esc(c.cp)} · ${esc(c.mun)}/${esc(c.uf)}</div>
    <h4>Sua média neste curso: ${fmt(r.media)}</h4>${r.minimos.length ? `<p class="alerta">Atenção — não atende: ${esc(r.minimos.join("; "))}</p>` : ""}
    <div class="tabela-wrap">${pesos}</div>${blocoSerie}
    <h4>Notas de corte por modalidade e ano</h4><div class="tabela-wrap">${tabela}</div>`;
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
  let txt = `Notas de corte finais: ${historico.join(", ")}`;
  if (D.tipos[ult] === "parcial") txt = `Parcial SiSU ${ult} atualizada em ${dataTxt} · ` + txt;
  $("#status-dados").textContent = txt;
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

  const cat = $("#f-cat");
  cat.innerHTML = Object.entries(D.cats).filter(([k]) => k !== "OUTRA").map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  const uniq = (f) => [...new Set(D.c.map(f))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  preencherSelect($("#f-uf"), uniq((c) => c.uf));
  preencherSelect($("#f-grau"), uniq((c) => c.g));
  preencherSelect($("#f-turno"), uniq((c) => c.t));

  const n = ler("sisu-notas");
  if (Array.isArray(n)) PROVAS.forEach((p, i) => { if (n[i] != null) $("#form-notas").elements[p].value = n[i]; });
  const f = ler("sisu-filtros");
  if (f) {
    for (const [id, v] of [["#f-cat", f.cat], ["#f-uf", f.uf], ["#f-grau", f.grau], ["#f-turno", f.turno], ["#f-ordem", f.ordem]]) {
      if (v != null && [...$(id).options].some((o) => o.value === v)) $(id).value = v;
    }
  }

  let t = null;
  const agendar = () => { clearTimeout(t); t = setTimeout(calcular, 150); };
  $("#form-notas").addEventListener("input", agendar);
  $("#f-busca").addEventListener("input", agendar);
  for (const id of ["#f-cat", "#f-uf", "#f-grau", "#f-turno", "#f-ordem", "#f-passa"]) $(id).addEventListener("change", calcular);
  $("#mais").addEventListener("click", () => { mostrando += POR_PAGINA; desenharLista(); });
  const abrir = (ev) => {
    const li = ev.target.closest(".curso");
    if (li) abrirDetalhe(resultados[+li.dataset.i]);
  };
  $("#lista").addEventListener("click", abrir);
  $("#lista").addEventListener("keydown", (ev) => { if (ev.key === "Enter") abrir(ev); });
  calcular();
}

iniciar();
