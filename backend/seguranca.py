"""Segurança: senhas (Argon2), sessão, CSRF, rate limit e headers.

Resumo das decisões (didático):
- Senha do dono: guardamos só o hash Argon2, nunca a senha em si.
- Sessão: token opaco aleatório vai no cookie httpOnly; no banco fica só o
  HMAC do token. Se o banco vazar, ninguém consegue montar o cookie.
- CSRF: double-submit — cookie `csrf` (legível pelo JS) + header
  `X-CSRF-Token` com o mesmo valor em todo POST/PATCH.
- Rate limit: contadores em memória por IP (suficiente para uso local;
  em produção com vários processos, usar Redis ou similar).
- Nenhum segredo no código: tudo vem de variáveis de ambiente.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# ---------------------------------------------------------------------------
# Senhas (Argon2)
# ---------------------------------------------------------------------------

_hasher = PasswordHasher()  # parâmetros padrão seguros da biblioteca
_hash_dummy: str | None = None
# Trava global da conferência de senha (A1): Argon2 é caro de propósito
# (~270 ms e dezenas de MB por conferência); sem serializar, um lote de
# logins em paralelo satura CPU/memória e derruba o site para todo mundo.
# Com a trava, no máximo uma conferência roda por vez.
_trava_conferencia_senha = threading.Lock()


def gerar_hash_senha(senha: str) -> str:
    """Hash Argon2 da senha (com salt aleatório embutido no próprio hash)."""
    return _hasher.hash(senha)


def conferir_senha(senha: str, hash_armazenado: str | None) -> bool:
    """Confere a senha contra o hash.

    Se o e-mail não existe (hash None), conferimos contra um hash dummy
    para o tempo de resposta não denunciar se o e-mail está cadastrado.
    """
    global _hash_dummy
    # A trava também protege a criação preguiçosa do hash dummy (M4):
    # quem chama com e-mail inexistente SEMPRE paga um Argon2, igual a
    # quem erra a senha de um e-mail que existe.
    with _trava_conferencia_senha:
        if hash_armazenado is None:
            if _hash_dummy is None:
                _hash_dummy = _hasher.hash(secrets.token_urlsafe(16))
            hash_armazenado = _hash_dummy
        try:
            return _hasher.verify(hash_armazenado, senha)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False


# ---------------------------------------------------------------------------
# Sessão (token opaco + HMAC no banco)
# ---------------------------------------------------------------------------

NOME_COOKIE_SESSAO = "sessao"
NOME_COOKIE_CSRF = "csrf"
HEADER_CSRF = "X-CSRF-Token"
DURACAO_SESSAO_SEGUNDOS = 8 * 60 * 60  # 8 horas


def gerar_token() -> str:
    """Token aleatório de alta entropia (sessão ou CSRF)."""
    return secrets.token_urlsafe(32)


def hmac_do_token(token: str, segredo: bytes) -> str:
    """HMAC-SHA256 do token de sessão — é isto que fica gravado no banco."""
    return hmac.new(segredo, token.encode("utf-8"), hashlib.sha256).hexdigest()


def tokens_iguais(a: str | None, b: str | None) -> bool:
    """Comparação em tempo constante (evita vazamento por timing)."""
    if not a or not b:
        return False
    return hmac.compare_digest(a, b)


def https_ativado() -> bool:
    """RESERVAS_HTTPS=1/true/sim liga o atributo Secure dos cookies."""
    return os.environ.get("RESERVAS_HTTPS", "").strip().lower() in {
        "1",
        "true",
        "sim",
        "yes",
    }


# ---------------------------------------------------------------------------
# Rate limit em memória (janela deslizante por chave, normalmente o IP)
# ---------------------------------------------------------------------------


class LimitadorTaxa:
    """Limita quantas vezes uma chave pode agir dentro de uma janela.

    Uso típico:
    - `excedeu(chave)`: já passou do limite? (sem registrar)
    - `registrar(chave)`: anota uma ocorrência (ex.: login que falhou)
    - `tentar(chave)`: registra e diz se ainda está dentro do limite
    - `limpar(chave)`: zera (ex.: depois de um login bem-sucedido)
    """

    def __init__(self, limite: int, janela_segundos: float) -> None:
        self.limite = limite
        self.janela = janela_segundos
        self._eventos: dict[str, deque[float]] = {}
        self._trava = threading.Lock()
        # M5: poda periódica das chaves expiradas. Sem ela, cada chave
        # nova (no login, IP|e-mail controlado pelo atacante) ficava no
        # dicionário para sempre e a memória crescia sem teto.
        self._intervalo_limpeza = min(janela_segundos, 60.0)
        self._ultima_limpeza = time.monotonic()

    def _podar_fila(self, fila: deque[float], agora: float) -> None:
        limite_tempo = agora - self.janela
        while fila and fila[0] <= limite_tempo:
            fila.popleft()

    def _limpar_expiradas(self, agora: float) -> None:
        """Apaga toda chave cuja janela já venceu. Exige a trava tomada."""
        for chave in list(self._eventos):
            fila = self._eventos[chave]
            self._podar_fila(fila, agora)
            if not fila:
                del self._eventos[chave]
        self._ultima_limpeza = agora

    def _talvez_limpar(self, agora: float) -> None:
        """Limpeza oportunista, no máximo 1× por intervalo (exige a trava).

        Limitar a frequência evita que a própria poda vire custo quadrático
        sob enxurrada de chaves novas ainda dentro da janela.
        """
        if agora - self._ultima_limpeza >= self._intervalo_limpeza:
            self._limpar_expiradas(agora)

    def _fila_viva(self, chave: str, agora: float) -> deque[float] | None:
        """Fila da chave já podada, ou None (apagando a chave se esvaziou).

        Nunca cria chave: só consultar (`excedeu`) não pode plantar uma
        entrada permanente no dicionário.
        """
        fila = self._eventos.get(chave)
        if fila is None:
            return None
        self._podar_fila(fila, agora)
        if not fila:
            del self._eventos[chave]
            return None
        return fila

    def excedeu(self, chave: str) -> bool:
        with self._trava:
            agora = time.monotonic()
            self._talvez_limpar(agora)
            fila = self._fila_viva(chave, agora)
            return fila is not None and len(fila) >= self.limite

    def registrar(self, chave: str) -> None:
        with self._trava:
            agora = time.monotonic()
            self._talvez_limpar(agora)
            fila = self._fila_viva(chave, agora)
            if fila is None:
                fila = self._eventos[chave] = deque()
            fila.append(agora)

    def tentar(self, chave: str) -> bool:
        """Registra a tentativa; False se o limite já tinha sido atingido."""
        with self._trava:
            agora = time.monotonic()
            self._talvez_limpar(agora)
            fila = self._fila_viva(chave, agora)
            if fila is not None and len(fila) >= self.limite:
                return False
            if fila is None:
                fila = self._eventos[chave] = deque()
            fila.append(agora)
            return True

    def limpar(self, chave: str) -> None:
        with self._trava:
            self._eventos.pop(chave, None)


# Limites (por IP). Login é o mais forte: a tentativa é reservada ANTES
# de conferir a senha (ver reservar_tentativa_login) e o sucesso limpa o
# contador da chave, para não punir quem acerta a senha.
LIMITADOR_LOGIN_FALHAS = LimitadorTaxa(limite=10, janela_segundos=5 * 60)
# Teto global de tentativas de login (todos os IPs/e-mails somados): mesmo
# distribuindo o ataque, o Argon2 roda no máximo 30×/min (~8 s de CPU/min,
# ainda por cima serializado pela trava de conferência).
LIMITADOR_LOGIN_GLOBAL = LimitadorTaxa(limite=30, janela_segundos=60)
LIMITADOR_RESERVAS = LimitadorTaxa(limite=90, janela_segundos=60)
LIMITADOR_LISTA_ESPERA = LimitadorTaxa(limite=90, janela_segundos=60)
LIMITADOR_ESTIMATIVA = LimitadorTaxa(limite=120, janela_segundos=60)
LIMITADOR_CONSULTA = LimitadorTaxa(limite=60, janela_segundos=60)
LIMITADOR_HORARIOS = LimitadorTaxa(limite=120, janela_segundos=60)
LIMITADOR_DONO = LimitadorTaxa(limite=120, janela_segundos=60)

# Trava global da reserva de tentativa de login (A1): conferir os dois
# limites e registrar a tentativa é uma operação só. Antes, conferir e
# registrar eram passos separados com um Argon2 no meio, e requisições
# simultâneas passavam todas juntas furando o limite.
_trava_reserva_login = threading.Lock()


def reservar_tentativa_login(chave: str) -> bool:
    """Reserva atomicamente uma tentativa de login para `chave` (IP|e-mail).

    Devolve False (sem registrar nada) se o limite da chave ou o teto
    global já tiver sido atingido — nesse caso nem o Argon2 deve rodar.
    Quem acerta a senha limpa o contador da chave depois (o global fica,
    pois ele mede custo de CPU, não culpa).
    """
    with _trava_reserva_login:
        if LIMITADOR_LOGIN_FALHAS.excedeu(chave):
            return False
        if LIMITADOR_LOGIN_GLOBAL.excedeu("global"):
            return False
        LIMITADOR_LOGIN_FALHAS.registrar(chave)
        LIMITADOR_LOGIN_GLOBAL.registrar("global")
        return True


# ---------------------------------------------------------------------------
# Headers de segurança / CSP
# ---------------------------------------------------------------------------

# CSP: só recursos próprios, com exceção das fontes do Google usadas pelo
# design aprovado. Sem 'unsafe-inline' (B3): o front não tem <script>,
# <style> nem atributo style= embutido — tudo vem de comum.js/index.js/
# painel.js e estilo.css externos, então a CSP pode barrar inline de verdade.
CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def headers_seguranca() -> dict[str, str]:
    headers = {
        "Content-Security-Policy": CSP,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if https_ativado():
        # HSTS só faz sentido (e só é respeitado) sobre HTTPS.
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers
