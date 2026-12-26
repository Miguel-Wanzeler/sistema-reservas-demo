"""Headers de segurança/CSP, cookie CSRF e validação de entrada (ESPEC)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import cabecalho_csrf, data_futura, payload_reserva


# ---------------------------------------------------------------------------
# Headers / CSP
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("caminho", ["/api/saude", "/api/pacotes", "/"])
def test_headers_seguranca_e_csp(cliente: TestClient, caminho: str) -> None:
    resposta = cliente.get(caminho)
    assert resposta.status_code == 200

    csp = resposta.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    # B3: front é todo externo, então nada de script/estilo inline liberado.
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "frame-ancestors 'none'" in csp
    assert "base-uri 'self'" in csp
    assert "form-action 'self'" in csp

    assert resposta.headers["x-content-type-options"] == "nosniff"
    assert resposta.headers["x-frame-options"] == "DENY"
    assert "referrer-policy" in resposta.headers
    assert "permissions-policy" in resposta.headers
    assert resposta.headers["cross-origin-opener-policy"] == "same-origin"


def test_headers_tambem_em_resposta_de_erro(cliente: TestClient) -> None:
    resposta = cliente.get("/api/dono/reservas")  # 401 sem auth
    assert resposta.status_code == 401
    assert "content-security-policy" in resposta.headers
    assert resposta.headers["x-content-type-options"] == "nosniff"
    # API nunca em cache (dados pessoais).
    assert resposta.headers["cache-control"] == "no-store"


def test_cookie_csrf_legivel_pelo_js_e_samesite(app) -> None:  # noqa: ANN001
    # Cliente novo, sem cookie: a primeira resposta entrega o csrf.
    with TestClient(app) as cliente_novo:
        resposta = cliente_novo.get("/api/saude")
    set_cookie = resposta.headers["set-cookie"].lower()
    assert "csrf=" in set_cookie
    assert "samesite=lax" in set_cookie
    # Double-submit exige o JS ler o cookie: NÃO pode ser httpOnly.
    assert "httponly" not in set_cookie


def test_hsts_e_cookie_secure_quando_https_ativado(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "strict-transport-security" not in cliente.get("/api/saude").headers

    monkeypatch.setenv("RESERVAS_HTTPS", "1")
    resposta = cliente.get("/api/saude")
    assert "max-age=" in resposta.headers["strict-transport-security"]


def test_estimativa_sem_csrf_403(cliente: TestClient) -> None:
    resposta = cliente.post(
        "/api/estimativa",
        json={"pessoas": 2, "pacote": "essencial", "extras": [],
              "duracao_h": 2},
    )
    assert resposta.status_code == 403


# ---------------------------------------------------------------------------
# Validação (422) — estimativa
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"pessoas": 0, "pacote": "essencial"},          # abaixo do mínimo
        {"pessoas": 61, "pacote": "essencial"},         # acima do máximo
        {"pessoas": -3, "pacote": "essencial"},
        {"pessoas": 4, "pacote": "inexistente"},        # pacote fora do catálogo
        {"pessoas": 4, "pacote": "essencial", "extras": ["jatinho"]},
        {"pessoas": 4, "pacote": "essencial", "duracao_h": 5},
        {"pessoas": 4, "pacote": "essencial", "duracao_h": 2.5},
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": 0.9},
        # M1: taxa só true/false — alíquota numérica do cliente é rejeitada,
        # mesmo as que antes eram aceitas (1% e 50%) ou disfarçadas de bool.
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": 0.01},
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": 50},
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": 1},
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": 0},
        {"pessoas": 4, "pacote": "essencial", "taxa_servico": "true"},
        # M6: teto de 10 itens na lista de extras enviada.
        {"pessoas": 4, "pacote": "essencial", "extras": ["bolo"] * 11},
        {"pacote": "essencial"},                        # falta pessoas
        {"pessoas": 4},                                 # falta pacote
    ],
)
def test_estimativa_invalida_422(cliente: TestClient, payload: dict) -> None:
    resposta = cliente.post(
        "/api/estimativa", json=payload, headers=cabecalho_csrf(cliente)
    )
    assert resposta.status_code == 422


# ---------------------------------------------------------------------------
# Validação (422) — reserva
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "alteracoes",
    [
        {"data": data_futura(-1)},        # ontem: passado
        {"data": data_futura(91)},        # além de 90 dias
        {"data": "26/12/2026"},           # formato errado
        {"horario": "16:00"},             # antes da grade
        {"horario": "23:30"},             # depois da grade
        {"horario": "19h"},               # formato errado
        {"pessoas": 0},
        {"pessoas": 61},
        {"nome": "A"},                    # curto demais
        {"nome": "   "},                  # só espaços
        {"telefone": "12345"},            # sem DDD/número completo
        {"telefone": ""},
        {"pacote": "luxo"},               # fora do catálogo
        {"extras": ["helicoptero"]},
        {"duracao_h": 1},
        {"ocasiao": "x" * 61},            # acima do tamanho máximo
    ],
)
def test_reserva_invalida_422(cliente: TestClient, alteracoes: dict) -> None:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(**alteracoes),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 422, alteracoes


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "nao-e-email", "senha": "qualquer"},
        {"email": "dono@teste.local", "senha": ""},
        {"email": "dono@teste.local"},  # falta senha
    ],
)
def test_login_invalido_422(cliente: TestClient, payload: dict) -> None:
    resposta = cliente.post(
        "/api/dono/login", json=payload, headers=cabecalho_csrf(cliente)
    )
    assert resposta.status_code == 422


def test_horarios_sem_data_ou_data_invalida_422(cliente: TestClient) -> None:
    assert cliente.get("/api/horarios").status_code == 422
    assert (
        cliente.get("/api/horarios", params={"data": "amanha"}).status_code
        == 422
    )


def test_painel_filtro_status_invalido_422(cliente_dono: TestClient) -> None:
    resposta = cliente_dono.get(
        "/api/dono/reservas", params={"status": "talvez"}
    )
    assert resposta.status_code == 422


def test_patch_status_invalido_422(cliente_dono: TestClient) -> None:
    from conftest import criar_reserva_ok

    reserva = criar_reserva_ok(cliente_dono)
    resposta = cliente_dono.patch(
        f"/api/dono/reservas/{reserva['id']}",
        json={"status": "arquivada"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert resposta.status_code == 422
