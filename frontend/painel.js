"use strict";
/* Zero Grau Restaurante da Família — painel do dono:
   POST /api/dono/login · POST /api/dono/logout · GET /api/dono/eu ·
   GET /api/dono/reservas?data=&status=&unidade=&tipo= ·
   PATCH /api/dono/reservas/{id} ·
   GET /api/dono/lista-espera?unidade=&status= (fila de hoje) ·
   PATCH /api/dono/lista-espera/{id} (chamar/atender/remover).
   Sessão em cookie httpOnly (o JS nunca vê o token); escrita leva
   X-CSRF-Token lido do cookie "csrf" — ver comum.js. */

const OCASIOES = {
  familia: "Família", aniversario: "Aniversário",
  encontro: "Encontro a dois", jogo: "Jogo com a galera", confraternizacao: "Confraternização",
};
const PACOTES = {
  essencial: "Família Essencial", gastrobar: "Família Completa", premium: "Família Premium",
  "festa-familia": "Festa Família", "festa-completa": "Festa Completa",
  "festa-premium": "Festa Premium",
};
const UNIDADES = { bangu: "Bangu", "campo-grande": "Campo Grande", realengo: "Realengo" };
const EXTRAS_ROTULO = {
  bolo: "Bolo personalizado", vip: "Espaço reservado da família",
  musica: "Música ao vivo", caipirinha: "Rodada de caipirinha",
};
const rotuloDe = (mapa, valor) => mapa[valor] || (valor ? String(valor) : "");
const num = (...vals) => { for (const v of vals) if (v !== undefined && v !== null && !Number.isNaN(Number(v))) return Number(v); return undefined; };

let timerToast = null;
function toast(texto, erro) {
  const el = $("toast");
  el.textContent = texto;
  el.className = "toast visivel" + (erro ? " erro-toast" : "");
  clearTimeout(timerToast);
  timerToast = setTimeout(() => el.classList.remove("visivel"), 3600);
}

function mostrarMensagem(id, texto) {
  const el = $(id);
  el.textContent = texto || "";
  el.className = "mensagem" + (texto ? " visivel erro-msg" : "");
}

function mostrarTela(logado, email) {
  $("tela-login").classList.toggle("oculto", logado);
  $("tela-painel").classList.toggle("oculto", !logado);
  $("quem").classList.toggle("oculto", !logado);
  if (email) $("quem-email").textContent = email;
}

/* ---------- sessão ---------- */
async function verificarSessao() {
  try {
    const dados = await api("/api/dono/eu");
    const eu = objetoDe(dados, "dono");
    mostrarTela(true, eu.email || "");
    carregarReservas();
    carregarFila();
  } catch (_) {
    mostrarTela(false);
  }
}

let entrando = false;
$("form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (entrando) return;
  const email = $("email").value.trim();
  const senha = $("senha").value;
  $("campo-email").classList.toggle("invalido", !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email));
  $("campo-senha").classList.toggle("invalido", !senha);
  if (!email || !senha) return;
  mostrarMensagem("login-mensagem", "");
  entrando = true;
  const btn = $("btn-entrar");
  btn.disabled = true; btn.textContent = "Entrando…";
  try {
    const dados = await api("/api/dono/login", { method: "POST", body: { email, senha } });
    const eu = objetoDe(dados, "dono");
    $("senha").value = "";
    mostrarTela(true, eu.email || email);
    toast("Bem-vindo de volta.");
    carregarReservas();
    carregarFila();
  } catch (erro) {
    mostrarMensagem("login-mensagem",
      erro.status === 401 ? "E-mail ou senha não conferem. Confira e tente de novo." : erro.message);
  } finally {
    entrando = false;
    btn.disabled = false; btn.textContent = "Entrar no painel";
  }
});

$("btn-sair").addEventListener("click", async () => {
  try { await api("/api/dono/logout", { method: "POST", body: {} }); } catch (_) { /* sai mesmo assim */ }
  mostrarTela(false);
  toast("Você saiu do painel.");
});

/* ---------- reservas ---------- */
function normalizarReserva(r) {
  let extras = r.extras ?? [];
  if (typeof extras === "string") {
    try { extras = JSON.parse(extras); } catch (_) { extras = extras.split(",").map((s) => s.trim()).filter(Boolean); }
  }
  return {
    id: r.id,
    codigo: r.codigo || "",
    nome: r.nome || "Sem nome",
    telefone: r.telefone || "",
    data: r.data || "",
    horario: r.horario || "",
    pessoas: num(r.pessoas) ?? 0,
    ocasiao: r.ocasiao || "",
    pacote: r.pacote || "",
    extras: Array.isArray(extras) ? extras : [],
    duracao_h: num(r.duracao_h, r.duracao),
    total: num(r.total, r.valor_total),
    status: r.status || "pendente",
    unidade: r.unidade || "bangu",
    tipo: r.tipo || "comum",
  };
}

function cartaoReserva(r) {
  const meta = [
    "<b>" + esc(rotuloDe(UNIDADES, r.unidade)) + "</b>",
    "<b>" + esc(r.pessoas) + (r.pessoas === 1 ? " pessoa" : " pessoas") + "</b>",
    r.ocasiao ? esc(rotuloDe(OCASIOES, r.ocasiao)) : "",
    r.pacote ? "Pacote " + esc(rotuloDe(PACOTES, r.pacote)) : "",
    r.duracao_h ? esc(r.duracao_h) + "h de mesa" : "",
    r.total !== undefined ? "<b>" + esc(formatBRL(r.total)) + "</b> estimado" : "",
  ].filter(Boolean).join(" · ");
  const pre = (r.pre_pedido||[]).length ? '<p class="meta">Pré-pedido: ' + r.pre_pedido.map((x)=>esc(x.quantidade)+"× "+esc(x.nome)).join(", ") + " (" + esc(formatBRL(r.pre_pedido_total||0)) + ")</p>" : "";
  const extras = pre + (r.extras.length
    ? '<p class="meta">Extras: ' + r.extras.map((x) => esc(rotuloDe(EXTRAS_ROTULO, x))).join(", ") + "</p>" : "");
  const contato = [
    r.codigo ? '<span class="codigo-mini">' + esc(r.codigo) + "</span>" : "",
    r.telefone ? esc(r.telefone) : "",
  ].filter(Boolean).join(" · ");

  let acoes = "";
  if (r.status === "pendente") {
    acoes =
      '<button class="btn btn-confirmar" type="button" data-acao="confirmada" data-id="' + esc(r.id) + '">Confirmar</button>' +
      '<button class="btn btn-cancelar" type="button" data-acao="cancelada" data-id="' + esc(r.id) + '">Cancelar</button>';
  } else if (r.status === "confirmada") {
    acoes =
      '<button class="btn btn-cancelar" type="button" data-acao="cancelada" data-id="' + esc(r.id) + '">Cancelar reserva</button>' +
      '<button class="btn-reabrir" type="button" data-acao="pendente" data-id="' + esc(r.id) + '">Voltar para pendente</button>';
  } else {
    acoes =
      '<button class="btn btn-confirmar" type="button" data-acao="confirmada" data-id="' + esc(r.id) + '">Confirmar mesmo assim</button>' +
      '<button class="btn-reabrir" type="button" data-acao="pendente" data-id="' + esc(r.id) + '">Voltar para pendente</button>';
  }

  return '<article class="reserva-item">' +
    '<div class="quando"><p class="hora">' + esc(r.horario || "—") + '</p>' +
    '<p class="dia">' + esc(r.data ? dataExtenso(r.data).replace(/ de \d{4}$/, "") : "") + "</p></div>" +
    "<div><h3>" + esc(r.nome) + " " + seloStatus(r.status) +
    (r.tipo === "aniversario" ? ' <span class="tipo-selo">Aniversário</span>' : "") + "</h3>" +
    '<p class="meta">' + meta + "</p>" + extras +
    (contato ? '<p class="meta">' + contato + "</p>" : "") + "</div>" +
    '<div class="reserva-acoes-painel">' + acoes + "</div></article>";
}

function pintarResumo(reservas) {
  const ativas = reservas.filter((r) => r.status !== "cancelada");
  const pessoas = ativas.reduce((a, r) => a + r.pessoas, 0);
  const pendentes = reservas.filter((r) => r.status === "pendente").length;
  const total = ativas.reduce((a, r) => a + (r.total || 0), 0);
  const cartoes = [
    [String(reservas.length), reservas.length === 1 ? "reserva na lista" : "reservas na lista"],
    [String(pessoas), pessoas === 1 ? "pessoa esperada" : "pessoas esperadas"],
    [String(pendentes), pendentes === 1 ? "aguardando confirmação" : "aguardando confirmação"],
    [formatBRL(total), "em estimativas ativas"],
  ];
  $("resumo-dia").innerHTML = cartoes.map(([valor, rotulo]) =>
    '<div class="numero-cartao"><b>' + esc(valor) + "</b><span>" + esc(rotulo) + "</span></div>").join("");
}

let carregando = false;
async function carregarReservas() {
  if (carregando) return;
  carregando = true;
  mostrarMensagem("painel-mensagem", "");
  const params = new URLSearchParams();
  if ($("filtro-data").value) params.set("data", $("filtro-data").value);
  if ($("filtro-status").value) params.set("status", $("filtro-status").value);
  if ($("filtro-unidade").value) params.set("unidade", $("filtro-unidade").value);
  if ($("filtro-tipo").value) params.set("tipo", $("filtro-tipo").value);
  const qs = params.toString();
  $("painel-subtitulo").textContent = $("filtro-data").value
    ? "Mesas de " + dataExtenso($("filtro-data").value).toLowerCase() + ", para confirmar ou cancelar."
    : "Todas as mesas pedidas pelo site, para confirmar ou cancelar.";
  try {
    const dados = await api("/api/dono/reservas" + (qs ? "?" + qs : ""));
    const reservas = listaDe(dados, "reservas").map(normalizarReserva)
      .sort((a, b) => (a.data + a.horario).localeCompare(b.data + b.horario));
    pintarResumo(reservas);
    $("lista-reservas").innerHTML = reservas.length
      ? reservas.map(cartaoReserva).join("")
      : '<div class="vazio"><h3>Nenhuma reserva por aqui</h3>' +
        "<p>Nada com esses filtros. Troque a data ou a situação — ou espere a próxima mesa chegar pelo site.</p></div>";
  } catch (erro) {
    if (erro.status === 401) { mostrarTela(false); toast("Sessão expirada. Entre de novo.", true); }
    else mostrarMensagem("painel-mensagem", erro.message);
  } finally {
    carregando = false;
  }
}

/* Confirmar / cancelar / reabrir (delegação: a lista é redesenhada) */
$("lista-reservas").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-acao]");
  if (!btn || btn.disabled) return;
  const status = btn.dataset.acao;
  const textos = {
    confirmada: "Reserva confirmada.",
    cancelada: "Reserva cancelada — os lugares voltaram para o horário.",
    pendente: "Reserva de volta para pendente.",
  };
  btn.disabled = true;
  const rotuloOriginal = btn.textContent;
  btn.textContent = "Salvando…";
  try {
    await api("/api/dono/reservas/" + encodeURIComponent(btn.dataset.id),
      { method: "PATCH", body: { status } });
    toast(textos[status] || "Reserva atualizada.");
    await carregarReservas();
  } catch (erro) {
    btn.disabled = false; btn.textContent = rotuloOriginal;
    if (erro.status === 401) { mostrarTela(false); toast("Sessão expirada. Entre de novo.", true); }
    else toast(erro.message, true);
  }
});

/* ---------- lista de espera de hoje (fila por unidade) ---------- */
function cartaoFila(e) {
  const posicao = e.posicao !== null && e.posicao !== undefined
    ? '<div class="posicao-bolha" aria-label="Posição ' + esc(e.posicao) + '">' + esc(e.posicao) + "</div>"
    : '<p class="hora">—</p>';
  const meta = [
    "<b>" + esc(rotuloDe(UNIDADES, e.unidade)) + "</b>",
    "<b>" + esc(e.pessoas) + (e.pessoas === 1 ? " pessoa" : " pessoas") + "</b>",
    e.observacao ? esc(e.observacao) : "",
  ].filter(Boolean).join(" · ");
  const contato = [
    e.codigo ? '<span class="codigo-mini">' + esc(e.codigo) + "</span>" : "",
    e.telefone ? esc(e.telefone) : "",
  ].filter(Boolean).join(" · ");

  let acoes = "";
  if (e.status === "aguardando") {
    acoes =
      '<button class="btn btn-chamar" type="button" data-fila-acao="chamado" data-id="' + esc(e.id) + '">Chamar</button>' +
      '<button class="btn btn-cancelar" type="button" data-fila-acao="removido" data-id="' + esc(e.id) + '">Remover da fila</button>';
  } else if (e.status === "chamado") {
    acoes =
      '<button class="btn btn-confirmar" type="button" data-fila-acao="atendido" data-id="' + esc(e.id) + '">Atendido</button>' +
      '<button class="btn btn-cancelar" type="button" data-fila-acao="removido" data-id="' + esc(e.id) + '">Não apareceu</button>' +
      '<button class="btn-reabrir" type="button" data-fila-acao="aguardando" data-id="' + esc(e.id) + '">Voltar para a fila</button>';
  } else {
    acoes =
      '<button class="btn-reabrir" type="button" data-fila-acao="aguardando" data-id="' + esc(e.id) + '">Voltar para a fila</button>';
  }

  return '<article class="reserva-item">' +
    '<div class="quando">' + posicao +
    '<p class="dia">' + (e.posicao ? "na fila" : esc(rotuloStatus(e.status))) + "</p></div>" +
    "<div><h3>" + esc(e.nome) + " " + seloStatus(e.status) + "</h3>" +
    '<p class="meta">' + meta + "</p>" +
    (contato ? '<p class="meta">' + contato + "</p>" : "") + "</div>" +
    '<div class="reserva-acoes-painel">' + acoes + "</div></article>";
}

let carregandoFila = false;
async function carregarFila() {
  if (carregandoFila) return;
  carregandoFila = true;
  mostrarMensagem("fila-mensagem", "");
  const params = new URLSearchParams();
  if ($("fila-unidade").value) params.set("unidade", $("fila-unidade").value);
  if ($("fila-status").value) params.set("status", $("fila-status").value);
  const qs = params.toString();
  try {
    const dados = await api("/api/dono/lista-espera" + (qs ? "?" + qs : ""));
    const fila = listaDe(dados, "lista_espera");
    const aguardando = fila.filter((e) => e.status === "aguardando");
    const pessoas = aguardando.reduce((a, e) => a + (num(e.pessoas) ?? 0), 0);
    $("resumo-fila").innerHTML = [
      [String(aguardando.length), aguardando.length === 1 ? "grupo aguardando" : "grupos aguardando"],
      [String(pessoas), pessoas === 1 ? "pessoa na fila" : "pessoas na fila"],
      [String(fila.filter((e) => e.status === "chamado").length), "chamados agora"],
      [String(fila.filter((e) => e.status === "atendido").length), "atendidos hoje"],
    ].map(([valor, rotulo]) =>
      '<div class="numero-cartao"><b>' + esc(valor) + "</b><span>" + esc(rotulo) + "</span></div>").join("");
    $("lista-espera-painel").innerHTML = fila.length
      ? fila.map(cartaoFila).join("")
      : '<div class="vazio"><h3>Fila vazia por aqui</h3>' +
        "<p>Ninguém na lista de espera de hoje com esses filtros. Quando alguém entrar pelo site, aparece aqui na ordem de chegada.</p></div>";
  } catch (erro) {
    if (erro.status === 401) { mostrarTela(false); toast("Sessão expirada. Entre de novo.", true); }
    else mostrarMensagem("fila-mensagem", erro.message);
  } finally {
    carregandoFila = false;
  }
}

/* Chamar / atender / remover / devolver (delegação: a lista é redesenhada) */
$("lista-espera-painel").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-fila-acao]");
  if (!btn || btn.disabled) return;
  const status = btn.dataset.filaAcao;
  const textos = {
    chamado: "Chamado! Avise pelo nome na porta.",
    atendido: "Atendido. Bom apetite para a família!",
    removido: "Removido da fila.",
    aguardando: "De volta para a fila.",
  };
  btn.disabled = true;
  const rotuloOriginal = btn.textContent;
  btn.textContent = "Salvando…";
  try {
    await api("/api/dono/lista-espera/" + encodeURIComponent(btn.dataset.id),
      { method: "PATCH", body: { status } });
    toast(textos[status] || "Fila atualizada.");
    await carregarFila();
  } catch (erro) {
    btn.disabled = false; btn.textContent = rotuloOriginal;
    if (erro.status === 401) { mostrarTela(false); toast("Sessão expirada. Entre de novo.", true); }
    else toast(erro.message, true);
  }
});

/* ---------- filtros ---------- */
$("filtro-data").value = isoLocal(new Date());
$("form-filtros").addEventListener("submit", (e) => { e.preventDefault(); carregarReservas(); });
$("filtro-data").addEventListener("change", carregarReservas);
$("filtro-status").addEventListener("change", carregarReservas);
$("filtro-unidade").addEventListener("change", carregarReservas);
$("filtro-tipo").addEventListener("change", carregarReservas);
$("btn-hoje").addEventListener("click", () => { $("filtro-data").value = isoLocal(new Date()); carregarReservas(); });
$("btn-todas-datas").addEventListener("click", () => { $("filtro-data").value = ""; carregarReservas(); });
$("form-filtros-fila").addEventListener("submit", (e) => { e.preventDefault(); carregarFila(); });
$("fila-unidade").addEventListener("change", carregarFila);
$("fila-status").addEventListener("change", carregarFila);

verificarSessao();

/* cardápio virtual: editor do dono */
async function carregarCardapioPainel(){
  try{
    const d=await api("/api/dono/cardapio");
    $("novo-categoria").innerHTML=(d.categorias||[]).map(c=>'<option value="'+esc(c.id)+'">'+esc(c.rotulo)+"</option>").join("");
    $("lista-cardapio-painel").innerHTML=(d.itens||[]).map(i=>
      '<article class="reserva-item item-editor" data-item="'+esc(i.id)+'"><div class="quando"><p class="hora">'+esc(formatBRL(i.preco))+'</p><p class="dia">'+esc(i.categoria_rotulo)+'</p></div>'+
      '<div><h3>'+esc(i.nome)+(i.disponivel?'':' <span class="tipo-selo">Indisponível</span>')+'</h3><p class="meta">'+esc(i.descricao)+'</p>'+
      '<div class="editor-campos"><label>Nome <input data-campo="nome" value="'+esc(i.nome)+'"></label>'+
      '<label>Preço R$ <input data-campo="preco" type="number" min="0" step="0.01" value="'+esc(i.preco)+'"></label>'+
      '<label>Descrição <input data-campo="descricao" value="'+esc(i.descricao)+'"></label>'+
      '<label><input data-campo="disponivel" type="checkbox"'+(i.disponivel?" checked":"")+'> Disponível</label>'+
      '<label><input data-campo="vegetariano" type="checkbox"'+(i.vegetariano?" checked":"")+'> Vegetariano</label>'+
      '<label><input data-campo="sem_gluten" type="checkbox"'+(i.sem_gluten?" checked":"")+'> Sem glúten</label>'+
      '<label>Picante <input data-campo="picante" type="number" min="0" max="3" step="1" value="'+esc(i.picante)+'"></label></div></div>'+
      '<div class="reserva-acoes-painel"><button class="btn btn-confirmar" type="button" data-salvar-item="'+esc(i.id)+'">Salvar</button></div></article>').join("");
  }catch(e){ if(e.status!==401) $("cardapio-mensagem").textContent=e.message; }
}
$("lista-cardapio-painel").addEventListener("click",async e=>{
  const b=e.target.closest("[data-salvar-item]"); if(!b)return;
  const art=b.closest("[data-item]"), corpo={};
  art.querySelectorAll("[data-campo]").forEach(el=>{corpo[el.dataset.campo]=el.type==="checkbox"?el.checked:(el.type==="number"?Number(el.value):el.value);});
  b.disabled=true;
  try{ await api("/api/dono/cardapio/"+encodeURIComponent(b.dataset.salvarItem),{method:"PATCH",body:corpo}); toast("Item salvo."); await carregarCardapioPainel(); }
  catch(erro){ toast(erro.message,true); b.disabled=false; }
});
$("form-novo-item").addEventListener("submit",async e=>{
  e.preventDefault();
  try{ await api("/api/dono/cardapio",{method:"POST",body:{nome:$("novo-nome").value,categoria:$("novo-categoria").value,preco:Number($("novo-preco").value||0)}});
    $("novo-nome").value="";$("novo-preco").value=""; toast("Item adicionado."); await carregarCardapioPainel();
  }catch(erro){ $("cardapio-mensagem").textContent=erro.message; }
});
const _mostrarTelaOrig=mostrarTela;
mostrarTela=function(logado,email){ _mostrarTelaOrig(logado,email); if(logado) carregarCardapioPainel(); };
