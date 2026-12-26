"""Fixtures compartilhadas dos testes do Sistema de Reservas.

Isolamento:
- Cada teste usa um banco SQLite temporário próprio (tmp_path), apontado
  pela variável RESERVAS_DB — o banco real do projeto nunca é tocado.
- O dono do painel é semeado direto no banco de teste (hash Argon2 gerado
  uma única vez e reaproveitado, para a suíte não ficar lenta).
- Os rate limiters são globais em memória no módulo `seguranca`; zeramos
  os contadores antes de cada teste para um teste não contaminar o outro.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

# Permite importar o pacote backend/ rodando pytest de qualquer pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import db, seguranca  # noqa: E402
from backend.main import criar_app  # noqa: E402

DONO_EMAIL = "dono@teste.local"
DONO_SENHA = "senha-de-teste-forte"

FUSO_CASA = ZoneInfo("America/Sao_Paulo")

_hash_dono_cache: str | None = None


def _hash_dono() -> str:
    global _hash_dono_cache
    if _hash_dono_cache is None:
        _hash_dono_cache = seguranca.gerar_hash_senha(DONO_SENHA)
    return _hash_dono_cache


def data_futura(dias: int = 7) -> str:
    """Data ISO `dias` à frente de hoje no fuso da casa (America/Sao_Paulo)."""
    return (datetime.now(FUSO_CASA).date() + timedelta(days=dias)).isoformat()


def _zerar_rate_limits() -> None:
    for limitador in (
        seguranca.LIMITADOR_LOGIN_FALHAS,
        seguranca.LIMITADOR_LOGIN_GLOBAL,
        seguranca.LIMITADOR_RESERVAS,
        seguranca.LIMITADOR_LISTA_ESPERA,
        seguranca.LIMITADOR_ESTIMATIVA,
        seguranca.LIMITADOR_CONSULTA,
        seguranca.LIMITADOR_HORARIOS,
        seguranca.LIMITADOR_DONO,
    ):
        with limitador._trava:
            limitador._eventos.clear()


@pytest.fixture()
def caminho_banco(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    caminho = tmp_path / "reservas-teste.db"
    monkeypatch.setenv("RESERVAS_DB", str(caminho))
    monkeypatch.delenv("RESERVAS_HTTPS", raising=False)
    monkeypatch.delenv("RESERVAS_SEGREDO", raising=False)
    _zerar_rate_limits()
    # Seed do dono de teste (só o hash Argon2 vai para o banco).
    db.criar_ou_atualizar_dono(DONO_EMAIL, _hash_dono())
    return caminho


@pytest.fixture()
def app(caminho_banco: Path):  # noqa: ANN201 - FastAPI
    return criar_app()


@pytest.fixture()
def cliente(app) -> TestClient:  # noqa: ANN001
    """TestClient já com o cookie CSRF (primeiro GET entrega o cookie)."""
    with TestClient(app) as cliente_teste:
        resposta = cliente_teste.get("/api/saude")
        assert resposta.status_code == 200
        assert cliente_teste.cookies.get("csrf")
        yield cliente_teste


# ---------------------------------------------------------------------------
# Ajudantes usados pelos testes
# ---------------------------------------------------------------------------


def cabecalho_csrf(cliente: TestClient) -> dict[str, str]:
    """Header X-CSRF-Token com o mesmo valor do cookie csrf (double-submit)."""
    token = cliente.cookies.get("csrf")
    assert token, "cliente sem cookie csrf; faça um GET antes"
    return {"X-CSRF-Token": token}


def payload_reserva(**alteracoes: Any) -> dict[str, Any]:
    """Reserva válida padrão; `alteracoes` sobrescreve campos pontuais."""
    payload: dict[str, Any] = {
        "nome": "Maria Teste",
        "telefone": "(21) 98765-4321",
        "data": data_futura(7),
        "horario": "19:00",
        "pessoas": 4,
        "ocasiao": "Aniversário",
        "pacote": "gastrobar",
        "extras": [],
        "duracao_h": 2,
    }
    payload.update(alteracoes)
    return payload


def criar_reserva_ok(cliente: TestClient, **alteracoes: Any) -> dict[str, Any]:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(**alteracoes),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def fazer_login(cliente: TestClient) -> dict[str, Any]:
    resposta = cliente.post(
        "/api/dono/login",
        json={"email": DONO_EMAIL, "senha": DONO_SENHA},
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


@pytest.fixture()
def cliente_dono(cliente: TestClient) -> TestClient:
    """Cliente já autenticado como dono (sessão no cookie httpOnly)."""
    fazer_login(cliente)
    return cliente


# Garante que nenhum teste rode contra o banco padrão do projeto por engano:
# se RESERVAS_DB não estiver apontando para um tmp, a fixture acima já o
# sobrescreve antes de qualquer conexão.
assert os.environ.get("RESERVAS_DB", "") != "reservas.db"
