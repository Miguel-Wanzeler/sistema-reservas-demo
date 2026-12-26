"""Reserva (201), lotação (409) e consulta por código + telefone (ESPEC)."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from conftest import cabecalho_csrf, criar_reserva_ok, data_futura, payload_reserva


def test_criar_reserva_201_codigo_status_e_total_do_servidor(
    cliente: TestClient,
) -> None:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(pessoas=4, pacote="gastrobar", total=0.01),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 201, resposta.text
    reserva = resposta.json()

    assert re.fullmatch(r"ZG-[A-Z0-9]{6}", reserva["codigo"])
    assert reserva["status"] == "pendente"
    # Total recalculado no servidor: 4×79=316 + 10% = 347,60 (não o 0,01).
    assert reserva["total"] == 347.6
    assert reserva["telefone"] == "21987654321"  # normalizado, só dígitos
    assert reserva["estimativa"]["total"] == reserva["total"]


def test_reserva_sem_csrf_403_e_nada_criado(cliente: TestClient) -> None:
    resposta = cliente.post("/api/reservas", json=payload_reserva())
    assert resposta.status_code == 403

    horarios = cliente.get(
        "/api/horarios", params={"data": data_futura(7)}
    ).json()
    assert all(h["lugares_restantes"] == 40 for h in horarios)


def test_lotacao_exata_depois_409(cliente: TestClient) -> None:
    data = data_futura(5)
    criar_reserva_ok(cliente, data=data, horario="19:00", pessoas=40)

    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(data=data, horario="19:00", pessoas=1),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 409

    horarios = {
        h["horario"]: h
        for h in cliente.get("/api/horarios", params={"data": data}).json()
    }
    assert horarios["19:00"] == {
        "horario": "19:00",
        "lugares_restantes": 0,
        "lotado": True,
    }
    # Outro horário do mesmo dia continua livre.
    criar_reserva_ok(cliente, data=data, horario="19:30", pessoas=40)


def test_lotacao_parcial_soma_pessoas(cliente: TestClient) -> None:
    data = data_futura(5)
    criar_reserva_ok(cliente, data=data, horario="21:00", pessoas=30)

    # 30 + 11 estoura a capacidade de 40 -> 409.
    estourou = cliente.post(
        "/api/reservas",
        json=payload_reserva(data=data, horario="21:00", pessoas=11),
        headers=cabecalho_csrf(cliente),
    )
    assert estourou.status_code == 409

    # 30 + 10 cabe exatamente -> 201.
    criar_reserva_ok(cliente, data=data, horario="21:00", pessoas=10)


def test_reserva_acima_da_capacidade_409_nao_422(cliente: TestClient) -> None:
    # pessoas=41 é válido na validação (1–60), mas não cabe em 40 lugares.
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(pessoas=41),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 409


def test_data_limite_90_dias_aceita(cliente: TestClient) -> None:
    criar_reserva_ok(cliente, data=data_futura(90), pessoas=2)


# ---------------------------------------------------------------------------
# Consulta por código + telefone
# ---------------------------------------------------------------------------


def test_consulta_codigo_e_telefone_corretos(cliente: TestClient) -> None:
    reserva = criar_reserva_ok(cliente)

    resposta = cliente.get(
        f"/api/reservas/{reserva['codigo']}",
        params={"telefone": "21987654321"},
    )
    assert resposta.status_code == 200
    assert resposta.json()["codigo"] == reserva["codigo"]
    assert resposta.json()["status"] == "pendente"
    # M7: resposta enxuta — só o que a tela mostra, sem nome/telefone.
    assert set(resposta.json()) == {
        "status",
        "codigo",
        "data",
        "horario",
        "pessoas",
        "total",
        "pre_pedido",
        "pre_pedido_total",
    }


def test_consulta_telefone_formatado_com_ddi_confere(
    cliente: TestClient,
) -> None:
    reserva = criar_reserva_ok(cliente, telefone="(21) 98765-4321")

    for telefone in ("+55 (21) 98765-4321", "55 21 98765 4321", "(21)98765-4321"):
        resposta = cliente.get(
            f"/api/reservas/{reserva['codigo']}",
            params={"telefone": telefone},
        )
        assert resposta.status_code == 200, telefone


def test_consulta_telefone_errado_404_igual_codigo_inexistente(
    cliente: TestClient,
) -> None:
    reserva = criar_reserva_ok(cliente)

    telefone_errado = cliente.get(
        f"/api/reservas/{reserva['codigo']}",
        params={"telefone": "21911112222"},
    )
    codigo_inexistente = cliente.get(
        "/api/reservas/ZG-000000", params={"telefone": "21987654321"}
    )
    # Mesmo status e mesma mensagem: não vaza se o código existe.
    assert telefone_errado.status_code == 404
    assert codigo_inexistente.status_code == 404
    assert telefone_errado.json() == codigo_inexistente.json()


def test_consulta_sem_telefone_422(cliente: TestClient) -> None:
    reserva = criar_reserva_ok(cliente)
    resposta = cliente.get(f"/api/reservas/{reserva['codigo']}")
    assert resposta.status_code == 422
