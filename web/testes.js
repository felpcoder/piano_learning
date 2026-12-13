// Testes do desenho da partitura (web/partitura.js) sem navegador.  Rode: node web/testes.js
// Os exercícios vêm do Python (scripts/testes_web_fixtures.py): são exatamente os que a página recebe.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { execFileSync } = require("child_process");

const RAIZ = path.resolve(__dirname, "..");
const ctx = { window: {}, console, Math, JSON, String, Number, Object, Array, Set, Map };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "partitura.js"), "utf8"), ctx);
const P = ctx.window.Partitura;
const EX = JSON.parse(execFileSync("python3", [path.join(RAIZ, "scripts", "testes_web_fixtures.py")], { encoding: "utf8" }));

function desenhar(nome, op = {}) {
  const alvo = { clientWidth: op.largura || 1000, innerHTML: "", querySelector: () => null };
  const ex = EX[nome];
  const d = P.desenharPartitura(alvo, ex, { modo: ex.modo, largura: op.largura || 1000, ...op });
  return { svg: alvo.innerHTML, d, ex };
}
const attrs = s => Object.fromEntries([...s.matchAll(/([\w-]+)="([^"]*)"/g)].map(m => [m[1], m[2]]));
const textos = (svg, classe) => [...svg.matchAll(new RegExp(`<text ([^>]*class="${classe}"[^>]*)>([^<]*)</text>`, "g"))]
  .map(m => ({ ...attrs(m[1]), t: m[2] }));
const cabecas = svg => [...svg.matchAll(/<ellipse ([^>]*)\/>/g)].map(m => attrs(m[1]));
const conta = (svg, re) => (svg.match(re) || []).length;
const linhasPauta = svg => [...svg.matchAll(/<line ([^>]*)\/>/g)].map(m => attrs(m[1]))
  .filter(a => a.y1 === a.y2 && Number(a.x2) - Number(a.x1) > 300).map(a => Number(a.y1));

const testes = [];
const teste = (nome, fn) => testes.push([nome, fn]);
function ok(cond, msg) { if (!cond) throw new Error(msg || "falhou"); }
function igual(a, b, msg) {
  const ja = JSON.stringify(a), jb = JSON.stringify(b);
  if (ja !== jb) throw new Error(`${msg || ""}\n   obtido:   ${ja}\n   esperado: ${jb}`);
}

// ---------------------------------------------------------------- teoria no piano
function teoria(op = {}) {
  const alvo = { innerHTML: "" };
  const d = P.desenharTeoria(alvo, EX.teoria, op);
  return { html: alvo.innerHTML, d };
}
teste("teoria: mostra a pergunta da vez, o nº e marca a nota de partida no teclado", () => {
  const ex = EX.teoria;
  const i = ex.perguntas.findIndex(q => q.mostrar.length);
  ok(i >= 0, "fixture sem pergunta com nota de partida");
  const { html, d } = teoria({ atual: i, marcas: [] });
  ok(html.includes(`Pergunta ${i + 1} de ${ex.perguntas.length}`), "nº da pergunta");
  ok(html.includes(`<div class="teoria-texto">${ex.perguntas[i].texto}</div>`), "texto da pergunta");
  const ref = [...html.matchAll(/<circle ([^>]*)\/>/g)].map(m => attrs(m[1]));
  igual(ref.map(r => [r.class, Number(r["data-p"])]), [["marca-tecla ref", ex.perguntas[i].mostrar[0]]]);
  ok(typeof d.moverCursor === "function" && typeof d.aoVivo === "function", "API de desenho compatível");
  ok(!html.includes(ex.perguntas[i].resposta + "</small>"), "não entrega a resposta antes");
});
teste("teoria: teclado tem 7 brancas por oitava e pretas no lugar certo", () => {
  const svg = P.tecladoSvg(60, 71, { 61: "ref" });
  igual(conta(svg, /class="tecla branca"/g), 7);
  igual(conta(svg, /class="tecla preta"/g), 5);
  const pretas = [...svg.matchAll(/<rect ([^>]*class="tecla preta"[^>]*)\/>/g)].map(m => Number(attrs(m[1])["data-p"]));
  igual(pretas, [61, 63, 66, 68, 70]);
});
teste("teoria: erro mostra o motivo; no fim, a lista traz resposta, tempo e tentativas", () => {
  const ex = EX.teoria;
  const { html } = teoria({ atual: 1, marcas: [{ status: "ok", tentativas: [], tempo_s: 1.2 }],
                            ultimo: { evento: "errado", idx: 1, motivo: "tocou Fá; era Mi" } });
  ok(html.includes("teoria-erro") && html.includes("tocou Fá; era Mi"), "motivo do erro");
  const marcas = ex.perguntas.map((q, k) => k === 2 ? { status: "corrigida", tempo_s: 3, tentativas: [{ motivo: "faltou Lá" }] }
                                                   : { status: "ok", tempo_s: 1, tentativas: [] });
  const fim = teoria({ marcas }).html;
  ok(!fim.includes("teoria-texto"), "sem pergunta da vez no fim");
  igual(conta(fim, /<li class="ok"/g), ex.perguntas.length - 1);
  igual(conta(fim, /<li class="corrigida"/g), 1);
  ok(fim.includes("faltou Lá") && ex.perguntas.every(q => fim.includes(q.resposta)), "respostas e tentativa");
});

// ---------------------------------------------------------------- dedilhado
teste("escala MD: uma cabeça por nota e os dedos na ordem certa, em cima da pauta", () => {
  const { svg, ex } = desenhar("escala_md");
  igual(cabecas(svg).length, ex.notas.length, "cabeças");
  const dedos = textos(svg, "dedo");
  igual(dedos.map(d => Number(d.t)), ex.notas.map(n => n.dedo), "dedos");
  igual(dedos.map(d => Number(d.t)), [1, 2, 3, 1, 2, 3, 4, 5, 4, 3, 2, 1, 3, 2, 1]);
  const topo = Math.min(...linhasPauta(svg));
  ok(dedos.every(d => Number(d.y) < topo), "dedos da MD acima da pauta");
  const xs = dedos.map(d => Number(d.x));
  ok(xs.every((x, i) => i === 0 || x > xs[i - 1]), "dedos da esquerda para a direita");
});

teste("escala ME (pauta só de Fá): dedos embaixo da pauta", () => {
  const { svg, ex } = desenhar("escala_me");
  igual(ex.clave, "fa");
  const dedos = textos(svg, "dedo");
  igual(dedos.map(d => Number(d.t)), ex.notas.map(n => n.dedo));
  const base = Math.max(...linhasPauta(svg));
  ok(dedos.every(d => Number(d.y) > base), "dedos da ME abaixo da pauta");
});

teste("escala MJ: pauta dupla, dedos da MD em cima da Sol e da ME embaixo da Fá", () => {
  const { svg, ex } = desenhar("escala_mj");
  igual(ex.clave, "dupla");
  ok(svg.includes("𝄞") && svg.includes("𝄢"), "duas claves");
  igual(cabecas(svg).length, ex.notas.length);
  const ys = linhasPauta(svg).sort((a, b) => a - b);
  const topoSol = ys[0], baseFa = ys[ys.length - 1];
  const dedos = textos(svg, "dedo");
  igual(dedos.length, ex.notas.length, "um dedo por nota");
  const md = dedos.filter(d => Number(d.y) < topoSol), me = dedos.filter(d => Number(d.y) > baseFa);
  igual([md.length, me.length], [15, 15], "metade em cima, metade embaixo");
  igual(me.map(d => Number(d.t)), ex.notas.filter(n => n.mao === "ME").map(n => n.dedo), "ordem dos dedos da ME");
});

// ---------------------------------------------------------------- acordes
teste("cadência MJ: acordes empilhados (3 cabeças na mesma coluna) e dedos empilhados", () => {
  const { svg, ex } = desenhar("cadencia_mj");
  igual(cabecas(svg).length, ex.notas.length);
  const porX = {};
  cabecas(svg).forEach(c => { porX[c.cx] = (porX[c.cx] || 0) + 1; });
  const porB = {};
  ex.notas.forEach(n => { porB[n.b] = (porB[n.b] || 0) + 1; });
  igual(Object.values(porX).sort(), Object.values(porB).sort(), "cabeças por coluna = notas por tempo");
  ok(Object.values(porX).every(v => v >= 3), "cada tempo da cadência é um acorde");
  const dedosX = {};
  textos(svg, "dedo").forEach(d => { dedosX[d.x] = (dedosX[d.x] || 0) + 1; });
  igual(Object.values(dedosX).reduce((a, b) => a + b, 0), ex.notas.filter(n => n.dedo).length, "todos os dedos");
});

teste("marcas de resultado em acorde: a nota errada fica vermelha e aparece 'tocou'", () => {
  const ex = EX.cadencia_mj;
  const marcas = ex.notas.map(() => ({ status: "ok", classe: "perfeito", desvio_ms: 5 }));
  marcas[1] = { status: "errada", tocada: "F4", desvio_ms: 12 };
  const { svg } = desenhar("cadencia_mj", { marcas });
  const vermelhas = cabecas(svg).filter(c => c.fill === P.COR.errada || c.stroke === P.COR.errada);
  igual(vermelhas.length, 1, "uma cabeça vermelha");
  ok(svg.includes("tocou Fá4"), "rótulo da nota tocada");
});

teste("acorde: um número de ms por coluna (o pior), nada sobreposto", () => {
  const ex = EX.cadencia_mj;
  const marcas = ex.notas.map((n, i) => ({ status: "ok", classe: "bom", desvio_ms: 10 + i }));
  const { svg } = desenhar("cadencia_mj", { marcas });
  const ms = [...svg.matchAll(/<text ([^>]*class="rotulo"[^>]*)>([-+]?\d+)<\/text>/g)].map(m => ({ ...attrs(m[1]), t: m[2] }));
  const lugares = ms.map(m => m.x + "," + m.y);
  igual(new Set(lugares).size, lugares.length, "dois números no mesmo lugar");
  ok(ms.length < ex.notas.length && ms.length >= 8, `um por coluna e pauta (${ms.length})`);
  // o número mostrado é o maior desvio da coluna
  ok(ms.every(m => Number(m.t) >= 10), "valores");
});

// ---------------------------------------------------------------- articulação e dinâmica
teste("staccato: um ponto por nota", () => {
  const { svg, ex } = desenhar("penta_stacc");
  igual(conta(svg, /class="stacc"/g), ex.notas.length);
  igual(conta(desenhar("escala_md").svg, /class="stacc"/g), 0, "legato não tem ponto");
});

teste("dinâmica p → f: letras na faixa embaixo da pauta, na ordem", () => {
  const { svg } = desenhar("din_pf");
  const d = textos(svg, "din");
  igual(d.map(x => x.t), ["p", "f"]);
  ok(Number(d[0].x) < Number(d[1].x), "p antes do f");
  ok(d.every(x => Number(x.y) > Math.max(...linhasPauta(svg))), "embaixo da pauta");
});

teste("cresc/dim: dois garfos (um abre, outro fecha), mesmo quebrando em sistemas", () => {
  const { svg } = desenhar("din_cresc", { largura: 640 });
  ok(conta(svg, /garfo cresc/g) >= 1 && conta(svg, /garfo dim/g) >= 1, "garfos");
  const largo = desenhar("din_cresc", { largura: 2400 }).svg;
  igual(conta(largo, /𝄞/g), 1, "2400 px: um sistema");
  igual([conta(largo, /garfo cresc/g), conta(largo, /garfo dim/g)], [1, 1], "num sistema só: um de cada");
  const dois = desenhar("din_cresc", { largura: 1600 }).svg;
  igual(conta(dois, /𝄞/g), 2, "1600 px: dois sistemas");
  igual([conta(dois, /garfo cresc/g), conta(dois, /garfo dim/g)], [1, 2], "o dim atravessa a quebra: dois pedaços");
});

teste("md-forte (pauta dupla): f embaixo da Sol, p embaixo da Fá", () => {
  const { svg } = desenhar("md_forte");
  const d = textos(svg, "din");
  igual(d.map(x => x.t).sort(), ["f", "p"]);
  const f = d.find(x => x.t === "f"), p = d.find(x => x.t === "p");
  ok(Number(f.y) < Number(p.y), "f (MD) acima do p (ME)");
});

teste("sem choque: rótulo 'tocou' acima do dedo; dinâmica abaixo dos números de ms", () => {
  const ex = EX.din_pf;
  const marcas = ex.notas.map(() => ({ status: "ok", classe: "perfeito", desvio_ms: -12 }));
  marcas[2] = { status: "errada", tocada: "F#4", desvio_ms: 3 };
  const { svg } = desenhar("din_pf", { marcas });
  const tocou = [...svg.matchAll(/<text ([^>]*)>tocou[^<]*<\/text>/g)].map(m => attrs(m[1]))[0];
  const dedo = textos(svg, "dedo").find(d => Math.abs(Number(d.x) - Number(tocou.x)) < 1);
  ok(Number(tocou.y) < Number(dedo.y) - 8, `tocou (${tocou.y}) acima do dedo (${dedo.y})`);
  const ms = [...svg.matchAll(/<text ([^>]*class="rotulo"[^>]*)>[-+]?\d+<\/text>/g)].map(m => Number(attrs(m[1]).y));
  const din = textos(svg, "din").map(d => Number(d.y));
  ok(ms.length === ex.notas.length - 1, "números de ms");
  ok(Math.min(...din) - 12 > Math.max(...ms), `dinâmica (${Math.min(...din)}) abaixo dos ms (${Math.max(...ms)})`);
});

// ---------------------------------------------------------------- sistemas e trechos
teste("2 oitavas MJ em tela estreita: vários sistemas, nenhuma nota perdida, número do compasso", () => {
  const { svg, d, ex } = desenhar("escala_mj_2oit", { largura: 640 });
  igual(cabecas(svg).length, ex.notas.length, "cabeças");
  igual(d.glifos.filter(Boolean).length, ex.notas.length, "toda nota tem posição (para cursor e marcas)");
  igual(textos(svg, "dedo").length, ex.notas.length, "dedos");
  ok(textos(svg, "num-compasso").length >= 1, "número do compasso no 2º sistema");
});

teste("trecho c. 5–8 da peça: começa numerado no 5", () => {
  const { svg } = desenhar("ode_trecho");
  igual(textos(svg, "num-compasso")[0].t, "5");
  igual(textos(desenhar("ode_md").svg, "num-compasso").map(x => x.t).includes("1"), false, "peça inteira não numera o c. 1");
});

// ---------------------------------------------------------------- o que já existia não muda
teste("leitura e ritmo: sem dedos, sem dinâmica, sem pontos", () => {
  for (const nome of ["leitura", "ritmo"]) {
    const { svg, ex } = desenhar(nome);
    igual([textos(svg, "dedo").length, textos(svg, "din").length, conta(svg, /stacc/g)], [0, 0, 0], nome);
    igual(cabecas(svg).length, ex.notas.filter(n => true).length, nome + ": cabeças");
  }
});

// ---------------------------------------------------------------- execução
let falhas = 0;
for (const [nome, fn] of testes) {
  try { fn(); console.log("ok    " + nome); } catch (e) { falhas++; console.log("FALHA " + nome + "\n   " + e.message); }
}
console.log(`\n${testes.length - falhas}/${testes.length} testes do desenho passaram.`);
process.exit(falhas ? 1 : 0);
