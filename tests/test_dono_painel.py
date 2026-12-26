"""Login do dono, painel autenticado e confirmar/cancelar com CSRF (ESPEC)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from conftest import (
    DONO_EMAIL,
    DONO_SENHA,
    cabecalho_csrf,
    criar_reserva_ok,
    data_futura,
    fazer_login,
)


def _login(cliente: TestClient, email: str, senha: str):  # noqa: ANN202
    return cliente.post(
        "/api/dono/login",
        json={"email": email, "senha": senha},
        headers=cabecalho_csrf(cliente),
    )


# ---------------------------------------------------------------------------
# Login errado / certo
# ---------------------------------------------------------------------------


def test_login_senha_errada_401_generico(cliente: TestClient) -> None:
    resposta = _login(cliente, DONO_EMAIL, "senha-errada")
    assert resposta.status_code == 401
    assert cliente.get("/api/dono/eu").status_code == 401


def test_login_email_inexistente_401_mesma_mensagem(
    cliente: TestClient,
) -> None:
    senha_errada = _login(cliente, DONO_EMAIL, "senha-errada")
    email_inexistente = _login(cliente, "ninguem@teste.local", DONO_SENHA)
    assert email_inexistente.status_code == 401
    # Não denuncia se foi o e-mail ou a senha.
    assert email_inexistente.json() == senha_errada.json()


def test_login_certo_sessao_httponly_e_eu(cliente: TestClient) -> None:
    resposta = _login(cliente, DONO_EMAIL, DONO_SENHA)
    assert resposta.status_code == 200
    assert resposta.json()["email"] == DONO_EMAIL

    set_cookie = resposta.headers["set-cookie"].lower()
    assert "sessao=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    eu = cliente.get("/api/dono/eu")
    assert eu.status_code == 200
    assert eu.json()["email"] == DONO_EMAIL
    assert eu.json()["autenticado"] is True


def test_login_sem_csrf_403(cliente: TestClient) -> None:
    resposta = cliente.post(
        "/api/dono/login", json={"email": DONO_EMAIL, "senha": DONO_SENHA}
    )
    assert resposta.status_code == 403
    assert cliente.get("/api/dono/eu").status_code == 401


def test_logout_encerra_sessao(cliente_dono: TestClient) -> None:
    assert cliente_dono.get("/api/dono/eu").status_code == 200

    resposta = cliente_dono.post(
        "/api/dono/logout", headers=cabecalho_csrf(cliente_dono)
    )
    assert resposta.status_code == 200
    assert cliente_dono.get("/api/dono/eu").status_code == 401
    assert cliente_dono.get("/api/dono/reservas").status_code == 401


def test_login_rate_limit_apos_falhas_repetidas(cliente: TestClient) -> None:
    for _ in range(10):
        assert _login(cliente, DONO_EMAIL, "senha-errada").status_code == 401
    # Na 11ª, mesmo com a senha certa, o rate limit forte barra (429).
    bloqueado = _login(cliente, DONO_EMAIL, DONO_SENHA)
    assert bloqueado.status_code == 429


def test_senha_e_sessao_nao_ficam_em_texto_puro_no_banco(
    cliente: TestClient, caminho_banco: Path
) -> None:
    fazer_login(cliente)
    token_cookie = cliente.cookies.get("sessao")
    assert token_cookie

    with sqlite3.connect(caminho_banco) as conexao:
        senha_hash = conexao.execute(
            "SELECT senha_hash FROM donos WHERE email = ?", (DONO_EMAIL,)
        ).fetchone()[0]
        token_hmac = conexao.execute(
            "SELECT token_hmac FROM sessoes"
        ).fetchone()[0]

    assert senha_hash.startswith("$argon2")
    assert DONO_SENHA not in senha_hash
    assert token_hmac != token_cookie  # só o HMAC do token fica no banco
    assert len(token_hmac) == 64  # hex de SHA-256


# ---------------------------------------------------------------------------
# Painel sem autenticação -> 401
# ---------------------------------------------------------------------------


def test_painel_sem_auth_401(cliente: TestClient) -> None:
    assert cliente.get("/api/dono/reservas").status_code == 401
    assert cliente.get("/api/dono/eu").status_code == 401


def test_patch_sem_auth_com_csrf_401(cliente: TestClient) -> None:
    reserva = criar_reserva_ok(cliente)
    resposta = cliente.patch(
        f"/api/dono/reservas/{reserva['id']}",
        json={"status": "confirmada"},
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 401


# ---------------------------------------------------------------------------
# Confirmar / cancelar: com CSRF funciona, sem CSRF 403
# ---------------------------------------------------------------------------


def test_confirmar_com_csrf_e_listar_com_filtros(
    cliente_dono: TestClient,
) -> None:
    data = data_futura(6)
    reserva = criar_reserva_ok(cliente_dono, data=data)

    resposta = cliente_dono.patch(
        f"/api/dono/reservas/{reserva['id']}",
        json={"status": "confirmada"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["status"] == "confirmada"

    por_data = cliente_dono.get("/api/dono/reservas", params={"data": data})
    assert [r["id"] for r in por_data.json()] == [reserva["id"]]

    confirmadas = cliente_dono.get(
        "/api/dono/reservas", params={"status": "confirmada"}
    )
    assert [r["id"] for r in confirmadas.json()] == [reserva["id"]]

    pendentes = cliente_dono.get(
        "/api/dono/reservas", params={"status": "pendente"}
    )
    assert pendentes.json() == []


def test_confirmar_sem_csrf_403_e_status_nao_muda(
    cliente_dono: TestClient,
) -> None:
    reserva = criar_reserva_ok(cliente_dono)

    sem_header = cliente_dono.patch(
        f"/api/dono/reservas/{reserva['id']}", json={"status": "confirmada"}
    )
    assert sem_header.status_code == 403

    header_errado = cliente_dono.patch(
        f"/api/dono/reservas/{reserva['id']}",
        json={"status": "confirmada"},
        headers={"X-CSRF-Token": "token-forjado"},
    )
    assert header_errado.status_code == 403

    lista = cliente_dono.get("/api/dono/reservas").json()
    assert lista[0]["status"] == "pendente"  # nada mudou


def test_cancelar_libera_lugares(cliente_dono: TestClient) -> None:
    data = data_futura(6)
    reserva = criar_reserva_ok(
        cliente_dono, data=data, horario="19:00", pessoas=40
    )

    resposta = cliente_dono.patch(
        f"/api/dono/reservas/{reserva['id']}",
        json={"status": "cancelada"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "cancelada"

    horarios = {
        h["horario"]: h
        for h in cliente_dono.get(
            "/api/horarios", params={"data": data}
        ).json()
    }
    assert horarios["19:00"]["lugares_restantes"] == 40
    assert horarios["19:00"]["lotado"] is False


def test_patch_reserva_inexistente_404(cliente_dono: TestClient) -> None:
    resposta = cliente_dono.patch(
        "/api/dono/reservas/999999",
        json={"status": "confirmada"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert resposta.status_code == 404
