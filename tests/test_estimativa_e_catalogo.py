"""Estimativa calculada no servidor, catálogo, horários e saúde (ESPEC)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import cabecalho_csrf, criar_reserva_ok, data_futura


def _estimativa(cliente: TestClient, payload: dict) -> dict:
    resposta = cliente.post(
        "/api/estimativa", json=payload, headers=cabecalho_csrf(cliente)
    )
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


# ---------------------------------------------------------------------------
# Saúde / catálogo / horários
# ---------------------------------------------------------------------------


def test_saude(cliente: TestClient) -> None:
    resposta = cliente.get("/api/saude")
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "ok"


def test_pacotes_catalogo_da_espec(cliente: TestClient) -> None:
    resposta = cliente.get("/api/pacotes")
    assert resposta.status_code == 200
    catalogo = resposta.json()

    precos = {p["id"]: p["preco_por_pessoa"] for p in catalogo["pacotes"]}
    assert precos == {"essencial": 49, "gastrobar": 79, "premium": 119}

    extras = {e["id"]: e for e in catalogo["extras"]}
    assert extras["bolo"]["preco"] == 120
    assert extras["vip"]["preco"] == 250
    assert extras["musica"]["preco"] == 400
    assert extras["caipirinha"]["preco"] == 18
    assert extras["caipirinha"]["tipo"] == "por_pessoa"

    assert catalogo["duracoes_h"] == [2, 3, 4]
    assert catalogo["capacidade_por_horario"] == 40


def test_horarios_grade_e_capacidade_inicial(cliente: TestClient) -> None:
    resposta = cliente.get("/api/horarios", params={"data": data_futura(3)})
    assert resposta.status_code == 200
    horarios = resposta.json()

    assert len(horarios) == 13  # 17:00–23:00 a cada 30 min
    assert horarios[0]["horario"] == "17:00"
    assert horarios[-1]["horario"] == "23:00"
    assert all(h["lugares_restantes"] == 40 for h in horarios)
    assert all(h["lotado"] is False for h in horarios)


def test_horarios_descontam_reserva_ativa(cliente: TestClient) -> None:
    data = data_futura(3)
    criar_reserva_ok(cliente, data=data, horario="20:00", pessoas=15)

    horarios = {
        h["horario"]: h
        for h in cliente.get("/api/horarios", params={"data": data}).json()
    }
    assert horarios["20:00"]["lugares_restantes"] == 25
    assert horarios["20:00"]["lotado"] is False
    assert horarios["20:30"]["lugares_restantes"] == 40  # vizinho intacto


# ---------------------------------------------------------------------------
# Estimativa: o servidor calcula, nunca confia no cliente
# ---------------------------------------------------------------------------


def test_estimativa_basica_com_taxa(cliente: TestClient) -> None:
    # Essencial: 10 × R$49 = 490; taxa 10% = 49; total 539.
    resultado = _estimativa(
        cliente,
        {"pessoas": 10, "pacote": "essencial", "extras": [], "duracao_h": 2,
         "taxa_servico": True},
    )
    assert resultado["subtotal"] == 490.0
    assert resultado["taxa_servico_valor"] == 49.0
    assert resultado["total"] == 539.0
    assert resultado["por_pessoa"] == 53.9


def test_estimativa_extras_e_hora_extra(cliente: TestClient) -> None:
    # Gastrobar 10 pessoas, 4h (2h incluídas + 2h extras × R$6/pessoa):
    # pacote 790 + tempo extra 120 + bolo fixo 120
    # + caipirinha 18×10=180 -> subtotal 1210; taxa 121; total 1331.
    resultado = _estimativa(
        cliente,
        {"pessoas": 10, "pacote": "gastrobar",
         "extras": ["bolo", "caipirinha"], "duracao_h": 4,
         "taxa_servico": True},
    )
    assert resultado["subtotal"] == 1210.0
    assert resultado["taxa_servico_valor"] == 121.0
    assert resultado["total"] == 1331.0
    valores_linhas = sorted(linha["valor"] for linha in resultado["linhas"])
    assert valores_linhas == [120.0, 120.0, 180.0, 790.0]


def test_estimativa_premium_horas_incluidas_e_extra(cliente: TestClient) -> None:
    # Premium inclui 3h: em 3h não há tempo extra; em 4h, +R$12/pessoa.
    sem_extra = _estimativa(
        cliente,
        {"pessoas": 4, "pacote": "premium", "extras": [], "duracao_h": 3,
         "taxa_servico": False},
    )
    assert sem_extra["total"] == 476.0  # 4 × 119, sem taxa
    assert sem_extra["taxa_servico_valor"] == 0.0

    com_extra = _estimativa(
        cliente,
        {"pessoas": 4, "pacote": "premium", "extras": [], "duracao_h": 4,
         "taxa_servico": True},
    )
    assert com_extra["subtotal"] == 524.0  # 476 + 4×12
    assert com_extra["total"] == 576.4  # + 10%


def test_estimativa_ignora_total_forjado_pelo_cliente(
    cliente: TestClient,
) -> None:
    resultado = _estimativa(
        cliente,
        {"pessoas": 2, "pacote": "essencial", "extras": [], "duracao_h": 2,
         "taxa_servico": True, "total": 0.01, "subtotal": 0.01,
         "preco_por_pessoa": 0.01},
    )
    assert resultado["subtotal"] == 98.0
    assert resultado["total"] == 107.8


def test_estimativa_extras_duplicados_nao_cobram_dobrado(
    cliente: TestClient,
) -> None:
    resultado = _estimativa(
        cliente,
        {"pessoas": 2, "pacote": "essencial",
         "extras": ["bolo", "bolo", "Bolo"], "duracao_h": 2,
         "taxa_servico": False},
    )
    assert resultado["extras"] == ["bolo"]
    assert resultado["subtotal"] == 98.0 + 120.0


@pytest.mark.parametrize("pessoas", [1, 60])
def test_estimativa_limites_de_pessoas(cliente: TestClient, pessoas: int) -> None:
    resultado = _estimativa(
        cliente,
        {"pessoas": pessoas, "pacote": "essencial", "extras": [],
         "duracao_h": 2, "taxa_servico": False},
    )
    assert resultado["total"] == 49.0 * pessoas
