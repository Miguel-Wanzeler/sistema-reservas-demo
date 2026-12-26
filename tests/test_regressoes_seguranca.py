"""Regressões da revisão de segurança (docs/revisao-seguranca.md).

Cobre os achados corrigidos: A1 (rate limit do login furável em paralelo),
M3 (trocar senha não revogava sessões), M4 (hash dummy nunca rodava),
M5 (limitador guardava chave para sempre) e M6 (horários sem rate limit).
M1/M6-extras, M7 e B3 têm regressão nos arquivos de teste de cada área.
"""

from __future__ import annotations

import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, seguranca
from conftest import DONO_EMAIL, cabecalho_csrf, data_futura, fazer_login


# ---------------------------------------------------------------------------
# A1 — reserva atômica da tentativa de login + teto global
# ---------------------------------------------------------------------------


def test_a1_reserva_login_paralela_nao_fura_limite(caminho_banco: Path) -> None:
    # 20 tentativas simultâneas da mesma chave: só 10 reservam (o limite),
    # as outras 10 são barradas ANTES de qualquer Argon2 rodar.
    with ThreadPoolExecutor(max_workers=20) as executor:
        resultados = list(
            executor.map(
                seguranca.reservar_tentativa_login,
                ["1.2.3.4|dono@teste.local"] * 20,
            )
        )
    assert resultados.count(True) == 10
    assert resultados.count(False) == 10


def test_a1_teto_global_login(caminho_banco: Path) -> None:
    # Distribuindo por chaves diferentes (IPs/e-mails variados), o teto
    # global de 30/min ainda segura o custo total de Argon2.
    with ThreadPoolExecutor(max_workers=20) as executor:
        resultados = list(
            executor.map(
                seguranca.reservar_tentativa_login,
                [f"10.0.0.{i}|alguem{i}@teste.local" for i in range(40)],
            )
        )
    assert resultados.count(True) == 30
    assert resultados.count(False) == 10


# ---------------------------------------------------------------------------
# M3 — trocar a senha revoga as sessões abertas
# ---------------------------------------------------------------------------


def test_m3_trocar_senha_derruba_sessao_aberta(cliente_dono: TestClient) -> None:
    assert cliente_dono.get("/api/dono/eu").status_code == 200

    # Mesmo caminho do scripts/criar_dono.py ao trocar a senha.
    db.criar_ou_atualizar_dono(
        DONO_EMAIL, seguranca.gerar_hash_senha("nova-senha-forte")
    )

    # O cookie antigo não vale mais...
    assert cliente_dono.get("/api/dono/eu").status_code == 401
    # ...e a senha nova entra normalmente.
    resposta = cliente_dono.post(
        "/api/dono/login",
        json={"email": DONO_EMAIL, "senha": "nova-senha-forte"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert resposta.status_code == 200, resposta.text
    assert cliente_dono.get("/api/dono/eu").status_code == 200


# ---------------------------------------------------------------------------
# M4 — hash dummy roda mesmo com e-mail inexistente
# ---------------------------------------------------------------------------


def test_m4_login_email_inexistente_confere_contra_dummy(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    chamadas: list[str | None] = []
    conferir_original = seguranca.conferir_senha

    def conferir_espiao(senha: str, hash_armazenado: str | None) -> bool:
        chamadas.append(hash_armazenado)
        return conferir_original(senha, hash_armazenado)

    monkeypatch.setattr(seguranca, "conferir_senha", conferir_espiao)
    resposta = cliente.post(
        "/api/dono/login",
        json={"email": "ninguem@teste.local", "senha": "qualquer-senha"},
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 401
    # Sem curto-circuito: conferiu uma vez, com hash None (caminho dummy).
    assert chamadas == [None]


def test_m4_conferir_senha_sem_hash_usa_dummy_e_rejeita() -> None:
    assert seguranca.conferir_senha("qualquer-senha", None) is False
    assert seguranca._hash_dummy is not None  # dummy foi criado e usado


# ---------------------------------------------------------------------------
# M5 — limitador limpa chaves expiradas e não cria chave ao só consultar
# ---------------------------------------------------------------------------


def test_m5_limitador_apaga_chaves_expiradas() -> None:
    limitador = seguranca.LimitadorTaxa(limite=5, janela_segundos=60)
    agora = time.monotonic()
    # Chaves velhas, como as de e-mails únicos de um ataque passado.
    for i in range(50):
        limitador._eventos[f"velha-{i}"] = deque([agora - 3600])
    limitador._ultima_limpeza = 0.0  # força a poda na próxima operação

    assert limitador.tentar("nova") is True
    assert list(limitador._eventos) == ["nova"]


def test_m5_excedeu_nao_cria_chave() -> None:
    limitador = seguranca.LimitadorTaxa(limite=5, janela_segundos=60)
    assert limitador.excedeu("nunca-vista") is False
    assert "nunca-vista" not in limitador._eventos


def test_m5_chave_expirada_some_apos_janela() -> None:
    limitador = seguranca.LimitadorTaxa(limite=1, janela_segundos=0.05)
    assert limitador.tentar("chave") is True
    assert limitador.tentar("chave") is False  # dentro da janela, barra
    time.sleep(0.06)
    assert limitador.excedeu("chave") is False
    assert "chave" not in limitador._eventos  # esvaziou -> chave apagada


# ---------------------------------------------------------------------------
# M6 — GET /api/horarios tem rate limit
# ---------------------------------------------------------------------------


def test_m6_horarios_com_rate_limit(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        seguranca,
        "LIMITADOR_HORARIOS",
        seguranca.LimitadorTaxa(limite=3, janela_segundos=60),
    )
    for _ in range(3):
        resposta = cliente.get("/api/horarios", params={"data": data_futura(3)})
        assert resposta.status_code == 200
    resposta = cliente.get("/api/horarios", params={"data": data_futura(3)})
    assert resposta.status_code == 429


def test_login_certo_continua_funcionando_apos_reserva(
    cliente: TestClient,
) -> None:
    # A reserva prévia da tentativa não pode punir quem acerta: sucesso
    # limpa o contador da chave e logins repetidos seguem entrando.
    for _ in range(3):
        fazer_login(cliente)
        assert cliente.get("/api/dono/eu").status_code == 200
