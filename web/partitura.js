// Desenho de partitura em SVG (sem bibliotecas externas).
// desenharPartitura(el, ex, opcoes) → { xDoTempo(b), overlay, ... }
// ex: { compasso, clave: "sol"|"fa"|"dupla"|"ritmo", anacruse, duracao_b, notas:[{b,d,p,nome}] }
// opcoes: { largura, marcas:[...], extras:[...], tocadas:[{b,p}], atual: idx, modo }
"use strict";

const LS = 10;               // distância entre linhas da pauta
const HS = LS / 2;           // um grau (linha → espaço)
const LETRAS = "CDEFGAB";
const NOMES_SUST = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const PT = { C: "Dó", D: "Ré", E: "Mi", F: "Fá", G: "Sol", A: "Lá", B: "Si" };
const CLAVES = {
  sol: { topo: 38, meio: 34, base: 30 },
  fa: { topo: 26, meio: 22, base: 18 },
  ritmo: { topo: 34, meio: 34, base: 34, linhaUnica: true },
};
const COR = {
  perfeito: "#1b9e4b", bom: "#7bb32e", ok: "#e9a100", fora: "#e8590c",
  errada: "#d62828", faltou: "#adb5bd", corrigida: "#e8590c", atual: "#1c6fd6", normal: "#1d1d1f",
};
const EPS = 1e-6;
const ALT_ROTULO = 11;         // altura de uma linha de texto das barras de duração
// armaduras: ordem dos sustenidos (Fá Dó Sol Ré Lá Mi Si) e dos bemóis (Si Mi Lá Ré Sol Dó Fá)
const ORDEM_SUST = "FCGDAEB", ORDEM_BEM = "BEADGCF";
const N_ARM = { C: 0, G: 1, D: 2, A: 3, E: 4, B: 5, "F#": 6, F: -1, Bb: -2, Eb: -3, Ab: -4, Db: -5, Gb: -6 };
const ARMADURAS = {};
for (const [k, n] of Object.entries(N_ARM)) {
  const o = {};
  if (n > 0) for (const l of ORDEM_SUST.slice(0, n)) o[l] = "#";
  if (n < 0) for (const l of ORDEM_BEM.slice(0, -n)) o[l] = "b";
  ARMADURAS[k] = o;
}
// posição (grau) de cada acidente da armadura, por clave (desenho tradicional)
const POS_ARMADURA = {
  sol: { "#": { F: 38, C: 35, G: 39, D: 36, A: 33, E: 37, B: 34 }, b: { B: 34, E: 37, A: 33, D: 36, G: 32, C: 35, F: 31 } },
  fa: { "#": { F: 24, C: 21, G: 25, D: 22, A: 19, E: 23, B: 20 }, b: { B: 20, E: 23, A: 19, D: 22, G: 18, C: 21, F: 17 } },
};
const GLIFO_ACID = { "#": "♯", b: "♭", n: "♮", "##": "𝄪", x: "𝄪", bb: "𝄫" };

function lerNome(nome) {
  const m = /^([A-G])(##|bb|#|b|x)?(-?\d)$/.exec(nome || "");
  if (!m) return null;
  return { pos: LETRAS.indexOf(m[1]) + 7 * parseInt(m[3], 10), acid: m[2] || "", letra: m[1], oit: m[3] };
}
function nomeDeMidi(p) { return NOMES_SUST[p % 12] + (Math.floor(p / 12) - 1); }
function nomePt(nome) {
  const n = lerNome(nome); if (!n) return nome || "";
  const a = { "#": "#", "##": "x", b: "b", bb: "bb", x: "x" }[n.acid] || "";
  return PT[n.letra] + a + n.oit;
}

// figura a partir da duração em tempos
function figura(d) {
  const bases = [4, 2, 1, 0.5, 0.25, 0.125];
  for (const b of bases) {
    if (Math.abs(d - b) < 1e-3) return { base: b, ponto: 0, tercina: false };
    if (Math.abs(d - 1.5 * b) < 1e-3) return { base: b, ponto: 1, tercina: false };
    if (Math.abs(d - 1.75 * b) < 1e-3) return { base: b, ponto: 2, tercina: false };
    if (Math.abs(d - (2 / 3) * b) < 1e-3) return { base: b, ponto: 0, tercina: true };
  }
  let melhor = 4; for (const b of bases) if (b <= d + EPS) { melhor = b; break; }
  return { base: melhor, ponto: 0, tercina: false };
}

function temposPorCompasso(c) {
  const [n, d] = c.split("/").map(Number);
  return n * 4 / d;
}
function unidadeBatida(c) {
  const [n, d] = c.split("/").map(Number);
  return (d === 8 && n % 3 === 0) ? 1.5 : 4 / d;
}

function unidadeClique(c) {          // tempos entre dois cliques (igual a unidade_clique em scripts/teoria.py)
  const [n, d] = c.split("/").map(Number);
  return d !== 8 ? 1 : n % 3 === 0 && n > 3 ? 1.5 : 0.5;
}

// ----------------------------------------------------------------- contagem de entrada
// Partes de um compasso contado em voz alta: número em cada clique e, se o exercício tiver nota ou pausa começando no
// meio do tempo (colcheias), "e" no meio entre dois cliques. [{t: "1", b: 0}, {t: "e", b: 0.5}, …]
function partesDaContagem(ex) {
  const uc = unidadeClique(ex.compasso), n = Math.round(temposPorCompasso(ex.compasso) / uc), anac = ex.anacruse || 0;
  const noMeio = b => { const r = (((b - anac) % uc) + uc) % uc; return Math.abs(r - uc / 2) < 1e-3; };
  const comE = uc === 1 && montarCompassos(ex).compassos.some(c => c.itens.some(it => noMeio(it.b)));
  return Array.from({ length: n }, (_, i) => [{ t: String(i + 1), b: i * uc }].concat(comE ? [{ t: "e", b: (i + 0.5) * uc }] : [])).flat();
}
function parteAcesa(partes, ex, beat) {          // índice da parte que vale no tempo `beat` (negativo = antes da música)
  const bpc = temposPorCompasso(ex.compasso), pos = (((beat - (ex.anacruse || 0) + 1e-6) % bpc) + bpc) % bpc;
  return partes.reduce((k, p, i) => (p.b <= pos ? i : k), 0);
}

// ----------------------------------------------------------------- estrutura (compassos, itens, pausas)
function montarCompassos(ex) {
  const bpc = temposPorCompasso(ex.compasso);
  const anac = ex.anacruse || 0;
  const fimNotas = Math.max(0, ...ex.notas.map(n => n.b + n.d));
  const dur = Math.max(ex.duracao_b || 0, fimNotas);
  const inicios = [];
  if (anac > EPS) inicios.push(0);
  for (let s = anac; s < dur - EPS; s += bpc) inicios.push(s);
  if (!inicios.length) inicios.push(0);
  const compassos = inicios.map((ini, i) => ({
    ini, fim: i + 1 < inicios.length ? inicios[i + 1] : Math.max(ini + (i === 0 && anac > EPS ? anac : bpc), ini + bpc * (anac > EPS && i === 0 ? 0 : 1)),
    itens: [],
  }));
  compassos.forEach((c, i) => { if (i === 0 && anac > EPS) c.fim = anac; else c.fim = c.ini + bpc; });
  // agrupa notas pelo ataque
  const porB = new Map();
  ex.notas.forEach((n, i) => {
    const k = n.b.toFixed(4);
    if (!porB.has(k)) porB.set(k, { tipo: "nota", b: n.b, d: n.d, notas: [] });
    const ev = porB.get(k); ev.notas.push({ ...n, i }); ev.d = Math.min(ev.d, n.d);
  });
  const eventos = [...porB.values()].sort((a, b) => a.b - b.b);
  for (const ev of eventos) {
    const c = compassos.find(c => ev.b >= c.ini - EPS && ev.b < c.fim - EPS) || compassos[compassos.length - 1];
    c.itens.push(ev);
  }
  // pausas nos buracos
  for (const c of compassos) {
    const novos = [];
    let cur = c.ini;
    const pausa = (de, ate) => {
      if (ate - de < 1e-3) return;
      if (Math.abs(de - c.ini) < EPS && Math.abs(ate - c.fim) < EPS && !c.itens.length) {
        novos.push({ tipo: "pausa", b: de, d: ate - de, inteira: true }); return;
      }
      let x = de;
      while (ate - x > 1e-3) {
        const rel = x - c.ini;
        let v = [4, 2, 1, 0.5, 0.25].find(v => v <= ate - x + EPS && Math.abs(rel / v - Math.round(rel / v)) < 1e-3);
        if (!v) v = ate - x;
        novos.push({ tipo: "pausa", b: x, d: v }); x += v;
      }
    };
    for (const ev of c.itens) {
      if (ev.b > cur + 1e-3) pausa(cur, ev.b);
      novos.push(ev);
      cur = Math.max(cur, ev.b + ev.d);
    }
    if (cur < c.fim - 1e-3) pausa(cur, c.fim);
    c.itens = novos;
  }
  const arm = ARMADURAS[ex.armadura] || {};
  for (const c of compassos) {
    const vigente = new Map();          // "F4" → acidente em vigor neste compasso
    for (const it of c.itens) {
      if (it.tipo !== "nota") continue;
      for (const n of it.notas) {
        const l = lerNome(n.nome); if (!l) { n.acidMostrar = ""; continue; }
        const chave = l.letra + l.oit;
        const esperado = vigente.has(chave) ? vigente.get(chave) : (arm[l.letra] || "");
        n.acidMostrar = l.acid === esperado ? "" : (l.acid || "n");
        vigente.set(chave, l.acid);
      }
    }
  }
  return { compassos, bpc, dur };
}

// ----------------------------------------------------------------- SVG helpers
function el(tag, at, filhos) {
  let s = `<${tag}`;
  for (const [k, v] of Object.entries(at || {})) if (v !== undefined && v !== null) s += ` ${k}="${v}"`;
  return filhos === undefined ? s + "/>" : s + ">" + filhos + `</${tag}>`;
}
const linha = (x1, y1, x2, y2, w = 1, cor = "#1d1d1f", extra = {}) =>
  el("line", { x1, y1, x2, y2, stroke: cor, "stroke-width": w, ...extra });
const texto = (x, y, t, at = {}) => el("text", { x, y, ...at }, String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;"));

function cabeca(x, y, vazada, cor, larga) {
  const rx = larga ? 7.2 : 6.2, ry = larga ? 4.6 : 4.4;
  if (vazada) {
    return el("ellipse", { cx: x, cy: y, rx, ry, fill: "none", stroke: cor, "stroke-width": larga ? 2.2 : 1.8,
      transform: larga ? undefined : `rotate(-22 ${x} ${y})` });
  }
  return el("ellipse", { cx: x, cy: y, rx, ry, fill: cor, transform: `rotate(-22 ${x} ${y})` });
}

function bandeirola(sx, sy, paraCima, n, cor) {
  let s = "";
  for (let k = 0; k < n; k++) {
    const o = k * 8 * (paraCima ? 1 : -1);
    const y = sy + o;
    if (paraCima) s += el("path", { d: `M${sx},${y} C${sx + 1},${y + 9} ${sx + 11},${y + 12} ${sx + 8},${y + 24} C${sx + 8},${y + 16} ${sx + 4},${y + 13} ${sx},${y + 11} Z`, fill: cor });
    else s += el("path", { d: `M${sx},${y} C${sx + 1},${y - 9} ${sx + 11},${y - 12} ${sx + 8},${y - 24} C${sx + 8},${y - 16} ${sx + 4},${y - 13} ${sx},${y - 11} Z`, fill: cor });
  }
  return s;
}

function desenharPausa(x, topoY, d, inteira, cor = "#1d1d1f") {
  const f = inteira ? { base: 4, ponto: 0 } : figura(d);
  const y2 = topoY + LS;       // 2ª linha de cima
  const y3 = topoY + 2 * LS;   // linha do meio
  let s = "";
  if (f.base >= 4) s += el("rect", { x: x - 6, y: y2, width: 12, height: 5, fill: cor });
  else if (f.base >= 2) s += el("rect", { x: x - 6, y: y3 - 5, width: 12, height: 5, fill: cor });
  else if (f.base >= 1) {
    const t = topoY + 6;
    s += el("path", { d: `M${x - 3},${t} L${x + 4},${t + 9} L${x - 2},${t + 15} L${x + 4},${t + 22} C${x - 3},${t + 19} ${x - 5},${t + 24} ${x},${t + 29} C${x - 8},${t + 25} ${x - 6},${t + 17} ${x + 1},${t + 20} L${x - 5},${t + 14} L${x + 1},${t + 8} Z`, fill: cor });
  } else {
    const n = f.base >= 0.5 ? 1 : 2;
    for (let k = 0; k < n; k++) {
      const yy = y2 + 4 + k * 9;
      s += el("circle", { cx: x - 2 - k * 1.5, cy: yy, r: 2.6, fill: cor });
      s += el("path", { d: `M${x - 2 - k * 1.5},${yy + 1} Q${x + 2},${yy + 2} ${x + 5 - k * 1.5},${yy - 3}`, stroke: cor, "stroke-width": 1.6, fill: "none" });
    }
    s += linha(x + 5, y2 + 1, x - 1 - (n - 1) * 3, y2 + 22 + (n - 1) * 9, 1.6, cor);
  }
  if (f.ponto) s += el("circle", { cx: x + 10, cy: y2 + 3, r: 1.9, fill: cor });
  return s;
}

// ----------------------------------------------------------------- desenho
function desenharPartitura(alvo, ex, op = {}) {
  const largura = op.largura || Math.max(600, alvo.clientWidth || 900);
  const { compassos, bpc } = montarCompassos(ex);
  const marcas = op.marcas || [];
  const dupla = ex.clave === "dupla";
  const ritmo = ex.clave === "ritmo";
  const pautas = dupla ? ["sol", "fa"] : [ex.clave in CLAVES ? ex.clave : "sol"];
  const pautaDe = p => (!dupla ? pautas[0] : (p >= 60 ? "sol" : "fa"));
  const ambasMaos = ex.notas.some(n => n.mao === "MD") && ex.notas.some(n => n.mao === "ME");
  const pautaDaNota = n => (dupla && ambasMaos && (n.mao === "MD" || n.mao === "ME")) ? (n.mao === "MD" ? "sol" : "fa") : pautaDe(n.p);
  // dinâmicas (p, f, cresc…): uma faixa embaixo da pauta da mão (ME → clave de Fá na pauta dupla)
  const dins = ritmo ? [] : (ex.dinamicas || []).filter(s => s && s.tipo);
  const pautaDaDin = s => (dupla ? (s.mao === "ME" ? "fa" : "sol") : pautas[0]);
  const pautasComDin = new Set(dins.map(pautaDaDin));
  const temDedos = !ritmo && op.modo !== "ritmo" && ex.notas.some(n => n.dedo !== null && n.dedo !== undefined && n.dedo !== "");
  const compIni = ex.compasso_inicial || 1;
  // nota acertada → o nome dela aparece embaixo (as erradas continuam em cima, em vermelho)
  const NAO_ACERTOU = new Set(["errada", "faltou", "pendente"]);
  const acertou = (n, m) => !!(m && m.status && !NAO_ACERTOU.has(m.status) && n.p !== null && n.p !== undefined);
  const mostraNomes = !ritmo && op.modo !== "ritmo";
  const linhasNomes = {};   // pauta → máximo de nomes empilhados numa coluna (para reservar espaço embaixo)
  if (mostraNomes) {
    const porCol = {};
    ex.notas.forEach((n, i) => {
      if (!acertou(n, marcas[i])) return;
      const pa = pautaDaNota(n), k = `${n.b}|${pa}`;
      porCol[k] = (porCol[k] || 0) + 1;
      linhasNomes[pa] = Math.max(linhasNomes[pa] || 0, porCol[k]);
    });
  }
  const ALT_NOME = 12;
  // barras de duração (correção): só se a gravação traz a medida do avaliador; ruim = curta ou longa
  const temBarras = op.modo !== "notas" && marcas.some(m => m && m.valor_b);
  const durRuim = m => !!m && (m.duracao === "curta" || m.duracao === "longa");

  // posição vertical (grau) de cada nota
  const grau = n => {
    if (ritmo || n.p === null || n.p === undefined) return CLAVES.ritmo.meio;
    const l = lerNome(n.nome || nomeDeMidi(n.p));
    return l ? l.pos : 30;
  };

  // largura de cada item
  const largItem = it => {
    const d = it.tipo === "pausa" && it.inteira ? 2 : it.d;
    let w = 22 + 30 * Math.pow(Math.max(d, 0.25), 0.62);
    if (it.tipo === "nota" && it.notas.some(n => n.acidMostrar)) w += 12;
    return w;
  };
  for (const c of compassos) {
    c.larg = 16 + c.itens.reduce((s, it) => s + largItem(it), 0);
  }

  // quebra em sistemas
  const nArm = ritmo ? 0 : Object.keys(ARMADURAS[ex.armadura] || {}).length;
  const largArm = nArm ? nArm * 10 + 6 : 0;
  const prefixo = (ritmo ? 34 : 46) + largArm, prefixo0 = prefixo + (op.modo === "notas" ? 0 : 30);
  const sistemas = [];
  let atual = null;
  compassos.forEach((c, i) => {
    const pref = sistemas.length === 0 ? prefixo0 : prefixo;
    if (!atual || atual.soma + c.larg > largura - atual.pref - 14) {
      atual = { compassos: [], soma: 0, pref, primeiro: sistemas.length === 0 };
      sistemas.push(atual);
    }
    atual.compassos.push(c); atual.soma += c.larg;
  });

  let svg = "";
  let ancoras = [];          // {b, x, sis}
  let yCursor = 0;
  const infoSis = [];
  const glifos = [];         // posições das cabeças por índice da nota
  const yDedoTopo = {};      // altura do dedo mais alto (MD) por tempo: os rótulos de cima ficam acima dele
  const primeira = ex.notas.find(n => n.p !== null && n.p !== undefined);
  let ultimaPauta = dupla ? (primeira ? pautaDaNota(primeira) : "sol") : pautas[0];

  sistemas.forEach((sis, si) => {
    const ultimo = si === sistemas.length - 1;
    let escala = (largura - sis.pref - 14) / sis.soma;
    if (ultimo && escala > 1.35) escala = 1.35;
    // extensão vertical
    const graus = { sol: [], fa: [] };
    sis.compassos.forEach(c => c.itens.forEach(it => {
      if (it.tipo === "nota") it.notas.forEach(n => (graus[dupla ? pautaDaNota(n) : pautas[0]] || (graus[pautas[0]] = [])).push(grau(n)));
    }));
    (op.extras || []).concat(op.tocadas || []).forEach(t => {
      if (t.p === null || t.p === undefined || ritmo) return;
      const pa = dupla ? pautaDe(t.p) : pautas[0];
      if (t.b >= sis.compassos[0].ini - EPS && t.b <= sis.compassos[sis.compassos.length - 1].fim + EPS)
        (graus[pa] || (graus[pa] = [])).push(lerNome(nomeDeMidi(t.p)).pos);
    });
    const topos = {}, faixaDin = {}, yBarra = {};
    let y = yCursor;
    pautas.forEach((pa, k) => {
      const cl = CLAVES[pa];
      const gs = graus[pa] || [];
      const acima = Math.max(0, ...gs.map(g => g - cl.topo)) * HS;
      const margemCima = Math.max(k === 0 ? (si === 0 ? 46 : 64) : 26, acima + 44) + (temDedos && pa !== "fa" ? 10 : 0);
      y += margemCima;
      topos[pa] = y;
      const abaixo = Math.max(0, ...gs.map(g => cl.base - g)) * HS;
      y += 4 * LS + Math.max(k === pautas.length - 1 ? 40 : 18, abaixo + 34) + (temDedos && pa === "fa" ? 14 : 0)
        + (linhasNomes[pa] || 0) * ALT_NOME;
      if (temBarras) {                    // uma linha de barras por pauta, abaixo dos nomes e dos ms, com lugar próprio
        const desce = Math.max(0, ...gs.map(g => cl.topo - g)) * HS;
        yBarra[pa] = topos[pa] + Math.max(desce + 3.6 * LS, (ritmo ? 3 : 4) * LS + 26) + (temDedos && (pa === "fa" || !dupla) ? 14 : 0)
          + (linhasNomes[pa] || 0) * ALT_NOME + 7;
        const ruins = ex.notas.filter((n, i) => durRuim(marcas[i]) && (dupla ? pautaDaNota(n) : pautas[0]) === pa).length;
        y = Math.max(y, yBarra[pa] + 16 + (1 + Math.min(ruins, 2)) * ALT_ROTULO);
      }
      if (pautasComDin.has(pa)) { faixaDin[pa] = y + 16; y += 34; }   // abaixo dos números de ms
    });
    infoSis.push({ topos, y0: yCursor, y1: y, faixaDin, yBarra });
    const yTopo = (pa) => topos[pa];
    const yDe = (pa, g) => yTopo(pa) + (CLAVES[pa].topo - g) * HS;
    const x0 = 6, x1 = x0 + sis.pref + sis.soma * escala;

    // linhas da pauta, clave, fórmula
    pautas.forEach(pa => {
      const t = yTopo(pa);
      if (CLAVES[pa].linhaUnica) svg += linha(x0, t, x1, t, 1);
      else for (let k = 0; k < 5; k++) svg += linha(x0, t + k * LS, x1, t + k * LS, 1);
      if (pa === "sol") svg += texto(x0 + 4, t + 36, "𝄞", { class: "clave", "font-size": 50 });
      else if (pa === "fa") svg += texto(x0 + 5, t + 22, "𝄢", { class: "clave", "font-size": 34 });
      else svg += el("rect", { x: x0 + 8, y: t - 10, width: 4, height: 20, fill: "#1d1d1f" }) + el("rect", { x: x0 + 15, y: t - 10, width: 4, height: 20, fill: "#1d1d1f" });
      if (nArm && POS_ARMADURA[pa]) {
        Object.entries(ARMADURAS[ex.armadura]).forEach(([letra, a], k) => {
          const g = POS_ARMADURA[pa][a][letra];
          svg += texto(x0 + 42 + k * 10, t + (CLAVES[pa].topo - g) * HS + 7, GLIFO_ACID[a], { class: "acid" });
        });
      }
      if (sis.primeiro && op.modo !== "notas") {
        const [n, d] = ex.compasso.split("/");
        const xc = x0 + prefixo + 8 - (nArm ? 2 : 0);
        if (CLAVES[pa].linhaUnica) {
          svg += texto(xc, t - 2, n, { class: "formula" }) + texto(xc, t + 18, d, { class: "formula" });
        } else {
          svg += texto(xc, t + 19, n, { class: "formula" }) + texto(xc, t + 39, d, { class: "formula" });
        }
      }
    });
    const yA = yTopo(pautas[0]);
    const yB = yTopo(pautas[pautas.length - 1]) + (ritmo ? 0 : 4 * LS);
    svg += linha(x0, ritmo ? yA - 10 : yA, x0, ritmo ? yA + 10 : yB, 1.2);
    if (dupla) svg += el("path", { d: `M${x0 - 1},${yA} C${x0 - 9},${yA + 20} ${x0 - 1},${yB - 50} ${x0 - 6},${(yA + yB) / 2} C${x0 - 1},${yA + 50} ${x0 - 9},${yB - 20} ${x0 - 1},${yB}`, fill: "none", stroke: "#1d1d1f", "stroke-width": 2 });

    let x = x0 + sis.pref;
    // número do compasso no começo do sistema (sempre a partir do 2º sistema; no 1º se o trecho não começa no c. 1)
    const nComp = compassos.indexOf(sis.compassos[0]) + compIni - ((ex.anacruse || 0) > EPS ? 1 : 0);
    if (!ritmo && (si > 0 || compIni > 1) && nComp >= 1) svg += texto(x0 + 2, yA - 8, nComp, { class: "num-compasso" });
    sis.compassos.forEach((c, ci) => {
      ancoras.push({ b: c.ini, x: x + 2, sis: si });
      let xi = x + 14 * escala;
      const grupos = [];     // para colchetes
      let grupoAtual = {};                // viga em formação, por pauta (mãos independentes)
      const unid = unidadeBatida(ex.compasso);
      c.itens.forEach(it => {
        const w = largItem(it) * escala;
        const xc = xi + 10;
        if (it.tipo === "pausa") {
          const xp = it.inteira ? x + (c.larg * escala) / 2 : xc;
          const paP = dupla ? ultimaPauta : pautas[0];
          svg += desenharPausa(xp, ritmo ? yTopo(paP) - 2 * LS : yTopo(paP), it.d, it.inteira);
          if (dupla && it.inteira) svg += desenharPausa(xp, yTopo("fa"), it.d, true);
          ancoras.push({ b: it.b, x: xc, sis: si });
          grupoAtual = {};
        } else {
          const f = figura(it.d);
          const porPauta = {};
          it.notas.forEach(n => { const pa = dupla ? pautaDaNota(n) : pautas[0]; (porPauta[pa] = porPauta[pa] || []).push(n); });
          ancoras.push({ b: it.b, x: xc, sis: si });
          ultimaPauta = Object.keys(porPauta)[0];
          for (const [pa, ns] of Object.entries(porPauta)) {
            const f = figura(Math.min(...ns.map(n => n.d)));     // figura de cada pauta (mãos diferentes)
            const cl = CLAVES[pa];
            const gs = ns.map(grau);
            // linhas suplementares
            if (!cl.linhaUnica) {
              const gmax = Math.max(...gs), gmin = Math.min(...gs);
              for (let g = cl.topo + 2; g <= gmax; g += 2) svg += linha(xc - 10, yDe(pa, g), xc + 10, yDe(pa, g), 1.2);
              for (let g = cl.base - 2; g >= gmin; g -= 2) svg += linha(xc - 10, yDe(pa, g), xc + 10, yDe(pa, g), 1.2);
            }
            const coresN = ns.map(n => corDaNota(n.i, marcas, op));
            const cimaH = cl.linhaUnica ? true : (gs.reduce((a, b) => a + b, 0) / gs.length < cl.meio);
            const yTopoGrupo = Math.min(...gs.map(g => yDe(pa, g))), yBaseGrupo = Math.max(...gs.map(g => yDe(pa, g)));
            // articulação (staccato/acento): do lado da cabeça, oposto à haste
            const art = ns.find(n => n.art === "st") ? "st" : null, acento = ns.some(n => n.acento);
            if (art || acento) {
              const yArt = cimaH || f.base >= 4 ? yBaseGrupo + 11 : yTopoGrupo - 11;
              if (art) svg += el("circle", { cx: xc, cy: yArt, r: 1.9, fill: coresN[0], class: "stacc" });
              if (acento) svg += texto(xc - 5, yArt + (cimaH ? 12 : -6), ">", { class: "acento" });
            }
            // dedilhado: MD em cima da pauta de Sol, ME embaixo da de Fá (acorde: números empilhados)
            const dedos = ns.filter(n => n.dedo !== null && n.dedo !== undefined && n.dedo !== "")
              .sort((a, b) => grau(b) - grau(a)).map(n => String(n.dedo));
            if (dedos.length) {
              const embaixo = pa === "fa" || (!dupla && ns.every(n => n.mao === "ME"));
              const yRef = embaixo ? Math.max(yBaseGrupo + (cimaH ? 0 : 3.5 * LS), yTopo(pa) + 4 * LS) + 16
                                   : Math.min(yTopoGrupo - (cimaH ? 3.5 * LS : 0), yTopo(pa)) - 8;
              const passo = 11, ordem = embaixo ? dedos.slice() : dedos.slice().reverse();
              ordem.forEach((d, k) => {
                svg += texto(xc, embaixo ? yRef + k * passo : yRef - k * passo, d, { class: "dedo", "text-anchor": "middle" });
              });
              if (!embaixo) yDedoTopo[it.b] = yRef - (ordem.length - 1) * passo;
            }
            ns.forEach((n, k) => {
              const g = gs[k];
              const yy = yDe(pa, g);
              const cor = coresN[k];
              if (n.acidMostrar) svg += texto(xc - 20, yy + 7, GLIFO_ACID[n.acidMostrar], { class: "acid", fill: cor });
              svg += cabeca(xc, yy, f.base >= 2, cor, f.base >= 4);
              if (f.ponto) {
                const naLinha = cl.linhaUnica ? true : ((g - cl.base) % 2 === 0);
                svg += el("circle", { cx: xc + 11, cy: naLinha ? yy - 3 : yy, r: 1.9, fill: cor });
                if (f.ponto > 1) svg += el("circle", { cx: xc + 16, cy: naLinha ? yy - 3 : yy, r: 1.9, fill: cor });
              }
              glifos[n.i] = { x: xc, y: yy, pa, sis: si, cor, dedoEmbaixo: !!(dedos.length && (pa === "fa" || (!dupla && ns.every(n => n.mao === "ME")))) };
            });
            if (f.base < 4) {
              const cima = cl.linhaUnica ? true : (gs.reduce((a, b) => a + b, 0) / gs.length < cl.meio);
              const ys = gs.map(g => yDe(pa, g));
              const hasteInfo = { x: cima ? xc + 5.6 : xc - 5.6, yBase: cima ? Math.max(...ys) : Math.min(...ys),
                                  yPonta: cima ? Math.min(...ys) - 3.5 * LS : Math.max(...ys) + 3.5 * LS, cima, cor: coresN[0] };
              if (f.base <= 0.5) {
                const beat = Math.floor((it.b - c.ini) / unid + EPS);
                const chave = pa + ":" + beat + (f.tercina ? ":t" : "");
                const ga = grupoAtual[pa];
                if (ga && ga.chave === chave) ga.itens.push({ it, f, h: hasteInfo, ys });
                else { grupoAtual[pa] = { chave, pa, itens: [{ it, f, h: hasteInfo, ys }], cl }; grupos.push(grupoAtual[pa]); }
              } else {
                grupoAtual[pa] = null;
                svg += linha(hasteInfo.x, hasteInfo.yBase, hasteInfo.x, hasteInfo.yPonta, 1.4, hasteInfo.cor);
              }
            } else grupoAtual[pa] = null;
          }
        }
        xi += w;
      });
      // colchetes / bandeirolas
      for (const gr of grupos) {
        if (gr.itens.length === 1) {
          const { h, f } = gr.itens[0];
          svg += linha(h.x, h.yBase, h.x, h.yPonta, 1.4, h.cor);
          svg += bandeirola(h.x, h.yPonta, h.cima, f.base <= 0.25 ? (f.base <= 0.125 ? 3 : 2) : 1, h.cor);
          if (f.tercina) svg += texto(h.x - 4, h.cima ? h.yPonta - 6 : h.yPonta + 14, "3", { class: "tercina" });
          continue;
        }
        const todasYs = gr.itens.flatMap(o => o.ys);
        const media = gr.cl.linhaUnica ? -1 : (gr.itens.flatMap(o => o.it.notas.map(grau)).reduce((a, b) => a + b, 0) / gr.itens.reduce((s, o) => s + o.it.notas.length, 0));
        const cima = gr.cl.linhaUnica || media < gr.cl.meio;
        const yViga = cima ? Math.min(...todasYs) - 3.3 * LS : Math.max(...todasYs) + 3.3 * LS;
        const xs = gr.itens.map(o => o.h.x = cima ? o.h.x + (o.h.cima ? 0 : 11.2) : o.h.x - (o.h.cima ? 11.2 : 0));
        gr.itens.forEach(o => {
          const yb = cima ? Math.max(...o.ys) : Math.min(...o.ys);
          svg += linha(o.h.x, yb, o.h.x, yViga, 1.4, o.h.cor);
        });
        const esp = 4.6, dir = cima ? 1 : -1;
        const viga = (xa, xb, nivel) => {
          const yv = yViga + dir * nivel * 7.5;
          return el("polygon", { points: `${xa},${yv} ${xb},${yv} ${xb},${yv + dir * esp} ${xa},${yv + dir * esp}`, fill: "#1d1d1f" });
        };
        svg += viga(xs[0] - 0.7, xs[xs.length - 1] + 0.7, 0);
        // segundo nível (semicolcheias)
        for (let k = 0; k < gr.itens.length; k++) {
          if (gr.itens[k].f.base > 0.25) continue;
          const prox = k + 1 < gr.itens.length && gr.itens[k + 1].f.base <= 0.25;
          const ant = k > 0 && gr.itens[k - 1].f.base <= 0.25;
          if (prox) svg += viga(xs[k] - 0.7, xs[k + 1] + 0.7, 1);
          else if (!ant) {
            const pontoSemi = gr.itens[k].f;
            if (k + 1 < gr.itens.length) svg += viga(xs[k] - 0.7, xs[k] + 9, 1);
            else svg += viga(xs[k] - 9, xs[k] + 0.7, 1);
          }
        }
        if (gr.itens.some(o => o.f.tercina)) {
          const xm = (xs[0] + xs[xs.length - 1]) / 2;
          svg += texto(xm - 4, cima ? yViga - 7 : yViga + 16, "3", { class: "tercina" });
        }
      }
      x += c.larg * escala;
      // barra
      const fimPeca = ci === sis.compassos.length - 1 && ultimo;
      const yb0 = ritmo ? yA - 10 : yA, yb1 = ritmo ? yA + 10 : yB;
      if (fimPeca) {
        svg += linha(x - 5, yb0, x - 5, yb1, 1.2) + el("rect", { x: x - 2, y: yb0, width: 4, height: yb1 - yb0, fill: "#1d1d1f" });
      } else svg += linha(x, yb0, x, yb1, 1.2);
      ancoras.push({ b: c.fim, x: x - 2, sis: si, fim: true });
    });
    yCursor = y;
  });

  // marcas (desvio, nota tocada, F) e extras
  let camadaMarcas = "";
  // acorde (várias notas na mesma coluna/pauta): um número de ms só (o pior) e os "tocou" empilhados
  const coluna = {}, pior = {};
  ex.notas.forEach((n, i) => {
    const g = glifos[i]; const m = marcas[i];
    if (!g || !m) return;
    const k = `${g.sis}:${g.pa}:${g.x.toFixed(1)}`;
    const dev = m.status === "errada" || m.status === "faltou" ? Infinity : Math.abs(m.desvio_ms ?? -1);
    if (!(k in pior) || dev > pior[k].dev) pior[k] = { i, dev };
  });
  // nomes das notas acertadas por coluna (a mais aguda em cima), desenhados embaixo; o resto (ms, tempo, ✗,
  // "faltou") desce o tanto de linhas de nomes daquela coluna. Base = a nota mais grave da coluna.
  const nomesCol = {}, baseCol = {};
  ex.notas.forEach((n, i) => {
    const g = glifos[i]; const m = marcas[i];
    if (!g || !m) return;
    const k = `${g.sis}:${g.pa}:${g.x.toFixed(1)}`;
    const topoP = infoSis[g.sis].topos[g.pa];
    const yb = Math.max(g.y + 3.6 * LS, topoP + (ritmo ? 3 : 4) * LS + 26) + (g.dedoEmbaixo ? 14 : 0);
    baseCol[k] = Math.max(baseCol[k] || -Infinity, yb);
    if (mostraNomes && acertou(n, m)) (nomesCol[k] = nomesCol[k] || []).push({ p: n.p, nome: nomePt(n.nome || nomeDeMidi(n.p)), cor: g.cor });
  });
  Object.entries(nomesCol).forEach(([k, lst]) => {
    const x = Number(k.split(":")[2]);
    lst.sort((a, b) => b.p - a.p).forEach((it, j) =>
      (camadaMarcas += texto(x, baseCol[k] + j * ALT_NOME, it.nome, { class: "rotulo nome", "text-anchor": "middle" })));
  });
  ex.notas.forEach((n, i) => {
    const g = glifos[i]; const m = marcas[i];
    if (!g || !m) return;
    const k = `${g.sis}:${g.pa}:${g.x.toFixed(1)}`;
    const nCol = coluna[k] = (coluna[k] || 0) + 1;
    if (op.modo !== "notas" && m.status !== "errada" && pior[k].i !== i) return;
    const sisInfo = infoSis[g.sis];
    const topoP = sisInfo.topos[g.pa];
    const yAbaixo = baseCol[k] + (nomesCol[k] ? nomesCol[k].length : 0) * ALT_NOME;
    const yAcima = Math.min(g.y - 2.6 * LS, topoP - 14, yDedoTopo[n.b] !== undefined ? yDedoTopo[n.b] - 13 : Infinity);
    if (op.modo === "notas") {
      if (m.tentativas && m.tentativas.length) camadaMarcas += texto(g.x, yAcima, m.tentativas.map(t => String(t).split("+").map(nomePt).join("+")).join(" "), { class: "rotulo erro", "text-anchor": "middle" });
      if (m.tempo_s !== null && m.tempo_s !== undefined) camadaMarcas += texto(g.x, yAbaixo, m.tempo_s.toFixed(1) + "s", { class: "rotulo", fill: g.cor, "text-anchor": "middle" });
      return;
    }
    if (m.status === "errada") {
      camadaMarcas += texto(g.x, yAcima - (nCol - 1) * 12, "tocou " + nomePt(m.tocada), { class: "rotulo erro", "text-anchor": "middle" });
      if (pior[k].i === i) camadaMarcas += texto(g.x, yAbaixo, "✗", { class: "rotulo", fill: COR.errada, "text-anchor": "middle" });
    } else if (m.status === "faltou" && m.fora_do_lugar !== undefined && m.fora_do_lugar !== null) {
      const t = (m.fora_do_lugar > 0 ? "+" : "−") + Math.abs(m.fora_do_lugar).toFixed(1).replace(".", ",") + " t";
      camadaMarcas += texto(g.x, yAbaixo, t, { class: "rotulo", fill: COR.errada, "text-anchor": "middle" });
    } else if (m.status === "faltou") {
      camadaMarcas += texto(g.x, yAbaixo, "faltou", { class: "rotulo", fill: COR.errada, "text-anchor": "middle" });
    } else if (m.desvio_ms !== null && m.desvio_ms !== undefined) {
      const v = Math.round(m.desvio_ms);
      camadaMarcas += texto(g.x, yAbaixo, (v > 0 ? "+" : "") + v, { class: "rotulo", fill: g.cor, "text-anchor": "middle" });
    }
  });
  const H = yCursor + 6;
  const xDoTempo = (b) => {
    // devolve {x, sis} interpolando pelas âncoras
    if (!ancoras.length) return null;
    const ord = ancoras;
    let a = null, z = null;
    for (const p of ord) {
      if (p.b <= b + EPS && !(p.fim && Math.abs(p.b - b) < EPS && ord.some(q => !q.fim && Math.abs(q.b - b) < EPS))) a = p;
      if (p.b >= b - EPS && !z) z = p;
    }
    if (!a) a = ord[0];
    if (!z) z = ord[ord.length - 1];
    if (a.sis !== z.sis) {
      // está no fim de um sistema: interpola até a barra
      const fimA = ord.find(p => p.sis === a.sis && p.fim && p.b >= a.b - EPS && p.b >= b - EPS);
      z = fimA || a;
    }
    const x = z.b - a.b > EPS ? a.x + (z.x - a.x) * (b - a.b) / (z.b - a.b) : a.x;
    return { x, sis: a.sis, y0: infoSis[a.sis].y0 + 10, y1: infoSis[a.sis].y1 - 10 };
  };
  const yDaNota = (b, p) => {
    const pos = xDoTempo(b); if (!pos) return null;
    const s = infoSis[pos.sis];
    if (ritmo || p === null || p === undefined) return { x: pos.x, y: s.topos[pautas[0]] };
    const pa = dupla ? pautaDe(p) : pautas[0];
    const g = lerNome(nomeDeMidi(p)).pos;
    return { x: pos.x, y: s.topos[pa] + (CLAVES[pa].topo - g) * HS, pa, g, sis: pos.sis };
  };

  const camadaBarras = temBarras ? barrasDeDuracao() : "";
  function barrasDeDuracao() {
    // uma barra por coluna e pauta (acorde: a pior nota manda, com "×2" se houver mais de uma ruim)
    const cols = new Map();
    ex.notas.forEach((n, i) => {
      const g = glifos[i], m = marcas[i];
      if (!g || !m) return;
      const k = `${g.sis}:${g.pa}:${g.x.toFixed(1)}`;
      const peso = durRuim(m) ? 10 + Math.abs(m.dur_tocada_b / m.valor_b - 1) : m.duracao ? 2 : m.valor_b ? 1 : 0;
      const c = cols.get(k) || { peso: -1, ruins: 0 };
      if (durRuim(m)) c.ruins++;
      if (peso > c.peso) Object.assign(c, { peso, n, m, g });
      cols.set(k, c);
    });
    const num = v => String(Math.round(v * 10) / 10).replace(".", ",");
    const valorTxt = v => String(Math.round(v * 100) / 100).replace(".", ",");
    const fimRotulo = {};                   // pauta e linha → onde acabou o último rótulo (para não sobrepor)
    let s = "";
    [...cols.values()].sort((a, b) => a.n.b - b.n.b).forEach(({ n, m, g, ruins }) => {
      const valor = m.valor_b || n.d, x0 = g.x - 6, y = infoSis[g.sis].yBarra[g.pa];
      // o cinza ocupa 80% do espaço até o fim da nota; os 20% que sobram mostram quem segurou demais
      const cinza = Math.max(8, (xFimDaNota(n.b + valor, g.sis) - g.x) * 0.8), max = cinza * 1.25 - 3;
      const ruim = durRuim(m), medida = m.valor_b && m.dur_tocada_b != null;
      const dica = !medida ? "" : `segurou ${valorTxt(m.dur_tocada_b)} de ${valorTxt(valor)} t` + (m.duracao ? "" : " (não julgada)");
      s += `<g class="dur${ruim ? " ruim" : ""}${medida ? "" : " faltou"}${medida && !m.duracao ? " sem-juizo" : ""}">` + (dica ? `<title>${dica}</title>` : "") +
        el("rect", { x: x0, y, width: cinza, height: 10, rx: 3, class: "dur-valor" });
      if (medida) s += el("rect", { x: x0, y: y + 1, width: Math.max(2, Math.min(max, cinza * m.dur_tocada_b / valor)), height: 8, rx: 3, class: "dur-tocada" });
      // % do valor escrito que ficou segurado (só nas julgadas: num staccato o número pareceria erro)
      if (medida && m.duracao) s += texto(x0, y + 20, Math.round(100 * m.dur_tocada_b / valor) + "%", { class: "dur-pct" });
      if (ruim) {
        const t = `${num(m.dur_tocada_b)} de ${valorTxt(valor)} t${ruins > 1 ? ` ×${ruins}` : ""}`;
        const k = `${g.sis}:${g.pa}:`, linha2 = (fimRotulo[k + 0] ?? -Infinity) > x0 - 4 ? 1 : 0;
        fimRotulo[k + linha2] = x0 + t.length * 5.6;
        s += texto(x0, y + 20 + (1 + linha2) * ALT_ROTULO, t, { class: "dur-texto" });
      }
      s += "</g>";
    });
    return s;
  }
  function xFimDaNota(b, sis) {             // x onde a nota termina, sem passar da barra de compasso nem do sistema
    const doSis = ancoras.filter(p => p.sis === sis), fim = doSis.filter(p => p.fim);
    const barra = fim.find(p => Math.abs(p.b - b) < EPS), ultima = fim[fim.length - 1];
    if (barra || b > ultima.b) return (barra || ultima).x;
    return xDoTempo(b).x;
  }

  let camadaExtras = "";
  (op.extras || []).forEach(t => {
    if (t.b === null || t.b === undefined) return;
    const q = yDaNota(t.b, t.p); if (!q) return;
    camadaExtras += el("g", { class: "extra" },
      linha(q.x - 5, q.y - 5, q.x + 5, q.y + 5, 2.4, COR.errada) + linha(q.x - 5, q.y + 5, q.x + 5, q.y - 5, 2.4, COR.errada) +
      texto(q.x + 8, q.y - 8, "a mais" + (t.nome ? " " + nomePt(t.nome) : ""), { class: "rotulo erro" }));
  });
  let camadaTocadas = "";
  // com o resultado na tela (marcas), as bolinhas do que foi tocado saem: ficavam na barra/um degrau fora e
  // pareciam erros numa rodada boa. O resultado já diz tudo (cor, ms, "tocou", ✕ a mais).
  const comResultado = marcas.some(Boolean);
  (comResultado ? [] : op.tocadas || []).forEach(t => {
    const q = yDaNota(t.b, t.p); if (!q) return;
    camadaTocadas += el("circle", { cx: q.x, cy: q.y, r: 3, class: "tocada" });
  });

  // dinâmicas: letra no início do trecho; cresc/dim como "garfo" (quebra em sistemas se precisar)
  let camadaDin = "";
  const fimDoSis = si => Math.max(...ancoras.filter(p => p.sis === si).map(p => p.x));
  const iniDoSis = si => Math.min(...ancoras.filter(p => p.sis === si).map(p => p.x));
  dins.forEach(s => {
    const pa = pautaDaDin(s);
    const p0 = xDoTempo(s.de_b + EPS), p1 = xDoTempo(Math.max(s.de_b, (s.ate_b ?? s.de_b) - 0.05));
    if (!p0 || !p1) return;
    const rot = !dupla && s.mao ? ` (${s.mao})` : "";
    if (s.tipo === "cresc" || s.tipo === "dim") {
      for (let si = p0.sis; si <= p1.sis; si++) {
        const yv = infoSis[si].faixaDin[pa];
        if (yv === undefined) continue;
        const xa = si === p0.sis ? p0.x : iniDoSis(si), xb = si === p1.sis ? p1.x + 8 : fimDoSis(si);
        if (xb - xa < 10) continue;
        const abre = s.tipo === "cresc";
        // garfo: cresc abre para a direita, dim fecha
        const [xBico, xBoca] = abre ? [xa, xb] : [xb, xa];
        camadaDin += el("path", { d: `M${xBoca},${yv - 6} L${xBico},${yv} L${xBoca},${yv + 6}`, fill: "none",
          stroke: "#1d1d1f", "stroke-width": 1.2, class: "garfo " + s.tipo });
      }
    } else {
      const yv = infoSis[p0.sis].faixaDin[pa];
      if (yv !== undefined) camadaDin += texto(p0.x - 4, yv + 5, s.tipo + rot, { class: "din" });
    }
  });

  const tela = op.tela || largura;      // largura na tela; menor que a do desenho = partitura reduzida (caberNaAltura)
  alvo.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${tela}" height="${H * tela / largura}" viewBox="0 0 ${largura} ${H}" class="partitura">` +
    svg + `<g class="tocadas">${camadaTocadas}</g>` + camadaDin + camadaMarcas + camadaBarras + camadaExtras +
    `<g class="overlay"><line class="cursor" x1="-10" x2="-10" y1="0" y2="0"/></g></svg>`;
  const svgEl = alvo.querySelector("svg");
  return {
    svg: svgEl, xDoTempo, yDaNota, glifos, bpc, altura: H,
    moverCursor(b) {
      const c = svgEl.querySelector(".cursor");
      const p = b === null ? null : xDoTempo(b);
      if (!p) { c.setAttribute("x1", -10); c.setAttribute("x2", -10); return; }
      c.setAttribute("x1", p.x); c.setAttribute("x2", p.x); c.setAttribute("y1", p.y0); c.setAttribute("y2", p.y1);
    },
  };
}
// Reduz a partitura que não cabe na altura: desenha mais larga (menos sistemas) e mostra na mesma largura de tela.
// Devolve as opções { largura, tela }; nunca abaixo de ESCALA_MIN (menor que isso não se lê do banco do piano).
const ESCALA_MIN = 0.6;
function caberNaAltura(ex, op, alturaMax) {
  const tela = op.largura;
  for (let pct = 100; ; pct -= 5) {
    const e = Math.max(pct / 100, ESCALA_MIN), largura = tela / e;
    const rascunho = { innerHTML: "", querySelector: () => null };
    if (e <= ESCALA_MIN || !(desenharPartitura(rascunho, ex, { ...op, largura }).altura * e > alturaMax)) return { largura, tela };
  }
}

function corDaNota(i, marcas, op) {
  if (op.modo === "notas") {
    const m = marcas[i];
    if (op.grupo && op.grupo.length ? op.grupo.includes(i) : op.atual === i) return COR.atual;
    if (!m) return COR.normal;
    if (m.status === "ok") return COR.perfeito;
    if (m.status === "corrigida") return COR.corrigida;
    return COR.normal;
  }
  const m = marcas[i];
  if (!m) return COR.normal;
  if (m.status === "errada") return COR.errada;
  if (m.status === "faltou") return COR.faltou;
  return COR[m.classe] || COR.perfeito;
}

// ----------------------------------------------------------------- teoria no piano (perguntas, não partitura)
const PRETAS = new Set([1, 3, 6, 8, 10]);
function tecladoSvg(de, ate, marcas = {}) {
  // de/ate em MIDI (ajustados para teclas brancas); marcas: {midi: "classe"} → bolinha na tecla
  while (PRETAS.has(de % 12)) de--;
  while (PRETAS.has(ate % 12)) ate++;
  const W = 26, H = 96, brancas = [];
  for (let p = de; p <= ate; p++) if (!PRETAS.has(p % 12)) brancas.push(p);
  const xDe = {}, partes = [];
  brancas.forEach((p, i) => {
    xDe[p] = i * W;
    partes.push(el("rect", { x: i * W, y: 0, width: W, height: H, fill: "#fff", stroke: "#888", class: "tecla branca", "data-p": p }));
    if (p % 12 === 0) partes.push(texto(i * W + W / 2, H - 6, "Dó" + (Math.floor(p / 12) - 1), { class: "tecla-nome", "text-anchor": "middle", "font-size": 9, fill: "#888" }));
  });
  for (let p = de; p <= ate; p++) if (PRETAS.has(p % 12)) {
    xDe[p] = xDe[p - 1] + W * 0.68;
    partes.push(el("rect", { x: xDe[p], y: 0, width: W * 0.64, height: H * 0.6, fill: "#222", class: "tecla preta", "data-p": p }));
  }
  Object.entries(marcas).forEach(([p, classe]) => {
    p = Number(p);
    if (xDe[p] === undefined) return;
    const preta = PRETAS.has(p % 12), cx = xDe[p] + (preta ? W * 0.32 : W / 2), cy = preta ? H * 0.45 : H * 0.72;
    partes.push(el("circle", { cx, cy, r: 7, class: "marca-tecla " + classe, "data-p": p }));
  });
  return el("svg", { width: brancas.length * W + 1, height: H + 1, viewBox: `0 0 ${brancas.length * W + 1} ${H + 1}`, class: "teclado" }, partes.join(""));
}

function desenharTeoria(alvo, ex, op = {}) {
  // op.marcas = status de cada pergunta (ok/corrigida/pendente + tentativas); op.atual = índice; op.ultimo = último retorno
  const pergs = ex.perguntas || [], marcas = op.marcas || [], atual = op.atual;
  const h = s => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const fim = atual === undefined || atual === null || atual >= pergs.length;
  let html = "";
  if (!fim) {
    const q = pergs[atual];
    const ref = q.mostrar && q.mostrar.length ? q.mostrar[0] : null;
    const de = ref !== null ? ref - 12 : 48, ate = ref !== null ? ref + 14 : 74;
    const mk = {}; if (ref !== null) mk[ref] = "ref";
    html += `<div class="teoria-q"><div class="teoria-n">Pergunta ${atual + 1} de ${pergs.length}</div>
      <div class="teoria-texto">${h(q.texto)}</div>${tecladoSvg(de, ate, mk)}</div>`;
    const ul = op.ultimo;
    if (ul && ul.evento === "errado" && ul.idx === atual) html += `<div class="teoria-erro">✗ ${h(ul.motivo)}<br>Tente de novo.</div>`;
    else if (ul && ul.evento === "certo" && ul.idx === atual - 1) html += `<div class="teoria-certo">✓ ${h(ul.tocado)}</div>`;
  }
  html += `<ol class="teoria-lista">` + pergs.map((q, i) => {
    const m = marcas[i] || { status: "pendente", tentativas: [] };
    const cls = i === atual && !fim ? "atual" : m.status;
    const simb = { ok: "✓", corrigida: "↻", pendente: "·", atual: "▶" }[cls] || "·";
    const tent = (m.tentativas || []).map(t => `<div class="teoria-tent">✗ ${h(t.motivo)}</div>`).join("");
    const resp = m.status !== "pendente" ? ` <small>— ${h(q.resposta)}${m.tempo_s != null ? ` · ${m.tempo_s} s` : ""}</small>` : "";
    return `<li class="${cls}" data-i="${i}"><span class="simb">${simb}</span> ${h(q.texto)}${resp}${fim ? tent : ""}</li>`;
  }).join("") + `</ol>`;
  alvo.innerHTML = `<div class="teoria">${html}</div>`;
  return { moverCursor() {} };
}

window.Partitura = { desenharPartitura, caberNaAltura, partesDaContagem, parteAcesa, desenharTeoria, tecladoSvg, nomePt, nomeDeMidi, temposPorCompasso, COR };
