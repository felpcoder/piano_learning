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
function desenharEx(ex, op = {}) {
  const alvo = { innerHTML: "", querySelector: () => null };
  P.desenharPartitura(alvo, ex, { modo: "leitura", largura: 1000, ...op });
  return alvo.innerHTML;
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

// ---------------------------------------------------------------- só notas com notas juntas
teste("só notas: tripla desenhada como acorde (3 cabeças na mesma coluna) e o grupo da vez todo em azul", () => {
  const ex = EX.notas_triplas;
  const porB = {};
  ex.notas.forEach((n, i) => (porB[n.b] = porB[n.b] || []).push(i));
  const grupos = Object.values(porB);
  igual(grupos.map(g => g.length), [3, 3, 3, 3], "4 triplas");
  const marcas = ex.notas.map(() => ({ status: "pendente", tentativas: [], tempo_s: null }));
  grupos[0].forEach(i => (marcas[i].status = "ok"));
  marcas[grupos[0][0]].tempo_s = 2.1;
  marcas[grupos[1][0]].tentativas = ["C4+E4"];
  const { svg } = desenhar("notas_triplas", { marcas, atual: grupos[1][0], grupo: grupos[1] });
  const cab = cabecas(svg);
  igual(cab.length, 12, "12 cabeças");
  const xs = [...new Set(cab.map(c => Number(c.cx).toFixed(1)))];
  igual(xs.length, 4, "4 colunas (uma por tripla)");
  const azuis = cab.filter(c => c.fill === "#1c6fd6").length;
  igual(azuis, 3, "as 3 notas do grupo da vez em azul");
  ok(textos(svg, "rotulo erro").some(t => t.t === "Dó4+Mi4"), "tentativa do grupo com nomes em português");
  igual(textos(svg, "rotulo").filter(t => t.t === "2.1s").length, 1, "tempo do grupo aparece uma vez só");
});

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
  ok(typeof d.moverCursor === "function", "API de desenho compatível");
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

// ---------------------------------------------------------------- nome da nota acertada embaixo
teste("só notas: nota acertada mostra o nome embaixo (tripla empilhada), erro em cima, tempo abaixo dos nomes", () => {
  const ex = EX.notas_triplas;
  const porB = {};
  ex.notas.forEach((n, i) => (porB[n.b] = porB[n.b] || []).push(i));
  const grupos = Object.values(porB);
  const marcas = ex.notas.map(() => ({ status: "pendente", tentativas: [], tempo_s: null }));
  grupos[0].forEach(i => (marcas[i].status = "ok"));
  marcas[grupos[0][0]].tempo_s = 2.1;
  marcas[grupos[1][0]].tentativas = ["C4+E4"];
  const { svg } = desenhar("notas_triplas", { marcas, atual: grupos[1][0], grupo: grupos[1] });
  const nomes = textos(svg, "rotulo nome");
  const esperados = grupos[0].map(i => ex.notas[i]).sort((a, b) => b.p - a.p).map(n => P.nomePt(n.nome || P.nomeDeMidi(n.p)));
  igual(nomes.map(t => t.t), esperados, "só os nomes da tripla acertada, do agudo ao grave");
  const ys = nomes.map(t => Number(t.y));
  ok(ys[0] < ys[1] && ys[1] < ys[2], "empilhados para baixo");
  const cab = cabecas(svg).filter(c => Math.abs(Number(c.cx) - Number(nomes[0].x)) < 0.5);
  ok(ys[0] > Math.max(...cab.map(c => Number(c.cy))), "embaixo das notas");
  const tempo = textos(svg, "rotulo").find(t => t.t === "2.1s");
  ok(Number(tempo.y) > ys[2], "tempo abaixo do último nome");
  ok(textos(svg, "rotulo erro").every(t => Number(t.y) < Math.min(...cabecas(svg).map(c => Number(c.cy)))), "erro continua em cima");
});

teste("leitura: certa (mesmo fora do tempo) ganha o nome embaixo; errada e faltou não", () => {
  const { ex } = desenhar("leitura");
  const idx = ex.notas.map((n, i) => i).filter(i => ex.notas[i].p !== null && ex.notas[i].p !== undefined);
  const marcas = ex.notas.map(() => null);
  marcas[idx[0]] = { status: "ok", desvio_ms: 12 };
  marcas[idx[1]] = { status: "fora", desvio_ms: 140 };
  marcas[idx[2]] = { status: "errada", tocada: "F#4" };
  marcas[idx[3]] = { status: "faltou" };
  const { svg } = desenhar("leitura", { marcas });
  const nomes = textos(svg, "rotulo nome");
  igual(nomes.map(t => t.t), [idx[0], idx[1]].map(i => P.nomePt(ex.notas[i].nome)), "só as duas certas");
  const ms = textos(svg, "rotulo").find(t => t.t === "+12");
  ok(ms && Number(ms.y) > Number(nomes[0].y), "ms abaixo do nome");
  ok(textos(svg, "rotulo erro").some(t => t.t === "tocou Fá#4"), "errada continua em cima");
  const r = desenhar("ritmo", { marcas: EX.ritmo.notas.map(() => ({ status: "ok", desvio_ms: 5 })) });
  igual(textos(r.svg, "rotulo nome").length, 0, "no ritmo não tem nome");
});

teste("resultado: sem as bolinhas do que foi tocado (pareciam erros); sem resultado, elas aparecem", () => {
  const { ex } = desenhar("leitura");
  const tocadas = ex.notas.filter(n => n.p !== null && n.p !== undefined).map(n => ({ b: n.b + 0.01, p: n.p }));
  const marcas = ex.notas.map(n => (n.p !== null && n.p !== undefined ? { status: "ok", desvio_ms: 5 } : null));
  igual(conta(desenhar("leitura", { marcas, tocadas }).svg, /class="tocada"/g), 0, "com resultado");
  ok(conta(desenhar("leitura", { tocadas }).svg, /class="tocada"/g) === tocadas.length, "sem resultado");
});

// ---------------------------------------------------------------- página (web/app.js) com DOM de mentira
// Carrega o app.js de verdade; cada elemento aceita qualquer coisa e guarda os ouvintes. `rotas` = respostas da API.
function carregarApp(rotas, op = {}) {
  const els = {}, pedidos = [], doc = {};
  const elemento = () => {
    const classes = new Set();
    const ouvintes = {}, dados = { hidden: false, disabled: false, value: "", textContent: "", innerHTML: "", children: [], dataset: {}, style: {}, clientWidth: 800,
      classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
        toggle: (c, sim = !classes.has(c)) => { if (sim) classes.add(c); else classes.delete(c); } } };
    dados.addEventListener = (t, f) => (ouvintes[t] = f);
    dados.disparar = (t, e = {}) => ouvintes[t] && ouvintes[t](e);
    return new Proxy(dados, { get: (o, k) => (k in o ? o[k] : typeof k === "string" ? () => null : undefined), set: (o, k, v) => ((o[k] = v), true) });
  };
  const $ = s => (els[s] = els[s] || elemento());
  Object.assign(doc, elemento(), { querySelector: $, querySelectorAll: () => [], createElement: elemento, body: elemento() });
  const ouvDoc = {};
  doc.addEventListener = (t, f) => (ouvDoc[t] = f);
  const c = { console, Math, JSON, String, Number, Object, Array, Set, Map, Promise, Error, URLSearchParams, decodeURIComponent, encodeURIComponent,
    document: doc, location: { hash: "" }, performance: { now: () => 0 }, localStorage: op.localStorage || { getItem: () => null, setItem() {} }, Option: function () {},
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 1, clearInterval() {}, requestAnimationFrame() {}, confirm: () => true,
    fetch: async (caminho, op) => {
      const rota = caminho.split("?")[0], corpo = op && op.body ? JSON.parse(op.body) : null;
      pedidos.push({ rota, corpo });
      if (!(rota in rotas)) return new Promise(() => {});              // rota sem resposta: fica pendente
      const r = rotas[rota];
      return { ok: !r.erro, statusText: "", json: async () => r };
    } };
  c.window = c; c.addEventListener = () => {};
  c.Partitura = op.Partitura || P;
  vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(__dirname, "app.js"), "utf8"), c);
  return { $, pedidos, elemento, tecla: k => ouvDoc.keydown({ key: k, target: { matches: () => false }, preventDefault() {} }),
    eval: cod => vm.runInContext(cod, c), espera: () => new Promise(r => setTimeout(r, 20)) };
}
const EX_TELA = '{ titulo: "t", modo: "teoria", bpm: 60, compasso: "4/4", notas: [], perguntas: [] }';

teste("página: Espaço se identifica como tecla e Lá0 como piano; clique no botão, como botão; recusa vira 'Aguarde'", async () => {
  const recusa = { erro: "Aguarde o próximo exercício do professor.", aguarde: true };
  const a = carregarApp({ "/api/tocar": recusa });
  const vias = () => a.pedidos.filter(p => p.rota === "/api/tocar").map(p => p.corpo.via);
  a.eval(`st.ex = ${EX_TELA}; st.fase = "pronto";`);
  a.tecla(" "); await a.espera();
  a.$("#tocar").disparar("click", { type: "click" }); await a.espera();
  igual(vias(), ["tecla", "botao"], "via enviada ao servidor");
  igual(a.$("#aviso").textContent, recusa.erro, "aviso ao aluno");
  ok(!a.$("#aviso").className.includes("erro"), "é um recado, não um erro");
  // Lá0 (long-poll /api/tecla): 1ª resposta = ponto de partida, 2ª = tecla tocada
  const b = carregarApp({ "/api/tocar": recusa });
  b.eval(`st.ex = ${EX_TELA}; st.fase = "pronto"; $("#aba-praticar").hidden = false; var n = 0;
    api = async (c, corpo) => { if (c.startsWith("/api/tecla")) { if (n > 1) return new Promise(() => {}); return { seq: n++ }; } pedidosLa0.push(corpo); return {}; };
    var pedidosLa0 = []; ouvirTeclaDoPiano();`);
  await b.espera();
  igual(b.eval("pedidosLa0.map(p => p && p.via)"), ["piano"], "Lá0");
});

teste("página: rodada descartada pelo professor (fase volta a 'pronto') solta a tela para o próximo exercício", async () => {
  const a = carregarApp({ "/api/status": { fase: "pronto" } });
  a.eval(`st.ex = ${EX_TELA}; st.fase = "tocando"; st.poll = 7; $("#tocar").disabled = true; $("#parar").disabled = false;`);
  await a.eval("consultar()");
  igual([a.eval("st.poll"), a.eval("emRodada()"), a.$("#tocar").disabled, a.$("#parar").disabled], [null, false, false, true]);
});

teste("página: o resultado mostra a meta que valeu na rodada, não um número fixo", () => {
  const a = carregarApp({});
  const html = (r, modo) => { a.eval(`mostrarResultado($("#resultado"), ${JSON.stringify({ aprovado: false, arquivo: "x", ...r })}, "${modo}")`); return a.$("#resultado").innerHTML; };
  const tem = (h, s) => ok(h.includes(s), `faltou "${s}" em ${h}`);
  // LEI-03 no D3: 1.6 s com alvo de 1.3 s reprovava ao lado de "alvo ≤ 2 s"
  let h = html({ acerto_pct: 100, tempo_medio_s: 1.6, criterios: { acerto_min_pct: 95, tempo_medio_max_s: 1.3 } }, "notas");
  tem(h, "por nota (alvo ≤ 1.3 s)"); tem(h, "de primeira (alvo ≥ 95%)");
  // critério tirado com null, ou gravação antiga sem critérios: nenhuma meta inventada
  h = html({ acerto_pct: 100, tempo_medio_s: 1.6, criterios: { acerto_min_pct: 95 } }, "notas");
  tem(h, "<small>por nota</small>");
  ok(!html({ acerto_pct: 100, tempo_medio_s: 1.6 }, "notas").includes("alvo"));
  const notas = { certas: 4, total: 4, erradas: 0, faltando: 0, extras: 0 }, duracao = { pct_ok: 80, curtas: 1, longas: 0 };
  h = html({ notas, pct_bom: 90, duracao, criterios: { pct_bom_min: 95, duracao_min_pct: 70 } }, "leitura");
  tem(h, "(±80 ms, alvo ≥ 95%)"); tem(h, "durações certas (alvo ≥ 70%)");
  tem(html({ notas, pct_bom: 90, criterios: {} }, "ritmo"), "no tempo (±80 ms)");
  tem(html({ acerto_pct: 80, tempo_medio_s: 3, criterios: { tempo_medio_max_s: { alvo: 4 } } }, "teoria"), "para responder (alvo ≤ 4 s)");
});

// Roda uma rodada de mentira no app.js de verdade: guarda cada desenho, cada movimento do cursor e cada bolinha acesa.
async function rodadaDeMentira(nome, { click = "som", beats, resultado }) {
  const reg = { desenhos: [], cursor: [], batidas: [], contagem: [] }, rotas = { "/api/tocar": { ok: true }, "/api/ouvir": { ok: true } };
  const Partitura = { ...P, desenharPartitura(alvo, ex, op) {
    const d = P.desenharPartitura(alvo, ex, op);
    reg.desenhos.push(alvo.innerHTML);
    return { ...d, moverCursor: b => reg.cursor.push(b) };
  } };
  const a = carregarApp(rotas, { Partitura });
  a.$("#click").value = click;
  a.eval(`st.ex = ${JSON.stringify(EX[nome])}; st.fase = "pronto"; var acesas = []; acenderBatida = b => acesas.push(b);`);
  const passo = async status => { rotas["/api/status"] = status; await a.eval("consultar()"); a.eval("animar()"); };
  const ler = () => ({ ...reg, batidas: a.eval("acesas.filter(b => b !== null)"), cursor: reg.cursor.filter(b => b !== null) });
  return { a, passo, ler, reg,
    async tocar() {
      reg.desenhos.length = 0;
      await a.eval('tocar("botao")');
      for (const beat of beats) await passo({ fase: "tocando", beat, contagem_b: 4 });
      const durante = JSON.parse(JSON.stringify(ler()));
      if (resultado) await passo({ fase: "resultado", resultado });
      return durante;
    } };
}
teste("Lá0: cronômetro de 3 s para repousar a mão antes de começar, também em 'Só notas' e teoria", async () => {
  for (const modo of ["leitura", "notas", "teoria"]) {
    const status = {}, desenhos = [];
    const a = carregarApp({ "/api/tocar": { ok: true, preparo_s: 3 }, "/api/status": status }, { Partitura: { ...P,
      desenharPartitura: (alvo, ex, op) => (desenhos.push(op.atual), { moverCursor() {} }),
      desenharTeoria: (alvo, ex, op) => (desenhos.push(op.atual), { moverCursor() {} }) } });
    a.eval(`st.ex = ${JSON.stringify({ ...EX.leitura, modo, perguntas: [] })}; st.fase = "pronto";`);
    a.$("#preparo").hidden = a.$("#contagem-grande").hidden = true;
    const passo = async s => { for (const k in status) delete status[k]; Object.assign(status, s); await a.eval("consultar()"); a.eval("animar()"); };
    const num = () => (a.$("#preparo").hidden ? null : +/>(\d)</.exec(a.$("#preparo").innerHTML)[1]);
    await a.eval('tocar("piano")');
    igual([num(), a.$("#contagem-grande").hidden, a.$(".faixa-tempo").hidden, a.eval("emRodada()")], [3, true, false, true], modo);
    const vistos = [];
    for (const s of [2.96, 2.4, 1.99, 1.01, 0.6, 0]) { await passo({ fase: "preparo", preparo_s: s }); vistos.push(num()); }
    igual(vistos, [3, 3, 2, 2, 1, 1], modo + ": 3, 2, 1");
    igual(desenhos, [undefined], modo + ": nada marcado na partitura antes da hora");
    a.eval('tocar("piano")');                                                     // Lá0 de novo no cronômetro: nada
    igual(a.pedidos.filter(p => p.rota === "/api/tocar").length, 1, modo + ": um pedido só");
    await passo({ fase: modo === "leitura" ? "contagem" : "tocando" });
    igual([num(), a.$("#contagem-grande").hidden], [null, modo !== "leitura"], modo + ": acabou o cronômetro");
    igual(desenhos, modo === "leitura" ? [undefined] : [undefined, 0], modo + ": 1ª nota/pergunta só agora");
    ok(!/Repouse/.test(a.$("#resultado").textContent), modo + ": a instrução da rodada voltou");
    // Parar no cronômetro: volta a "pronto" e solta os botões
    a.eval('st.fase = "pronto"'); await a.eval('tocar("piano")'); await passo({ fase: "pronto" });
    igual([num(), a.$("#tocar").disabled, a.eval("emRodada()")], [null, false, false], modo + ": Parar cancela");
  }
});

const CORES = Object.entries(P.COR).filter(([k]) => k !== "normal").map(([, v]) => v);
const pintada = svg => CORES.some(c => svg.includes(c)) || /class="(tocada|rotulo[^"]*|extra)"/.test(svg);

teste("rodada com clique: sem cursor, sem cor e sem bolinhas da contagem ao fim; a correção aparece só no fim", async () => {
  for (const nome of ["leitura", "ritmo", "escala_mj", "ode_trecho"]) {
    const ex = EX[nome];
    const marcas = ex.notas.map((n, i) => (i ? { status: "ok", classe: "bom", desvio_ms: 50 } : { status: "errada", tocada: "F#4" }));
    const resultado = { aprovado: false, notas: { certas: 1, total: 2, erradas: 1, faltando: 0, extras: 0 }, observacoes: [], marcas, extras: [], tocadas: [] };
    const r = await rodadaDeMentira(nome, { beats: [-3.9, -1.5, 0, 1.2, ex.duracao_b - 0.1, ex.duracao_b + 0.4], resultado });
    const d = await r.tocar();
    igual([d.cursor, d.batidas], [[], []], nome + ": cursor e bolinhas parados");
    igual(d.desenhos.length, 1, nome + ": desenhada uma vez só, no começo");
    ok(!pintada(d.desenhos[0]), nome + ": partitura preta durante a rodada");
    ok(pintada(r.reg.desenhos[r.reg.desenhos.length - 1]), nome + ": correção no fim");
  }
});

teste("Ouvir continua com cursor e bolinhas; metrônomo 'só visual' mantém só as bolinhas (são o clique)", async () => {
  const o = await rodadaDeMentira("leitura", { beats: [] });
  o.a.eval("redesenhar()");
  await o.a.eval("ouvir()");
  await o.passo({ fase: "ouvindo", beat: 1.5 });
  igual([o.ler().cursor, o.ler().batidas], [[1.5], [1.5]], "Ouvir");
  const v = await (await rodadaDeMentira("leitura", { click: "visual", beats: [0.5, 1.5] })).tocar();
  igual([v.cursor, v.batidas], [[], [0.5, 1.5]], "só visual");
});

teste("centralizar: no meio se couber; senão a partitura inteira aparece; nunca com a música andando", async () => {
  const a = carregarApp({ "/api/novo": { ex: EX.leitura }, "/api/tocar": { ok: true } });
  igual(a.eval("rolagemCentral(600, 700, 1000, 800)"), 400, "cabe: 200 px de sobra em cima e embaixo");
  igual(a.eval("rolagemCentral(600, 1000, 1500, 800)"), 708, "cartão comprido: o fim da partitura fica na tela");
  igual(a.eval("rolagemCentral(600, 700, 1700, 800)"), 692, "partitura maior que a tela: começa pelo topo dela");
  const rolou = a.eval(`var rolou = []; window.innerHeight = 800; window.scrollY = 0; window.scrollTo = (x, y) => rolou.push(y);
    $(".partitura-box").getBoundingClientRect = () => ({ top: 600, bottom: 1100 });
    $("#partitura").getBoundingClientRect = () => ({ top: 700, bottom: 1000, height: 300 });
    $("#aba-praticar").hidden = false; $("#modo").value = "leitura"; st.fase = "pronto"; rolou`);
  await a.eval("nova()"); igual([...rolou], [400], "partitura nova");
  await a.eval('tocar("tecla")'); igual([...rolou], [400, 400], "Espaço: antes da contagem");
  a.eval("st.ultimoBeat = 1.5; centralizar()"); igual(rolou.length, 2, "música andando: não rola");
});

// ---------------------------------------------------------------- barra de duração
const medida = (duracao, dur_tocada_b, valor_b) => ({ status: "ok", classe: "perfeito", desvio_ms: 1, duracao, dur_tocada_b, valor_b });
const barras = svg => [...svg.matchAll(/<g class="dur([^"]*)">(.*?)<\/g>/g)].map(m => {
  const r = [...m[2].matchAll(/<rect ([^>]*)\/>/g)].map(x => attrs(x[1]));
  return { classe: m[1].trim(), x: Number(r[0].x), y: Number(r[0].y), valor: Number(r[0].width), tocada: r[1] ? Number(r[1].width) : null,
    texto: (m[2].match(/class="dur-texto">([^<]*)</) || [])[1] || "", pct: (m[2].match(/class="dur-pct">([^<]*)</) || [])[1] || "" };
});
teste("barra de duração: certa discreta, curta e longa com número, não julgada sem erro, faltou sem barra tocada", () => {
  const ex = seq("4/4", 2, 1, 1, 1, 1, 2);
  const marcas = [medida("curta", 1.6, 2), medida("ok", 0.9, 1), medida("longa", 1.9, 1), medida(null, 0.2, 1), { status: "faltou" }, medida("ok", 2, 2)];
  const svg = desenharEx(ex, { marcas }), b = barras(svg);
  igual(b.map(x => [x.classe, x.texto]), [["ruim", "1,6 de 2 t"], ["", ""], ["ruim", "1,9 de 1 t"], ["sem-juizo", ""], ["faltou", ""], ["", ""]]);
  igual(b.map(x => x.pct), ["80%", "90%", "190%", "", "", "100%"], "% em cada nota julgada");
  ok(Math.abs(b[0].tocada / b[0].valor - 0.8) < 0.01, "proporção da curta");
  ok(b[2].tocada > b[2].valor, "longa passa do cinza");
  igual(b[4].tocada, null, "faltou: só o valor escrito");
});
teste("barra de duração: gravação antiga sem o dado abre sem barra, do mesmo tamanho de antes", () => {
  const ex = seq("4/4", 2, 1, 1), marcas = ex.notas.map(() => ({ status: "ok", desvio_ms: 1 }));
  igual(barras(desenharEx(ex, { marcas })).length, 0);
  igual(barras(desenhar("notas_triplas", { marcas: EX.notas_triplas.notas.map(() => medida("ok", 1, 1)) }).svg).length, 0, "Só notas");
  igual(barras(desenhar("escala_mj").svg).length, 0, "antes da correção");
});
teste("barras não se sobrepõem em pauta dupla com mãos juntas, nem com todas longas ou curtas", () => {
  for (const nome of ["escala_mj", "escala_mj_2oit", "cadencia_mj", "ode_trecho", "ritmo"]) for (const [tipo, f] of [["longa", 3], ["curta", 0.2]]) for (const largura of [640, 1000]) {
    const marcas = EX[nome].notas.map(n => medida(tipo, n.d * f, n.d)), { svg } = desenhar(nome, { marcas, largura });
    const b = barras(svg), porY = {};
    ok(b.length > 0, nome);
    b.forEach(x => (porY[x.y] = porY[x.y] || []).push(x));
    Object.values(porY).forEach(l => l.sort((p, q) => p.x - q.x).forEach((x, i) =>
      ok(!i || l[i - 1].x + Math.max(l[i - 1].valor, l[i - 1].tocada) <= x.x, `${nome} ${tipo} ${largura}: barras em cima uma da outra`)));
    const ys = Object.keys(porY).map(Number).sort((p, q) => p - q), pauta = linhasPauta(svg);
    ok(ys.every(y => pauta.every(l => l < y - 2 || l > y + 20 + 22)), `${nome} ${largura}: barra ou número em cima da pauta`);
    const outros = [...textos(svg, "rotulo"), ...textos(svg, "rotulo nome")].map(t => Number(t.y));
    ok(ys.every(y => outros.every(t => t <= y + 0.01 || t > y + 18)), `${nome} ${largura}: barra em cima de nome ou ms`);
    const tx = textos(svg, "dur-texto"), linhas = {};
    tx.forEach(t => (linhas[t.y] = linhas[t.y] || []).push(t));
    Object.values(linhas).forEach(l => l.sort((p, q) => p.x - q.x).forEach((t, i) =>
      ok(!i || Number(l[i - 1].x) + l[i - 1].t.length * 5.2 <= Number(t.x), `${nome} ${tipo} ${largura}: números em cima um do outro (${l[i - 1] && l[i - 1].t} | ${t.t})`)));
  }
});

// ---------------------------------------------------------------- contagem de entrada
const seq = (compasso, ...ds) => {              // ["1", "r.5"…] → notas em sequência (r = pausa)
  let b = 0; const notas = [];
  ds.forEach(d => { const pausa = String(d)[0] === "r", v = Number(String(d).replace("r", "")); if (!pausa) notas.push({ b, d: v, p: 60, nome: "C4" }); b += v; });
  return { compasso, notas, duracao_b: b, clave: "sol" };
};
const contar = ex => P.partesDaContagem(ex).map(p => p.t).join(" ");
teste("contagem: 'e' só com nota ou pausa no meio do tempo; 4/4, 3/4 e 2/4", () => {
  igual(contar(seq("4/4", .5, .5, 1, 2)), "1 e 2 e 3 e 4 e");
  igual(contar(seq("3/4", 1, .5, .5, 1)), "1 e 2 e 3 e");
  igual(contar(seq("2/4", 1.5, .5)), "1 e 2 e", "semínima pontuada + colcheia");
  igual(contar(seq("4/4", .5, "r.5", 1, 2)), "1 e 2 e 3 e 4 e", "pausa no meio do tempo");
  igual([contar(seq("4/4", 1, 1, 2)), contar(seq("3/4", 2, "r1")), contar(seq("2/4", 2))], ["1 2 3 4", "1 2 3", "1 2"], "sem colcheias");
  igual([contar(EX.escala_me), contar(EX.din_pf)], ["1 e 2 e 3 e 4 e", "1 2 3 4"], "escala em colcheias × pentacorde em semínimas");
  igual(P.partesDaContagem(seq("2/4", .5, .5, 1)).map(p => p.b), [0, .5, 1, 1.5], "'e' exatamente no meio de dois cliques");
  const anac = { ...seq("3/4", 1, 1, 1, 1), anacruse: 1 };
  igual([-5, -3, -2, -1].map(b => P.partesDaContagem(anac)[P.parteAcesa(P.partesDaContagem(anac), anac, b)].t), ["1", "3", "1", "2"], "com anacruse a música entra no 3");
});

teste("contagem na tela: acende no relógio do clique, nada aceso antes do 1, some quando a música começa", async () => {
  const status = {}, a = carregarApp({ "/api/tocar": { ok: true }, "/api/status": status });
  a.eval(`st.ex = ${JSON.stringify(EX.escala_me)}; st.fase = "pronto"; st.ex.bpm = 60;`);
  await a.eval('tocar("botao")');
  const alvo = a.$("#contagem-grande");
  ok(!alvo.hidden && /class="num">1<.*class="e">e<.*class="num">4<.*class="e">e</.test(alvo.innerHTML), "compasso inteiro em linha");
  alvo.children = Array.from({ length: 8 }, a.elemento);
  const aceso = async beat => {
    Object.assign(status, { fase: "tocando", beat, contagem_b: 4 });
    await a.eval("consultar()"); a.eval("animar()");
    return alvo.hidden ? "sumiu" : alvo.children.map((e, i) => (e.classList.contains("ligada") ? i : "")).join("");
  };
  const vistos = [];
  for (const b of [-4.4, -4, -3.51, -3.5, -3, -0.5, -0.01, 0, 1.5]) vistos.push(await aceso(b));
  igual(vistos, ["", "0", "0", "1", "2", "7", "7", "sumiu", "sumiu"]);
});

teste("contagem: a preferência antiga de 2 compassos é ignorada e sai do navegador", async () => {
  const guardado = { "piano-prefs": JSON.stringify({ contagem: "2", bpm: "72" }) };
  const a = carregarApp({ "/api/tocar": { ok: true }, "/api/novo": { ex: EX.leitura } },
    { localStorage: { getItem: k => guardado[k] ?? null, setItem: (k, v) => (guardado[k] = v) } });
  a.eval(`carregarPrefs(); $("#modo").value = "leitura"; st.ex = ${JSON.stringify(EX.leitura)}; st.fase = "pronto";`);
  igual(a.$("#bpm").value, "72", "as outras preferências continuam");
  await a.eval("nova()"); await a.eval('tocar("botao")');
  const corpos = a.pedidos.filter(p => ["/api/novo", "/api/tocar"].includes(p.rota)).map(p => p.corpo);
  ok(corpos.length === 2 && corpos.every(c => !("contagem" in c)), "nada de contagem no pedido: " + JSON.stringify(corpos));
  ok(!("contagem" in JSON.parse(guardado["piano-prefs"])), "a preferência antiga some no próximo salvar");
  ok(!/id="contagem"/.test(fs.readFileSync(path.join(__dirname, "index.html"), "utf8")), "sem o seletor");
});

teste("partitura que não cabe na altura é reduzida inteira (até 60%); a que cabe não muda", () => {
  const ex = EX.escala_mj_2oit, op = { modo: ex.modo, largura: 700 };
  const altura = o => desenhar("escala_mj_2oit", o).d.altura * (o.tela || o.largura) / o.largura;
  const cheia = altura(op);
  igual(P.caberNaAltura(ex, op, cheia + 1), { largura: 700, tela: 700 }, "cabe: igual");
  igual(P.caberNaAltura(ex, op, Infinity), { largura: 700, tela: 700 }, "sem limite: igual");
  const alvo = cheia * 0.6, r = { ...op, ...P.caberNaAltura(ex, op, alvo) };
  ok(r.largura > 700 && altura(r) <= alvo, `coube: ${Math.round(altura(r))} em ${Math.round(alvo)}`);
  const { svg } = desenhar("escala_mj_2oit", r);
  ok(svg.includes('width="700"'), "mesma largura na tela");
  igual(cabecas(svg).length, ex.notas.length, "nenhuma nota perdida");
  igual(P.caberNaAltura(ex, op, 10).largura, 700 / 0.6, "nunca menor que 60%");
});

// ---------------------------------------------------------------- execução
(async () => {
  let falhas = 0;
  for (const [nome, fn] of testes) {
    try { await fn(); console.log("ok    " + nome); } catch (e) { falhas++; console.log("FALHA " + nome + "\n   " + e.message); }
  }
  console.log(`\n${testes.length - falhas}/${testes.length} testes do desenho e da página passaram.`);
  process.exit(falhas ? 1 : 0);
})();
