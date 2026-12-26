"""Banco de dados SQLite do Sistema de Reservas.

- Caminho do arquivo: variável de ambiente RESERVAS_DB
  (padrão: reservas.db na raiz do projeto, ao lado de backend/).
- O caminho é lido a cada conexão, o que facilita testes isolados
  (basta apontar RESERVAS_DB para um arquivo temporário).
- Tabelas: donos, sessoes (só o HMAC do token), reservas, lista_espera
  (fila do dia, por unidade) e meta.
- Migração segura: bancos antigos (sem unidade/tipo em reservas) ganham as
  colunas novas com padrão 'bangu'/'comum' na primeira conexão — nenhuma
  reserva antiga é perdida ou alterada além do padrão.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:  # import como pacote (backend.db) ou como módulo solto (db)
    from . import modelos
except ImportError:  # pragma: no cover
    import modelos  # type: ignore[no-redef]

RAIZ_PROJETO = Path(__file__).resolve().parent.parent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS donos (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    email      TEXT NOT NULL UNIQUE,
    senha_hash TEXT NOT NULL,
    criado_em  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessoes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    dono_id    INTEGER NOT NULL REFERENCES donos(id) ON DELETE CASCADE,
    token_hmac TEXT NOT NULL UNIQUE,
    criado_em  TEXT NOT NULL,
    expira_em  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo          TEXT NOT NULL UNIQUE,
    nome            TEXT NOT NULL,
    telefone        TEXT NOT NULL,
    data            TEXT NOT NULL,
    horario         TEXT NOT NULL,
    pessoas         INTEGER NOT NULL,
    ocasiao         TEXT,
    pacote          TEXT NOT NULL,
    extras          TEXT NOT NULL DEFAULT '[]',
    duracao_h       INTEGER NOT NULL,
    subtotal        REAL NOT NULL,
    taxa_servico    REAL NOT NULL,
    total           REAL NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pendente'
                    CHECK (status IN ('pendente', 'confirmada', 'cancelada')),
    unidade         TEXT NOT NULL DEFAULT 'bangu',
    tipo            TEXT NOT NULL DEFAULT 'comum'
                    CHECK (tipo IN ('comum', 'aniversario')),
    criado_em       TEXT NOT NULL,
    atualizado_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reservas_data_horario
    ON reservas (data, horario, status);
CREATE TABLE IF NOT EXISTS lista_espera (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo          TEXT NOT NULL UNIQUE,
    nome            TEXT NOT NULL,
    telefone        TEXT NOT NULL,
    unidade         TEXT NOT NULL DEFAULT 'bangu',
    pessoas         INTEGER NOT NULL,
    data            TEXT NOT NULL,
    observacao      TEXT,
    status          TEXT NOT NULL DEFAULT 'aguardando'
                    CHECK (status IN
                        ('aguardando', 'chamado', 'atendido', 'removido')),
    criado_em       TEXT NOT NULL,
    atualizado_em   TEXT NOT NULL,
    chamado_em      TEXT
);
CREATE INDEX IF NOT EXISTS idx_lista_espera_dia
    ON lista_espera (data, unidade, status, id);
CREATE TABLE IF NOT EXISTS cardapio_itens (
    id TEXT PRIMARY KEY, nome TEXT NOT NULL, categoria TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '', preco REAL NOT NULL,
    imagem TEXT NOT NULL DEFAULT 'img/prato.webp',
    vegetariano INTEGER NOT NULL DEFAULT 0, sem_gluten INTEGER NOT NULL DEFAULT 0,
    picante INTEGER NOT NULL DEFAULT 0, destaque INTEGER NOT NULL DEFAULT 0,
    disponivel INTEGER NOT NULL DEFAULT 1, ordem INTEGER NOT NULL DEFAULT 0,
    criado_em TEXT NOT NULL, atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
"""


def caminho_db() -> Path:
    """Caminho do SQLite, vindo de RESERVAS_DB ou o padrão do projeto."""
    configurado = os.environ.get("RESERVAS_DB", "").strip()
    if configurado:
        return Path(configurado).expanduser()
    return RAIZ_PROJETO / "reservas.db"


def _migrar(conexao: sqlite3.Connection) -> None:
    """Migração segura e idempotente para bancos de versões anteriores.

    `CREATE TABLE IF NOT EXISTS` não adiciona coluna em tabela que já
    existe; por isso conferimos as colunas de `reservas` e adicionamos
    `unidade`/`tipo` com padrão quando faltam. Rodar de novo não faz nada.
    """
    colunas = {
        linha["name"] for linha in conexao.execute("PRAGMA table_info(reservas)")
    }
    if "unidade" not in colunas:
        conexao.execute(
            "ALTER TABLE reservas ADD COLUMN unidade TEXT NOT NULL DEFAULT 'bangu'"
        )
    if "tipo" not in colunas:
        conexao.execute(
            "ALTER TABLE reservas ADD COLUMN tipo TEXT NOT NULL DEFAULT 'comum'"
        )
    if "pre_pedido" not in colunas:
        conexao.execute("ALTER TABLE reservas ADD COLUMN pre_pedido TEXT NOT NULL DEFAULT '[]'")
    if "pre_pedido_total" not in colunas:
        conexao.execute("ALTER TABLE reservas ADD COLUMN pre_pedido_total REAL NOT NULL DEFAULT 0")
    # Seed demonstrativo do cardápio (só na primeira vez; edições do dono ficam)
    if conexao.execute("SELECT COUNT(*) c FROM cardapio_itens").fetchone()["c"] == 0:
        agora=_iso(_agora())
        conexao.executemany(
          "INSERT OR IGNORE INTO cardapio_itens (id,nome,categoria,descricao,preco,imagem,vegetariano,sem_gluten,picante,destaque,disponivel,ordem,criado_em,atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?,?)",
          [(*s[:6],int(s[6]),int(s[7]),s[8],int(s[9]),i,agora,agora) for i,s in enumerate(modelos.CARDAPIO_SEED)])
    conexao.execute(
        "CREATE INDEX IF NOT EXISTS idx_reservas_unidade "
        "ON reservas (unidade, data, horario, status)"
    )
    conexao.commit()


def conectar() -> sqlite3.Connection:
    """Abre uma conexão nova, garantindo schema + migração."""
    caminho = caminho_db()
    if str(caminho) != ":memory:":
        caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho, timeout=10)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA journal_mode = WAL")
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute("PRAGMA busy_timeout = 5000")
    conexao.executescript(_SCHEMA)
    _migrar(conexao)
    return conexao


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _iso(momento: datetime) -> str:
    return momento.isoformat()


# ---------------------------------------------------------------------------
# Segredo do HMAC das sessões
# ---------------------------------------------------------------------------


def segredo_hmac() -> bytes:
    """Chave do HMAC dos tokens de sessão.

    Preferência: variável RESERVAS_SEGREDO (recomendado em produção, para a
    chave não morar junto dos dados). Sem ela, geramos uma chave aleatória e
    guardamos na tabela meta — suficiente para a prévia local, e assim
    nenhum segredo fica escrito no código.
    """
    do_ambiente = os.environ.get("RESERVAS_SEGREDO", "").strip()
    if do_ambiente:
        return do_ambiente.encode("utf-8")
    with conectar() as conexao:
        linha = conexao.execute(
            "SELECT valor FROM meta WHERE chave = 'segredo_hmac'"
        ).fetchone()
        if linha is None:
            valor = secrets.token_hex(32)
            conexao.execute(
                "INSERT OR IGNORE INTO meta (chave, valor) VALUES ('segredo_hmac', ?)",
                (valor,),
            )
            linha = conexao.execute(
                "SELECT valor FROM meta WHERE chave = 'segredo_hmac'"
            ).fetchone()
        return str(linha["valor"]).encode("utf-8")


# ---------------------------------------------------------------------------
# Dono (login do painel)
# ---------------------------------------------------------------------------


def buscar_dono_por_email(email: str) -> sqlite3.Row | None:
    with conectar() as conexao:
        return conexao.execute(
            "SELECT * FROM donos WHERE email = ?", (email.strip().lower(),)
        ).fetchone()


def criar_ou_atualizar_dono(email: str, senha_hash: str) -> int:
    """Cria o dono ou troca a senha de um existente. Devolve o id.

    Trocar a senha revoga TODAS as sessões abertas do dono (M3): trocar a
    senha é a reação a um vazamento, e uma sessão roubada não pode
    continuar válida por até 8h depois dela. Na criação não há sessão
    nenhuma, então apagar é inofensivo.
    """
    email = email.strip().lower()
    with conectar() as conexao:
        conexao.execute(
            """
            INSERT INTO donos (email, senha_hash, criado_em) VALUES (?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET senha_hash = excluded.senha_hash
            """,
            (email, senha_hash, _iso(_agora())),
        )
        linha = conexao.execute(
            "SELECT id FROM donos WHERE email = ?", (email,)
        ).fetchone()
        dono_id = int(linha["id"])
        conexao.execute("DELETE FROM sessoes WHERE dono_id = ?", (dono_id,))
        return dono_id


# ---------------------------------------------------------------------------
# Sessões (guardamos só o HMAC do token, nunca o token)
# ---------------------------------------------------------------------------


def criar_sessao(dono_id: int, token_hmac: str, duracao_segundos: int) -> None:
    agora = _agora()
    with conectar() as conexao:
        # Limpeza oportunista de sessões vencidas.
        conexao.execute("DELETE FROM sessoes WHERE expira_em <= ?", (_iso(agora),))
        conexao.execute(
            "INSERT INTO sessoes (dono_id, token_hmac, criado_em, expira_em)"
            " VALUES (?, ?, ?, ?)",
            (
                dono_id,
                token_hmac,
                _iso(agora),
                _iso(agora + timedelta(seconds=duracao_segundos)),
            ),
        )


def buscar_dono_da_sessao(token_hmac: str) -> sqlite3.Row | None:
    """Dono da sessão, se ela existir e ainda não tiver expirado."""
    with conectar() as conexao:
        return conexao.execute(
            """
            SELECT donos.id, donos.email
            FROM sessoes JOIN donos ON donos.id = sessoes.dono_id
            WHERE sessoes.token_hmac = ? AND sessoes.expira_em > ?
            """,
            (token_hmac, _iso(_agora())),
        ).fetchone()


def apagar_sessao(token_hmac: str) -> None:
    with conectar() as conexao:
        conexao.execute("DELETE FROM sessoes WHERE token_hmac = ?", (token_hmac,))


# ---------------------------------------------------------------------------
# Reservas
# ---------------------------------------------------------------------------


def _reserva_para_dict(linha: sqlite3.Row) -> dict[str, Any]:
    dados = dict(linha)
    dados["extras"] = json.loads(dados.get("extras") or "[]")
    dados["pre_pedido"] = json.loads(dados.get("pre_pedido") or "[]")
    dados["taxa_servico_valor"] = dados["taxa_servico"]
    return dados


def ocupacao_por_horario(
    data_iso: str, unidade: str = modelos.UNIDADE_PADRAO
) -> dict[str, int]:
    """Pessoas em reservas ativas (pendente/confirmada) por horário.

    A lotação é por unidade: reserva em Bangu não ocupa lugar em
    Campo Grande nem em Realengo.
    """
    marcadores = ",".join("?" for _ in modelos.STATUS_ATIVOS)
    with conectar() as conexao:
        linhas = conexao.execute(
            f"""
            SELECT horario, COALESCE(SUM(pessoas), 0) AS pessoas
            FROM reservas
            WHERE data = ? AND unidade = ? AND status IN ({marcadores})
            GROUP BY horario
            """,
            (data_iso, unidade, *modelos.STATUS_ATIVOS),
        ).fetchall()
    return {linha["horario"]: int(linha["pessoas"]) for linha in linhas}


def _gerar_codigo() -> str:
    """Código público da reserva: ZG-XXXXXX (letras maiúsculas e dígitos)."""
    alfabeto = string.ascii_uppercase + string.digits
    return "ZG-" + "".join(secrets.choice(alfabeto) for _ in range(6))


class HorarioLotado(Exception):
    """Não há lugares suficientes no horário pedido."""


def criar_reserva(dados: dict[str, Any]) -> dict[str, Any]:
    """Insere a reserva se couber no horário; senão levanta HorarioLotado.

    A conferência de lotação e a inserção acontecem na mesma transação
    (BEGIN IMMEDIATE), para duas reservas simultâneas não estourarem a
    capacidade da unidade naquele horário (Bangu 40, Campo Grande 60,
    Realengo 30 lugares por horário).
    """
    agora = _iso(_agora())
    unidade = dados.get("unidade") or modelos.UNIDADE_PADRAO
    capacidade = modelos.capacidade_da_unidade(unidade)
    conexao = conectar()
    try:
        conexao.execute("BEGIN IMMEDIATE")
        marcadores = ",".join("?" for _ in modelos.STATUS_ATIVOS)
        ocupados = conexao.execute(
            f"""
            SELECT COALESCE(SUM(pessoas), 0) AS pessoas FROM reservas
            WHERE data = ? AND horario = ? AND unidade = ?
              AND status IN ({marcadores})
            """,
            (dados["data"], dados["horario"], unidade, *modelos.STATUS_ATIVOS),
        ).fetchone()["pessoas"]
        if int(ocupados) + int(dados["pessoas"]) > capacidade:
            conexao.rollback()
            raise HorarioLotado(
                "horário lotado para a quantidade de pessoas pedida"
            )

        # Tenta gerar um código único (colisão é raríssima; tentamos de novo).
        for _ in range(10):
            codigo = _gerar_codigo()
            try:
                cursor = conexao.execute(
                    """
                    INSERT INTO reservas (
                        codigo, nome, telefone, data, horario, pessoas, ocasiao,
                        pacote, extras, duracao_h, subtotal, taxa_servico,
                        total, pre_pedido, pre_pedido_total, status, unidade, tipo, criado_em, atualizado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendente',
                              ?, ?, ?, ?)
                    """,
                    (
                        codigo,
                        dados["nome"],
                        dados["telefone"],
                        dados["data"],
                        dados["horario"],
                        dados["pessoas"],
                        dados.get("ocasiao"),
                        dados["pacote"],
                        json.dumps(dados["extras"]),
                        dados["duracao_h"],
                        dados["subtotal"],
                        dados["taxa_servico"],
                        dados["total"],
                        json.dumps(dados.get("pre_pedido") or []),
                        dados.get("pre_pedido_total") or 0,
                        unidade,
                        dados.get("tipo") or "comum",
                        agora,
                        agora,
                    ),
                )
                break
            except sqlite3.IntegrityError:
                continue
        else:  # pragma: no cover - praticamente impossível
            conexao.rollback()
            raise RuntimeError("não foi possível gerar um código único")

        linha = conexao.execute(
            "SELECT * FROM reservas WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        conexao.commit()
        return _reserva_para_dict(linha)
    finally:
        conexao.close()


def buscar_reserva_por_codigo(codigo: str) -> dict[str, Any] | None:
    with conectar() as conexao:
        linha = conexao.execute(
            "SELECT * FROM reservas WHERE codigo = ?", (codigo.strip().upper(),)
        ).fetchone()
    return _reserva_para_dict(linha) if linha else None


def listar_reservas(
    data_iso: str | None = None,
    status: str | None = None,
    unidade: str | None = None,
    tipo: str | None = None,
) -> list[dict[str, Any]]:
    """Reservas p/ o painel, com filtros de data/status/unidade/tipo."""
    condicoes: list[str] = []
    parametros: list[Any] = []
    if data_iso:
        condicoes.append("data = ?")
        parametros.append(data_iso)
    if status:
        condicoes.append("status = ?")
        parametros.append(status)
    if unidade:
        condicoes.append("unidade = ?")
        parametros.append(unidade)
    if tipo:
        condicoes.append("tipo = ?")
        parametros.append(tipo)
    onde = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
    with conectar() as conexao:
        linhas = conexao.execute(
            f"SELECT * FROM reservas {onde} ORDER BY data, horario, id",
            parametros,
        ).fetchall()
    return [_reserva_para_dict(linha) for linha in linhas]


def atualizar_status_reserva(
    reserva_id: int, novo_status: str
) -> dict[str, Any] | None:
    """Muda o status; devolve a reserva atualizada ou None se não existir.

    Reativar uma reserva cancelada (pendente/confirmada) respeita a lotação:
    se não couber mais, levanta HorarioLotado.
    """
    conexao = conectar()
    try:
        conexao.execute("BEGIN IMMEDIATE")
        linha = conexao.execute(
            "SELECT * FROM reservas WHERE id = ?", (reserva_id,)
        ).fetchone()
        if linha is None:
            conexao.rollback()
            return None

        reativando = (
            linha["status"] == "cancelada" and novo_status in modelos.STATUS_ATIVOS
        )
        if reativando:
            marcadores = ",".join("?" for _ in modelos.STATUS_ATIVOS)
            unidade = linha["unidade"] or modelos.UNIDADE_PADRAO
            ocupados = conexao.execute(
                f"""
                SELECT COALESCE(SUM(pessoas), 0) AS pessoas FROM reservas
                WHERE data = ? AND horario = ? AND unidade = ?
                  AND status IN ({marcadores})
                """,
                (linha["data"], linha["horario"], unidade, *modelos.STATUS_ATIVOS),
            ).fetchone()["pessoas"]
            if (
                int(ocupados) + int(linha["pessoas"])
                > modelos.capacidade_da_unidade(unidade)
            ):
                conexao.rollback()
                raise HorarioLotado("horário lotado; não dá para reativar")

        conexao.execute(
            "UPDATE reservas SET status = ?, atualizado_em = ? WHERE id = ?",
            (novo_status, _iso(_agora()), reserva_id),
        )
        atualizada = conexao.execute(
            "SELECT * FROM reservas WHERE id = ?", (reserva_id,)
        ).fetchone()
        conexao.commit()
        return _reserva_para_dict(atualizada)
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# Lista de espera do dia (fila por unidade, ordem de chegada)
# ---------------------------------------------------------------------------
# Posição = quantas pessoas/grupos "aguardando" estão na frente + 1, na
# mesma unidade e no mesmo dia. Quem foi "chamado" saiu da contagem da
# fila (já está sendo atendido na porta); "atendido"/"removido" não têm
# posição. A data é sempre hoje (fuso da casa), definida no servidor.


def _gerar_codigo_lista() -> str:
    """Código público da fila: LE-XXXXXX."""
    alfabeto = string.ascii_uppercase + string.digits
    return "LE-" + "".join(secrets.choice(alfabeto) for _ in range(6))


def _posicao_na_fila(conexao: sqlite3.Connection, linha: sqlite3.Row) -> int | None:
    """Posição 1-based de quem aguarda; None para os demais status."""
    if linha["status"] != "aguardando":
        return None
    na_frente = conexao.execute(
        """
        SELECT COUNT(*) AS total FROM lista_espera
        WHERE data = ? AND unidade = ? AND status = 'aguardando' AND id < ?
        """,
        (linha["data"], linha["unidade"], linha["id"]),
    ).fetchone()["total"]
    return int(na_frente) + 1


def _lista_para_dict(
    conexao: sqlite3.Connection, linha: sqlite3.Row
) -> dict[str, Any]:
    dados = dict(linha)
    dados["posicao"] = _posicao_na_fila(conexao, linha)
    return dados


def entrar_lista_espera(dados: dict[str, Any]) -> dict[str, Any]:
    """Entra na fila de hoje da unidade e devolve a entrada com a posição.

    Se o mesmo telefone já estiver na fila ativa (aguardando/chamado) da
    mesma unidade hoje, devolve a entrada existente com `ja_estava=True`
    em vez de duplicar a pessoa na fila.
    """
    agora = _iso(_agora())
    hoje = modelos.hoje_casa().isoformat()
    unidade = dados.get("unidade") or modelos.UNIDADE_PADRAO
    conexao = conectar()
    try:
        conexao.execute("BEGIN IMMEDIATE")
        marcadores = ",".join("?" for _ in modelos.STATUS_FILA_ATIVOS)
        existente = conexao.execute(
            f"""
            SELECT * FROM lista_espera
            WHERE data = ? AND unidade = ? AND telefone = ?
              AND status IN ({marcadores})
            ORDER BY id LIMIT 1
            """,
            (hoje, unidade, dados["telefone"], *modelos.STATUS_FILA_ATIVOS),
        ).fetchone()
        if existente is not None:
            resultado = _lista_para_dict(conexao, existente)
            resultado["ja_estava"] = True
            conexao.commit()
            return resultado

        for _ in range(10):
            codigo = _gerar_codigo_lista()
            try:
                cursor = conexao.execute(
                    """
                    INSERT INTO lista_espera (
                        codigo, nome, telefone, unidade, pessoas, data,
                        observacao, status, criado_em, atualizado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'aguardando', ?, ?)
                    """,
                    (
                        codigo,
                        dados["nome"],
                        dados["telefone"],
                        unidade,
                        dados["pessoas"],
                        hoje,
                        dados.get("observacao"),
                        agora,
                        agora,
                    ),
                )
                break
            except sqlite3.IntegrityError:
                continue
        else:  # pragma: no cover - praticamente impossível
            conexao.rollback()
            raise RuntimeError("não foi possível gerar um código único")

        linha = conexao.execute(
            "SELECT * FROM lista_espera WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        resultado = _lista_para_dict(conexao, linha)
        resultado["ja_estava"] = False
        conexao.commit()
        return resultado
    finally:
        conexao.close()


def buscar_lista_espera_por_codigo(codigo: str) -> dict[str, Any] | None:
    """Entrada da fila pelo código, já com a posição atual."""
    with conectar() as conexao:
        linha = conexao.execute(
            "SELECT * FROM lista_espera WHERE codigo = ?",
            (codigo.strip().upper(),),
        ).fetchone()
        return _lista_para_dict(conexao, linha) if linha else None


def listar_lista_espera(
    data_iso: str | None = None,
    unidade: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Fila para o painel do dono (padrão: hoje), em ordem de chegada."""
    condicoes = ["data = ?"]
    parametros: list[Any] = [data_iso or modelos.hoje_casa().isoformat()]
    if unidade:
        condicoes.append("unidade = ?")
        parametros.append(unidade)
    if status:
        condicoes.append("status = ?")
        parametros.append(status)
    with conectar() as conexao:
        linhas = conexao.execute(
            f"SELECT * FROM lista_espera WHERE {' AND '.join(condicoes)} "
            "ORDER BY unidade, id",
            parametros,
        ).fetchall()
        return [_lista_para_dict(conexao, linha) for linha in linhas]


def atualizar_status_lista_espera(
    entrada_id: int, novo_status: str
) -> dict[str, Any] | None:
    """Chama/atende/remove/devolve p/ fila; None se a entrada não existir."""
    agora = _iso(_agora())
    conexao = conectar()
    try:
        conexao.execute("BEGIN IMMEDIATE")
        linha = conexao.execute(
            "SELECT * FROM lista_espera WHERE id = ?", (entrada_id,)
        ).fetchone()
        if linha is None:
            conexao.rollback()
            return None
        conexao.execute(
            """
            UPDATE lista_espera
            SET status = ?, atualizado_em = ?,
                chamado_em = CASE WHEN ? = 'chamado' THEN ? ELSE chamado_em END
            WHERE id = ?
            """,
            (novo_status, agora, novo_status, agora, entrada_id),
        )
        atualizada = conexao.execute(
            "SELECT * FROM lista_espera WHERE id = ?", (entrada_id,)
        ).fetchone()
        resultado = _lista_para_dict(conexao, atualizada)
        conexao.commit()
        return resultado
    finally:
        conexao.close()

# --- Cardápio virtual -------------------------------------------------------
def _item_dict(linha):
    d=dict(linha)
    for k in ("vegetariano","sem_gluten","destaque","disponivel"): d[k]=bool(d[k])
    d["categoria_rotulo"]=modelos.ROTULOS_CATEGORIA.get(d["categoria"],d["categoria"])
    return d

def listar_cardapio(busca=None,categoria=None,vegetariano=False,sem_gluten=False,picante=False,somente_disponiveis=True):
    cond=[]; par=[]
    if somente_disponiveis: cond.append("disponivel=1")
    if categoria: cond.append("categoria=?"); par.append(categoria)
    if vegetariano: cond.append("vegetariano=1")
    if sem_gluten: cond.append("sem_gluten=1")
    if picante: cond.append("picante>0")
    with conectar() as c:
        linhas=c.execute(f"SELECT * FROM cardapio_itens {'WHERE '+' AND '.join(cond) if cond else ''} ORDER BY CASE categoria WHEN 'entradas' THEN 0 WHEN 'principais' THEN 1 WHEN 'pizzas-lanches' THEN 2 WHEN 'bebidas' THEN 3 ELSE 4 END,ordem,nome",par).fetchall()
    itens=[_item_dict(l) for l in linhas]
    if busca:
        q=modelos._sem_acento(busca)
        itens=[i for i in itens if q in modelos._sem_acento(i["nome"]+" "+i["descricao"]+" "+i["categoria_rotulo"])]
    return itens

def resolver_pre_pedido(pedido):
    """Preço/disponibilidade vêm do banco; item inválido/indisponível -> ValueError."""
    if not pedido: return []
    with conectar() as c:
        out=[]
        for p in pedido:
            l=c.execute("SELECT * FROM cardapio_itens WHERE id=?",(p["item_id"],)).fetchone()
            if l is None: raise ValueError(f"item do cardápio não existe: {p['item_id']}")
            if not l["disponivel"]: raise ValueError(f"item indisponível no momento: {l['nome']}")
            out.append({"item_id":l["id"],"nome":l["nome"],"quantidade":int(p["quantidade"]),
                        "preco_unitario":float(l["preco"]),"subtotal":round(float(l["preco"])*int(p["quantidade"]),2)})
    return out

def criar_item_cardapio(dados):
    import re as _re
    base=_re.sub(r"[^a-z0-9]+","-",modelos._sem_acento(dados["nome"])).strip("-") or "item"
    agora=_iso(_agora())
    with conectar() as c:
        item_id=base; n=2
        while c.execute("SELECT 1 FROM cardapio_itens WHERE id=?",(item_id,)).fetchone():
            item_id=f"{base}-{n}"; n+=1
        ordem=c.execute("SELECT COALESCE(MAX(ordem),0)+1 o FROM cardapio_itens").fetchone()["o"]
        c.execute("INSERT INTO cardapio_itens (id,nome,categoria,descricao,preco,imagem,vegetariano,sem_gluten,picante,destaque,disponivel,ordem,criado_em,atualizado_em) VALUES (?,?,?,?,?,'img/prato.webp',?,?,?,?,?,?,?,?)",
          (item_id,dados["nome"],dados["categoria"],dados.get("descricao",""),dados["preco"],int(dados.get("vegetariano",False)),int(dados.get("sem_gluten",False)),dados.get("picante",0),int(dados.get("destaque",False)),int(dados.get("disponivel",True)),ordem,agora,agora))
        return _item_dict(c.execute("SELECT * FROM cardapio_itens WHERE id=?",(item_id,)).fetchone())

def atualizar_item_cardapio(item_id,dados):
    campos={k:v for k,v in dados.items() if v is not None}
    if not campos:
        with conectar() as c:
            l=c.execute("SELECT * FROM cardapio_itens WHERE id=?",(item_id,)).fetchone()
            return _item_dict(l) if l else None
    for k in ("vegetariano","sem_gluten","destaque","disponivel"):
        if k in campos: campos[k]=int(campos[k])
    campos["atualizado_em"]=_iso(_agora())
    sets=", ".join(f"{k}=?" for k in campos)
    with conectar() as c:
        cur=c.execute(f"UPDATE cardapio_itens SET {sets} WHERE id=?",(*campos.values(),item_id))
        if cur.rowcount==0: return None
        return _item_dict(c.execute("SELECT * FROM cardapio_itens WHERE id=?",(item_id,)).fetchone())
