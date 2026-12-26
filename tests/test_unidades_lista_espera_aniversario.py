"""Nova versão: hub por unidade, lista de espera do dia e aniversário.

Cobre:
- unidades fictícias e lotação separada por unidade;
- migração segura de banco antigo (sem unidade/tipo);
- lista de espera: entrar hoje, posição, duplicado, consulta, painel
  do dono chamando/removendo (com auth + CSRF);
- aniversário: catálogo transparente, estimativa, reserva tipo
  aniversário e as travas de pacote/mínimo de pessoas.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, modelos
from conftest import cabecalho_csrf, criar_reserva_ok, data_futura, payload_reserva


def _entrar_fila(cliente: TestClient, **alteracoes) -> dict:
    payload = {
        "nome": "Família Teste",
        "telefone": "(21) 98765-4321",
        "unidade": "bangu",
        "pessoas": 4,
    }
    payload.update(alteracoes)
    resposta = cliente.post(
        "/api/lista-espera", json=payload, headers=cabecalho_csrf(cliente)
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


# ---------------------------------------------------------------------------
# Unidades e lotação por unidade
# ---------------------------------------------------------------------------


def test_unidades_do_hub(cliente: TestClient) -> None:
    resposta = cliente.get("/api/unidades")
    assert resposta.status_code == 200
    dados = resposta.json()
    unidades = {u["id"]: u for u in dados["unidades"]}
    assert set(unidades) == {"bangu", "campo-grande", "realengo"}
    assert unidades["bangu"]["capacidade_por_horario"] == 40
    assert unidades["campo-grande"]["capacidade_por_horario"] == 60
    assert unidades["realengo"]["capacidade_por_horario"] == 30
    assert dados["unidade_padrao"] == "bangu"
    # Endereços são declaradamente fictícios (prévia demonstrativa).
    assert all("fictício" in u["endereco"] for u in unidades.values())


def test_catalogo_traz_unidades_aniversario_e_regras(cliente: TestClient) -> None:
    catalogo = cliente.get("/api/pacotes").json()
    assert {u["id"] for u in catalogo["unidades"]} == {
        "bangu",
        "campo-grande",
        "realengo",
    }
    festa = {p["id"]: p for p in catalogo["pacotes_aniversario"]}
    assert festa["festa-familia"]["preco_por_pessoa"] == 59
    assert festa["festa-completa"]["preco_por_pessoa"] == 89
    assert festa["festa-premium"]["preco_por_pessoa"] == 129
    assert festa["festa-completa"]["minimo_pessoas"] == 15
    assert festa["festa-completa"]["inclui"]  # o que inclui é público
    titulos_regras = [r["titulo"] for r in catalogo["regras"]]
    assert any("Tolerância" in t for t in titulos_regras)
    assert any("Cancelamento" in t for t in titulos_regras)
    assert any("Taxa de serviço" in t for t in titulos_regras)


def test_lotacao_e_por_unidade(cliente: TestClient) -> None:
    data = data_futura(4)
    # Enche Bangu às 20:00 (40 lugares).
    criar_reserva_ok(cliente, data=data, horario="20:00", pessoas=40, unidade="bangu")

    def restantes(unidade: str) -> dict:
        horarios = cliente.get(
            "/api/horarios", params={"data": data, "unidade": unidade}
        ).json()
        return {h["horario"]: h for h in horarios}

    assert restantes("bangu")["20:00"] == {
        "horario": "20:00",
        "lugares_restantes": 0,
        "lotado": True,
    }
    # As outras unidades não são afetadas.
    assert restantes("campo-grande")["20:00"]["lugares_restantes"] == 60
    assert restantes("realengo")["20:00"]["lugares_restantes"] == 30
    # Sem unidade, o padrão continua Bangu (compatibilidade).
    padrao = {
        h["horario"]: h
        for h in cliente.get("/api/horarios", params={"data": data}).json()
    }
    assert padrao["20:00"]["lotado"] is True


def test_capacidade_maior_em_campo_grande_e_menor_em_realengo(
    cliente: TestClient,
) -> None:
    data = data_futura(4)
    # 50 pessoas: cabe em Campo Grande (60), não cabe em Bangu (40).
    reserva = criar_reserva_ok(
        cliente, data=data, horario="19:00", pessoas=50, unidade="campo-grande"
    )
    assert reserva["unidade"] == "campo-grande"
    estourou = cliente.post(
        "/api/reservas",
        json=payload_reserva(data=data, horario="19:00", pessoas=50, unidade="bangu"),
        headers=cabecalho_csrf(cliente),
    )
    assert estourou.status_code == 409
    # Realengo: 31 pessoas já estoura os 30 lugares.
    estourou_realengo = cliente.post(
        "/api/reservas",
        json=payload_reserva(
            data=data, horario="19:00", pessoas=31, unidade="realengo"
        ),
        headers=cabecalho_csrf(cliente),
    )
    assert estourou_realengo.status_code == 409


def test_unidade_invalida_422_e_padrao_bangu(cliente: TestClient) -> None:
    invalida = cliente.post(
        "/api/reservas",
        json=payload_reserva(unidade="copacabana"),
        headers=cabecalho_csrf(cliente),
    )
    assert invalida.status_code == 422
    assert (
        cliente.get(
            "/api/horarios",
            params={"data": data_futura(2), "unidade": "copacabana"},
        ).status_code
        == 422
    )
    # Cliente antigo, sem campo unidade: cai no padrão e o tipo é comum.
    reserva = criar_reserva_ok(cliente)
    assert reserva["unidade"] == "bangu"
    assert reserva["tipo"] == "comum"
    # Nome por extenso também é aceito e normalizado.
    reserva_cg = criar_reserva_ok(cliente, unidade="Campo Grande", horario="18:00")
    assert reserva_cg["unidade"] == "campo-grande"


def test_migracao_banco_antigo_sem_unidade_e_tipo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Banco da versão anterior ganha as colunas sem perder a reserva."""
    caminho = tmp_path / "antigo.db"
    conexao = sqlite3.connect(caminho)
    conexao.executescript(
        """
        CREATE TABLE reservas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE, nome TEXT NOT NULL,
            telefone TEXT NOT NULL, data TEXT NOT NULL, horario TEXT NOT NULL,
            pessoas INTEGER NOT NULL, ocasiao TEXT, pacote TEXT NOT NULL,
            extras TEXT NOT NULL DEFAULT '[]', duracao_h INTEGER NOT NULL,
            subtotal REAL NOT NULL, taxa_servico REAL NOT NULL,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pendente',
            criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL
        );
        INSERT INTO reservas (codigo, nome, telefone, data, horario, pessoas,
            pacote, duracao_h, subtotal, taxa_servico, total,
            criado_em, atualizado_em)
        VALUES ('ZG-ANTIGA', 'Cliente Antigo', '21987654321', '2027-01-10',
            '19:00', 4, 'gastrobar', 2, 316, 31.6, 347.6, 'x', 'x');
        """
    )
    conexao.commit()
    conexao.close()

    monkeypatch.setenv("RESERVAS_DB", str(caminho))
    antiga = db.buscar_reserva_por_codigo("ZG-ANTIGA")
    assert antiga is not None
    assert antiga["unidade"] == "bangu"  # padrão da migração
    assert antiga["tipo"] == "comum"
    # E reserva nova (com unidade/tipo) grava no mesmo banco migrado.
    nova = db.criar_reserva(
        {
            "nome": "Cliente Novo",
            "telefone": "21911112222",
            "data": "2027-01-10",
            "horario": "19:00",
            "pessoas": 4,
            "ocasiao": None,
            "pacote": "gastrobar",
            "extras": [],
            "duracao_h": 2,
            "subtotal": 316,
            "taxa_servico": 31.6,
            "total": 347.6,
            "unidade": "realengo",
            "tipo": "comum",
        }
    )
    assert nova["unidade"] == "realengo"


# ---------------------------------------------------------------------------
# Lista de espera do dia
# ---------------------------------------------------------------------------


def test_lista_espera_posicao_por_ordem_de_chegada(cliente: TestClient) -> None:
    primeira = _entrar_fila(cliente)
    segunda = _entrar_fila(
        cliente, nome="Outra Família", telefone="(21) 91111-2222", pessoas=2
    )
    terceira = _entrar_fila(
        cliente, nome="Terceira Família", telefone="(21) 93333-4444", pessoas=6
    )
    assert primeira["posicao"] == 1
    assert segunda["posicao"] == 2
    assert terceira["posicao"] == 3
    assert primeira["status"] == "aguardando"
    assert primeira["data"] == modelos.hoje_casa().isoformat()  # só hoje
    assert primeira["codigo"].startswith("LE-")
    assert primeira["ja_estava"] is False


def test_lista_espera_fila_separada_por_unidade(cliente: TestClient) -> None:
    _entrar_fila(cliente, unidade="bangu")
    _entrar_fila(cliente, telefone="(21) 91111-2222", unidade="bangu")
    # Mesmo telefone pode estar na fila de outra unidade (fila é por unidade).
    campo_grande = _entrar_fila(cliente, unidade="campo-grande")
    assert campo_grande["posicao"] == 1


def test_lista_espera_duplicado_nao_duplica(cliente: TestClient) -> None:
    primeira = _entrar_fila(cliente)
    repetida = _entrar_fila(cliente, pessoas=8)
    assert repetida["ja_estava"] is True
    assert repetida["codigo"] == primeira["codigo"]
    assert repetida["posicao"] == 1


def test_lista_espera_consulta_posicao_e_telefone_errado(
    cliente: TestClient,
) -> None:
    _entrar_fila(cliente)
    segunda = _entrar_fila(cliente, telefone="(21) 91111-2222")
    resposta = cliente.get(
        f"/api/lista-espera/{segunda['codigo']}",
        params={"telefone": "+55 (21) 91111-2222"},
    )
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["posicao"] == 2
    assert dados["status"] == "aguardando"
    assert "nome" not in dados and "telefone" not in dados  # resposta enxuta

    errado = cliente.get(
        f"/api/lista-espera/{segunda['codigo']}",
        params={"telefone": "21999998888"},
    )
    inexistente = cliente.get(
        "/api/lista-espera/LE-000000", params={"telefone": "21911112222"}
    )
    assert errado.status_code == 404
    assert inexistente.status_code == 404
    assert errado.json() == inexistente.json()


def test_lista_espera_validacoes(cliente: TestClient) -> None:
    # Sem CSRF: 403.
    sem_csrf = cliente.post(
        "/api/lista-espera",
        json={"nome": "Família", "telefone": "21987654321", "pessoas": 4},
    )
    assert sem_csrf.status_code == 403
    # Grupo maior que a capacidade da unidade: 422 (Realengo = 30).
    grande = cliente.post(
        "/api/lista-espera",
        json={
            "nome": "Família Grande",
            "telefone": "21987654321",
            "unidade": "realengo",
            "pessoas": 31,
        },
        headers=cabecalho_csrf(cliente),
    )
    assert grande.status_code == 422
    # Unidade inválida e telefone inválido: 422.
    for payload in (
        {"nome": "Família", "telefone": "21987654321", "unidade": "x", "pessoas": 2},
        {"nome": "Família", "telefone": "123", "pessoas": 2},
        {"nome": "F", "telefone": "21987654321", "pessoas": 2},
    ):
        resposta = cliente.post(
            "/api/lista-espera", json=payload, headers=cabecalho_csrf(cliente)
        )
        assert resposta.status_code == 422, payload


def test_painel_lista_espera_exige_login_e_csrf(cliente: TestClient) -> None:
    entrada = _entrar_fila(cliente)
    assert cliente.get("/api/dono/lista-espera").status_code == 401
    sem_csrf = cliente.patch(
        f"/api/dono/lista-espera/{entrada['id']}", json={"status": "chamado"}
    )
    assert sem_csrf.status_code == 403


def test_dono_ve_chama_e_remove_da_fila(cliente_dono: TestClient) -> None:
    primeira = _entrar_fila(cliente_dono)
    segunda = _entrar_fila(cliente_dono, telefone="(21) 91111-2222")

    fila = cliente_dono.get("/api/dono/lista-espera").json()
    assert [e["codigo"] for e in fila] == [primeira["codigo"], segunda["codigo"]]
    assert [e["posicao"] for e in fila] == [1, 2]

    # Dono chama a primeira: a segunda vira a posição 1.
    chamada = cliente_dono.patch(
        f"/api/dono/lista-espera/{primeira['id']}",
        json={"status": "chamado"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert chamada.status_code == 200
    assert chamada.json()["status"] == "chamado"
    assert chamada.json()["posicao"] is None
    consulta = cliente_dono.get(
        f"/api/lista-espera/{segunda['codigo']}",
        params={"telefone": "21911112222"},
    ).json()
    assert consulta["posicao"] == 1

    # Dono atende a chamada e remove a segunda da fila.
    atendida = cliente_dono.patch(
        f"/api/dono/lista-espera/{primeira['id']}",
        json={"status": "atendido"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert atendida.json()["status"] == "atendido"
    removida = cliente_dono.patch(
        f"/api/dono/lista-espera/{segunda['id']}",
        json={"status": "removido"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert removida.json()["status"] == "removido"
    aguardando = cliente_dono.get(
        "/api/dono/lista-espera", params={"status": "aguardando"}
    ).json()
    assert aguardando == []

    # Status inválido: 422; id inexistente: 404.
    invalido = cliente_dono.patch(
        f"/api/dono/lista-espera/{primeira['id']}",
        json={"status": "voando"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert invalido.status_code == 422
    inexistente = cliente_dono.patch(
        "/api/dono/lista-espera/999999",
        json={"status": "chamado"},
        headers=cabecalho_csrf(cliente_dono),
    )
    assert inexistente.status_code == 404


# ---------------------------------------------------------------------------
# Aniversário (funil próprio)
# ---------------------------------------------------------------------------


def test_estimativa_pacote_de_aniversario(cliente: TestClient) -> None:
    # Festa Completa: 20 × R$89 = 1780; 3h incluídas; taxa 10% = 178.
    resposta = cliente.post(
        "/api/estimativa",
        json={
            "pessoas": 20,
            "pacote": "festa-completa",
            "extras": [],
            "duracao_h": 3,
            "taxa_servico": True,
        },
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["subtotal"] == 1780.0
    assert resposta.json()["total"] == 1958.0


def test_reserva_de_aniversario_cria_tipo_aniversario(
    cliente: TestClient,
) -> None:
    reserva = criar_reserva_ok(
        cliente,
        tipo="aniversario",
        pacote="festa-completa",
        pessoas=20,
        unidade="campo-grande",
        ocasiao="Aniversário",
        duracao_h=3,
        horario="19:00",
    )
    assert reserva["tipo"] == "aniversario"
    assert reserva["unidade"] == "campo-grande"
    assert reserva["pacote"] == "festa-completa"
    assert reserva["total"] == 1958.0  # recalculado no servidor
    assert reserva["status"] == "pendente"


def test_aniversario_com_pacote_comum_422(cliente: TestClient) -> None:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(tipo="aniversario", pacote="gastrobar", pessoas=20),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 422


def test_pacote_de_festa_fora_do_funil_422(cliente: TestClient) -> None:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(tipo="comum", pacote="festa-familia", pessoas=20),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 422


def test_aniversario_abaixo_do_minimo_422(cliente: TestClient) -> None:
    # Festa Completa pede pelo menos 15 pessoas.
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(
            tipo="aniversario", pacote="festa-completa", pessoas=10
        ),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 422
    assert "15" in resposta.json()["detail"]


def test_tipo_invalido_422(cliente: TestClient) -> None:
    resposta = cliente.post(
        "/api/reservas",
        json=payload_reserva(tipo="formatura"),
        headers=cabecalho_csrf(cliente),
    )
    assert resposta.status_code == 422


def test_dono_filtra_reservas_por_tipo_e_unidade(
    cliente_dono: TestClient,
) -> None:
    criar_reserva_ok(cliente_dono, unidade="bangu", horario="18:00")
    criar_reserva_ok(
        cliente_dono,
        tipo="aniversario",
        pacote="festa-familia",
        pessoas=12,
        unidade="realengo",
        duracao_h=3,
        horario="19:00",
    )
    aniversarios = cliente_dono.get(
        "/api/dono/reservas", params={"tipo": "aniversario"}
    ).json()
    assert len(aniversarios) == 1
    assert aniversarios[0]["unidade"] == "realengo"
    de_bangu = cliente_dono.get(
        "/api/dono/reservas", params={"unidade": "bangu"}
    ).json()
    assert len(de_bangu) == 1
    assert de_bangu[0]["tipo"] == "comum"
