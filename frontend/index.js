"use strict";
/* Zero Grau Restaurante da Família — página pública ligada à API real:
   GET /api/unidades · GET /api/pacotes (pacotes, festa e regras) ·
   GET /api/horarios?data=&unidade= (lotação real por unidade) ·
   POST /api/estimativa (servidor calcula) · POST /api/reservas ·
   GET /api/reservas/{codigo}?telefone= ·
   POST /api/lista-espera · GET /api/lista-espera/{codigo}?telefone=.
   Os valores abaixo são só o desenho inicial/fallback de exibição:
   unidade, pacote, extras e total valem sempre os que o servidor devolver.
   Identidade própria (azul-marinho + amarelo), dados fictícios, selo de
   prévia e WhatsApp desativado. */

const GUESTS_MIN = 1, GUESTS_MAX = 60, SERVICE_RATE = 0.1;
const OCCASIONS = [
  { id: "familia", label: "Almoço/jantar em família" },
  { id: "aniversario", label: "Aniversário" },
  { id: "encontro", label: "Encontro a dois" },
  { id: "jogo", label: "Jogo com a galera" },
  { id: "confraternizacao", label: "Confraternização" }];
let UNIDADES = [
  { id: "bangu", nome: "Unidade Bangu", bairro: "Bangu", endereco: "Rua das Palmeiras, 100 — Bangu, Rio de Janeiro (endereço fictício)", descricao: "Salão da família com espaço kids e mesas para grupos grandes.", capacidade_por_horario: 40, funcionamento: "Terça a domingo, 17h às 23h" },
  { id: "campo-grande", nome: "Unidade Campo Grande", bairro: "Campo Grande", endereco: "Avenida Central, 250 — Campo Grande, Rio de Janeiro (endereço fictício)", descricao: "A maior das três: quintal coberto, ideal para aniversários.", capacidade_por_horario: 60, funcionamento: "Terça a domingo, 17h às 23h" },
  { id: "realengo", nome: "Unidade Realengo", bairro: "Realengo", endereco: "Rua do Comércio, 75 — Realengo, Rio de Janeiro (endereço fictício)", descricao: "Clima de casa de vó: salão menor e atendimento bem próximo.", capacidade_por_horario: 30, funcionamento: "Terça a domingo, 17h às 23h" }];
let PACKAGES = [
  { id: "essencial", name: "Família Essencial", pricePerPerson: 49, description: "Petiscos para compartilhar e refrigerante, mesa por até 2h.", includes: ["Petiscos para compartilhar", "Refrigerante e suco", "Mesa por até 2h"], includedHours: 2, extraHourPerPerson: 6, popular: false },
  { id: "gastrobar", name: "Família Completa", pricePerPerson: 79, description: "Petiscos + prato principal para compartilhar, mesa por até 2h.", includes: ["Petiscos para compartilhar", "Prato principal da casa", "Refrigerante, suco e água", "Mesa por até 2h"], includedHours: 2, extraHourPerPerson: 6, popular: true },
  { id: "premium", name: "Família Premium", pricePerPerson: 119, description: "Menu completo da família com sobremesa, mesa por até 3h.", includes: ["Entradas + prato principal + sobremesa", "Bebidas não alcoólicas à vontade", "Espaço kids liberado", "Mesa por até 3h"], includedHours: 3, extraHourPerPerson: 12, popular: false }];
let FESTA = [
  { id: "festa-familia", name: "Festa Família", pricePerPerson: 59, description: "O básico bem feito para comemorar sem preocupação.", includes: ["Salgadinhos e petiscos para compartilhar", "Refrigerante, suco e água", "Mesa decorada com balões da casa", "Mesa por até 3h"], includedHours: 3, extraHourPerPerson: 6, minimo: 10, popular: false },
  { id: "festa-completa", name: "Festa Completa", pricePerPerson: 89, description: "Comida, bebida e bolo: a família só chega e comemora.", includes: ["Salgadinhos, petiscos e prato principal", "Refrigerante, suco e água à vontade", "Bolo de aniversário incluso", "Mesa decorada + espaço kids", "Mesa por até 3h"], includedHours: 3, extraHourPerPerson: 8, minimo: 15, popular: true },
  { id: "festa-premium", name: "Festa Premium", pricePerPerson: 129, description: "A festa inteira por nossa conta, com sobremesa e lembrancinha.", includes: ["Menu completo + sobremesa", "Bebidas não alcoólicas à vontade", "Bolo personalizado incluso", "Decoração temática + espaço kids com monitor", "Lembrancinha para o aniversariante", "Mesa por até 4h"], includedHours: 4, extraHourPerPerson: 12, minimo: 20, popular: false }];
let EXTRAS = [
  { id: "bolo", label: "Bolo personalizado", price: 120, unit: "fixed", note: "Feito sob encomenda para a ocasião" },
  { id: "vip", label: "Espaço reservado da família", price: 250, unit: "fixed", note: "Cantinho só do grupo, perto do espaço kids" },
  { id: "musica", label: "Música ao vivo", price: 400, unit: "fixed", note: "Sujeito à agenda da casa" },
  { id: "caipirinha", label: "Rodada de caipirinha (adultos)", price: 18, unit: "perPerson", note: "Uma rodada para os adultos do grupo" }];
let DURATIONS = [2, 3, 4];
let REGRAS = [];
const CARDAPIO = [
  { titulo: "Para começar", subtitulo: "Entradas da família", itens: [["Bolinho de costela", "Seis unidades crocantes com maionese defumada da casa.", 39], ["Batata rústica", "Parmesão, alecrim e flor de sal, com aioli de alho assado.", 32], ["Bruschetta de cogumelos", "Cogumelos salteados no tomilho sobre pão tostado.", 34], ["Salada da casa", "Folhas, tomate confitado e molho de mostarda e mel.", 28]] },
  { titulo: "Pratos para compartilhar", subtitulo: "Da cozinha", itens: [["Frango da casa com farofa", "Frango assado lentamente, farofa crocante e vinagrete.", 86], ["Costela no bafo", "Costela macia com mandioca cozida e couve refogada.", 98], ["Risoto de camarão", "Arroz arbóreo, camarões grelhados e raspas de limão.", 79], ["Massa fresca ao ragu", "Massa da casa com ragu cozido lentamente por oito horas.", 68]] },
  { titulo: "Pizzas e lanches", subtitulo: "Para a criançada e todo mundo", itens: [["Pizza margherita", "Molho de tomate, muçarela de búfala e manjericão fresco.", 58], ["Pizza de calabresa", "Calabresa curada, cebola roxa e azeitonas pretas.", 62], ["Mini lanches da casa", "Quatro mini hambúrgueres com batata rústica.", 54]] },
  { titulo: "Bebidas e sobremesas", subtitulo: "Para fechar", itens: [["Suco natural do dia", "Fruta da estação, feito na hora. 500 ml.", 16], ["Refrigerante lata", "Sabores variados, bem gelado.", 8], ["Pudim da vó", "Pudim de leite condensado com calda de caramelo.", 24], ["Petit gâteau de doce de leite", "Servido quente com sorvete de creme.", 34]] }];

const sel = { unidade: "bangu", guests: 4, occasion: "familia", packageId: "gastrobar", extras: [], duration: 2, includeService: true, passo: 1 };
const aniv = { unidade: "bangu", pacote: "festa-completa", extras: [], includeService: true };
const clampGuests = (v) => Math.min(GUESTS_MAX, Math.max(GUESTS_MIN, Math.round(v) || 4));
const getPackage = (id) => [...PACKAGES, ...FESTA].find((p) => p.id === id) || PACKAGES[0];
const getUnidade = (id) => UNIDADES.find((u) => u.id === id) || UNIDADES[0];
const getOccasion = (id) => OCCASIONS.find((o) => o.id === id) || OCCASIONS[0];
const extraHoursFor = (pkg, d) => Math.max(0, d - pkg.includedHours);
const round2 = (n) => Math.round(n * 100) / 100;
const num = (...vals) => { for (const v of vals) if (v !== undefined && v !== null && !Number.isNaN(Number(v))) return Number(v); return undefined; };
const irPara = (id) => document.getElementById(id).scrollIntoView({ behavior: "smooth", block: "start" });

/* ---------- cardápio virtual + pré-pedido ---------- */
let ITENS_CARDAPIO=[], CATS_CARDAPIO=[], catAtiva="";
const prePedido=new Map(); // item_id -> quantidade
const prePedidoPayload=()=>[...prePedido].map(([item_id,quantidade])=>({item_id,quantidade}));
function selosItem(i){const s=[];if(i.destaque)s.push("Destaque da casa");if(i.vegetariano)s.push("Vegetariano");if(i.sem_gluten)s.push("Sem glúten");if(i.picante>0)s.push("Picante "+"●".repeat(i.picante));return s;}
function renderCardapio(){
  $("cardapio-categorias").innerHTML=[{id:"",rotulo:"Tudo"},...CATS_CARDAPIO].map(c=>
    '<button type="button" class="chip-cat'+(c.id===catAtiva?" ativa":"")+'" data-cat="'+esc(c.id)+'">'+esc(c.rotulo)+"</button>").join("");
  $("grade-cardapio").innerHTML=ITENS_CARDAPIO.length?ITENS_CARDAPIO.map(i=>{
    const q=prePedido.get(i.id)||0;
    return '<article class="item-virtual"><div class="item-foto"><img src="'+esc(i.imagem||"img/prato.webp")+'" alt="Ilustração demonstrativa de '+esc(i.nome)+'" loading="lazy"><span class="item-cat">'+esc(i.categoria_rotulo)+'</span></div>'+
    '<div class="item-corpo"><h4>'+esc(i.nome)+'</h4><p>'+esc(i.descricao)+'</p>'+
    (selosItem(i).length?'<p class="selos">'+selosItem(i).map(s=>"<span>"+esc(s)+"</span>").join("")+"</p>":"")+
    '<div class="item-rodape"><b class="preco">'+formatBRL(i.preco)+'</b>'+
    '<span class="qtd-controle"><button type="button" data-menos="'+esc(i.id)+'" aria-label="Tirar '+esc(i.nome)+'">−</button><b>'+q+'</b><button type="button" data-mais="'+esc(i.id)+'" aria-label="Adicionar '+esc(i.nome)+'">+</button></span></div></div></article>';
  }).join(""):'<p class="ajuda">Nenhum item com esses filtros.</p>';
  renderPrePedido();
}
function renderPrePedido(){
  const itens=[...prePedido].map(([id,q])=>({i:ITENS_CARDAPIO.find(x=>x.id===id),q})).filter(x=>x.i);
  const total=itens.reduce((a,x)=>a+x.i.preco*x.q,0), n=itens.reduce((a,x)=>a+x.q,0);
  $("pre-pedido-barra").classList.toggle("oculto",n===0);
  $("pre-pedido-resumo").textContent=n?("Pré-pedido: "+n+" item(ns) · "+formatBRL(total)+" (total final calculado pelo servidor)"):"";
  const lista=$("pre-pedido-lista"); if(lista) lista.innerHTML=itens.map(x=>"<li>"+x.q+" × "+esc(x.i.nome)+" — "+formatBRL(x.i.preco*x.q)+"</li>").join("");
  const vazio=$("pre-pedido-vazio"); if(vazio) vazio.classList.toggle("oculto",n>0);
}
async function carregarCardapio(){
  const q=new URLSearchParams();
  const busca=$("cardapio-busca").value.trim(); if(busca)q.set("busca",busca);
  if(catAtiva)q.set("categoria",catAtiva);
  if($("filtro-vegetariano").checked)q.set("vegetariano","true");
  if($("filtro-sem-gluten").checked)q.set("sem_gluten","true");
  if($("filtro-picante").checked)q.set("picante","true");
  try{
    const d=await api("/api/cardapio?"+q.toString());
    ITENS_CARDAPIO=d.itens||[]; CATS_CARDAPIO=d.categorias||CATS_CARDAPIO;
    $("cardapio-estado").textContent=ITENS_CARDAPIO.length+" itens · valores demonstrativos desta prévia";
  }catch(e){ $("cardapio-estado").textContent="Cardápio indisponível agora: "+e.message; }
  renderCardapio();
}
let timerCardapio=null;
$("cardapio-busca").addEventListener("input",()=>{clearTimeout(timerCardapio);timerCardapio=setTimeout(carregarCardapio,250);});
["filtro-vegetariano","filtro-sem-gluten","filtro-picante"].forEach(id=>$(id).addEventListener("change",carregarCardapio));
$("cardapio-categorias").addEventListener("click",e=>{const b=e.target.closest("[data-cat]");if(!b)return;catAtiva=b.dataset.cat;carregarCardapio();});
$("grade-cardapio").addEventListener("click",e=>{
  const mais=e.target.closest("[data-mais]"), menos=e.target.closest("[data-menos]");
  if(mais)prePedido.set(mais.dataset.mais,Math.min(20,(prePedido.get(mais.dataset.mais)||0)+1));
  else if(menos){const q=(prePedido.get(menos.dataset.menos)||0)-1; q>0?prePedido.set(menos.dataset.menos,q):prePedido.delete(menos.dataset.menos);}
  else return;
  renderCardapio(); atualizar(true);
});
$("pre-pedido-ir").addEventListener("click",()=>{mostrarPasso(3);irPara("reservar");atualizar(true);});
carregarCardapio();

/* ---------- hub por unidade: 4 ações grandes por unidade ---------- */
function renderHub() {
  $("grade-unidades").innerHTML = UNIDADES.map((u) =>
    '<article class="unidade-cartao">' +
    '<p class="unidade-bairro">' + esc(u.bairro) + '</p>' +
    "<h3>" + esc(u.nome) + "</h3>" +
    '<p class="unidade-desc">' + esc(u.descricao) + "</p>" +
    '<p class="unidade-meta">' + esc(u.endereco) + "<br>" + esc(u.funcionamento) +
    " · até <b>" + esc(u.capacidade_por_horario) + " lugares</b> por horário</p>" +
    '<div class="unidade-acoes">' +
    '<button class="btn btn-amarelo acao-grande" type="button" data-acao="reservar" data-unidade="' + esc(u.id) + '">Reservar</button>' +
    '<button class="btn btn-marinho acao-grande" type="button" data-acao="espera" data-unidade="' + esc(u.id) + '">Lista de espera hoje</button>' +
    '<button class="btn btn-ghost acao-grande" type="button" data-acao="aniversario" data-unidade="' + esc(u.id) + '">Aniversário</button>' +
    '<button class="btn btn-whats acao-grande" type="button" disabled aria-disabled="true">WhatsApp (desativado)</button>' +
    "</div></article>").join("");
  $("rodape-unidades").innerHTML =
    UNIDADES.map((u) => esc(u.bairro)).join(" · ") + "<br>Rio de Janeiro, RJ";
}

$("grade-unidades").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-acao]");
  if (!btn) return;
  const unidade = btn.dataset.unidade;
  if (btn.dataset.acao === "reservar") {
    definirUnidade(unidade);
    mostrarPasso(1);
    irPara("reservar");
  } else if (btn.dataset.acao === "espera") {
    $("espera-unidade").value = unidade;
    irPara("lista-espera");
  } else if (btn.dataset.acao === "aniversario") {
    aniv.unidade = unidade;
    $("aniv-unidade").value = unidade;
    atualizarAniversario();
    irPara("aniversario");
  }
});

/* ---------- opções do fluxo ---------- */
function renderEscolhaUnidade() {
  $("escolha-unidade").innerHTML = UNIDADES.map((u) =>
    '<label><input type="radio" name="unidade" value="' + esc(u.id) + '"' +
    (u.id === sel.unidade ? " checked" : "") + '><span class="cartao unidade-opcao">' +
    '<span class="nome">' + esc(u.bairro) + "</span>" +
    '<span class="desc">' + esc(u.capacidade_por_horario) + " lugares por horário</span>" +
    "</span></label>").join("");
  const opcoes = UNIDADES.map((u) =>
    '<option value="' + esc(u.id) + '">' + esc(u.nome) + " (" + esc(u.capacidade_por_horario) + " lugares/horário)</option>").join("");
  $("espera-unidade").innerHTML = opcoes;
  $("aniv-unidade").innerHTML = opcoes;
  $("espera-unidade").value = sel.unidade;
  $("aniv-unidade").value = aniv.unidade;
}

function cartaoPacote(p, nomeGrupo, marcado) {
  return '<label><input type="radio" name="' + nomeGrupo + '" value="' + esc(p.id) + '"' +
    (marcado ? " checked" : "") + '><span class="cartao">' +
    '<span class="nome">' + esc(p.name) + (p.popular ? '<span class="mais-pedido">Mais pedido</span>' : "") + "</span>" +
    '<span class="valor">' + formatBRL(p.pricePerPerson).replace(/,00$/, "") + " <small>por pessoa</small></span>" +
    '<span class="desc">' + esc(p.description) + "</span>" +
    (p.includes && p.includes.length
      ? '<span class="inclui">' + p.includes.map((i) => "✓ " + esc(i)).join("<br>") + "</span>" : "") +
    "</span></label>";
}

function renderOpcoes() {
  $("opcoes-ocasiao").innerHTML = OCCASIONS.map((o) =>
    '<label><input type="radio" name="ocasiao" value="' + esc(o.id) + '"' + (o.id === sel.occasion ? " checked" : "") + "><span>" + esc(o.label) + "</span></label>").join("");
  $("opcoes-pacote").innerHTML = PACKAGES.map((p) => cartaoPacote(p, "pacote", p.id === sel.packageId)).join("");
  const extrasHtml = (grupo, marcados, lista) => (lista || EXTRAS).map((e) =>
    '<label><input type="checkbox" name="' + grupo + '" value="' + esc(e.id) + '"' + (marcados.includes(e.id) ? " checked" : "") + '><span class="extra">' +
    '<span class="caixa" aria-hidden="true">✓</span>' +
    '<span class="cresce"><span class="rotulo">' + esc(e.label) + '</span><span class="desc">' + esc(e.note) + "</span></span>" +
    '<span class="valor">' + formatBRL(e.price).replace(/,00$/, "") + (e.unit === "perPerson" ? "<small> por pessoa</small>" : "") + "</span></span></label>").join("");
  $("opcoes-extras").innerHTML = extrasHtml("extra", sel.extras);
  /* Na festa da família, sem rodada alcoólica: bolo, espaço e música. */
  $("aniv-extras").innerHTML = extrasHtml("aniv-extra",
    aniv.extras, EXTRAS.filter((e) => e.id !== "caipirinha"));
  renderDuracoes();
  renderFesta();
  renderTabelas();
}

function renderDuracoes() {
  const pkg = getPackage(sel.packageId);
  $("opcoes-duracao").innerHTML = DURATIONS.map((h) => {
    const extra = extraHoursFor(pkg, h);
    return '<label><input type="radio" name="duracao" value="' + h + '"' + (h === sel.duration ? " checked" : "") + '><span class="cartao">' +
      '<span class="valor">' + h + 'h</span><span class="desc">' +
      (extra > 0 ? "+ " + formatBRL(pkg.extraHourPerPerson * extra) + " por pessoa" : "Incluído no pacote") +
      "</span></span></label>";
  }).join("");
  const eh = extraHoursFor(pkg, sel.duration);
  $("info-duracao").textContent = "O pacote " + pkg.name + " já inclui até " + pkg.includedHours + "h de mesa. Cada hora a mais soma " +
    formatBRL(pkg.extraHourPerPerson) + " por pessoa. " +
    (eh > 0 ? "Com " + sel.duration + "h, entram " + formatBRL(pkg.extraHourPerPerson * eh) + " por pessoa na estimativa."
            : "Com a duração escolhida, não há acréscimo.");
}

/* ---------- aniversário: cartões transparentes ---------- */
function renderFesta() {
  $("grade-festa").innerHTML = FESTA.map((p) =>
    '<article class="festa-pacote' + (p.id === aniv.pacote ? " escolhido" : "") + '">' +
    (p.popular ? '<span class="mais-pedido">Mais pedido</span>' : "") +
    "<h3>" + esc(p.name) + "</h3>" +
    '<p class="festa-preco">' + formatBRL(p.pricePerPerson).replace(/,00$/, "") + " <small>por pessoa</small></p>" +
    '<p class="desc">' + esc(p.description) + "</p>" +
    '<ul class="inclui-lista">' + p.includes.map((i) => "<li>✓ " + esc(i) + "</li>").join("") + "</ul>" +
    '<p class="festa-regras">Mínimo de <b>' + esc(p.minimo) + " pessoas</b> · mesa por até <b>" +
    esc(p.includedHours) + "h</b> · hora extra " + formatBRL(p.extraHourPerPerson) + "/pessoa</p>" +
    '<button class="btn ' + (p.id === aniv.pacote ? "btn-marinho" : "btn-amarelo") +
    ' btn-larga" type="button" data-festa="' + esc(p.id) + '">' +
    (p.id === aniv.pacote ? "Pacote escolhido" : "Escolher este pacote") + "</button>" +
    "</article>").join("");
}

$("grade-festa").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-festa]");
  if (!btn) return;
  aniv.pacote = btn.dataset.festa;
  const minimo = getPackage(aniv.pacote).minimo || 1;
  if (+$("aniv-pessoas").value < minimo) $("aniv-pessoas").value = minimo;
  renderFesta();
  atualizarAniversario();
});

/* ---------- tabelas de preço e regras ---------- */
function renderTabelas() {
  const linhaPacote = (p, comMinimo) =>
    "<tr><td><b>" + esc(p.name) + "</b><br><small>" + esc(p.description) + "</small></td>" +
    "<td>" + formatBRL(p.pricePerPerson) + "</td>" +
    (comMinimo ? "<td>" + esc(p.minimo) + " pessoas</td>" : "") +
    "<td>até " + esc(p.includedHours) + "h</td>" +
    "<td>" + formatBRL(p.extraHourPerPerson) + "/pessoa</td>" +
    "<td>" + (p.includes || []).map(esc).join("; ") + "</td></tr>";
  $("tabela-pacotes").querySelector("tbody").innerHTML =
    PACKAGES.map((p) => linhaPacote(p, false)).join("");
  $("tabela-festa").querySelector("tbody").innerHTML =
    FESTA.map((p) => linhaPacote(p, true)).join("");
  $("tabela-extras").querySelector("tbody").innerHTML = EXTRAS.map((e) =>
    "<tr><td><b>" + esc(e.label) + "</b></td><td>" + formatBRL(e.price) + "</td><td>" +
    (e.unit === "perPerson" ? "por pessoa" : "valor fixo") + "</td><td>" + esc(e.note) + "</td></tr>").join("");
  if (REGRAS.length) {
    $("grade-regras").innerHTML = REGRAS.map((r) =>
      '<article class="regra"><h3>' + esc(r.titulo) + "</h3><p>" + esc(r.texto) + "</p></article>").join("");
  }
}

/* Catálogo oficial vem do servidor; os textos da prévia completam o que
   a API não trouxer. */
async function carregarCatalogo() {
  try {
    const dados = await api("/api/pacotes");
    const unidades = listaDe(dados, "unidades");
    if (unidades.length) {
      UNIDADES = unidades.map((u) => ({
        id: String(u.id), nome: u.nome || u.id, bairro: u.bairro || u.nome || u.id,
        endereco: u.endereco || "", descricao: u.descricao || "",
        capacidade_por_horario: num(u.capacidade_por_horario) ?? 40,
        funcionamento: u.funcionamento || "Terça a domingo, 17h às 23h",
      }));
      if (!UNIDADES.some((u) => u.id === sel.unidade)) sel.unidade = UNIDADES[0].id;
      if (!UNIDADES.some((u) => u.id === aniv.unidade)) aniv.unidade = UNIDADES[0].id;
    }
    const mapearPacote = (p, base) => ({
      id: String(p.id ?? base.id),
      name: p.nome ?? p.name ?? base.name,
      pricePerPerson: num(p.preco_por_pessoa, p.preco, p.pricePerPerson) ?? base.pricePerPerson ?? 0,
      description: p.descricao ?? p.description ?? base.description ?? "",
      includes: Array.isArray(p.inclui) ? p.inclui : (base.includes || []),
      includedHours: num(p.horas_incluidas, p.includedHours) ?? base.includedHours ?? 2,
      extraHourPerPerson: num(p.hora_extra_por_pessoa, p.extraHourPerPerson) ?? base.extraHourPerPerson ?? 0,
      minimo: num(p.minimo_pessoas, p.minimo) ?? base.minimo,
      popular: base.popular || false,
    });
    const pacotes = listaDe(dados, "pacotes");
    if (pacotes.length) {
      PACKAGES = pacotes.map((p) => mapearPacote(p, PACKAGES.find((b) => b.id === p.id) || {}));
      if (!PACKAGES.some((p) => p.id === sel.packageId)) sel.packageId = PACKAGES[0].id;
    }
    const festa = listaDe(dados, "pacotes_aniversario");
    if (festa.length) {
      FESTA = festa.map((p) => mapearPacote(p, FESTA.find((b) => b.id === p.id) || {}));
      if (!FESTA.some((p) => p.id === aniv.pacote)) aniv.pacote = FESTA[0].id;
    }
    const extras = listaDe(dados, "extras");
    if (extras.length) {
      EXTRAS = extras.map((e) => {
        const base = EXTRAS.find((b) => b.id === e.id) || {};
        return {
          id: String(e.id ?? base.id),
          label: e.nome ?? e.label ?? base.label ?? e.id,
          price: num(e.preco, e.price) ?? base.price ?? 0,
          unit: (e.tipo === "por_pessoa" || e.unit === "perPerson") ? "perPerson" : "fixed",
          note: e.descricao ?? e.note ?? base.note ?? "",
        };
      });
    }
    const duracoes = listaDe(dados, "duracoes_h").length ? listaDe(dados, "duracoes_h") : listaDe(dados, "duracoes");
    if (duracoes.length) DURATIONS = duracoes.map((d) => num(d) ?? d).filter((d) => d > 0);
    REGRAS = listaDe(dados, "regras");
    renderHub();
    renderEscolhaUnidade();
    renderOpcoes();
  } catch (_) { /* mantém o desenho da prévia; a estimativa acusa se cair */ }
}

/* ---------- estimativa: quem calcula é o servidor ---------- */
function estimativaLocal(guests, pkg, extrasIds, duration, includeService) {
  /* Só para a página não ficar muda se a API estiver fora do ar.
     É rotulada como local e nunca é enviada como valor da reserva. */
  const lines = [{ label: "Pacote " + pkg.name, detail: guests + " × " + formatBRL(pkg.pricePerPerson), amount: guests * pkg.pricePerPerson }];
  const eh = extraHoursFor(pkg, duration);
  if (eh > 0) lines.push({ label: "Tempo extra (+" + eh + "h)", detail: guests + " × " + formatBRL(pkg.extraHourPerPerson * eh), amount: guests * pkg.extraHourPerPerson * eh });
  for (const ex of EXTRAS) {
    if (!extrasIds.includes(ex.id)) continue;
    lines.push(ex.unit === "perPerson"
      ? { label: ex.label, detail: guests + " × " + formatBRL(ex.price), amount: guests * ex.price }
      : { label: ex.label, detail: "Valor fixo", amount: ex.price });
  }
  for (const [id,q] of prePedido) { const i=ITENS_CARDAPIO.find(x=>x.id===id); if(i) lines.push({label:"Pré-pedido: "+i.nome,detail:q+" × "+formatBRL(i.preco),amount:round2(i.preco*q)}); }
  const subtotal = round2(lines.reduce((a, l) => a + l.amount, 0));
  const serviceFee = includeService ? round2(subtotal * SERVICE_RATE) : 0;
  const total = round2(subtotal + serviceFee);
  return { guests, lines, subtotal, serviceFee, total, perPerson: round2(total / guests) };
}

function normalizarEstimativa(dados, guests) {
  const d = objetoDe(dados, "estimativa");
  const brutas = listaDe(d, "linhas").length ? listaDe(d, "linhas") : listaDe(d, "itens");
  const lines = brutas.map((l) => ({
    label: l.rotulo ?? l.label ?? l.nome ?? "Item",
    detail: l.detalhe ?? l.detail ?? "",
    amount: num(l.valor, l.amount) ?? 0,
  }));
  const total = num(d.total) ?? round2(lines.reduce((a, l) => a + l.amount, 0));
  return {
    guests: num(d.pessoas) ?? guests,
    lines,
    serviceFee: num(d.taxa_servico_valor, d.serviceFee) ?? 0,
    total,
    perPerson: num(d.por_pessoa, d.perPerson) ?? round2(total / guests),
  };
}

async function pedirEstimativa(payload, guests, pkg, extrasIds, duration, includeService) {
  try {
    const dados = await api("/api/estimativa", { method: "POST", body: payload });
    return { est: normalizarEstimativa(dados, guests), doServidor: true };
  } catch (_) {
    return { est: estimativaLocal(guests, pkg, extrasIds, duration, includeService), doServidor: false };
  }
}

let seqEstimativa = 0, timerEstimativa = null;
function pintarResumo(est, nota, notaErro) {
  $("resumo-contexto").textContent =
    getUnidade(sel.unidade).nome + " · " + est.guests + " pessoas · " +
    getOccasion(sel.occasion).label + " · " + sel.duration + "h de mesa";
  $("linhas").innerHTML = est.lines.map((l) =>
    '<li><span><span class="rot">' + esc(l.label) + '</span>' +
    (l.detail ? '<span class="det">' + esc(l.detail) + "</span>" : "") + "</span>" +
    '<span class="amt">' + formatBRL(l.amount) + "</span></li>").join("");
  $("taxa").textContent = sel.includeService ? formatBRL(est.serviceFee) : "—";
  $("total-grande").textContent = formatBRL(est.total);
  $("por-pessoa").textContent = formatBRL(est.perPerson);
  const notaEl = $("resumo-nota");
  notaEl.textContent = nota;
  notaEl.classList.toggle("erro-nota", !!notaErro);
}

async function atualizarEstimativa() {
  const seq = ++seqEstimativa;
  const { est, doServidor } = await pedirEstimativa(
    { pessoas: sel.guests, pacote: sel.packageId, extras: sel.extras, duracao_h: sel.duration, taxa_servico: sel.includeService, pre_pedido: prePedidoPayload() },
    sel.guests, getPackage(sel.packageId), sel.extras, sel.duration, sel.includeService);
  if (seq !== seqEstimativa) return;
  pintarResumo(est, doServidor
    ? "Estimativa calculada pelo servidor — o valor final é confirmado pela casa."
    : "Servidor indisponível agora: mostrando uma estimativa local, só para referência.", !doServidor);
}

function atualizar(imediato) {
  sel.guests = clampGuests(sel.guests);
  $("qtd-pessoas").textContent = sel.guests;
  $("slider-pessoas").value = sel.guests;
  $("menos").disabled = sel.guests <= GUESTS_MIN;
  $("mais").disabled = sel.guests >= GUESTS_MAX;
  renderDuracoes();
  renderHorarios(); /* a lotação depende do tamanho do grupo */
  clearTimeout(timerEstimativa);
  timerEstimativa = setTimeout(atualizarEstimativa, imediato ? 0 : 250);
}

$("menos").addEventListener("click", () => { sel.guests = clampGuests(sel.guests - 1); atualizar(); });
$("mais").addEventListener("click", () => { sel.guests = clampGuests(sel.guests + 1); atualizar(); });
$("slider-pessoas").addEventListener("input", (e) => { sel.guests = clampGuests(+e.target.value); atualizar(); });
$("opcoes-ocasiao").addEventListener("change", (e) => { sel.occasion = e.target.value; atualizar(); });
$("opcoes-pacote").addEventListener("change", (e) => { sel.packageId = e.target.value; atualizar(); });
$("opcoes-duracao").addEventListener("change", (e) => { sel.duration = +e.target.value; atualizar(); });
$("opcoes-extras").addEventListener("change", () => {
  sel.extras = [...document.querySelectorAll('input[name="extra"]:checked')].map((x) => x.value);
  atualizar();
});
$("taxa-servico").addEventListener("change", (e) => { sel.includeService = e.target.checked; atualizar(); });

/* ---------- horários e lotação por unidade ---------- */
let horarios = [], horarioEscolhido = null, horariosCarregados = false;

function renderHorarios() {
  if (!horariosCarregados) return;
  let escolhidoSumiu = false;
  $("horarios").innerHTML = horarios.map((h) => {
    const semLugar = h.lotado || h.restantes < sel.guests;
    if (semLugar && horarioEscolhido === h.horario) escolhidoSumiu = true;
    const marcado = !semLugar && horarioEscolhido === h.horario;
    const legenda = h.lotado || h.restantes <= 0 ? "esgotado"
      : semLugar ? "só " + h.restantes + (h.restantes === 1 ? " lugar" : " lugares")
      : h.restantes + (h.restantes === 1 ? " lugar livre" : " lugares livres");
    return '<label class="' + (semLugar ? "lotado" : "") + '">' +
      '<input type="radio" name="horario" value="' + esc(h.horario) + '"' +
      (marcado ? " checked" : "") + (semLugar ? " disabled" : "") + ">" +
      "<span>" + esc(h.horario) + '<small class="restam">' + esc(legenda) + "</small></span></label>";
  }).join("");
  if (escolhidoSumiu) {
    horarioEscolhido = null;
    $("horarios-estado").textContent =
      "O horário escolhido não comporta mais " + sel.guests + " pessoas. Escolha outro, por favor.";
  } else if (horarios.length && horarios.every((h) => h.lotado || h.restantes < sel.guests)) {
    $("horarios-estado").textContent =
      "Nenhum horário comporta " + sel.guests + " pessoas nesse dia nesta unidade. Tente outra data, outra unidade, um grupo menor — ou a lista de espera de hoje.";
  } else if (horarios.length) {
    $("horarios-estado").textContent = "Lugares livres por horário na " + getUnidade(sel.unidade).nome + ", para o seu grupo de " + sel.guests + ".";
  }
  $("horarios-legenda").textContent = $("data").value
    ? "— " + getUnidade(sel.unidade).bairro + ", " + dataExtenso($("data").value).toLowerCase() : "";
  atualizarResumosEscolha();
}

async function buscarHorarios(data, unidade) {
  const dados = await api("/api/horarios?data=" + encodeURIComponent(data) +
    "&unidade=" + encodeURIComponent(unidade));
  return listaDe(dados, "horarios").map((h) => ({
    horario: String(h.horario ?? h.hora ?? ""),
    restantes: num(h.lugares_restantes, h.restantes) ?? 0,
    lotado: h.lotado === true,
  })).filter((h) => h.horario);
}

async function carregarHorarios() {
  const data = $("data").value;
  if (!data) return;
  horariosCarregados = false;
  $("horarios-estado").textContent = "Carregando horários…";
  try {
    horarios = await buscarHorarios(data, sel.unidade);
    horariosCarregados = true;
    if (!horarioEscolhido) {
      const preferido = horarios.find((h) => h.horario === "19:00" && !h.lotado && h.restantes >= sel.guests)
        || horarios.find((h) => !h.lotado && h.restantes >= sel.guests);
      horarioEscolhido = preferido ? preferido.horario : null;
    }
    renderHorarios();
  } catch (e) {
    horarios = []; horariosCarregados = true;
    $("horarios").innerHTML = "";
    $("horarios-estado").innerHTML = esc(e.message) +
      ' <button type="button" id="horarios-repetir">Tentar de novo</button>';
    const btn = $("horarios-repetir");
    if (btn) btn.addEventListener("click", carregarHorarios);
  }
}

$("horarios").addEventListener("change", (e) => {
  horarioEscolhido = e.target.value;
  $("campo-horario").classList.remove("invalido");
  atualizarResumosEscolha();
});

/* ---------- datas: hoje até +90 dias, padrão próximo sábado ---------- */
const hoje = new Date(); hoje.setHours(0, 0, 0, 0);
const limite = new Date(hoje); limite.setDate(hoje.getDate() + 90);
const proximoSabado = new Date(hoje);
proximoSabado.setDate(hoje.getDate() + ((6 - hoje.getDay() + 7) % 7 || 7));
for (const id of ["data", "aniv-data"]) {
  $(id).min = isoLocal(hoje);
  $(id).max = isoLocal(limite);
  $(id).value = isoLocal(proximoSabado);
}
const dataValida = (valor) => !!valor && valor >= isoLocal(hoje) && valor <= isoLocal(limite);

$("data").addEventListener("change", () => {
  $("campo-data").classList.remove("invalido");
  horarioEscolhido = null;
  carregarHorarios();
});

function definirUnidade(unidade) {
  sel.unidade = unidade;
  renderEscolhaUnidade();
  horarioEscolhido = null;
  carregarHorarios();
  atualizar(true);
}
$("escolha-unidade").addEventListener("change", (e) => definirUnidade(e.target.value));

/* ---------- navegação entre os 3 passos ---------- */
function atualizarResumosEscolha() {
  const base = getUnidade(sel.unidade).nome + " · " +
    ($("data").value ? dataExtenso($("data").value) : "sem data") +
    " · " + sel.guests + " pessoas";
  $("resumo-passo2").textContent = base;
  $("resumo-passo3").textContent = base + (horarioEscolhido ? " · às " + horarioEscolhido : "");
}

function mostrarPasso(passo) {
  sel.passo = passo;
  for (const n of [1, 2, 3]) {
    $("painel-passo-" + n).classList.toggle("oculto", n !== passo);
  }
  document.querySelectorAll("#passos-indicador li").forEach((li) => {
    const n = +li.dataset.passo;
    li.classList.toggle("ativo", n === passo);
    li.classList.toggle("feito", n < passo);
  });
  atualizarResumosEscolha();
}

$("btn-passo1").addEventListener("click", () => {
  const ok = dataValida($("data").value);
  $("campo-data").classList.toggle("invalido", !ok);
  if (!ok) { $("data").focus(); return; }
  carregarHorarios();
  mostrarPasso(2);
  irPara("reservar");
});
$("btn-voltar1").addEventListener("click", () => { mostrarPasso(1); irPara("reservar"); });
$("btn-passo2").addEventListener("click", () => {
  const ok = !!horarioEscolhido;
  $("campo-horario").classList.toggle("invalido", !ok);
  if (!ok) return;
  mostrarPasso(3);
  atualizar(true);
  irPara("reservar");
});
$("btn-voltar2").addEventListener("click", () => { mostrarPasso(2); irPara("reservar"); });

/* ---------- confirmação (reserva comum e aniversário) ---------- */
function mostrarMensagem(id, texto, ok) {
  const el = $(id);
  el.textContent = texto || "";
  el.className = "mensagem" + (texto ? " visivel " + (ok ? "ok-msg" : "erro-msg") : "");
}

function abrirConfirmacao(reserva, contexto) {
  const total = num(reserva.total, reserva.valor_total);
  $("conf-titulo").textContent = reserva.tipo === "aniversario"
    ? "Aniversário registrado" : "Reserva registrada";
  $("conf-codigo").textContent = reserva.codigo || "ZG-XXXXXX";
  const linhas = [
    ["Nome", reserva.nome || contexto.nome],
    ["Unidade", getUnidade(reserva.unidade || contexto.unidade).nome],
    ["Data", dataExtenso(reserva.data || contexto.data)],
    ["Horário", reserva.horario || contexto.horario],
    ["Grupo", (reserva.pessoas ?? contexto.guests) + " pessoas" +
      (reserva.tipo === "aniversario" ? " · aniversário" : " · " + getOccasion(contexto.occasion || sel.occasion).label)],
    ["Pacote", getPackage(reserva.pacote || contexto.pacote).name +
      " · " + (reserva.duracao_h ?? contexto.duracao) + "h de mesa"],
    ["Situação", rotuloStatus(reserva.status || "pendente") + " — a casa confirma em seguida"],
  ];
  if (total !== undefined) linhas.push(["Total estimado", formatBRL(total)]);
  $("conf-detalhes").innerHTML = linhas.map(([k, v]) =>
    "<div><dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd></div>").join("");
  const dlg = $("confirmacao");
  if (typeof dlg.showModal === "function") { dlg.showModal(); dlg.focus({ preventScroll: true }); }
  else dlg.setAttribute("open", "");
}
$("conf-fechar").addEventListener("click", () => $("confirmacao").close());
$("conf-nova").addEventListener("click", () => {
  $("confirmacao").close();
  mostrarPasso(1);
  irPara("unidades");
});
$("confirmacao").addEventListener("click", (e) => { if (e.target.id === "confirmacao") e.target.close(); });

/* ---------- envio da reserva (passo 3) ---------- */
let enviando = false;
$("form-reserva").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (enviando) return;
  if (sel.passo !== 3) { mostrarPasso(Math.min(3, sel.passo + 1)); return; }
  const nome = $("nome").value.trim();
  const telefone = $("telefone").value.trim();
  const data = $("data").value;
  const nomeOk = nome.length >= 2;
  const telOk = telefone.replace(/\D/g, "").length >= 10;
  $("campo-nome").classList.toggle("invalido", !nomeOk);
  $("campo-telefone").classList.toggle("invalido", !telOk);
  if (!nomeOk) { $("nome").focus(); return; }
  if (!telOk) { $("telefone").focus(); return; }
  if (!horarioEscolhido) { mostrarPasso(2); return; }
  mostrarMensagem("reserva-mensagem", "", false);
  enviando = true;
  const btn = $("btn-reservar");
  btn.disabled = true; btn.textContent = "Enviando reserva…";
  try {
    const dados = await api("/api/reservas", {
      method: "POST",
      body: {
        nome, telefone, data, horario: horarioEscolhido,
        pessoas: sel.guests, ocasiao: sel.occasion, pacote: sel.packageId,
        extras: sel.extras, duracao_h: sel.duration, taxa_servico: sel.includeService, pre_pedido: prePedidoPayload(),
        unidade: sel.unidade, tipo: "comum",
      },
    });
    const reserva = objetoDe(dados, "reserva");
    abrirConfirmacao(reserva, {
      nome, unidade: sel.unidade, data, horario: horarioEscolhido,
      guests: sel.guests, pacote: sel.packageId, duracao: sel.duration,
    });
    $("consulta-codigo").value = reserva.codigo || "";
    $("consulta-telefone").value = telefone;
    horarioEscolhido = null;
    carregarHorarios(); /* a lotação mudou com a nova reserva */
  } catch (erro) {
    mostrarMensagem("reserva-mensagem", erro.message, false);
    if (erro.status === 409) { horarioEscolhido = null; carregarHorarios(); mostrarPasso(2); }
  } finally {
    enviando = false;
    btn.disabled = false; btn.textContent = "Confirmar reserva";
  }
});
$("nome").addEventListener("input", () => $("campo-nome").classList.remove("invalido"));
$("telefone").addEventListener("input", () => $("campo-telefone").classList.remove("invalido"));

/* ---------- consulta pelo código ---------- */
$("btn-consultar").addEventListener("click", async () => {
  const codigo = $("consulta-codigo").value.trim().toUpperCase();
  const telefone = $("consulta-telefone").value.trim();
  const caixa = $("consulta-resultado");
  caixa.classList.add("visivel");
  if (!codigo || telefone.replace(/\D/g, "").length < 10) {
    caixa.textContent = "Informe o código da reserva e o telefone com DDD usado nela.";
    return;
  }
  caixa.textContent = "Consultando…";
  try {
    const dados = await api("/api/reservas/" + encodeURIComponent(codigo) +
      "?telefone=" + encodeURIComponent(telefone));
    const r = objetoDe(dados, "reserva");
    caixa.innerHTML = esc("Reserva " + (r.codigo || codigo) + ": ") + seloStatus(r.status || "pendente") +
      (r.data ? "<br>" + esc(dataExtenso(r.data)) + (r.horario ? " às " + esc(r.horario) : "") : "") +
      (r.pessoas ? " · " + esc(r.pessoas) + " pessoas" : "") +
      (num(r.total) !== undefined ? " · total estimado " + esc(formatBRL(num(r.total))) : "");
  } catch (erro) {
    caixa.textContent = erro.status === 404
      ? "Não encontramos reserva com esse código e telefone. Confira os dois e tente de novo."
      : erro.message;
  }
});

/* ---------- lista de espera do dia ---------- */
function textoPosicao(entrada) {
  if (entrada.status === "chamado") return "É a sua vez: chamamos pelo nome na porta!";
  if (entrada.status === "atendido") return "Você já foi atendido. Bom apetite!";
  if (entrada.status === "removido") return "Esta entrada saiu da fila. Se ainda quiser mesa hoje, entre de novo.";
  return "Você é o número " + entrada.posicao + " da fila";
}

let entrandoFila = false;
$("form-espera").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (entrandoFila) return;
  const nome = $("espera-nome").value.trim();
  const telefone = $("espera-telefone").value.trim();
  const pessoas = clampGuests(+$("espera-pessoas").value);
  const nomeOk = nome.length >= 2;
  const telOk = telefone.replace(/\D/g, "").length >= 10;
  $("campo-espera-nome").classList.toggle("invalido", !nomeOk);
  $("campo-espera-telefone").classList.toggle("invalido", !telOk);
  if (!nomeOk) { $("espera-nome").focus(); return; }
  if (!telOk) { $("espera-telefone").focus(); return; }
  mostrarMensagem("espera-mensagem", "", false);
  entrandoFila = true;
  const btn = $("btn-espera");
  btn.disabled = true; btn.textContent = "Entrando na fila…";
  try {
    const entrada = await api("/api/lista-espera", {
      method: "POST",
      body: { nome, telefone, unidade: $("espera-unidade").value, pessoas },
    });
    const caixa = $("espera-resultado");
    caixa.classList.remove("oculto");
    caixa.innerHTML =
      "<b>" + esc(textoPosicao(entrada)) + "</b> na " + esc(getUnidade(entrada.unidade).nome) +
      " (" + esc(entrada.pessoas) + " pessoas, hoje)." +
      (entrada.ja_estava ? "<br>Esse telefone já estava na fila — mantivemos a sua posição." : "") +
      '<br>Código da fila: <b class="codigo-fila">' + esc(entrada.codigo) + "</b>" +
      "<br>Chamamos pelo nome na porta. Guarde o código + telefone para consultar a posição.";
    $("espera-codigo").value = entrada.codigo || "";
    $("espera-consulta-telefone").value = telefone;
  } catch (erro) {
    mostrarMensagem("espera-mensagem", erro.message, false);
  } finally {
    entrandoFila = false;
    btn.disabled = false; btn.textContent = "Entrar na lista de espera de hoje";
  }
});

$("btn-espera-consultar").addEventListener("click", async () => {
  const codigo = $("espera-codigo").value.trim().toUpperCase();
  const telefone = $("espera-consulta-telefone").value.trim();
  const caixa = $("espera-consulta-resultado");
  caixa.classList.add("visivel");
  if (!codigo || telefone.replace(/\D/g, "").length < 10) {
    caixa.textContent = "Informe o código da fila e o telefone com DDD usado nela.";
    return;
  }
  caixa.textContent = "Consultando…";
  try {
    const entrada = await api("/api/lista-espera/" + encodeURIComponent(codigo) +
      "?telefone=" + encodeURIComponent(telefone));
    caixa.innerHTML = "<b>" + esc(textoPosicao(entrada)) + "</b> na " +
      esc(getUnidade(entrada.unidade).nome) + " (" + esc(entrada.pessoas) + " pessoas).";
  } catch (erro) {
    caixa.textContent = erro.status === 404
      ? "Não encontramos essa entrada na fila. Confira código e telefone."
      : erro.message;
  }
});

/* ---------- aniversário: horários, estimativa e envio ---------- */
let anivHorarios = [], seqAniv = 0, timerAniv = null;

async function carregarHorariosAniversario() {
  const data = $("aniv-data").value;
  const pessoas = clampGuests(+$("aniv-pessoas").value);
  const select = $("aniv-horario");
  if (!dataValida(data)) { select.innerHTML = '<option value="">Escolha a data primeiro</option>'; return; }
  select.innerHTML = '<option value="">Carregando horários…</option>';
  try {
    anivHorarios = await buscarHorarios(data, aniv.unidade);
    select.innerHTML = anivHorarios.map((h) => {
      const semLugar = h.lotado || h.restantes < pessoas;
      const rotulo = h.horario + (h.lotado || h.restantes <= 0 ? " — esgotado"
        : semLugar ? " — só " + h.restantes + " lugares"
        : " — " + h.restantes + " lugares livres");
      return '<option value="' + esc(h.horario) + '"' + (semLugar ? " disabled" : "") + ">" +
        esc(rotulo) + "</option>";
    }).join("");
    const livre = anivHorarios.find((h) => !h.lotado && h.restantes >= pessoas);
    if (livre) select.value = livre.horario;
  } catch (_) {
    select.innerHTML = '<option value="">Não foi possível carregar os horários</option>';
  }
}

async function atualizarAniversario() {
  const pkg = getPackage(aniv.pacote);
  const pessoas = clampGuests(+$("aniv-pessoas").value);
  $("aniv-minimo").textContent = "O pacote " + pkg.name + " pede pelo menos " +
    (pkg.minimo || 1) + " pessoas pagantes. Criança até 5 anos não paga.";
  $("aniv-resumo-escolha").textContent = pkg.name + " · " + getUnidade(aniv.unidade).nome +
    " · " + pessoas + " pessoas · mesa por até " + pkg.includedHours + "h";
  const seq = ++seqAniv;
  const { est, doServidor } = await pedirEstimativa(
    { pessoas, pacote: aniv.pacote, extras: aniv.extras, duracao_h: pkg.includedHours, taxa_servico: aniv.includeService },
    pessoas, pkg, aniv.extras, pkg.includedHours, aniv.includeService);
  if (seq !== seqAniv) return;
  $("aniv-total").textContent = formatBRL(est.total);
  $("aniv-por-pessoa").textContent = formatBRL(est.perPerson);
  $("aniv-detalhe").textContent = (aniv.includeService ? "com taxa de serviço de 10%" : "sem taxa de serviço") +
    (doServidor ? " · calculado pelo servidor" : " · estimativa local (servidor indisponível)");
}

function agendarAniversario(recarregarHorarios) {
  if (recarregarHorarios) carregarHorariosAniversario();
  clearTimeout(timerAniv);
  timerAniv = setTimeout(atualizarAniversario, 200);
}

$("aniv-unidade").addEventListener("change", (e) => { aniv.unidade = e.target.value; agendarAniversario(true); });
$("aniv-data").addEventListener("change", () => {
  $("campo-aniv-data").classList.remove("invalido");
  agendarAniversario(true);
});
$("aniv-pessoas").addEventListener("input", () => agendarAniversario(true));
$("aniv-extras").addEventListener("change", () => {
  aniv.extras = [...document.querySelectorAll('input[name="aniv-extra"]:checked')].map((x) => x.value);
  agendarAniversario(false);
});
$("aniv-taxa").addEventListener("change", (e) => { aniv.includeService = e.target.checked; agendarAniversario(false); });

let enviandoAniv = false;
$("form-aniversario").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (enviandoAniv) return;
  const pkg = getPackage(aniv.pacote);
  const nome = $("aniv-nome").value.trim();
  const telefone = $("aniv-telefone").value.trim();
  const data = $("aniv-data").value;
  const horario = $("aniv-horario").value;
  const pessoas = clampGuests(+$("aniv-pessoas").value);
  const nomeOk = nome.length >= 2;
  const telOk = telefone.replace(/\D/g, "").length >= 10;
  const dataOk = dataValida(data);
  $("campo-aniv-nome").classList.toggle("invalido", !nomeOk);
  $("campo-aniv-telefone").classList.toggle("invalido", !telOk);
  $("campo-aniv-data").classList.toggle("invalido", !dataOk);
  $("campo-aniv-horario").classList.toggle("invalido", !horario);
  if (pessoas < (pkg.minimo || 1)) {
    mostrarMensagem("aniv-mensagem",
      "O pacote " + pkg.name + " pede pelo menos " + pkg.minimo + " pessoas. Aumente os convidados ou escolha outro pacote.", false);
    $("aniv-pessoas").focus();
    return;
  }
  if (!nomeOk) { $("aniv-nome").focus(); return; }
  if (!telOk) { $("aniv-telefone").focus(); return; }
  if (!dataOk) { $("aniv-data").focus(); return; }
  if (!horario) {
    mostrarMensagem("aniv-mensagem", "Escolha um horário com lugares para a festa.", false);
    return;
  }
  mostrarMensagem("aniv-mensagem", "", false);
  enviandoAniv = true;
  const btn = $("btn-aniversario");
  btn.disabled = true; btn.textContent = "Reservando a festa…";
  try {
    const dados = await api("/api/reservas", {
      method: "POST",
      body: {
        nome, telefone, data, horario, pessoas,
        ocasiao: "aniversario", pacote: aniv.pacote, extras: aniv.extras,
        duracao_h: pkg.includedHours, taxa_servico: aniv.includeService,
        unidade: aniv.unidade, tipo: "aniversario",
      },
    });
    const reserva = objetoDe(dados, "reserva");
    abrirConfirmacao(reserva, {
      nome, unidade: aniv.unidade, data, horario, guests: pessoas,
      pacote: aniv.pacote, duracao: pkg.includedHours,
    });
    $("consulta-codigo").value = reserva.codigo || "";
    $("consulta-telefone").value = telefone;
    carregarHorariosAniversario();
    carregarHorarios();
  } catch (erro) {
    mostrarMensagem("aniv-mensagem", erro.message, false);
    if (erro.status === 409) carregarHorariosAniversario();
  } finally {
    enviandoAniv = false;
    btn.disabled = false; btn.textContent = "Reservar o aniversário";
  }
});

/* ---------- header ao rolar ---------- */
const cabecalho = $("cabecalho");
const aoRolar = () => cabecalho.classList.toggle("rolou", window.scrollY > 40);
window.addEventListener("scroll", aoRolar, { passive: true }); aoRolar();

/* ---------- arranque (aceita ?unidade=&passo= para link direto) ---------- */
renderHub();
renderEscolhaUnidade();
renderOpcoes();
const params = new URLSearchParams(window.location.search);
if (params.get("unidade") && UNIDADES.some((u) => u.id === params.get("unidade"))) {
  sel.unidade = params.get("unidade");
  aniv.unidade = sel.unidade;
  renderEscolhaUnidade();
}
mostrarPasso([1, 2, 3].includes(+params.get("passo")) ? +params.get("passo") : 1);
/* Deep-link com #âncora (ex.: #unidades, ?passo=2#reservar): rola direto
   para a seção, sem a animação suave atrapalhar a chegada. */
function rolarParaAncora() {
  if (!window.location.hash) return;
  const alvo = document.querySelector(window.location.hash);
  if (alvo) alvo.scrollIntoView({ behavior: "instant", block: "start" });
}
rolarParaAncora();
atualizar(true);
carregarCatalogo().then(() => {
  atualizar(true);
  carregarHorarios();
  agendarAniversario(true);
  rolarParaAncora(); /* o catálogo pode mudar alturas; reposiciona */
});
carregarHorarios();
agendarAniversario(true);
