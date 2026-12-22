"use strict";
const $ = s => document.querySelector(s);
const P = window.Partitura;

const st = {
  info: null, ex: null, desenho: null, fase: "ocioso", poll: null,
  ultimoBeat: null, ultimoT: 0, spb: 1, prog: "", modo: "leitura",
  plano: null, planos: [], aulas: [],
};
// conversa com o professor (painel à direita; ver o fim do arquivo)
const cv = { seq: 0, pendente: null, lembretes: [], teclas: {}, ativas: true, somPendente: false, naoLidas: 0 };

// ----------------------------------------------------------------- API
async function api(caminho, corpo) {
  const op = corpo === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) };
  const r = await fetch(caminho, op);
  const j = await r.json().catch(() => ({ erro: "resposta inválida" }));
  if (!r.ok || j.erro) throw Object.assign(new Error(j.erro || r.statusText), { dados: j });
  return j;
}
function aviso(msg, erro = false, ms = 4000) {
  const a = $("#aviso");
  a.textContent = msg; a.className = "aviso" + (erro ? " erro" : ""); a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => (a.hidden = true), ms);
}

// ----------------------------------------------------------------- preferências
const CAMPOS = ["modo", "faixa", "de", "ate", "acidentes", "juntas", "nivel", "saltos", "compasso", "compassos", "n", "bpm", "click",
  "t_tipo", "t_tom", "t_modo", "t_maos", "t_oitavas", "t_figura", "t_art", "t_din", "t_mov", "t_prog", "t_estilo", "p_nome", "p_comp",
  "q_passo", "q_intervalo", "q_triade", "q_escala", "q_qual", "q_inv", "q_n"];
const valor = e => (e.type === "checkbox" ? e.checked : e.value);
const ACORDES = ["cadencia", "inversoes", "triades"];
function salvarPrefs() {
  const o = {}; CAMPOS.forEach(c => (o[c] = valor($("#" + c))));
  localStorage.setItem("piano-prefs", JSON.stringify(o));
}
function carregarPrefs() {
  try {
    const o = JSON.parse(localStorage.getItem("piano-prefs") || "{}");
    CAMPOS.forEach(c => {
      const e = $("#" + c);
      if (o[c] === undefined || !e) return;
      if (e.type === "checkbox") e.checked = !!o[c]; else e.value = o[c];
    });
  } catch (e) { /* nada */ }
}
function ajustarCampos() {
  const m = $("#modo").value;
  st.modo = m;
  const acordes = ACORDES.includes($("#t_tipo").value);
  const mostra = (sel, cond) => document.querySelectorAll(sel).forEach(e => e.classList.toggle("escondido", !cond));
  mostra(".so-leitura", m === "leitura" || m === "notas");
  mostra(".so-gerado", m === "leitura" || m === "ritmo");
  mostra(".so-tempo", m !== "notas" && m !== "teoria");
  mostra(".so-teoria", m === "teoria");
  mostra(".so-sem-tempo", m === "notas");
  mostra(".so-tecnica, .so-peca", false);
  mostra(".so-tecnica", m === "tecnica");
  mostra(".so-peca", m === "peca");
  if (m === "tecnica") { mostra(".so-escala", !acordes); mostra(".so-acordes", acordes); }
}

// ----------------------------------------------------------------- início
// ----------------------------------------------------------------- tempo
function mmss(seg) { seg = Math.max(0, Math.round(seg || 0)); return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}`; }
function minutos(seg) { if (seg === null || seg === undefined) return "–"; return seg >= 60 ? `${Math.round(seg / 60)} min` : `${Math.round(seg)} s`; }
function textoEstimativa(e) {
  if (!e) return "";
  if (e.fixado_pelo_professor) return `~${minutos(e.total_s)} (definido pelo professor)`;
  const p = e.partes_s;
  return `~${minutos(e.total_s)} — tocar ${minutos(p.tocar_s)} · ler ${minutos(p.ler_s)} · ver resultados ${minutos(p.resultado_s)}` +
    (e.amostras >= 2 ? ` · ajustado ao seu ritmo (×${e.fator}, ${e.amostras} etapas medidas)` : " · ainda sem medidas suas para ajustar");
}
function atualizarRelogio() {
  const el = document.getElementById("plano-relogio");
  if (!st.plano || !el) return;
  if (st.plano.esperando_aluno) { el.textContent = `⏱ começa no Espaço · ~${minutos(st.plano.estimado_s)}`; return; }
  const dec = st.plano.decorrido_s + (performance.now() - st.planoT) / 1000;
  el.textContent = `⏱ ${mmss(dec)} de ~${minutos(st.plano.estimado_s)}`;
  el.classList.toggle("passou", dec > st.plano.estimado_s);
}
setInterval(atualizarRelogio, 1000);

// ----------------------------------------------------------------- aulas e planos
function preencherAulas(sel, atual, livre) {
  const d = new Date(), hoje = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  const ops = st.aulas.slice();
  if (atual && !ops.includes(atual)) ops.push(atual);  // marcada numa aula que não está na lista: mostra assim mesmo
  sel.innerHTML = `<option value="">${livre ? "sem aula" : "— sem aula —"}</option>` +
    ops.map(a => `<option value="${esc(a)}">${esc(a)}${a.endsWith(" - " + hoje) ? " (hoje)" : ""}</option>`).join("");
  sel.value = atual || "";
}
async function carregarPlanos(selecionar) {
  const sel = $("#plano-sel");
  const antes = selecionar || sel.value;               // relê sem perder o plano que o aluno estava olhando
  try {
    const r = await api("/api/planos");
    st.planos = r.planos || [];
    if (r.carimbo) st.carimbo = r.carimbo;
  } catch (e) { st.planos = []; }
  if (!st.planos.length) { sel.innerHTML = `<option value="">— nenhum plano do professor ainda —</option>`; $("#plano-comecar").disabled = true; return; }
  sel.innerHTML = st.planos.map(p => {
    const est = p.erro ? "⚠ com erro" : p.aprovado_alguma_vez ? "✓ já aprovado" : p.execucoes ? `✗ ${p.execucoes}× sem aprovar` : "novo";
    return `<option value="${esc(p.id)}">${esc(p.titulo)}${p.aula ? " · aula " + p.aula : ""} — ${est}</option>`;
  }).join("");
  if (antes && st.planos.some(p => p.id === antes)) sel.value = antes;
  $("#plano-comecar").disabled = !!st.plano;
  mostrarInfoPlano();
}
function mostrarInfoPlano() {
  const p = st.planos.find(x => x.id === $("#plano-sel").value);
  const box = $("#plano-info");
  if (!p || st.plano) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = p.erro ? `Plano com erro: ${esc(p.erro)}` :
    `${p.comentario ? `<div><b>Professor:</b> ${esc(p.comentario)}</div>` : ""}
     ${p.retorno ? `<div class="retorno">${esc(p.retorno)}</div>` : ""}
     <div><b>Etapas:</b> ${p.etapas.map(esc).join(" → ")}</div>
     <div><b>Tempo estimado:</b> ${esc(textoEstimativa(p.estimativa))}</div>
     <div><b>Para aprovar:</b><ul>${p.aceite.map(a => `<li>${esc(a)}</li>`).join("")}</ul></div>
     ${p.ultima ? `<div class="plano-meta">Última vez: ${(p.ultima.quando || "").replace("T", " ").slice(0, 16)} — ${p.ultima.aprovado ? "aprovada" : "não aprovada"}${p.ultima.status === "interrompida" ? " (interrompida)" : ""}${p.ultima.duracao_s ? ` · durou ${minutos(p.ultima.duracao_s)}` : ""}</div>` : ""}`;
}
async function comecarPlano() {
  const id = $("#plano-sel").value; if (!id) return;
  if (tocandoAgora()) return;
  try {
    const r = await api("/api/plano/iniciar", { id });
    mostrarPlano(r.plano);
    limparResultado();
    mostrarSessao({ rodadas: [], resumo: null });
    await nova();
  } catch (e) { aviso(e.message, true, 8000); }
}
async function abandonarPlano() {
  if (!confirm("Abandonar a sessão? Ela fica salva como interrompida (não aprovada).")) return;
  try {
    const r = await api("/api/plano/abandonar", {});
    mostrarPlano(null);
    if (r.plano_fim) mostrarFimPlano(r.plano_fim);
    carregarPlanos();
  } catch (e) { aviso(e.message, true); }
}
function bolinhas(et) {
  const feitas = et.rodadas.map(ok => `<span class="${ok ? "s" : "n"}">●</span>`).join("");
  const faltam = Math.max(0, (et.ate_aprovar ? 0 : et.alvo) - et.feitas);
  return feitas + `<span class="p">${"○".repeat(faltam)}</span>`;
}
function mostrarPlano(pl) {
  st.plano = pl || null;
  st.planoT = performance.now();
  const ativo = !!pl;
  $("#plano-painel").hidden = !ativo;
  $("#controles").hidden = ativo;
  $("#planos-barra").querySelectorAll("#plano-sel, #plano-comecar").forEach(e => (e.disabled = ativo || !st.planos.length));
  $("#fim-sessao").hidden = ativo;
  $("#nova").hidden = ativo;
  document.querySelector(".sessao").hidden = ativo;                    // no plano a partitura vem do professor: sem pular
  mostrarInfoPlano();
  if (!ativo) return;
  $("#plano-titulo").textContent = pl.titulo;
  $("#plano-meta").innerHTML = [pl.aula ? "aula " + pl.aula : "sem aula", pl.habilidade, `etapa ${Math.min(pl.atual + 1, pl.etapas.length)} de ${pl.etapas.length}`].filter(Boolean).map(esc).join(" · ") +
    ` · <span class="relogio" id="plano-relogio"></span>`;
  atualizarRelogio();
  $("#plano-retorno").textContent = pl.retorno || "";
  $("#plano-comentario").textContent = pl.comentario || "";
  $("#plano-etapas").innerHTML = pl.etapas.map((et, k) => {
    const cls = k === pl.atual ? "atual" : et.concluida ? (et.passou ? "passou" : "falhou") : "";
    let meta = et.ate_aprovar ? `${et.aprovadas}/${et.min_aprovadas} aprovadas (máx. ${et.alvo})` : `${et.aprovadas} aprovadas · precisa ${et.min_aprovadas} de ${et.alvo}`;
    if (et.andamento) meta = `♩ ${et.andamento.bpm} → alvo ${et.andamento.alvo} · ${et.aprovadas}/${et.min_aprovadas} aprovadas no alvo (máx. ${et.alvo} rodadas)`;
    const tempo = et.concluida ? `levou ${minutos(et.duracao_s)} (est. ~${minutos(et.estimado_s)})` : `~${minutos(et.estimado_s)}`;
    return `<li class="${cls}"><b>${k + 1}. ${esc(et.titulo)}</b>${et.concluida ? (et.passou ? " ✓" : " ✗") : ""}<div class="plano-meta">${meta}</div><div class="plano-meta">${tempo}</div><div class="bolinhas">${bolinhas(et)}</div></li>`;
  }).join("");
  const at = pl.etapas[pl.atual];
  $("#plano-etapa-coment").textContent = at && at.comentario ? at.comentario : "";
}
function mostrarFimPlano(fim) {
  const v = fim.veredito;
  const box = $("#resultado");
  box.className = "resultado";
  box.innerHTML = `<div class="final ${v.aprovado ? "ok" : "nao"}"><h3>${v.aprovado ? "✓ Sessão APROVADA" : "✗ Sessão REPROVADA"}</h3>
    <div>${esc(fim.titulo)}${fim.aula ? ` <span class="tag-aula">aula ${fim.aula}</span>` : ""}</div>
    ${fim.conduta_texto ? `<div class="conduta-res ${fim.conduta.respeitada ? "ok" : "nao"}">Conduta: ${esc(fim.conduta_texto)}</div>` : ""}
    <div class="plano-meta">⏱ durou ${mmss(fim.duracao_s)} · estimado ~${minutos(fim.estimado_s)}</div>
    <ul>${fim.etapas.map(e => `<li>${e.passou ? "✓" : "✗"} ${esc(e.titulo)}: ${e.aprovadas}/${e.feitas} aprovadas (mínimo ${e.min_aprovadas})${e.duracao_s != null ? ` · ${minutos(e.duracao_s)}` : ""}</li>`).join("")}</ul>
    ${v.motivos.length ? `<div><b>Por quê:</b> ${v.motivos.map(esc).join("; ")}</div>` : ""}
    </div><div class="arq">${esc(fim.arquivo || "nada gravado")}</div>` + box.innerHTML;
  const avisar = fim.professor_aguardando ? "O professor já recebeu o resultado." : "Diga \"pronto\" ao professor.";
  aviso((v.aprovado ? "Sessão aprovada! " : "Sessão não aprovada. ") + avisar, !v.aprovado, 8000);
}

async function iniciar() {
  try {
    st.info = await api("/api/info");
  } catch (e) { aviso("Servidor não respondeu: " + e.message, true, 10000); return; }
  const fx = $("#faixa");
  const NOMES = { "sol-basica": "Clave de Sol básica", "sol-ampla": "Clave de Sol ampla", "fa-basica": "Clave de Fá básica",
    "fa-ampla": "Clave de Fá ampla", "central": "Ao redor do Dó central", "dupla-basica": "Pauta dupla básica", "dupla-ampla": "Pauta dupla ampla" };
  Object.entries(st.info.faixas).forEach(([k, v]) => fx.add(new Option(`${NOMES[k] || k} (${v[1]}–${v[2]})`, k)));
  const nv = $("#nivel");
  Object.entries(st.info.niveis).forEach(([k, v]) => nv.add(new Option(`${k} · ${v}`, k)));
  $("#click").value = st.info.click_padrao === "nenhum" ? "som" : st.info.click_padrao;
  await carregarPecas();
  carregarPrefs();
  ajustarCampos();
  mostrarPiano();
  mostrarSessao(st.info.sessao);
  desenharLegenda();
  st.aulas = st.info.aulas || [];
  preencherAulas($("#aula"), st.info.aula, true);
  await carregarPlanos(st.info.plano && st.info.plano.id);
  st.carimbo = st.info.planos_carimbo;
  st.profPedido = st.info.professor_pedido;
  mostrarPlano(st.info.plano);
  if (st.info.ex) mostrarEstado(st.info);   // recarregou a página: mostra o que estava na tela
  const avisoIni = $("#aviso-inicial");     // `web --aula --plano`: o aviso do carregamento sai quando o plano aparece
  if (avisoIni) avisoIni.remove();
}
function mostrarEstado(info) {
  st.ex = info.ex; st.fase = info.fase;
  $("#modo").value = st.ex.modo; ajustarCampos(); desenharLegenda();
  $("#titulo-ex").textContent = st.ex.titulo;
  mostrarDicas(st.ex);
  montarBatidas();
  $("#tocar").disabled = false; travarOuvir();
  $("#tocar").innerHTML = 'Tocar <kbd>Espaço</kbd>';
  const r = info.resultado;
  if (r && !r.erro) { redesenhar({ marcas: r.marcas, extras: r.extras, tocadas: r.tocadas }); mostrarResultado($("#resultado"), r, st.ex.modo); }
  else { limparResultado(); redesenhar(); }
  if (tocandoAgora()) { st.spb = 60 / st.ex.bpm; st.visual = $("#click").value === "visual"; st.contagemB = Infinity; if (comTempo(st.ex)) montarContagem(); marcarRodada(); st.poll = setInterval(consultar, 45); requestAnimationFrame(animar); }
  else centralizar();
}

// ----------------------------------------------------------------- professor → página (sem F5)
const tocandoAgora = () => ["preparo", "contagem", "tocando", "avaliando"].includes(st.fase);
const emRodada = () => st.ocupado || st.ouvindo || st.fase === "ouvindo" || tocandoAgora();
async function sinaisDoProfessor(a) {
  if (emRodada()) return;                      // nunca mexe na tela no meio de uma rodada: fica para o próximo ciclo
  if (a.professor_pedido !== undefined && st.profPedido !== undefined && a.professor_pedido !== st.profPedido) {
    st.profPedido = a.professor_pedido;
    let info;
    try { info = await api("/api/info"); } catch (e) { return; }
    await carregarPlanos(info.plano && info.plano.id);
    mostrarPlano(info.plano);
    mostrarSessao({ rodadas: [], resumo: null });
    if (info.ex) mostrarEstado(info);
    if (info.plano) aviso(`O professor abriu: ${info.plano.titulo}. Aperte Espaço para começar.`, false, 10000);
    return;
  }
  if (a.planos_carimbo && st.carimbo !== undefined && a.planos_carimbo !== st.carimbo) {
    const n = st.planos.length;
    await carregarPlanos();
    if (st.planos.length > n && !st.plano) aviso("Plano novo do professor na lista.", false, 5000);
  }
}
function mostrarPiano() {
  const e = $("#piano");
  if (st.info.piano) { e.textContent = st.info.piano + (st.info.simulado ? " (teste)" : ""); e.className = "piano-status ok"; }
  else { e.textContent = "Piano não encontrado: " + (st.info.erro_piano || ""); e.className = "piano-status erro"; }
}
function desenharLegenda() {
  const C = P.COR;
  if (st.modo === "teoria") {
    $("#legenda").innerHTML = `<span>● azul = nota de partida</span><span>✓ certa de primeira</span><span>↻ certa depois de errar</span>`;
    return;
  }
  const itens = st.modo === "notas"
    ? [[C.atual, "nota da vez"], [C.perfeito, "acertou de primeira"], [C.corrigida, "acertou depois de errar"]]
    : [[C.perfeito, "no tempo (±40 ms)"], [C.bom, "±80 ms"], [C.ok, "±120 ms (menos nas notas rápidas)"], [C.fora, "fora do tempo"], [C.errada, "nota errada"], [C.faltou, "faltou · +0,5 t = nota certa fora do lugar (entrou ½ tempo depois)"]];
  $("#legenda").innerHTML = itens.map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join("") +
    (st.modo === "notas" ? "" : `<span>números embaixo = ms em relação ao clique: + entrou atrasado (depois do clique), − entrou adiantado (antes)</span><span>barra = valor da nota (cinza) e quanto você segurou (azul), com o % do valor; vermelha = curta ou longa demais</span>`) +
    (st.modo === "tecnica" || st.modo === "peca" ? `<span>números pequenos em cima (MD) / embaixo (ME) = dedos</span>` : "");
}

// ----------------------------------------------------------------- exercício
function comandoTecnica() {
  const v = id => $("#" + id).value;
  const tipo = v("t_tipo");
  if (ACORDES.includes(tipo)) {
    const modo = v("t_modo") === "maior" ? "maior" : "menor";
    let c = `acordes --tipo ${tipo} --tom ${v("t_tom")} --modo ${modo} --maos ${v("t_maos")}`;
    if (tipo === "cadencia") c += ` --progressao '${v("t_prog").replace(/'/g, "")}' --estilo ${v("t_estilo")}`;
    return c;
  }
  let c = `escala --tipo ${tipo} --tom ${v("t_tom")} --modo ${v("t_modo")} --maos ${v("t_maos")} --figura ${v("t_figura")}`;
  if (tipo !== "pentacorde") c += ` --oitavas ${v("t_oitavas")}`;
  if (v("t_art")) c += ` --articulacao ${v("t_art")}`;
  if (v("t_din")) c += ` --dinamica ${v("t_din")}`;
  if (v("t_maos") === "MJ" && v("t_mov") === "contrario") c += " --movimento contrario";
  return c;
}
function parametros() {
  const m = $("#modo").value;
  const tempo = { bpm: $("#bpm").value, click: $("#click").value };
  if (m === "tecnica") return { modo: m, comando: comandoTecnica(), ...tempo };
  if (m === "teoria") {
    const tipos = ["passo", "intervalo", "triade", "escala"].filter(t => $("#q_" + t).checked);
    return { modo: m, tipos: (tipos.length ? tipos : ["passo"]).join(","), qualidades: $("#q_qual").value,
             fundamental: !$("#q_inv").checked, n: $("#q_n").value };
  }
  if (m === "peca") {
    const o = { modo: m, nome: $("#p_nome").value, ...tempo };
    if ($("#p_comp").value.trim()) o.compassos = $("#p_comp").value.trim();
    if ($("#t_maos").value !== "MJ") o.so_mao = $("#t_maos").value;
    return o;
  }
  const o = {}; CAMPOS.filter(c => !/^[tpq]_/.test(c)).forEach(c => (o[c] = $("#" + c).value));
  if (!o.de) delete o.de; if (!o.ate) delete o.ate;
  return o;
}
async function carregarPecas() {
  try {
    const { pecas } = await api("/api/pecas");
    const sel = $("#p_nome");
    sel.innerHTML = pecas.filter(p => !p.erro).map(p => `<option value="${esc(p.nome)}">${esc(p.titulo)} (${p.compassos} c.)</option>`).join("");
  } catch (e) { /* sem peças */ }
}
async function nova() {
  if (st.ocupado || tocandoAgora()) return;
  st.ocupado = true;
  salvarPrefs();
  try {
    const r = await api("/api/novo", st.plano ? {} : parametros());
    if (r.plano) mostrarPlano(r.plano);
    if (r.sessao_fechada && r.sessao_fechada.arquivo) aviso("Sessão anterior salva (" + r.sessao_fechada.arquivo + ")");
    if (r.avisos && r.avisos.length) console.warn(r.avisos);
    st.ex = r.ex; st.fase = "pronto";
    $("#titulo-ex").textContent = r.ex.titulo;
    mostrarDicas(r.ex);
    limparResultado();
    redesenhar();
    montarBatidas();
    $("#tocar").disabled = false; travarOuvir();
    $("#tocar").focus({ preventScroll: true });
    centralizar();
  } catch (e) { aviso(e.message, true); }
  finally { st.ocupado = false; }
}
// conduta do exercício (conduta-exercicios.md): Ouvir bloqueado em primeira vista / a frio; a frio = uma tentativa
const conduta = () => (st.ex && st.ex.explicacao && st.ex.explicacao.conduta) || "ensino";
function travarOuvir() {
  const b = $("#ouvir"), e = st.ex && st.ex.explicacao;
  const bloq = !!(e && e.ouvir_bloqueado);
  b.disabled = !st.ex || st.ex.modo === "teoria" || bloq;
  b.title = bloq ? `${conduta() === "a_frio" ? "A frio" : "Primeira vista"}: sem Ouvir — quando o professor mede, não se ensaia (conduta-exercicios.md)`
    : "Toca o trecho no andamento do exercício (não conta como rodada)";
}
function mostrarExplicacao(ex) {
  // o que é o exercício + como fazer (antes da partitura); o texto vem do servidor (web.explicacao)
  const box = $("#explica-ex"), e = ex && ex.explicacao;
  box.hidden = !e;
  if (!e) { box.innerHTML = ""; return; }
  // lembretes (curtos, ficam visíveis até durante a rodada) · o que é · como fazer · teoria (recolhida)
  const fixos = (cv.lembretes || []).map(l => `<span class="chip-lembrete fixo" title="Lembrete do professor">💡 ${esc(l.texto)}</span>`);
  box.innerHTML = (e.selo ? `<div class="selo-conduta conduta-${esc(e.conduta)}">${esc(e.selo)}</div>` : "") +
    `<div class="lembretes-ex">${(e.lembretes || []).map(l => `<span class="chip-lembrete">💡 ${esc(l)}</span>`).join("")}${fixos.join("")}</div>` +
    `<details open><summary>🎯 O que é</summary>${esc(e.o_que)}</details>` +
    (e.passos && e.passos.length ? `<details open><summary>🪜 Como fazer</summary><ol>${e.passos.map(p => `<li>${esc(p)}</li>`).join("")}</ol></details>` : "") +
    (e.teoria ? `<details class="teoria-det"><summary>📖 Teoria <span class="sub">— clique para abrir</span></summary><div class="teoria-ex">${textoRico(e.teoria)}</div></details>` : "");
}
function mostrarDicas(ex) {
  mostrarExplicacao(ex);
  // o texto do terminal repete notas e dedos (a partitura já mostra): fica só o resto (articulação, dicas…)
  const linhas = (ex && ex.texto || []).map(t => String(t).trim()).filter(t => t && !/^(MD|ME) (notas|dedos):/.test(t));
  $("#dicas-ex").innerHTML = linhas.map(esc).join("<br>");
}
const comTempo = ex => !!ex && ex.modo !== "notas" && ex.modo !== "teoria";     // exercício com clique
function redesenhar(op = {}) {
  if (!st.ex) return;
  if (st.ex.modo === "teoria") {
    st.desenho = P.desenharTeoria($("#partitura"), st.ex, op);
    return;
  }
  const o = { modo: st.ex.modo, largura: Math.max(600, $("#partitura").clientWidth - 4), ...op };
  // antes e durante a rodada com clique a partitura cabe inteira na tela (nada rola enquanto ele toca); a
  // correção volta ao tamanho normal
  if (comTempo(st.ex) && !op.marcas) Object.assign(o, P.caberNaAltura(st.ex, o, alturaLivre()));
  st.desenho = P.desenharPartitura($("#partitura"), st.ex, o);
}
// Centraliza na janela o exercício (do título ao fim da partitura): a cada partitura nova, quando o professor abre um
// exercício, no Espaço (antes da contagem) e na correção. Nunca com a música andando. O aluno fica longe do mouse.
function rolagemCentral(topo, topoPartitura, fim, janela) {
  if (fim - topo <= janela - 16) return topo - (janela - (fim - topo)) / 2;       // cabe tudo: no meio
  return fim - topoPartitura <= janela - 16 ? fim - janela + 8 : topoPartitura - 8;   // senão, a partitura inteira manda
}
function centralizar() {
  if ($("#aba-praticar").hidden || !st.ex || st.ultimoBeat !== null) return;
  const b = $(".partitura-box").getBoundingClientRect(), p = $("#partitura").getBoundingClientRect();
  if (!b || !p || !p.height) return;
  const y = window.scrollY;
  window.scrollTo(0, Math.max(0, Math.round(rolagemCentral(b.top + y, p.top + y, p.bottom + y, window.innerHeight))));
}
// altura que sobra para a partitura com a caixa dela no topo da janela e o cartão recolhido (como fica na rodada)
function alturaLivre() {
  const a = $("#partitura").getBoundingClientRect(), b = $(".partitura-box").getBoundingClientRect();
  if (!a || !b) return Infinity;
  const cartao = [...document.querySelectorAll("#explica-ex details")].reduce((s, d) => s + d.getBoundingClientRect().height, 0);
  return window.innerHeight - (a.top - b.top - cartao) - 20;
}
function montarBatidas() {
  const b = $("#batidas");
  $(".faixa-tempo").hidden = !comTempo(st.ex);
  if (!comTempo(st.ex)) { b.innerHTML = ""; return; }
  const n = Math.round(P.temposPorCompasso(st.ex.compasso));
  b.classList.toggle("visual", $("#click").value === "visual");    // "só visual": as bolinhas são o clique
  b.innerHTML = Array.from({ length: n }, (_, i) => `<span class="${i === 0 ? "forte" : ""}"></span>`).join("");
}
function acenderBatida(beat) {
  const spans = $("#batidas").children;
  const n = spans.length; if (!n) return;
  const k = beat === null ? -1 : ((Math.floor(beat + 1e-6) % n) + n) % n;
  for (let i = 0; i < n; i++) spans[i].classList.toggle("ligada", i === k);
}

// Contagem de entrada: o compasso inteiro em linha ("1 e 2 e 3 e 4 e"), uma parte acesa de cada vez. `beat` vem da
// grade do clique (servidor): < 0 = contando; null = ainda não começou; ≥ 0 = a música começou e a contagem some.
function montarContagem() {
  st.partes = P.partesDaContagem(st.ex);
  $("#contagem-grande").innerHTML = st.partes.map(p => `<span class="${p.t === "e" ? "e" : "num"}">${p.t}</span>`).join("");
}
function mostrarContagem(beat, contando = beat === null || beat < 0) {
  $("#contagem-grande").hidden = !contando;
  $(".faixa-tempo").classList.toggle("contando", contando);
  if (!contando) return;
  const k = beat === null || beat < -st.contagemB - 1e-6 ? -1 : P.parteAcesa(st.partes, st.ex, beat);
  [...$("#contagem-grande").children].forEach((s, i) => s.classList.toggle("ligada", i === k));
}

// Cronômetro do Lá0: a mão sai da tecla mais grave e repousa no lugar antes de a rodada começar. Fica no lugar da
// contagem (a partitura não se mexe nem é coberta), também em "Só notas" e teoria, que não têm contagem.
function mostrarPreparo(s) {
  $("#preparo").hidden = s === null;
  $(".faixa-tempo").classList.toggle("contando", s !== null);
  if (s === null) return;
  $(".faixa-tempo").hidden = false;
  $("#preparo").innerHTML = `<span class="ligada">${Math.max(1, Math.ceil(s))}</span><small>repouse a mão no lugar…</small>`;
}

// ----------------------------------------------------------------- tocar
// via: "botao" (clique em Tocar), "tecla" (Espaço ou Enter) ou "piano" (Lá0: começa com o cronômetro). Com a aula
// gravando e o plano já terminado, o servidor recusa tecla e Lá0 ("Aguarde o próximo exercício do professor"); o
// botão continua valendo.
async function tocar(via) {
  if (st.plano && st.fase === "resultado") return nova();     // no plano, cada rodada é uma partitura nova
  if (st.ocupado || !st.ex || tocandoAgora()) return;
  st.ocupado = true;
  salvarPrefs();
  let preparo;
  try {
    preparo = (await api("/api/tocar", { click: $("#click").value, via })).preparo_s;
    if (st.plano && st.plano.esperando_aluno) {      // aberto pelo professor: o relógio começa agora
      st.plano.esperando_aluno = false; st.plano.decorrido_s = 0; st.planoT = performance.now();
    }
  } catch (e) { const espere = !!(e.dados && e.dados.aguarde); aviso(e.message, !espere, espere ? 7000 : 4000); return; }
  finally { st.ocupado = false; }
  const semTempo = !comTempo(st.ex);
  st.fase = preparo ? "preparo" : semTempo ? "tocando" : "contagem";
  st.ultimoBeat = null;
  limparResultado();
  montarBatidas();
  if (preparo) { mostrarPreparo(preparo); $("#resultado").textContent = "Repouse a mão no lugar. Já vai começar."; }
  else comecarNaTela();
  marcarRodada();
  redesenhar({ atual: semTempo && !preparo ? 0 : undefined });
  centralizar();
  $("#tocar").disabled = true; $("#nova").disabled = true; $("#ouvir").disabled = true; $("#parar").disabled = false;
  $("#tocar").innerHTML = 'Tocar <kbd>Espaço</kbd>';
  clearInterval(st.poll);
  st.poll = setInterval(consultar, 45);
  requestAnimationFrame(animar);
}
// a rodada começou (na hora ou no fim do cronômetro): contagem de entrada ou 1ª nota/pergunta
function comecarNaTela() {
  const semTempo = !comTempo(st.ex);
  st.prog = "";
  st.visual = !semTempo && $("#click").value === "visual";
  st.contagemB = Infinity;
  st.spb = 60 / st.ex.bpm;
  if (!semTempo) { montarContagem(); mostrarContagem(null); }
  $("#resultado").textContent = st.ex.modo === "notas" ? "Toque a nota azul. Errou? Tente de novo até acertar."
    : st.ex.modo === "teoria" ? "Leia a pergunta e responda tocando. Errou? A pergunta fica até acertar."
    : "Ouça a contagem e toque no tempo.";
}
async function ouvir() {
  if (st.ex && st.ex.modo === "teoria") { aviso("Na teoria não tem Ouvir: seria ouvir a resposta."); return; }
  if (st.ocupado || !st.ex || st.fase === "ouvindo" || tocandoAgora()) return;
  st.ocupado = true;
  try { await api("/api/ouvir", { click: $("#click").value }); }
  catch (e) { aviso(e.message, true); return; }
  finally { st.ocupado = false; }
  st.ouvindo = true; st.faseAntes = st.fase; st.fase = "ouvindo"; st.ultimoBeat = null;
  st.spb = 60 / st.ex.bpm;
  ["#tocar", "#nova", "#ouvir"].forEach(x => ($(x).disabled = true)); $("#parar").disabled = false;
  clearInterval(st.poll); st.poll = setInterval(consultar, 45); requestAnimationFrame(animar);
}
async function parar() { try { await api("/api/parar", {}); } catch (e) { /* nada */ } }

async function consultar() {
  let s;
  try { s = await api("/api/status"); } catch (e) { return; }
  if (st.ouvindo) {
    if (s.fase === "ouvindo") {
      if (s.beat !== undefined) { st.ultimoBeat = s.beat; st.ultimoT = performance.now(); }
      return;
    }
    clearInterval(st.poll); st.poll = null; st.ouvindo = false; st.ultimoBeat = null;
    st.fase = st.faseAntes || "pronto";
    acenderBatida(null); if (st.desenho) st.desenho.moverCursor(null);
    $("#tocar").disabled = false; $("#nova").disabled = false; travarOuvir(); $("#parar").disabled = true;
    return;
  }
  const antes = st.fase;
  st.fase = s.fase;
  if (s.fase === "preparo") { mostrarPreparo(s.preparo_s); return; }
  if (antes === "preparo") {
    mostrarPreparo(null);
    if (tocandoAgora()) { comecarNaTela(); if (!comTempo(st.ex)) redesenhar({ atual: 0 }); }
  }
  if (s.contagem_b != null) st.contagemB = s.contagem_b;
  if (s.beat !== undefined) { st.ultimoBeat = s.beat; st.ultimoT = performance.now(); }
  if (s.prog) {
    const chave = JSON.stringify(s.prog);
    if (chave !== st.prog) { st.prog = chave; redesenhar({ marcas: s.prog.marcas, atual: s.prog.idx, grupo: s.prog.grupo, ultimo: s.prog.ultimo }); }
  }
  if (s.fase === "avaliando") $("#resultado").textContent = "Avaliando…";
  if (s.fase === "pronto" || s.fase === "ocioso") {      // o professor trocou uma rodada avulsa ainda sem notas
    clearInterval(st.poll); st.poll = null; st.ultimoBeat = null;
    mostrarContagem(null, false); acenderBatida(null); limparResultado();
    $("#tocar").disabled = false; $("#nova").disabled = false; travarOuvir(); $("#parar").disabled = true;
    return;
  }
  if (s.fase === "resultado" || s.fase === "erro") {
    clearInterval(st.poll); st.poll = null;
    st.ultimoBeat = null;
    mostrarContagem(null, false);
    acenderBatida(null);
    $("#tocar").disabled = false; $("#nova").disabled = false; travarOuvir(); $("#parar").disabled = true;
    if (s.fase === "erro") { aviso("Erro: " + (s.resultado && s.resultado.erro), true, 10000); return; }
    const r = s.resultado;
    redesenhar({ marcas: r.marcas, extras: r.extras, tocadas: r.tocadas });
    mostrarResultado($("#resultado"), r, st.ex.modo);
    if (["a_frio", "primeira_vista"].includes(conduta()) && !r.plano) $("#tocar").disabled = true;   // sem "de novo"
    if (r.plano_fim) {
      mostrarPlano(null);
      mostrarFimPlano(r.plano_fim);
      st.fase = "pronto";
      carregarPlanos().then(centralizar);       // a lista de planos volta para cima da partitura e a empurra
    } else if (r.plano) {
      mostrarPlano(r.plano);    // traz decorrido_s atualizado do servidor
      $("#tocar").innerHTML = 'Próxima rodada <kbd>Espaço</kbd>';
    } else mostrarSessao(s.sessao);
    document.querySelectorAll("#explica-ex details").forEach(d => (d.open = false));   // já leu: abre espaço para a correção
    centralizar();
  }
}

function animar() {
  if (!st.poll) { if (st.desenho) st.desenho.moverCursor(null); return; }
  if (st.ultimoBeat !== null && (st.ex.modo !== "notas" || st.ouvindo)) {
    const b = st.ultimoBeat + (performance.now() - st.ultimoT) / 1000 / st.spb;
    if (!st.ouvindo) mostrarContagem(b);
    // Rodada valendo: a partitura fica parada e limpa, e o tempo vem só do som do clique (pedido do aluno,
    // 2026-12-19: ele seguia a tela em vez de contar). O cursor e as bolinhas andam só no Ouvir; no metrônomo
    // "só visual" as bolinhas são o clique e continuam.
    if (st.ouvindo) st.desenho.moverCursor(b >= 0 && b <= (st.ex.duracao_b || 0) + 0.25 ? b : null);
    if (st.ouvindo || st.visual) acenderBatida(b);
  }
  requestAnimationFrame(animar);
}

// ----------------------------------------------------------------- resultado
function limparResultado() { const r = $("#resultado"); r.className = "resultado vazio"; r.textContent = "O resultado aparece aqui."; }
function esc(t) { return String(t ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;"); }
// a meta que valeu nesta rodada ("alvo ≤ 1.3 s"), do critério que o servidor julgou; critério tirado = sem meta
function meta(r, nome, sinal, un) {
  const c = (r.criterios || {})[nome], v = c && typeof c === "object" ? c.alvo : c;
  return v === null || v === undefined ? "" : `alvo ${sinal} ${v}${un}`;
}
const entre = t => (t ? ` (${t})` : "");
function mostrarResultado(alvo, r, modo) {
  alvo.className = "resultado";
  let nums;
  if (modo === "teoria") {
    const n = r.notas || {};
    nums = `<div><b>${r.acerto_pct}%</b><small>certas de primeira${entre(meta(r, "acerto_min_pct", "≥", "%"))}</small></div>
            <div><b>${r.tempo_medio_s ?? "–"} s</b><small>para responder${entre(meta(r, "tempo_medio_max_s", "≤", " s"))}</small></div>
            ${n.total != null ? `<div><b>${n.erradas}</b><small>pergunta(s) com erro</small></div>` : ""}`;
  } else if (modo === "notas") {
    nums = `<div><b>${r.acerto_pct}%</b><small>acertou de primeira${entre(meta(r, "acerto_min_pct", "≥", "%"))}</small></div>
            <div><b>${r.tempo_medio_s ?? "–"} s</b><small>por nota${entre(meta(r, "tempo_medio_max_s", "≤", " s"))}</small></div>`;
  } else {
    const n = r.notas;
    nums = `<div><b>${n.certas}/${n.total}</b><small>notas certas</small></div>
            <div><b>${r.pct_bom ?? "–"}%</b><small>no tempo${entre(["±80 ms", meta(r, "pct_bom_min", "≥", "%")].filter(Boolean).join(", "))}</small></div>
            <div><b>${r.desvio_medio_ms ?? "–"} ms</b><small>desvio médio do clique</small></div>
            <div><b>${n.erradas + n.faltando + n.extras}</b><small>erradas · faltando · a mais</small></div>
            ${durBox(r)}`;
  }
  if (r.tecnica && (modo === "tecnica" || modo === "peca")) {
    const n = r.notas, t = r.tecnica;
    nums = `<div><b>${n.certas}/${n.total}</b><small>notas certas</small></div>
            <div><b>${n.erradas + n.faltando + n.extras}</b><small>erradas · faltando · a mais</small></div>
            <div><b>${r.desvio_medio_ms ?? "–"} ms</b><small>desvio médio${t.desvio_max_ms != null ? ` (máx. ${t.desvio_max_ms})` : ""}</small></div>
            <div><b>♩ ${t.bpm_real ?? "–"}</b><small>alvo ${t.bpm_alvo ?? "–"}${t.hesitacoes ? ` · ${t.hesitacoes} parada(s)` : ""}</small></div>
            ${durBox(r)}`;
  }
  const umaSo = r.conduta && ["a_frio", "primeira_vista"].includes(r.conduta.tipo);
  alvo.innerHTML = `<div class="veredito ${r.aprovado ? "ok" : "nao"}">${r.aprovado ? "✓ Passou" : umaSo ? "✗ Não passou" : "✗ De novo"}</div>
    ${r.conduta_texto ? `<div class="conduta-res ${r.conduta.respeitada ? "ok" : "nao"}">Conduta: ${esc(r.conduta_texto)}</div>` : ""}
    <div class="nums">${nums}</div>${r.tecnica && (modo === "tecnica" || modo === "peca") ? blocoTecnica(r.tecnica) : ""}
    ${r.observacoes && r.observacoes.length ? `<ul>${r.observacoes.slice(0, 5).map(o => `<li>${esc(o)}</li>`).join("")}</ul>` : ""}
    <div class="arq">${esc(r.arquivo || "")}</div>`;
}
function durBox(r) {
  const d = r.duracao;
  if (!d) return "";
  const ruins = [d.curtas ? `${d.curtas} curta(s)` : "", d.longas ? `${d.longas} longa(s)` : ""].filter(Boolean).join(" · ");
  return `<div><b>${d.pct_ok}%</b><small>durações certas${entre(meta(r, "duracao_min_pct", "≥", "%"))}${ruins ? " · " + ruins : ""}</small></div>`;
}
function blocoTecnica(t) {
  const itens = [];
  if (t.maos) {
    const d = t.maos.md_menos_me_ms;
    const quem = Math.abs(d) < 8 ? "mãos juntas" : d > 0 ? `MD atrasa ${Math.round(d)} ms` : `ME atrasa ${Math.round(-d)} ms`;
    itens.push(`Mãos juntas: assincronia ${t.maos.assincronia_media_ms} ms (${quem})`);
  }
  if (t.acordes) itens.push(`Acordes: notas espalhadas ${t.acordes.espalhamento_medio_ms} ms em média`);
  const art = t.articulacao || {};
  if (art.legato) itens.push(`Legato: ${art.legato.pct_ok}% das notas ligadas`);
  if (art.staccato) itens.push(`Staccato: ${art.staccato.pct_ok}% das notas curtas`);
  if (t.dinamica && t.dinamica.cv_pct != null) {
    let s = `Volume: média ${t.dinamica.vel_media}, irregularidade ${t.dinamica.cv_pct}%`;
    if (t.dinamica.vel_media_MD != null && t.dinamica.vel_media_ME != null) s += ` · MD ${t.dinamica.vel_media_MD} × ME ${t.dinamica.vel_media_ME}`;
    itens.push(s);
  }
  ((t.dinamica || {}).checagens || []).filter(c => c.ok !== undefined).forEach(c =>
    itens.push(`${c.ok ? "✓" : "✗"} ${c.tipo}${c.mao ? " " + c.mao : ""}: ${c.comparado_com ? `diferença ${c.diferenca} de velocity` : `média ${c.vel_media}`}`));
  const susp = ((t.dedilhado || {}).passagens || []).filter(p => p.suspeita);
  if (susp.length) itens.push("Passagem do polegar: " + susp.map(p => `${p.mao} ${p.nota} (c. ${p.comp}) ${p.atraso_ms > 0 ? "+" : ""}${Math.round(p.atraso_ms)} ms`).join("; "));
  const crit = (t.criterios || []).map(c => `<li class="${c.ok ? "sim" : "nao"}">${c.ok ? "✓" : "✗"} ${esc(c.desc)} <small>[${esc(c.valor ?? "não medido")}]</small></li>`).join("");
  return `${itens.length ? `<ul class="tec">${itens.map(i => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}
    ${crit ? `<details class="criterios"><summary>Critérios (${(t.criterios || []).filter(c => c.ok).length}/${(t.criterios || []).length})</summary><ul>${crit}</ul></details>` : ""}`;
}
function mostrarSessao(s) {
  if (!s) return;
  const lista = $("#sessao-rodadas");
  const teo = st.ex && st.ex.modo === "teoria", un = teo ? "pergunta" : "nota";
  lista.innerHTML = (s.rodadas || []).map(r => `<li><span class="${r.aprovado ? "sim" : "nao"}">${r.aprovado ? "✓" : "✗"}</span>
    ${r.notas_certas}/${r.notas_total} ${teo ? "de primeira" : "notas"}${r.pct_bom !== null && r.pct_bom !== undefined ? ` · ${r.pct_bom}% no tempo` : ""}${r.duracao_pct != null ? ` · ${r.duracao_pct}% durações` : ""}${r.tempo_medio_s ? ` · ${r.tempo_medio_s} s/${un}` : ""}</li>`).join("");
  const z = s.resumo;
  $("#sessao-resumo").innerHTML = z
    ? `<b>${z.aprovadas}/${z.rodadas}</b> rodadas aprovadas · ${z.pct_notas_certas}% ${teo ? "certas de primeira" : "notas certas"}` +
      (z.desvio_medio_ms !== null ? ` · desvio ${z.desvio_medio_ms} ms` : "") +
      `<br>Sessão aprovada com ≥ 80% das rodadas (mín. 4): <span class="${z.aprovado ? "sim" : "nao"}">${z.aprovado ? "sim" : "ainda não"}</span>`
    : "Nenhuma rodada ainda.";
}
async function fimSessao() {
  try {
    const r = await api("/api/sessao/fim", {});
    if (r.arquivo) aviso("Sessão salva: " + r.arquivo, false, 6000); else aviso("Nada para salvar ainda.");
    mostrarSessao({ rodadas: [], resumo: null });
  } catch (e) { aviso(e.message, true); }
}

// ----------------------------------------------------------------- sessões salvas
const NOME_MODO = { leitura: "Leitura (notas + ritmo)", notas: "Só notas", ritmo: "Só ritmo", tecnica: "Técnica", peca: "Peça", teoria: "Teoria no piano" };
async function carregarSessoes() {
  const alvo = $("#lista-sessoes");
  alvo.textContent = "Carregando…";
  try {
    const { sessoes } = await api("/api/sessoes");
    if (!sessoes.length) { alvo.textContent = "Nenhuma sessão salva ainda."; return; }
    alvo.innerHTML = sessoes.map(s => (s.modo === "plano" ? cartaoPlano(s) : cartaoLivre(s))).join("");
    alvo.querySelectorAll("select.aula-sel").forEach(sel => {
      preencherAulas(sel, sel.dataset.aula, false);
      sel.addEventListener("change", async () => {
        try { await api("/api/sessao/aula", { arquivo: sel.dataset.arq, aula: sel.value }); aviso(sel.value ? "Marcada na aula " + sel.value : "Aula desmarcada"); }
        catch (e) { aviso(e.message, true); }
      });
    });
    alvo.querySelectorAll("button[data-arq]").forEach(b => b.addEventListener("click", () => verGravacao(b.dataset.arq)));
  } catch (e) { alvo.textContent = "Erro: " + e.message; }
}
function botoesRodadas(rods) {
  return (rods || []).map((r, k) => r.arquivo ? `<button class="${r.aprovado ? "ok" : "nao"}" data-arq="${esc(r.arquivo)}">${k + 1} ${r.aprovado ? "✓" : "✗"}</button>` : "").join("");
}
function seletorAula(s) {
  return `<label class="plano-meta">aula <select class="aula-sel" data-arq="${esc(s.arquivo)}" data-aula="${esc(s.aula || "")}"></select></label>`;
}
function cartaoLivre(s, op = {}) {
  const z = s.resumo || {};
  const quando = (s.quando || "").replace("T", " ").slice(0, 16);
  const det = [s.nivel && s.modo !== "notas" ? `ritmo nível ${s.nivel}` : null, (s.faixa || []).join("–") || null,
               s.bpm && s.modo !== "notas" ? `♩=${s.bpm}` : null, s.origem === "web" ? "página" : "terminal"].filter(Boolean).join(" · ");
  return `<div class="cartao"><div class="cab"><b>${NOME_MODO[s.modo] || s.modo}${s.titulo ? ": " + esc(s.titulo) : ""}</b><span class="${z.aprovado ? "sim" : "nao"}">${z.aprovado ? "aprovada" : "não aprovada"}</span></div>
    <div class="meta">${quando} · ${det}${s.duracao_s ? ` · ⏱ ${minutos(s.duracao_s)}` : ""}</div>
    <div class="meta">${z.aprovadas ?? "?"}/${z.rodadas ?? "?"} rodadas · ${z.pct_notas_certas ?? "–"}% notas${z.desvio_medio_ms != null ? ` · desvio ${z.desvio_medio_ms} ms` : ""}${z.tempo_medio_s != null ? ` · ${z.tempo_medio_s} s/nota` : ""}</div>
    ${op.semAula ? "" : seletorAula(s)}
    ${s.comentario_professor ? `<div class="coment-prof">${esc(s.comentario_professor)}</div>` : ""}
    <div class="rod">${botoesRodadas(s.rodadas)}</div></div>`;
}
function cartaoPlano(s, op = {}) {
  const v = s.veredito || {};
  const quando = (s.quando || "").replace("T", " ").slice(0, 16);
  return `<div class="cartao"><div class="cab"><b>📋 ${esc(s.titulo || s.plano)}</b><span class="${v.aprovado ? "sim" : "nao"}">${v.aprovado ? "APROVADA" : "REPROVADA"}${s.status === "interrompida" ? " (interrompida)" : ""}</span></div>
    <div class="meta">${quando} · sessão do professor${s.habilidade ? " · " + esc(s.habilidade) : ""}${s.duracao_s ? ` · ⏱ ${minutos(s.duracao_s)}${s.estimado_s ? ` (est. ~${minutos(s.estimado_s)})` : ""}` : ""}</div>
    ${op.semAula ? "" : seletorAula(s)}
    ${(s.etapas || []).map(e => `<div class="etapa-linha">${e.veredito.passou ? "✓" : "✗"} <b>${esc(e.titulo)}</b> — ${e.veredito.aprovadas}/${e.veredito.feitas} (mín. ${e.veredito.min_aprovadas}) <span class="rod">${botoesRodadas(e.rodadas)}</span></div>`).join("")}
    ${v.motivos && v.motivos.length ? `<div class="meta">Por quê: ${v.motivos.map(esc).join("; ")}</div>` : ""}
    ${s.comentario_professor ? `<div class="coment-prof">${esc(s.comentario_professor)}</div>` : ""}</div>`;
}
async function verGravacao(arq) {
  try {
    const g = await api("/api/gravacao?arquivo=" + encodeURIComponent(arq));
    st.visorArq = arq;
    $("#visor-ouvir").disabled = false; $("#visor-comparar").disabled = false;
    $("#visor-titulo").textContent = `${g.ex.titulo} — ${(g.quando || "").replace("T", " ")}`;
    if (g.ex.modo === "teoria") st.visorDesenho = P.desenharTeoria($("#visor-partitura"), g.ex, { marcas: g.resultado.marcas });
    else st.visorDesenho = P.desenharPartitura($("#visor-partitura"), g.ex, { modo: g.ex.modo, marcas: g.resultado.marcas, extras: g.resultado.extras,
      tocadas: g.resultado.tocadas, largura: Math.max(600, $("#visor-partitura").clientWidth - 4) });
    mostrarResultado($("#visor-resultado"), g.resultado, g.ex.modo);
    if (st.compararA && st.compararA !== arq) {
      const a = st.compararA;
      compararModo(null);
      mostrarComparacao(await api(`/api/comparar?a=${encodeURIComponent(a)}&b=${encodeURIComponent(arq)}`));
    } else if (!st.compararA) $("#visor-comparacao").hidden = true;
  } catch (e) { aviso(e.message, true); }
}

// ----------------------------------------------------------------- comparar duas rodadas (Sessões salvas)
function compararModo(a) {
  st.compararA = a;
  $("#visor-comparar").textContent = a ? "✕ Cancelar comparação" : "⇄ Comparar com…";
  if (a) aviso("Agora clique na outra rodada (B = depois) na lista de sessões.");
}
function fmtComp(v, un) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "sim" : "não";
  return `${v}${un}`;
}
function mostrarComparacao(c) {
  const el = $("#visor-comparacao");
  const quando = q => (q || "?").replace("T", " ").slice(0, 19);
  const linhas = c.linhas.map(l => {
    const cls = l.melhor === "B" ? "melhor" : l.melhor === "A" ? "pior" : "igual";
    const tit = l.melhor === "B" ? "melhorou" : l.melhor === "A" ? "piorou" : (l.seta === "=" ? "igual (dentro da margem)" : "mudou (nem melhor nem pior)");
    const palavra = l.melhor === "B" ? "melhor" : l.melhor === "A" ? "pior" : (l.seta === "=" ? "igual" : "mudou");
    return `<tr class="${cls}"><td>${esc(l.medida)}</td><td>${esc(fmtComp(l.a, l.unidade))}</td><td>${esc(fmtComp(l.b, l.unidade))}</td><td title="${tit}"><span class="selo">${l.seta} ${palavra}</span></td></tr>`;
  }).join("");
  const cab = c.mesmo_exercicio || c.a.titulo === c.b.titulo
    ? `${esc(c.a.titulo)}<br>A = ${quando(c.a.quando)} → B = ${quando(c.b.quando)}`
    : `A: ${esc(c.a.titulo)} (${quando(c.a.quando)})<br>B: ${esc(c.b.titulo)} (${quando(c.b.quando)})`;
  el.innerHTML = `<div class="comp-cab"><b>Comparação (A antes → B depois)</b> — ${cab}</div>
    ${c.avisos.map(a => `<div class="comp-aviso">⚠ ${esc(a)}</div>`).join("")}
    <table><thead><tr><th>medida</th><th>A</th><th>B</th><th></th></tr></thead><tbody>${linhas}</tbody></table>
    <div class="comp-resumo"><span class="melhor">↑ melhorou: ${esc(c.melhorou.join(", ") || "nada além da margem")}</span><br>
    <span class="pior">↓ piorou: ${esc(c.piorou.join(", ") || "nada além da margem")}</span></div>`;
  el.hidden = false;
}

// ----------------------------------------------------------------- ouvir a gravação (Sessões salvas)
async function ouvirGravacao() {
  if (!st.visorArq) return;
  let r;
  try { r = await api("/api/ouvir_gravacao", { arquivo: st.visorArq, click: $("#click").value }); }
  catch (e) { aviso(e.message, true); return; }
  $("#visor-ouvir").disabled = true; $("#visor-parar").disabled = false;
  if (r.contagem) aviso(`Contagem de ${r.contagem} e a gravação, com o metrônomo de quando você tocou`);
  const ini = performance.now() + 400 + (r.pre_s || 0) * 1000;   // t=0 = 1ª nota; antes disso, a contagem
  let ultimoStatus = 0;
  const passo = async () => {
    const agora = performance.now();
    const seg = (agora - ini) / 1000;
    if (st.visorDesenho && r.b0 !== null && r.spb) st.visorDesenho.moverCursor(seg >= 0 ? r.b0 + seg / r.spb : null);
    if (agora - ultimoStatus > 300) {           // terminou ou foi parado?
      ultimoStatus = agora;
      try { const s = await api("/api/status"); if (s.fase !== "ouvindo" && seg > 0) return fim(); } catch (e) { return fim(); }
    }
    if (seg > r.dur_s + 1.5 + (r.clique ? 2 * (r.spb || 0) : 0)) return fim();
    requestAnimationFrame(passo);
  };
  const fim = () => {
    if (st.visorDesenho) st.visorDesenho.moverCursor(null);
    $("#visor-ouvir").disabled = false; $("#visor-parar").disabled = true;
  };
  requestAnimationFrame(passo);
}

// ----------------------------------------------------------------- aba Aulas (o que rolou em cada aula; só leitura)
const aulasSt = { carregada: false, atual: null, det: null };
const escA = t => esc(t).replace(/"/g, "&quot;");
function dataBR(iso) { const [a, m, d] = (iso || "").slice(0, 10).split("-"); return d ? `${d}/${m}/${a}` : ""; }
function horaDe(iso) { return (iso || "").slice(11, 16); }
function horaMais(iso, seg) {                      // hora do relógio = início da aula + seg
  if (seg === null || seg === undefined || !iso) return "";
  const t = new Date(iso.slice(0, 19)); t.setSeconds(t.getSeconds() + Math.round(seg));
  return `${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`;
}
function tituloHist(t) { return (t || "").replace(/^Aula de \d{4}-\d\d-\d\d\s*[—–-]\s*/, ""); }

async function carregarAulas(abrir) {
  const alvo = $("#lista-aulas");
  alvo.textContent = "Carregando…";
  try {
    const { aulas } = await api("/api/aulas");
    aulasSt.carregada = true;
    if (!aulas.length) { alvo.textContent = "Nenhuma aula gravada ainda."; return; }
    alvo.innerHTML = aulas.map(a => {
      const pct = a.exercicios ? Math.round(100 * a.exercicios_ok / a.exercicios) : 0;
      return `<button class="cartao-aula" data-arq="${escA(a.arquivo)}">
        <span class="n">${a.numero ? "Aula " + a.numero : esc(a.id)}</span>
        <span class="meta">${a.dia_semana} ${dataBR(a.inicio)} · ${horaDe(a.inicio)} · ${minutos(a.duracao_s)}${a.estado && a.estado !== "encerrada" ? " · " + esc(a.estado) : ""}</span>
        ${a.titulo ? `<span class="tit">${esc(tituloHist(a.titulo))}</span>` : ""}
        <span class="meta">${a.sessoes_ok}/${a.sessoes} sessões ✓ · ${a.exercicios_ok}/${a.exercicios} exercícios ✓ · ${a.notas} notas</span>
        <span class="barrinha" title="${pct}% dos exercícios aprovados"><span style="width:${pct}%"></span></span></button>`;
    }).join("");
    alvo.querySelectorAll(".cartao-aula").forEach(b => b.addEventListener("click", () => abrirAula(b.dataset.arq)));
    const ini = abrir || aulasSt.atual || aulas[0].arquivo;
    if (ini) abrirAula(ini);
  } catch (e) { alvo.textContent = "Erro: " + e.message; }
}

async function abrirAula(arq) {
  aulasSt.atual = arq;
  document.querySelectorAll(".cartao-aula").forEach(b => b.classList.toggle("ativa", b.dataset.arq === arq));
  history.replaceState(null, "", "#aula=" + encodeURIComponent(arq));
  const el = $("#aula-detalhe");
  $("#sessoes-layout").appendChild($("#visor"));     // tira o visor antes de redesenhar o detalhe
  el.innerHTML = `<div class="vazio-aula">Carregando…</div>`;
  let d;
  try { d = await api("/api/aulas/detalhe?arquivo=" + encodeURIComponent(arq)); }
  catch (e) { el.innerHTML = `<div class="vazio-aula">Erro: ${esc(e.message)}</div>`; return; }
  if (aulasSt.atual !== arq) return;
  aulasSt.det = d;
  const n = d.numeros;
  const tile = (v, rot) => `<div><b>${v}</b><small>${rot}</small></div>`;
  el.innerHTML = `
    <div class="aula-cab">
      <h2>${d.numero ? "Aula " + d.numero : esc(d.id || "Aula")}${d.estado && d.estado !== "encerrada" ? `<span class="estado">${esc(d.estado)}</span>` : ""}</h2>
      <div class="sub">${d.dia_semana} ${dataBR(d.inicio)} · ${horaDe(d.inicio)}–${d.fim ? horaDe(d.fim) : horaMais(d.inicio, d.duracao_s)}${d.id ? " · " + esc(d.id) : ""}</div>
      <div class="tiles">
        ${tile(minutos(d.duracao_s), "duração")}
        ${tile(`${n.sessoes_ok}/${n.sessoes}`, "sessões aprovadas")}
        ${tile(`${n.exercicios_ok}/${n.exercicios}`, "exercícios aprovados")}
        ${tile(n.notas, "notas tocadas")}
        ${n.extensao ? tile(`${esc(n.extensao[0])}–${esc(n.extensao[1])}`, "extensão") : ""}
        ${n.mensagens ? tile(n.mensagens, "mensagens") : ""}
      </div>
    </div>
    <div class="painel-aula"><h3>Linha do tempo</h3><div id="linha-tempo"></div>
      <div class="legenda-tempo"><span><i style="background:#e3f4e9;border:1px solid var(--verde)"></i>sessão aprovada</span>
        <span><i style="background:#fbe6e6;border:1px solid var(--vermelho)"></i>reprovada</span>
        <span><i style="background:#fdf1d4;border:1px solid var(--amarelo)"></i>interrompida</span>
        <span><i style="background:var(--verde)"></i><i style="background:var(--vermelho)"></i>exercício (clique abre)</span>
        <span><i style="background:#9fbfe6"></i>notas por minuto</span>
        <span><i style="background:var(--azul);border-radius:5px"></i><i style="background:var(--laranja);border-radius:5px"></i>mensagem professor / aluno</span></div>
    </div>
    <div class="visor-aula" id="visor-slot" hidden><button class="discreto visor-fechar" id="visor-fechar" title="Fechar">✕</button></div>
    ${d.historico ? `<details class="painel-aula" open><summary>Registro do professor <span class="fonte">${esc(d.historico_arquivo)}</span></summary><div class="md">${md(d.historico)}</div></details>`
                  : `<div class="painel-aula"><h3>Registro do professor</h3><div class="vazio-aula" style="padding:4px 0">Sem histórico escrito para este dia.</div></div>`}
    <details class="painel-aula" open><summary>Blocos (${d.sessoes.length} sessões)</summary>
      <div class="lista-sessoes blocos-aula">${d.sessoes.length ? d.sessoes.map((s, k) => `<div class="bloco-hora">${horaMais(d.inicio, s.t_ini ?? s.t_fim)}${s.t_ini != null && s.t_fim != null ? `–${horaMais(d.inicio, s.t_fim)} · ${minutos(s.t_fim - s.t_ini)}` : ""}</div>
        <div id="bloco-${k}">${s.modo === "plano" ? cartaoPlano(s, { semAula: true }) : cartaoLivre(s, { semAula: true })}</div>`).join("")
        : `<div class="vazio-aula" style="padding:4px 0">Nenhuma sessão marcada nesta aula.</div>`}</div></details>
    ${d.mensagens.length ? `<details class="painel-aula"><summary>Conversa (${d.mensagens.length} mensagens)</summary><div class="conversa-aula">${d.mensagens.map(m =>
        `<div class="m ${escA(m.de)}"><span class="h">${esc((m.hora || "").slice(0, 5))}</span><div class="txt"><b>${m.de === "aluno" ? "Você" : "Professor"}</b>${m.rotulo && m.rotulo !== "fala" && m.rotulo !== "resposta" ? ` <small>(${esc(m.rotulo)})</small>` : ""}: ${esc(m.texto)}${m.detalhe ? `<div class="det">${esc(m.detalhe)}</div>` : ""}</div></div>`).join("")}</div></details>` : ""}
    ${d.resumo ? `<details class="painel-aula"><summary>Resumo automático <span class="fonte">${esc(d.resumo_arquivo)}</span></summary><div class="md">${md(d.resumo)}</div></details>` : ""}`;
  desenharLinhaTempo($("#linha-tempo"), d);
  el.querySelectorAll(".blocos-aula button[data-arq]").forEach(b => b.addEventListener("click", () => abrirNoVisorDaAula(b.dataset.arq)));
  $("#visor-fechar").addEventListener("click", () => { $("#sessoes-layout").appendChild($("#visor")); $("#visor-slot").hidden = true; });
}

function abrirNoVisorDaAula(arq) {
  const slot = $("#visor-slot");
  if (!slot) return;
  slot.appendChild($("#visor"));
  slot.hidden = false;
  verGravacao(arq);
  slot.scrollIntoView({ behavior: "smooth", block: "start" });
}

function desenharLinhaTempo(alvo, d) {
  const L = Math.max(560, alvo.clientWidth || 900), esq = 6, dir = 6, W = L - esq - dir;
  const dur = Math.max(60, d.duracao_s || 60), x = t => esq + W * Math.min(1, Math.max(0, t / dur));
  const ySes = 4, hSes = 26, yEx = 38, yBar = 62, hBar = 54, yMsg = yBar + hBar + 10, yEixo = yMsg + 10, H = yEixo + 32;
  const p = [];
  // notas por minuto
  const npm = d.notas_por_minuto || [], max = Math.max(1, ...npm);
  npm.forEach((v, k) => {
    if (!v) return;
    const x0 = x(k * 60), x1 = x(Math.min(dur, (k + 1) * 60)), h = Math.max(1.5, hBar * v / max);
    p.push(`<rect class="barra" x="${x0 + 0.5}" y="${yBar + hBar - h}" width="${Math.max(1, x1 - x0 - 1)}" height="${h}"><title>min ${k}–${k + 1} (${horaMais(d.inicio, k * 60)}): ${v} notas</title></rect>`);
  });
  // sessões
  d.sessoes.forEach((s, k) => {
    const a = s.t_ini ?? s.t_fim, b = s.t_fim ?? s.t_ini;
    if (a === null || a === undefined) return;
    const x0 = x(a), w = Math.max(4, x(b) - x0), nome = s.titulo || NOME_MODO[s.modo] || s.modo || "sessão";
    const cabe = Math.floor((w - 8) / 6.2), rot = cabe >= 4 ? (nome.length > cabe ? nome.slice(0, cabe - 1) + "…" : nome) : "";
    p.push(`<g class="faixa ${escA(s.situacao)}" data-k="${k}"><rect x="${x0}" y="${ySes}" width="${w}" height="${hSes}" rx="4"></rect>
      ${rot ? `<text x="${x0 + 5}" y="${ySes + 17}">${esc(rot)}</text>` : ""}
      <title>${esc(nome)} — ${s.situacao} · ${horaMais(d.inicio, a)}–${horaMais(d.inicio, b)}</title></g>`);
  });
  // exercícios
  d.exercicios.forEach(e => {
    const cls = e.sem_fim ? "sem" : e.aprovado ? "ok" : "nao", t = e.t_fim ?? e.t_ini;
    p.push(`<rect class="tique ${cls}" ${e.arquivo ? `data-arq="${escA(e.arquivo)}"` : ""} x="${x(t) - 2}" y="${yEx}" width="4" height="16" rx="1.5">
      <title>${esc(e.rotulo || "exercício")} · ${esc((e.hora || "").slice(0, 5))} · ${e.sem_fim ? "sem fim (descartado/parado)" : e.aprovado ? "aprovado ✓" : "não aprovado ✗"}</title></rect>`);
  });
  // mensagens
  d.mensagens.forEach(m => p.push(`<circle class="msg ${escA(m.de)}" cx="${x(m.t)}" cy="${yMsg}" r="3.5"><title>${esc((m.hora || "").slice(0, 5))} ${m.de === "aluno" ? "você" : "professor"}: ${esc((m.texto || "").slice(0, 140))}</title></circle>`));
  // eixo
  p.push(`<line class="eixo" x1="${esq}" x2="${esq + W}" y1="${yEixo}" y2="${yEixo}"></line>`);
  const passo = dur > 3600 ? 10 : 5;
  for (let mnt = 0; mnt * 60 <= dur; mnt += passo) {
    const xx = x(mnt * 60), anc = mnt === 0 ? "start" : (mnt * 60 > dur - 90 ? "end" : "middle");
    p.push(`<line class="eixo" x1="${xx}" x2="${xx}" y1="${yEixo}" y2="${yEixo + 4}"></line><text x="${xx}" y="${yEixo + 15}" text-anchor="${anc}">${mnt} min</text><text x="${xx}" y="${yEixo + 28}" text-anchor="${anc}">${horaMais(d.inicio, mnt * 60)}</text>`);
  }
  alvo.innerHTML = `<svg class="linha-tempo" viewBox="0 0 ${L} ${H}" width="${L}" height="${H}">${p.join("")}</svg>`;
  alvo.querySelectorAll(".tique[data-arq]").forEach(r => r.addEventListener("click", () => abrirNoVisorDaAula(r.dataset.arq)));
  alvo.querySelectorAll(".faixa").forEach(g => g.addEventListener("click", () => {
    const c = $("#bloco-" + g.dataset.k);
    if (!c) return;
    c.closest("details").open = true;
    document.querySelectorAll(".blocos-aula .cartao.foco").forEach(x => x.classList.remove("foco"));
    const card = c.querySelector(".cartao"); if (card) card.classList.add("foco");
    c.scrollIntoView({ behavior: "smooth", block: "center" });
  }));
}

// markdown mínimo (títulos, listas, tabelas, citações, **negrito**, `código`) — o texto é escapado antes
function md(texto) {
  const inl = t => escA(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  const linhas = String(texto || "").replace(/\r/g, "").split("\n"), out = [];
  let i = 0;
  while (i < linhas.length) {
    const l = linhas[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { out.push(`<h${m[1].length}>${inl(m[2])}</h${m[1].length}>`); i++; continue; }
    if (l.trim().startsWith("|")) {
      const rows = [];
      while (i < linhas.length && linhas[i].trim().startsWith("|")) rows.push(linhas[i++].trim());
      const cel = r => r.replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());
      const sep = rows.length > 1 && /^\|?\s*:?-{2,}/.test(rows[1]);
      const cab = sep ? `<thead><tr>${cel(rows[0]).map(c => `<th>${inl(c)}</th>`).join("")}</tr></thead>` : "";
      const corpo = rows.slice(sep ? 2 : 0).map(r => `<tr>${cel(r).map(c => `<td>${inl(c)}</td>`).join("")}</tr>`).join("");
      out.push(`<table>${cab}<tbody>${corpo}</tbody></table>`);
      continue;
    }
    if (l.startsWith(">")) {
      const q = [];
      while (i < linhas.length && linhas[i].startsWith(">")) q.push(linhas[i++].replace(/^>\s?/, ""));
      out.push(`<blockquote>${q.map(inl).join("<br>")}</blockquote>`);
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {          // lista (aninha pelo recuo; linha recuada sem marcador continua o item)
      const pilha = [];
      let html = "";
      while (i < linhas.length && linhas[i].trim() && (/^\s*([-*]|\d+\.)\s+/.test(linhas[i]) || /^\s+\S/.test(linhas[i]))) {
        const li = linhas[i++], mm = li.match(/^(\s*)([-*]|\d+\.)\s+(.*)/);
        if (!mm) { html += " " + inl(li.trim()); continue; }
        const nivel = Math.floor(mm[1].length / 2), tag = /\d/.test(mm[2]) ? "ol" : "ul";
        while (pilha.length > nivel + 1 || (pilha.length === nivel + 1 && pilha[nivel] !== tag)) html += `</li></${pilha.pop()}>`;
        if (pilha.length === nivel + 1) html += "</li>";
        while (pilha.length < nivel + 1) { pilha.push(tag); html += `<${tag}>`; }
        html += `<li>${inl(mm[3])}`;
      }
      while (pilha.length) html += `</li></${pilha.pop()}>`;
      out.push(html);
      continue;
    }
    const par = [];
    while (i < linhas.length && linhas[i].trim() && !/^(#{1,4}\s|\||>|\s*([-*]|\d+\.)\s+)/.test(linhas[i])) par.push(linhas[i++]);
    out.push(`<p>${par.map(inl).join("<br>")}</p>`);
  }
  return out.join("\n");
}

// ----------------------------------------------------------------- eventos
document.querySelectorAll(".aba").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".aba").forEach(x => x.classList.toggle("ativa", x === b));
  $("#aba-praticar").hidden = b.dataset.aba !== "praticar";
  $("#aba-sessoes").hidden = b.dataset.aba !== "sessoes";
  $("#aba-aulas").hidden = b.dataset.aba !== "aulas";
  if (b.dataset.aba === "sessoes") { $("#sessoes-layout").appendChild($("#visor")); carregarSessoes(); }
  if (b.dataset.aba === "aulas" && !aulasSt.carregada) carregarAulas();
}));
$("#modo").addEventListener("change", () => { ajustarCampos(); desenharLegenda(); salvarPrefs(); });
$("#t_tipo").addEventListener("change", () => { ajustarCampos(); salvarPrefs(); });
$("#faixa").addEventListener("change", () => { $("#de").value = ""; $("#ate").value = ""; });
$("#nova").addEventListener("click", nova);
$("#tocar").addEventListener("click", () => tocar("botao"));
$("#parar").addEventListener("click", parar);
$("#ouvir").addEventListener("click", ouvir);
$("#fim-sessao").addEventListener("click", fimSessao);
$("#plano-sel").addEventListener("change", mostrarInfoPlano);
$("#plano-comecar").addEventListener("click", comecarPlano);
$("#plano-abandonar").addEventListener("click", abandonarPlano);
$("#aula").addEventListener("change", async () => {
  try { await api("/api/aula", { aula: $("#aula").value }); aviso($("#aula").value ? "Sessões livres serão marcadas na aula " + $("#aula").value : "Sessões livres sem aula"); }
  catch (e) { aviso(e.message, true); }
});
$("#recarregar").addEventListener("click", carregarSessoes);
$("#aulas-recarregar").addEventListener("click", () => carregarAulas(aulasSt.atual));
$("#visor-ouvir").addEventListener("click", ouvirGravacao);
$("#visor-comparar").addEventListener("click", () => compararModo(st.compararA ? null : st.visorArq));
$("#visor-parar").addEventListener("click", parar);
$("#sair").addEventListener("click", async () => {
  if (!confirm("Salvar a sessão e desligar a página?")) return;
  try { const r = await api("/api/sair", {}); document.body.innerHTML = `<main><h2>Página encerrada.</h2><p>${r.arquivo ? "Sessão salva em " + esc(r.arquivo) : "Nada novo para salvar."}</p><p>Para abrir de novo: <code>./piano web</code></p></main>`; }
  catch (e) { aviso(e.message, true); }
});
document.addEventListener("keydown", e => {
  if (e.target.matches("input, select") && e.key !== "Escape") return;
  if (e.target.matches("button") && (e.key === " " || e.key === "Enter")) e.target.blur();
  if (e.key === " " || e.key === "Enter") { e.preventDefault(); tocar("tecla"); }
  else if ((e.key === "n" || e.key === "N") && !st.plano) nova();
  else if (e.key === "Escape") parar();
  else if (e.key === "o" || e.key === "O") ouvir();
});
// tecla de comando do piano (padrão: a mais grave, Lá0) = Espaço com 3 s para repousar a mão antes de começar
async function ouvirTeclaDoPiano() {
  let seq = null;
  for (;;) {
    let r;
    try { r = await api(`/api/tecla?desde=${seq ?? 0}&espera=${seq === null ? 0 : 20}`); }
    catch (e) { await new Promise(ok => setTimeout(ok, 3000)); continue; }
    // pergunta do professor esperando resposta (ou nada para tocar): Lá0 = ✅ Pronto; senão = Espaço
    if (seq !== null && r.seq > seq) {
      if (cv.pendente || (!st.ex && !st.plano)) responder("pronto", null, "tecla");
      else if (!$("#aba-praticar").hidden) tocar("piano");
    }
    seq = r.seq;
  }
}
let redim;
window.addEventListener("resize", () => { clearTimeout(redim); redim = setTimeout(() => { if (st.fase === "pronto") redesenhar(); }, 200); });
iniciar().then(() => {
  ouvirConversa();
  if (st.info && st.info.tecla_comando) {
    ouvirTeclaDoPiano();
    $("#tocar").title = `Espaço, Enter ou a tecla ${st.info.tecla_comando} do piano`;
  }
  const h = decodeURIComponent(location.hash || "");
  if (h.startsWith("#aulas")) document.querySelector('.aba[data-aba="aulas"]').click();
  if (h.startsWith("#aula=")) { document.querySelector('.aba[data-aba="aulas"]').click(); abrirAula(h.slice(6)); }
  if (h.startsWith("#sessoes") || h.startsWith("#ver=") || h.startsWith("#comparar=")) document.querySelector('.aba[data-aba="sessoes"]').click();
  if (h.startsWith("#ver=")) verGravacao(h.slice(5));
  if (h.startsWith("#comparar=")) {                 // #comparar=<A>,<B>: abre B já comparado com A
    const [a, b] = decodeURIComponent(h.slice(10)).split(",");
    st.compararA = a; verGravacao(b);
  }
});

// ----------------------------------------------------------------- gravação da aula (selo no topo)
async function atualizarAula() {
  let a;
  try { a = await api("/api/aula"); } catch (e) { return; }
  const el = $("#aula-rec");
  if (!el) return;
  const partes = [];
  if (a.ativa) partes.push(`● Gravando a aula · ${mmss(a.aula.decorrido_s)} · ${a.aula.notas} notas`);
  if (a.terminal) partes.push(`⌨ Terminal usando o piano: ${a.terminal}`);
  el.textContent = partes.join("  ·  ");
  el.classList.toggle("escondido", !partes.length);
  el.classList.toggle("terminal", !!a.terminal);
  if (st.info) sinaisDoProfessor(a);
}
setInterval(atualizarAula, 2000);
atualizarAula();

// ----------------------------------------------------------------- conversa com o professor (painel à direita)
// O professor escreve com ./piano professor dizer; o aluno responde pelas teclas graves do piano, pelos botões
// ou digitando. Tudo fica no log gravacoes/AAAA-MM-DD/conversa-HHMM.jsonl (servidor).
const RESPOSTAS = [["pronto", "✅ Pronto"], ["nao_entendi", "❓ Não entendi"], ["de_novo", "🔁 Repete / explica"], ["pausa", "⏸ Pausa"]];
const ROTULO_TIPO = { fala: "", teoria: "teoria", dica: "dica", lembrete: "lembrete", feedback: "feedback" };

// texto do professor: escapa e aceita o mínimo — **negrito**, linhas "- item" e quebras de linha
function textoRico(t) {
  const linhas = esc(t).split(/\n/);
  let html = "", lista = false;
  for (const l of linhas) {
    const m = l.match(/^\s*[-•]\s+(.*)$/);
    if (m && !lista) { html += "<ul>"; lista = true; }
    if (!m && lista) { html += "</ul>"; lista = false; }
    html += m ? `<li>${m[1]}</li>` : (l.trim() ? l + "<br>" : "<br>");
  }
  if (lista) html += "</ul>";
  return html.replace(/(<br>)+$/, "").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}
function montarRapidas() {
  const porNome = Object.fromEntries(Object.entries(cv.teclas).map(([tecla, nome]) => [nome, tecla]));
  if (st.info && st.info.tecla_comando) porNome.pronto = st.info.tecla_comando;
  $("#prof-rapidas").innerHTML = RESPOSTAS.map(([nome, rot]) =>
    `<button data-resp="${nome}" class="${nome === "pronto" && cv.pendente ? "destaque" : ""}">${rot}` +
    (porNome[nome] && (cv.ativas || nome === "pronto") ? ` <kbd>${esc(porNome[nome])}</kbd>` : "") + "</button>").join("");
}
function mostrarMensagem(m, antiga = false) {
  const feed = $("#prof-feed");
  const vazio = feed.querySelector(".prof-vazio");
  if (vazio) vazio.remove();
  const el = document.createElement("div");
  const aluno = m.de === "aluno";
  el.className = `msg ${aluno ? "aluno" : esc(m.tipo)}` + (m.pergunta && cv.pendente === m.id ? " pergunta" : "") + (aluno || antiga ? "" : " nova");
  el.dataset.id = m.id;
  if (m.responde_a) { const q = feed.querySelector(`.msg[data-id="${m.responde_a}"]`); if (q) q.classList.remove("pergunta"); }
  const hora = (m.quando || "").slice(11, 16);
  const via = { tecla: " · pela tecla", botao: "", texto: "" }[m.via] || "";
  const cab = aluno ? `${hora} · você${via}` : `${hora}${ROTULO_TIPO[m.tipo] ? " · " + ROTULO_TIPO[m.tipo] : ""}${m.pergunta ? " · espera sua resposta" : ""}`;
  el.innerHTML = `<div class="h">${cab}</div>${aluno ? esc(m.texto) : textoRico(m.texto)}` +
    (m.detalhe ? `<details><summary>ver detalhe</summary>${textoRico(m.detalhe)}</details>` : "");
  feed.appendChild(el);
  feed.scrollTop = feed.scrollHeight;
  if (!aluno) setTimeout(() => el.classList.remove("nova"), 8000);
}
function sino() {
  if (localStorage.getItem("prof_sino") === "0") return;
  if (tocandoAgora()) { cv.somPendente = true; return; }       // nunca por cima do clique: toca quando a rodada acabar
  try {
    const ctx = sino.ctx || (sino.ctx = new (window.AudioContext || window.webkitAudioContext)());
    [[880, 0], [1320, 0.12]].forEach(([f, t0]) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.type = "sine";
      g.gain.setValueAtTime(0.0001, ctx.currentTime + t0);
      g.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t0 + 0.35);
      o.connect(g).connect(ctx.destination); o.start(ctx.currentTime + t0); o.stop(ctx.currentTime + t0 + 0.4);
    });
  } catch (e) { /* sem áudio */ }
}
async function responder(resposta, texto, via = "botao") {
  try { await api("/api/conversa/responder", { resposta, texto, via }); }
  catch (e) { aviso("Não consegui mandar ao professor: " + e.message, true); }
}
function aplicarConversa(r) {
  const lembAntes = JSON.stringify(cv.lembretes);
  let novaDoProf = false;
  if (r.pendente) cv.pendente = r.pendente;                 // a pergunta nova já sai com contorno
  for (const m of r.mensagens || []) {
    mostrarMensagem(m);
    if (m.de === "professor") novaDoProf = true;
  }
  cv.seq = r.seq; cv.pendente = r.pendente; cv.lembretes = r.lembretes || []; cv.teclas = r.teclas || {}; cv.ativas = r.teclas_ativas !== false;
  $("#prof-estado").textContent = cv.pendente ? "esperando sua resposta" : "";
  montarRapidas();
  if (JSON.stringify(cv.lembretes) !== lembAntes && st.ex) mostrarExplicacao(st.ex);
  if (novaDoProf) {
    sino();
    if ($(".com-professor").classList.contains("recolhido")) { cv.naoLidas++; $("#prof-badge").textContent = cv.naoLidas; }
  }
}
async function ouvirConversa() {
  let primeira = true;
  for (;;) {
    let r;
    try { r = await api(`/api/conversa?desde=${cv.seq}&espera=${primeira ? 0 : 20}`); }
    catch (e) { await new Promise(ok => setTimeout(ok, 3000)); continue; }
    if (primeira) { cv.pendente = r.pendente; (r.mensagens || []).forEach(m => mostrarMensagem(m, true)); r.mensagens = []; primeira = false; }
    aplicarConversa(r);
  }
}
$("#prof-rapidas").addEventListener("click", e => {
  const b = e.target.closest("button[data-resp]");
  if (b) { responder(b.dataset.resp); b.blur(); }
});
$("#prof-form").addEventListener("submit", e => {
  e.preventDefault();
  const t = $("#prof-texto").value.trim();
  if (!t) return;
  responder(null, t, "texto");
  $("#prof-texto").value = ""; $("#prof-texto").blur();
});
function atualizarSino() { $("#prof-sino").classList.toggle("prof-sino-off", localStorage.getItem("prof_sino") === "0"); }
$("#prof-sino").addEventListener("click", () => {
  localStorage.setItem("prof_sino", localStorage.getItem("prof_sino") === "0" ? "1" : "0"); atualizarSino();
  if (localStorage.getItem("prof_sino") !== "0") sino();
});
function recolherProfessor(sim) {
  $(".com-professor").classList.toggle("recolhido", sim); $("#prof-abrir").hidden = !sim;
  localStorage.setItem("prof_recolhido", sim ? "1" : "0");
  if (!sim) { cv.naoLidas = 0; $("#prof-badge").textContent = ""; }
  if (st.fase === "pronto") redesenhar();
}
$("#prof-recolher").addEventListener("click", () => recolherProfessor(true));
$("#prof-abrir").addEventListener("click", () => recolherProfessor(false));
if (localStorage.getItem("prof_recolhido") === "1") recolherProfessor(true);
atualizarSino(); montarRapidas();
// durante a rodada: o cartão recolhe (fica selo + lembretes) e o sino espera
function marcarRodada() { document.body.classList.toggle("em-rodada", tocandoAgora()); }
setInterval(() => {
  marcarRodada();
  if (!tocandoAgora() && cv.somPendente) { cv.somPendente = false; sino(); }
}, 250);
