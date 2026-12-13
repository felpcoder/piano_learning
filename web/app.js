"use strict";
const $ = s => document.querySelector(s);
const P = window.Partitura;

const st = {
  info: null, ex: null, desenho: null, fase: "ocioso", poll: null,
  ultimoBeat: null, ultimoT: 0, spb: 1, prog: "", modo: "leitura",
  plano: null, planos: [], aulas: [],
};

// ----------------------------------------------------------------- API
async function api(caminho, corpo) {
  const op = corpo === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) };
  const r = await fetch(caminho, op);
  const j = await r.json().catch(() => ({ erro: "resposta inválida" }));
  if (!r.ok || j.erro) throw new Error(j.erro || r.statusText);
  return j;
}
function aviso(msg, erro = false, ms = 4000) {
  const a = $("#aviso");
  a.textContent = msg; a.className = "aviso" + (erro ? " erro" : ""); a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => (a.hidden = true), ms);
}

// ----------------------------------------------------------------- preferências
const CAMPOS = ["modo", "faixa", "de", "ate", "acidentes", "nivel", "saltos", "compasso", "compassos", "n", "bpm", "click", "contagem",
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
  const hoje = new Date().toISOString().slice(0, 10);
  sel.innerHTML = `<option value="">${livre ? "sem aula" : "— sem aula —"}</option>` +
    st.aulas.map(a => `<option value="${a}">${a}${a === hoje ? " (hoje)" : ""}</option>`).join("");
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
  if (["contagem", "tocando", "avaliando"].includes(st.fase)) return;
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
  $("#contagem").value = String(st.info.contagem_padrao || 1);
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
}
function mostrarEstado(info) {
  st.ex = info.ex; st.fase = info.fase;
  $("#modo").value = st.ex.modo; ajustarCampos(); desenharLegenda();
  $("#titulo-ex").textContent = st.ex.titulo;
  mostrarDicas(st.ex);
  montarBatidas();
  $("#tocar").disabled = false; $("#ouvir").disabled = st.ex.modo === "teoria";
  $("#tocar").innerHTML = 'Tocar <kbd>Espaço</kbd>';
  const r = info.resultado;
  if (r && !r.erro) { redesenhar({ marcas: r.marcas, extras: r.extras, tocadas: r.tocadas }); mostrarResultado($("#resultado"), r, st.ex.modo); }
  else { limparResultado(); redesenhar(); }
  if (["contagem", "tocando", "avaliando"].includes(st.fase)) { st.spb = 60 / st.ex.bpm; st.poll = setInterval(consultar, 45); requestAnimationFrame(animar); }
}

// ----------------------------------------------------------------- professor → página (sem F5)
const emRodada = () => st.ocupado || st.ouvindo || ["contagem", "tocando", "avaliando", "ouvindo"].includes(st.fase);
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
    : [[C.perfeito, "no tempo (±40 ms)"], [C.bom, "±80 ms"], [C.ok, "±120 ms"], [C.fora, "fora do tempo"], [C.errada, "nota errada"], [C.faltou, "faltou"]];
  $("#legenda").innerHTML = itens.map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join("") +
    (st.modo === "notas" ? "" : `<span>números embaixo = ms em relação ao clique (+ atrasado, − adiantado)</span>`) +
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
  const tempo = { bpm: $("#bpm").value, click: $("#click").value, contagem: $("#contagem").value };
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
  if (st.ocupado || ["contagem", "tocando", "avaliando"].includes(st.fase)) return;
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
    $("#tocar").disabled = false; $("#ouvir").disabled = r.ex.modo === "teoria";
    $("#tocar").focus();
  } catch (e) { aviso(e.message, true); }
  finally { st.ocupado = false; }
}
function mostrarDicas(ex) {
  // o texto do terminal repete notas e dedos (a partitura já mostra): fica só o resto (articulação, dicas…)
  const linhas = (ex && ex.texto || []).map(t => String(t).trim()).filter(t => t && !/^(MD|ME) (notas|dedos):/.test(t));
  $("#dicas-ex").innerHTML = linhas.map(esc).join("<br>");
}
function redesenhar(op = {}) {
  if (!st.ex) return;
  if (st.ex.modo === "teoria") {
    st.desenho = P.desenharTeoria($("#partitura"), st.ex, op);
    return;
  }
  st.desenho = P.desenharPartitura($("#partitura"), st.ex, { modo: st.ex.modo, largura: Math.max(600, $("#partitura").clientWidth - 4), ...op });
}
function montarBatidas() {
  const b = $("#batidas");
  if (!st.ex || st.ex.modo === "notas" || st.ex.modo === "teoria") { b.innerHTML = ""; return; }
  const n = Math.round(P.temposPorCompasso(st.ex.compasso));
  b.innerHTML = Array.from({ length: n }, (_, i) => `<span class="${i === 0 ? "forte" : ""}"></span>`).join("");
}
function acenderBatida(beat) {
  const spans = $("#batidas").children;
  const n = spans.length; if (!n) return;
  const k = beat === null ? -1 : ((Math.floor(beat + 1e-6) % n) + n) % n;
  for (let i = 0; i < n; i++) spans[i].classList.toggle("ligada", i === k);
}

// ----------------------------------------------------------------- tocar
async function tocar() {
  if (st.plano && st.fase === "resultado") return nova();     // no plano, cada rodada é uma partitura nova
  if (st.ocupado || !st.ex || ["contagem", "tocando", "avaliando"].includes(st.fase)) return;
  st.ocupado = true;
  salvarPrefs();
  try {
    await api("/api/tocar", { click: $("#click").value, contagem: $("#contagem").value });
    if (st.plano && st.plano.esperando_aluno) {      // aberto pelo professor: o relógio começa agora
      st.plano.esperando_aluno = false; st.plano.decorrido_s = 0; st.planoT = performance.now();
    }
  } catch (e) { aviso(e.message, true); return; }
  finally { st.ocupado = false; }
  const semTempo = st.ex.modo === "notas" || st.ex.modo === "teoria";
  st.fase = semTempo ? "tocando" : "contagem";
  st.prog = ""; st.ultimoBeat = null;
  limparResultado();
  redesenhar({ atual: semTempo ? 0 : undefined });
  $("#tocar").disabled = true; $("#nova").disabled = true; $("#ouvir").disabled = true; $("#parar").disabled = false;
  $("#tocar").innerHTML = 'Tocar <kbd>Espaço</kbd>';
  $("#resultado").textContent = st.ex.modo === "notas" ? "Toque a nota azul. Errou? Tente de novo até acertar."
    : st.ex.modo === "teoria" ? "Leia a pergunta e responda tocando. Errou? A pergunta fica até acertar."
    : "Ouça a contagem e toque no tempo.";
  st.spb = 60 / st.ex.bpm;
  clearInterval(st.poll);
  st.poll = setInterval(consultar, 45);
  requestAnimationFrame(animar);
}
async function ouvir() {
  if (st.ex && st.ex.modo === "teoria") { aviso("Na teoria não tem Ouvir: seria ouvir a resposta."); return; }
  if (st.ocupado || !st.ex || ["contagem", "tocando", "avaliando", "ouvindo"].includes(st.fase)) return;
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
    $("#tocar").disabled = false; $("#nova").disabled = false; $("#ouvir").disabled = !!(st.ex && st.ex.modo === "teoria"); $("#parar").disabled = true;
    return;
  }
  st.fase = s.fase;
  if (s.beat !== undefined) { st.ultimoBeat = s.beat; st.ultimoT = performance.now(); }
  if (s.tocadas && st.desenho && st.ex.modo !== "notas" && st.ex.modo !== "teoria") st.desenho.aoVivo(s.tocadas);
  if (s.prog) {
    const chave = JSON.stringify(s.prog);
    if (chave !== st.prog) { st.prog = chave; redesenhar({ marcas: s.prog.marcas, atual: s.prog.idx, ultimo: s.prog.ultimo }); }
  }
  if (s.fase === "avaliando") $("#resultado").textContent = "Avaliando…";
  if (s.fase === "resultado" || s.fase === "erro") {
    clearInterval(st.poll); st.poll = null;
    st.ultimoBeat = null;
    $("#contagem-grande").textContent = "";
    acenderBatida(null);
    $("#tocar").disabled = false; $("#nova").disabled = false; $("#ouvir").disabled = !!(st.ex && st.ex.modo === "teoria"); $("#parar").disabled = true;
    if (s.fase === "erro") { aviso("Erro: " + (s.resultado && s.resultado.erro), true, 10000); return; }
    const r = s.resultado;
    redesenhar({ marcas: r.marcas, extras: r.extras, tocadas: r.tocadas });
    mostrarResultado($("#resultado"), r, st.ex.modo);
    if (r.plano_fim) {
      mostrarPlano(null);
      mostrarFimPlano(r.plano_fim);
      st.fase = "pronto";
      carregarPlanos();
    } else if (r.plano) {
      mostrarPlano(r.plano);    // traz decorrido_s atualizado do servidor
      $("#tocar").innerHTML = 'Próxima rodada <kbd>Espaço</kbd>';
    } else mostrarSessao(s.sessao);
  }
}

function animar() {
  if (!st.poll) { if (st.desenho) st.desenho.moverCursor(null); return; }
  if (st.ultimoBeat !== null && (st.ex.modo !== "notas" || st.ouvindo)) {
    const b = st.ultimoBeat + (performance.now() - st.ultimoT) / 1000 / st.spb;
    const bpc = P.temposPorCompasso(st.ex.compasso);
    if (b < 0) {
      const n = Math.round(bpc);
      const k = ((Math.floor(b + 1e-6) % n) + n) % n + 1;
      $("#contagem-grande").textContent = k;
      st.desenho.moverCursor(null);
    } else {
      $("#contagem-grande").textContent = "";
      st.desenho.moverCursor(b <= (st.ex.duracao_b || 0) + 0.25 ? b : null);
    }
    acenderBatida(b);
  }
  requestAnimationFrame(animar);
}

// ----------------------------------------------------------------- resultado
function limparResultado() { const r = $("#resultado"); r.className = "resultado vazio"; r.textContent = "O resultado aparece aqui."; }
function esc(t) { return String(t ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;"); }
function mostrarResultado(alvo, r, modo) {
  alvo.className = "resultado";
  let nums;
  if (modo === "teoria") {
    const c = r.criterios || {}, n = r.notas || {};
    nums = `<div><b>${r.acerto_pct}%</b><small>certas de primeira (alvo ≥ ${c.acerto_min_pct ? c.acerto_min_pct.alvo : 90}%)</small></div>
            <div><b>${r.tempo_medio_s ?? "–"} s</b><small>para responder (alvo ≤ ${c.tempo_medio_max_s ? c.tempo_medio_max_s.alvo : 4} s)</small></div>
            ${n.total != null ? `<div><b>${n.erradas}</b><small>pergunta(s) com erro</small></div>` : ""}`;
  } else if (modo === "notas") {
    nums = `<div><b>${r.acerto_pct}%</b><small>acertou de primeira</small></div>
            <div><b>${r.tempo_medio_s ?? "–"} s</b><small>por nota (alvo ≤ 2 s)</small></div>`;
  } else {
    const n = r.notas;
    nums = `<div><b>${n.certas}/${n.total}</b><small>notas certas</small></div>
            <div><b>${r.pct_bom ?? "–"}%</b><small>no tempo (±80 ms, alvo ≥ 85%)</small></div>
            <div><b>${r.desvio_medio_ms ?? "–"} ms</b><small>desvio médio do clique</small></div>
            <div><b>${n.erradas + n.faltando + n.extras}</b><small>erradas · faltando · a mais</small></div>`;
  }
  if (r.tecnica && (modo === "tecnica" || modo === "peca")) {
    const n = r.notas, t = r.tecnica;
    nums = `<div><b>${n.certas}/${n.total}</b><small>notas certas</small></div>
            <div><b>${n.erradas + n.faltando + n.extras}</b><small>erradas · faltando · a mais</small></div>
            <div><b>${r.desvio_medio_ms ?? "–"} ms</b><small>desvio médio${t.desvio_max_ms != null ? ` (máx. ${t.desvio_max_ms})` : ""}</small></div>
            <div><b>♩ ${t.bpm_real ?? "–"}</b><small>alvo ${t.bpm_alvo ?? "–"}${t.hesitacoes ? ` · ${t.hesitacoes} parada(s)` : ""}</small></div>`;
  }
  alvo.innerHTML = `<div class="veredito ${r.aprovado ? "ok" : "nao"}">${r.aprovado ? "✓ Passou" : "✗ De novo"}</div>
    <div class="nums">${nums}</div>${r.tecnica && (modo === "tecnica" || modo === "peca") ? blocoTecnica(r.tecnica) : ""}
    ${r.observacoes && r.observacoes.length ? `<ul>${r.observacoes.slice(0, 5).map(o => `<li>${esc(o)}</li>`).join("")}</ul>` : ""}
    <div class="arq">${esc(r.arquivo || "")}</div>`;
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
    ${r.notas_certas}/${r.notas_total} ${teo ? "de primeira" : "notas"}${r.pct_bom !== null && r.pct_bom !== undefined ? ` · ${r.pct_bom}% no tempo` : ""}${r.tempo_medio_s ? ` · ${r.tempo_medio_s} s/${un}` : ""}</li>`).join("");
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
function cartaoLivre(s) {
  const z = s.resumo || {};
  const quando = (s.quando || "").replace("T", " ").slice(0, 16);
  const det = [s.nivel && s.modo !== "notas" ? `ritmo nível ${s.nivel}` : null, (s.faixa || []).join("–") || null,
               s.bpm && s.modo !== "notas" ? `♩=${s.bpm}` : null, s.origem === "web" ? "página" : "terminal"].filter(Boolean).join(" · ");
  return `<div class="cartao"><div class="cab"><b>${NOME_MODO[s.modo] || s.modo}${s.titulo ? ": " + esc(s.titulo) : ""}</b><span class="${z.aprovado ? "sim" : "nao"}">${z.aprovado ? "aprovada" : "não aprovada"}</span></div>
    <div class="meta">${quando} · ${det}${s.duracao_s ? ` · ⏱ ${minutos(s.duracao_s)}` : ""}</div>
    <div class="meta">${z.aprovadas ?? "?"}/${z.rodadas ?? "?"} rodadas · ${z.pct_notas_certas ?? "–"}% notas${z.desvio_medio_ms != null ? ` · desvio ${z.desvio_medio_ms} ms` : ""}${z.tempo_medio_s != null ? ` · ${z.tempo_medio_s} s/nota` : ""}</div>
    ${seletorAula(s)}
    ${s.comentario_professor ? `<div class="coment-prof">${esc(s.comentario_professor)}</div>` : ""}
    <div class="rod">${botoesRodadas(s.rodadas)}</div></div>`;
}
function cartaoPlano(s) {
  const v = s.veredito || {};
  const quando = (s.quando || "").replace("T", " ").slice(0, 16);
  return `<div class="cartao"><div class="cab"><b>📋 ${esc(s.titulo || s.plano)}</b><span class="${v.aprovado ? "sim" : "nao"}">${v.aprovado ? "APROVADA" : "REPROVADA"}${s.status === "interrompida" ? " (interrompida)" : ""}</span></div>
    <div class="meta">${quando} · sessão do professor${s.habilidade ? " · " + esc(s.habilidade) : ""}${s.duracao_s ? ` · ⏱ ${minutos(s.duracao_s)}${s.estimado_s ? ` (est. ~${minutos(s.estimado_s)})` : ""}` : ""}</div>
    ${seletorAula(s)}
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
  const ini = performance.now() + 400;
  let ultimoStatus = 0;
  const passo = async () => {
    const agora = performance.now();
    const seg = (agora - ini) / 1000;
    if (st.visorDesenho && r.b0 !== null && r.spb) st.visorDesenho.moverCursor(seg >= 0 ? r.b0 + seg / r.spb : null);
    if (agora - ultimoStatus > 300) {           // terminou ou foi parado?
      ultimoStatus = agora;
      try { const s = await api("/api/status"); if (s.fase !== "ouvindo" && seg > 0) return fim(); } catch (e) { return fim(); }
    }
    if (seg > r.dur_s + 1.5) return fim();
    requestAnimationFrame(passo);
  };
  const fim = () => {
    if (st.visorDesenho) st.visorDesenho.moverCursor(null);
    $("#visor-ouvir").disabled = false; $("#visor-parar").disabled = true;
  };
  requestAnimationFrame(passo);
}

// ----------------------------------------------------------------- eventos
document.querySelectorAll(".aba").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".aba").forEach(x => x.classList.toggle("ativa", x === b));
  $("#aba-praticar").hidden = b.dataset.aba !== "praticar";
  $("#aba-sessoes").hidden = b.dataset.aba !== "sessoes";
  if (b.dataset.aba === "sessoes") carregarSessoes();
}));
$("#modo").addEventListener("change", () => { ajustarCampos(); desenharLegenda(); salvarPrefs(); });
$("#t_tipo").addEventListener("change", () => { ajustarCampos(); salvarPrefs(); });
$("#faixa").addEventListener("change", () => { $("#de").value = ""; $("#ate").value = ""; });
$("#nova").addEventListener("click", nova);
$("#tocar").addEventListener("click", tocar);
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
  if (e.key === " " || e.key === "Enter") { e.preventDefault(); tocar(); }
  else if ((e.key === "n" || e.key === "N") && !st.plano) nova();
  else if (e.key === "Escape") parar();
  else if (e.key === "o" || e.key === "O") ouvir();
});
let redim;
window.addEventListener("resize", () => { clearTimeout(redim); redim = setTimeout(() => { if (st.fase === "pronto") redesenhar(); }, 200); });
iniciar().then(() => {
  const h = decodeURIComponent(location.hash || "");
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
