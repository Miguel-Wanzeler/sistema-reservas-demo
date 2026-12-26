"""API do Sistema de Reservas (FastAPI + SQLite) — prévia local didática.

Como rodar (na raiz do projeto):
    .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000

Rotas:
    GET   /api/saude
    GET   /api/unidades                    (hub: unidades fictícias)
    GET   /api/horarios?data=&unidade=     (lotação real por unidade)
    GET   /api/pacotes                     (pacotes, aniversário e regras)
    POST  /api/estimativa                  (CSRF)
    POST  /api/reservas                    (CSRF) -> 201 / 409 se lotado
    GET   /api/reservas/{codigo}?telefone= (telefone precisa conferir)
    POST  /api/lista-espera                (CSRF) fila de hoje -> posição
    GET   /api/lista-espera/{codigo}?telefone= (posição atual)
    POST  /api/dono/login                  (CSRF + rate limit forte)
    POST  /api/dono/logout                 (CSRF)
    GET   /api/dono/eu                     (auth)
    GET   /api/dono/reservas?data=&status=&unidade=&tipo= (auth)
    PATCH /api/dono/reservas/{id}          (auth + CSRF)
    GET   /api/dono/lista-espera?data=&unidade=&status=   (auth)
    PATCH /api/dono/lista-espera/{id}      (auth + CSRF) chama/remove

CSRF (double-submit): qualquer resposta entrega o cookie `csrf` se o
navegador ainda não tiver um; o front lê esse cookie e manda o mesmo valor
no header `X-CSRF-Token` em todo POST/PATCH (público ou autenticado).

O front estático (frontend/index.html, painel.html, img/) é servido na raiz.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

try:  # import como pacote (backend.main) ou como módulo solto (main)
    from . import db, modelos, seguranca
except ImportError:  # pragma: no cover
    import db  # type: ignore[no-redef]
    import modelos  # type: ignore[no-redef]
    import seguranca  # type: ignore[no-redef]

logger = logging.getLogger("sistema-reservas")

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
PASTA_FRONTEND = RAIZ_PROJETO / "frontend"


# ---------------------------------------------------------------------------
# Ajudantes de requisição: IP, CSRF, autenticação e rate limit
# ---------------------------------------------------------------------------


def ip_do_cliente(request: Request) -> str:
    """IP de quem chamou.

    Não confiamos em X-Forwarded-For: sem um proxy conhecido na frente,
    esse header é forjável e furaria o rate limit.
    """
    return request.client.host if request.client else "desconhecido"


def exigir_csrf(request: Request) -> None:
    """Double-submit: cookie `csrf` precisa ser igual ao header."""
    cookie = request.cookies.get(seguranca.NOME_COOKIE_CSRF)
    header = request.headers.get(seguranca.HEADER_CSRF)
    if not seguranca.tokens_iguais(cookie, header):
        raise HTTPException(
            status_code=403,
            detail="token CSRF ausente ou inválido; recarregue a página",
        )


def dono_autenticado(request: Request) -> dict[str, Any]:
    """Dono da sessão (cookie httpOnly) ou 401."""
    token = request.cookies.get(seguranca.NOME_COOKIE_SESSAO)
    if token:
        dono = db.buscar_dono_da_sessao(
            seguranca.hmac_do_token(token, db.segredo_hmac())
        )
        if dono is not None:
            return {"id": int(dono["id"]), "email": dono["email"]}
    raise HTTPException(status_code=401, detail="não autenticado")


def _limitar(limitador: seguranca.LimitadorTaxa, chave: str) -> None:
    if not limitador.tentar(chave):
        raise HTTPException(
            status_code=429,
            detail="muitas requisições; aguarde um pouco e tente de novo",
            headers={"Retry-After": "60"},
        )


def _definir_cookie_sessao(response: Response, token: str) -> None:
    response.set_cookie(
        seguranca.NOME_COOKIE_SESSAO,
        token,
        max_age=seguranca.DURACAO_SESSAO_SEGUNDOS,
        path="/",
        httponly=True,  # JS não lê: protege contra roubo via XSS
        samesite="lax",
        secure=seguranca.https_ativado(),
    )


def _apagar_cookie_sessao(response: Response) -> None:
    response.delete_cookie(
        seguranca.NOME_COOKIE_SESSAO,
        path="/",
        httponly=True,
        samesite="lax",
        secure=seguranca.https_ativado(),
    )


# ---------------------------------------------------------------------------
# Aplicação
# ---------------------------------------------------------------------------


def criar_app() -> FastAPI:
    app = FastAPI(
        title="Sistema de Reservas",
        # Sem /docs nesta prévia: menos superfície exposta.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def headers_e_csrf(request: Request, call_next):  # type: ignore[no-untyped-def]
        """Headers de segurança em tudo + cookie CSRF para quem não tem."""
        response = await call_next(request)
        for nome, valor in seguranca.headers_seguranca().items():
            response.headers.setdefault(nome, valor)
        if request.url.path.startswith("/api/"):
            # Resposta de API nunca deve ficar em cache (dados pessoais).
            response.headers.setdefault("Cache-Control", "no-store")
        if not request.cookies.get(seguranca.NOME_COOKIE_CSRF):
            # Cookie legível pelo JS de propósito: é assim que o front sabe
            # qual valor mandar no header X-CSRF-Token (double-submit).
            response.set_cookie(
                seguranca.NOME_COOKIE_CSRF,
                seguranca.gerar_token(),
                path="/",
                httponly=False,
                samesite="lax",
                secure=seguranca.https_ativado(),
            )
        return response

    @app.exception_handler(Exception)
    async def erro_inesperado(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("erro inesperado em %s", request.url.path)
        return JSONResponse(
            status_code=500, content={"detail": "erro interno do servidor"}
        )

    # -- Rotas públicas -----------------------------------------------------

    @app.get("/api/saude")
    def saude() -> dict[str, Any]:
        return {"status": "ok", "ok": True, "servico": "sistema-reservas"}

    @app.get("/api/unidades")
    def unidades() -> dict[str, Any]:
        """Unidades fictícias do hub (nome, endereço demonstrativo, lotação)."""
        return {
            "unidades": list(modelos.UNIDADES.values()),
            "unidade_padrao": modelos.UNIDADE_PADRAO,
        }

    @app.get("/api/horarios")
    def horarios(
        request: Request,
        data: date = Query(...),
        unidade: str = Query(default=modelos.UNIDADE_PADRAO),
    ) -> list[dict[str, Any]]:
        """Horários do dia com lugares restantes na unidade pedida.

        Sem `unidade`, vale a padrão (Bangu, 40 lugares) — clientes antigos
        continuam funcionando. Horário esgotado volta com `lotado: true`
        para a tela mostrar riscado, em vez de sumir com o horário.
        """
        # Rota pública com rate limit (M6): cada chamada abre conexão
        # SQLite, então enxurrada sem freio queimava CPU/IO à toa.
        _limitar(seguranca.LIMITADOR_HORARIOS, ip_do_cliente(request))
        try:
            unidade_id = modelos.normalizar_unidade(unidade)
        except ValueError:
            raise HTTPException(
                status_code=422, detail="unidade inválida"
            ) from None
        capacidade = modelos.capacidade_da_unidade(unidade_id)
        ocupacao = db.ocupacao_por_horario(data.isoformat(), unidade_id)
        resultado = []
        for horario in modelos.HORARIOS:
            restantes = max(0, capacidade - ocupacao.get(horario, 0))
            resultado.append(
                {
                    "horario": horario,
                    "lugares_restantes": restantes,
                    "lotado": restantes == 0,
                }
            )
        return resultado

    @app.get("/api/cardapio")
    def cardapio(request: Request, busca: str | None = Query(default=None, max_length=80),
                 categoria: str | None = Query(default=None),
                 vegetariano: bool = Query(default=False),
                 sem_gluten: bool = Query(default=False),
                 picante: bool = Query(default=False)) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_HORARIOS, ip_do_cliente(request))
        try: cat = modelos.normalizar_categoria(categoria)
        except ValueError: raise HTTPException(status_code=422, detail="categoria inválida") from None
        itens = db.listar_cardapio(busca=busca, categoria=cat, vegetariano=vegetariano,
                                   sem_gluten=sem_gluten, picante=picante)
        return {"itens": itens, "categorias": [{"id": c, "rotulo": modelos.ROTULOS_CATEGORIA[c]} for c in modelos.CATEGORIAS_CARDAPIO],
                "total_itens": len(itens), "previa": True}

    @app.get("/api/pacotes")
    def pacotes() -> dict[str, Any]:
        return modelos.catalogo_publico()

    @app.post("/api/estimativa", dependencies=[Depends(exigir_csrf)])
    def estimativa(
        entrada: modelos.EstimativaEntrada, request: Request
    ) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_ESTIMATIVA, ip_do_cliente(request))
        try: pre = db.resolver_pre_pedido(entrada.pre_pedido)
        except ValueError as e: raise HTTPException(status_code=422, detail=str(e)) from None
        return modelos.calcular_estimativa(
            pessoas=entrada.pessoas,
            pacote_id=entrada.pacote,
            extras_ids=entrada.extras,
            duracao_h=entrada.duracao_h,
            taxa_servico=entrada.taxa_servico, pre_pedido_detalhado=pre,
        )

    @app.post(
        "/api/reservas", status_code=201, dependencies=[Depends(exigir_csrf)]
    )
    def criar_reserva(
        entrada: modelos.ReservaEntrada, request: Request
    ) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_RESERVAS, ip_do_cliente(request))
        # Aniversário só com pacote de festa (e mínimo de pessoas), e
        # pacote de festa só no funil de aniversário.
        try:
            modelos.validar_tipo_e_pacote(
                entrada.tipo, entrada.pacote, entrada.pessoas
            )
        except ValueError as erro:
            raise HTTPException(status_code=422, detail=str(erro)) from None
        try: pre = db.resolver_pre_pedido(entrada.pre_pedido)
        except ValueError as e: raise HTTPException(status_code=422, detail=str(e)) from None
        estimativa_calculada = modelos.calcular_estimativa(
            pessoas=entrada.pessoas,
            pacote_id=entrada.pacote,
            extras_ids=entrada.extras,
            duracao_h=entrada.duracao_h,
            taxa_servico=entrada.taxa_servico, pre_pedido_detalhado=pre,
        )
        try:
            reserva = db.criar_reserva(
                {
                    "nome": entrada.nome,
                    "telefone": entrada.telefone,
                    "data": entrada.data.isoformat(),
                    "horario": entrada.horario,
                    "pessoas": entrada.pessoas,
                    "ocasiao": entrada.ocasiao,
                    "pacote": entrada.pacote,
                    "extras": entrada.extras,
                    "duracao_h": entrada.duracao_h,
                    "subtotal": estimativa_calculada["subtotal"],
                    "taxa_servico": estimativa_calculada["taxa_servico_valor"],
                    "total": estimativa_calculada["total"], "pre_pedido": pre, "pre_pedido_total": estimativa_calculada["pre_pedido_total"],
                    "unidade": entrada.unidade,
                    "tipo": entrada.tipo,
                }
            )
        except db.HorarioLotado:
            raise HTTPException(
                status_code=409,
                detail="horário lotado para essa quantidade de pessoas",
            ) from None
        return {**reserva, "estimativa": estimativa_calculada}

    @app.get("/api/reservas/{codigo}")
    def consultar_reserva(
        codigo: str, request: Request, telefone: str = Query(...)
    ) -> dict[str, Any]:
        """Consulta pelo código, exigindo o telefone da reserva.

        Código inexistente e telefone errado devolvem o mesmo 404, para não
        vazar se um código existe.
        """
        _limitar(seguranca.LIMITADOR_CONSULTA, ip_do_cliente(request))
        try:
            telefone_normalizado = modelos.normalizar_telefone(telefone)
        except ValueError:
            raise HTTPException(
                status_code=404, detail="reserva não encontrada"
            ) from None
        reserva = db.buscar_reserva_por_codigo(codigo)
        if reserva is None or not seguranca.tokens_iguais(
            reserva["telefone"], telefone_normalizado
        ):
            raise HTTPException(status_code=404, detail="reserva não encontrada")
        # Resposta enxuta (M7): só o que a tela de consulta mostra. Nome,
        # telefone, ocasião, id interno e timestamps não voltam para quem
        # só provou saber código+telefone.
        return {
            "status": reserva["status"],
            "codigo": reserva["codigo"],
            "data": reserva["data"],
            "horario": reserva["horario"],
            "pessoas": reserva["pessoas"],
            "total": reserva["total"], "pre_pedido": reserva.get("pre_pedido") or [], "pre_pedido_total": reserva.get("pre_pedido_total") or 0,
        }

    # -- Lista de espera do dia ---------------------------------------------
    # Fila só de hoje, por unidade. A data vem do servidor (fuso da casa);
    # o cliente não escolhe dia nem posição — posição é ordem de chegada.

    @app.post(
        "/api/lista-espera", status_code=201, dependencies=[Depends(exigir_csrf)]
    )
    def entrar_lista_espera(
        entrada: modelos.ListaEsperaEntrada, request: Request
    ) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_LISTA_ESPERA, ip_do_cliente(request))
        capacidade = modelos.capacidade_da_unidade(entrada.unidade)
        if entrada.pessoas > capacidade:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"grupo maior que a capacidade da unidade "
                    f"({capacidade} lugares por horário); "
                    "fale com a casa para grupos grandes"
                ),
            )
        return db.entrar_lista_espera(
            {
                "nome": entrada.nome,
                "telefone": entrada.telefone,
                "unidade": entrada.unidade,
                "pessoas": entrada.pessoas,
                "observacao": entrada.observacao,
            }
        )

    @app.get("/api/lista-espera/{codigo}")
    def consultar_lista_espera(
        codigo: str, request: Request, telefone: str = Query(...)
    ) -> dict[str, Any]:
        """Posição atual na fila, exigindo o telefone (igual à reserva)."""
        _limitar(seguranca.LIMITADOR_CONSULTA, ip_do_cliente(request))
        try:
            telefone_normalizado = modelos.normalizar_telefone(telefone)
        except ValueError:
            raise HTTPException(
                status_code=404, detail="entrada não encontrada"
            ) from None
        entrada = db.buscar_lista_espera_por_codigo(codigo)
        if entrada is None or not seguranca.tokens_iguais(
            entrada["telefone"], telefone_normalizado
        ):
            raise HTTPException(status_code=404, detail="entrada não encontrada")
        # Resposta enxuta: sem nome/telefone/observação de volta.
        return {
            "codigo": entrada["codigo"],
            "status": entrada["status"],
            "posicao": entrada["posicao"],
            "unidade": entrada["unidade"],
            "pessoas": entrada["pessoas"],
            "data": entrada["data"],
        }

    # -- Dono (painel) ------------------------------------------------------

    @app.post("/api/dono/login", dependencies=[Depends(exigir_csrf)])
    def login(
        entrada: modelos.LoginEntrada, request: Request, response: Response
    ) -> dict[str, Any]:
        chave_limite = f"{ip_do_cliente(request)}|{entrada.email}"
        # A1: reserva a tentativa atomicamente (trava global + teto global)
        # ANTES do Argon2. Requisições simultâneas não passam mais todas
        # juntas, e quem estourou o limite nem chega a queimar CPU.
        if not seguranca.reservar_tentativa_login(chave_limite):
            raise HTTPException(
                status_code=429,
                detail="muitas tentativas de login; aguarde alguns minutos",
                headers={"Retry-After": "300"},
            )

        dono = db.buscar_dono_por_email(entrada.email)
        hash_armazenado = dono["senha_hash"] if dono is not None else None
        # M4: conferir_senha roda SEMPRE — com e-mail inexistente ela
        # confere contra o hash dummy, e o tempo de resposta não denuncia
        # se o e-mail está cadastrado. (O `dono is None or ...` de antes
        # fazia curto-circuito e a defesa nunca rodava.)
        senha_confere = seguranca.conferir_senha(entrada.senha, hash_armazenado)
        if dono is None or not senha_confere:
            # A tentativa já foi registrada na reserva acima.
            # Mensagem genérica: não diz se foi o e-mail ou a senha.
            raise HTTPException(
                status_code=401, detail="e-mail ou senha inválidos"
            )

        seguranca.LIMITADOR_LOGIN_FALHAS.limpar(chave_limite)
        token = seguranca.gerar_token()
        db.criar_sessao(
            dono_id=int(dono["id"]),
            token_hmac=seguranca.hmac_do_token(token, db.segredo_hmac()),
            duracao_segundos=seguranca.DURACAO_SESSAO_SEGUNDOS,
        )
        _definir_cookie_sessao(response, token)
        return {"ok": True, "email": dono["email"], "autenticado": True}

    @app.post("/api/dono/logout", dependencies=[Depends(exigir_csrf)])
    def logout(request: Request, response: Response) -> dict[str, Any]:
        # Logout funciona mesmo com sessão já vencida: só limpa o cookie.
        token = request.cookies.get(seguranca.NOME_COOKIE_SESSAO)
        if token:
            db.apagar_sessao(seguranca.hmac_do_token(token, db.segredo_hmac()))
        _apagar_cookie_sessao(response)
        return {"ok": True, "autenticado": False}

    @app.get("/api/dono/eu")
    def eu(dono: dict[str, Any] = Depends(dono_autenticado)) -> dict[str, Any]:
        return {"ok": True, "email": dono["email"], "autenticado": True}

    @app.get("/api/dono/reservas")
    def reservas_do_dono(
        request: Request,
        dono: dict[str, Any] = Depends(dono_autenticado),
        data: date | None = Query(default=None),
        status: str | None = Query(default=None),
        unidade: str | None = Query(default=None),
        tipo: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        if status is not None and status not in modelos.STATUS_RESERVA:
            raise HTTPException(
                status_code=422,
                detail=f"status deve ser um de {modelos.STATUS_RESERVA}",
            )
        unidade_id = None
        if unidade is not None:
            try:
                unidade_id = modelos.normalizar_unidade(unidade)
            except ValueError:
                raise HTTPException(
                    status_code=422, detail="unidade inválida"
                ) from None
        tipo_id = None
        if tipo is not None:
            try:
                tipo_id = modelos.normalizar_tipo(tipo)
            except ValueError:
                raise HTTPException(
                    status_code=422, detail="tipo inválido"
                ) from None
        return db.listar_reservas(
            data_iso=data.isoformat() if data else None,
            status=status,
            unidade=unidade_id,
            tipo=tipo_id,
        )

    @app.get("/api/dono/lista-espera")
    def lista_espera_do_dono(
        request: Request,
        dono: dict[str, Any] = Depends(dono_autenticado),
        data: date | None = Query(default=None),
        unidade: str | None = Query(default=None),
        status: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        """Fila do dia (padrão hoje) para o dono ver, chamar e remover."""
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        if status is not None and status not in modelos.STATUS_LISTA_ESPERA:
            raise HTTPException(
                status_code=422,
                detail=f"status deve ser um de {modelos.STATUS_LISTA_ESPERA}",
            )
        unidade_id = None
        if unidade is not None:
            try:
                unidade_id = modelos.normalizar_unidade(unidade)
            except ValueError:
                raise HTTPException(
                    status_code=422, detail="unidade inválida"
                ) from None
        return db.listar_lista_espera(
            data_iso=data.isoformat() if data else None,
            unidade=unidade_id,
            status=status,
        )

    @app.patch(
        "/api/dono/lista-espera/{entrada_id}",
        dependencies=[Depends(exigir_csrf)],
    )
    def atualizar_lista_espera(
        entrada_id: int,
        entrada: modelos.StatusListaEsperaEntrada,
        request: Request,
        dono: dict[str, Any] = Depends(dono_autenticado),
    ) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        atualizada = db.atualizar_status_lista_espera(entrada_id, entrada.status)
        if atualizada is None:
            raise HTTPException(status_code=404, detail="entrada não encontrada")
        return atualizada

    @app.patch(
        "/api/dono/reservas/{reserva_id}", dependencies=[Depends(exigir_csrf)]
    )
    def atualizar_reserva(
        reserva_id: int,
        entrada: modelos.StatusEntrada,
        request: Request,
        dono: dict[str, Any] = Depends(dono_autenticado),
    ) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        try:
            reserva = db.atualizar_status_reserva(reserva_id, entrada.status)
        except db.HorarioLotado:
            raise HTTPException(
                status_code=409,
                detail="horário lotado; não dá para reativar esta reserva",
            ) from None
        if reserva is None:
            raise HTTPException(status_code=404, detail="reserva não encontrada")
        return reserva

    @app.get("/api/dono/cardapio")
    def cardapio_do_dono(request: Request, dono: dict[str, Any] = Depends(dono_autenticado)) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        return {"itens": db.listar_cardapio(somente_disponiveis=False),
                "categorias": [{"id": c, "rotulo": modelos.ROTULOS_CATEGORIA[c]} for c in modelos.CATEGORIAS_CARDAPIO]}

    @app.post("/api/dono/cardapio", status_code=201, dependencies=[Depends(exigir_csrf)])
    def criar_item(entrada: modelos.ItemCardapioEntrada, request: Request,
                   dono: dict[str, Any] = Depends(dono_autenticado)) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        return db.criar_item_cardapio(entrada.model_dump())

    @app.patch("/api/dono/cardapio/{item_id}", dependencies=[Depends(exigir_csrf)])
    def editar_item(item_id: str, entrada: modelos.ItemCardapioEdicao, request: Request,
                    dono: dict[str, Any] = Depends(dono_autenticado)) -> dict[str, Any]:
        _limitar(seguranca.LIMITADOR_DONO, ip_do_cliente(request))
        item = db.atualizar_item_cardapio(item_id, entrada.model_dump(exclude_unset=True))
        if item is None: raise HTTPException(status_code=404, detail="item não encontrado")
        return item

    # -- Front estático (por último, para não engolir as rotas /api) --------
    if PASTA_FRONTEND.is_dir():
        app.mount(
            "/", StaticFiles(directory=PASTA_FRONTEND, html=True), name="frontend"
        )

    return app


app = criar_app()
