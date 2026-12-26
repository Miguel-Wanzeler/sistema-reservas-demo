"use strict";
/* Zero Grau Restaurante da Família — utilidades compartilhadas (index + painel).
   Contrato da API: docs/ESPEC.md. CSRF double-submit: cookie "csrf"
   lido aqui e enviado no header X-CSRF-Token em toda escrita. */

const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const _brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const formatBRL = (v) => _brl.format(Number(v) || 0).replace(/\u00a0/g, " ");

function lerCookie(nome) {
  for (const parte of document.cookie.split(";")) {
    const [chave, ...resto] = parte.trim().split("=");
    if (chave === nome) return decodeURIComponent(resto.join("="));
  }
  return null;
}

/* Mensagem amigável a partir do corpo de erro do FastAPI ({detail: ...}). */
function mensagemDeErro(corpo, status) {
  const d = corpo && (corpo.detail ?? corpo.mensagem ?? corpo.message ?? corpo.erro);
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d) && d.length) {
    return d.map((e) => (typeof e === "string" ? e : e.msg || "")).filter(Boolean).join(" ");
  }
  if (status === 401) return "Sessão expirada ou login necessário.";
  if (status === 403) return "Verificação de segurança falhou. Recarregue a página e tente de novo.";
  if (status === 409) return "Esse horário acabou de lotar para o tamanho do seu grupo.";
  if (status === 429) return "Muitas tentativas em pouco tempo. Aguarde um instante e tente de novo.";
  return "Algo não saiu como esperado. Tente de novo em instantes.";
}

class ErroApi extends Error {
  constructor(status, corpo) {
    super(mensagemDeErro(corpo, status));
    this.status = status;
    this.corpo = corpo;
  }
}

/* Chama a API (mesma origem). Escrita leva X-CSRF-Token do cookie;
   se o cookie ainda não existir / for recusado (403), busca um novo
   via GET /api/saude e repete a chamada uma única vez. */
async function api(caminho, opcoes = {}, _repetiu = false) {
  const metodo = (opcoes.method || "GET").toUpperCase();
  const headers = { Accept: "application/json", ...(opcoes.headers || {}) };
  let body;
  if (opcoes.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opcoes.body);
  }
  if (metodo !== "GET") {
    const token = lerCookie("csrf");
    if (token) headers["X-CSRF-Token"] = token;
  }
  let resp;
  try {
    resp = await fetch(caminho, { method: metodo, headers, body, credentials: "same-origin" });
  } catch (_) {
    throw new ErroApi(0, { detail: "Não foi possível falar com o servidor. Confira a conexão e tente de novo." });
  }
  if (resp.status === 403 && metodo !== "GET" && !_repetiu) {
    try { await fetch("/api/saude", { credentials: "same-origin" }); } catch (_) { /* segue p/ erro */ }
    if (lerCookie("csrf")) return api(caminho, opcoes, true);
  }
  const texto = await resp.text();
  let dados = null;
  if (texto) { try { dados = JSON.parse(texto); } catch (_) { dados = null; } }
  if (!resp.ok) throw new ErroApi(resp.status, dados);
  return dados;
}

/* "2026-12-31" -> "quinta-feira, 31 de dezembro de 2026" (capitalizado) */
function dataExtenso(iso) {
  if (!iso) return "";
  const d = new Date(String(iso).slice(0, 10) + "T12:00:00");
  if (Number.isNaN(d.getTime())) return String(iso);
  const s = new Intl.DateTimeFormat("pt-BR",
    { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(d);
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function isoLocal(d) {
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") +
    "-" + String(d.getDate()).padStart(2, "0");
}

const ROTULO_STATUS = {
  pendente: "Pendente", confirmada: "Confirmada", cancelada: "Cancelada",
  aguardando: "Aguardando", chamado: "Chamado", atendido: "Atendido",
  removido: "Removido",
};
const rotuloStatus = (s) => ROTULO_STATUS[s] || String(s || "—");
const seloStatus = (s) =>
  '<span class="status status-' + esc(s || "pendente") + '">' + esc(rotuloStatus(s)) + "</span>";

/* Desembrulha respostas que podem vir como lista pura ou {chave: [...]}. */
function listaDe(dados, chave) {
  if (Array.isArray(dados)) return dados;
  if (dados && Array.isArray(dados[chave])) return dados[chave];
  return [];
}
/* Desembrulha {reserva: {...}} / {dono: {...}} quando o servidor aninha. */
function objetoDe(dados, chave) {
  if (dados && typeof dados === "object" && dados[chave] && typeof dados[chave] === "object") {
    return dados[chave];
  }
  return dados || {};
}
