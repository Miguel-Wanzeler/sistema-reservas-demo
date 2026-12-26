"""Modelos de dados e regras de preço do Sistema de Reservas.

Aqui ficam:
- o catálogo (unidades, pacotes comuns e de aniversário, extras, durações,
  horários e regras da casa) — fonte única da verdade;
- a função pura que calcula a estimativa (o servidor NUNCA confia em total
  enviado pelo cliente; ele recalcula tudo a partir do catálogo);
- os modelos pydantic que validam o que chega pela API.

Identidade própria (azul-marinho + amarelo, temática familiar), unidades e
dados fictícios demonstrativos: nada aqui copia marca, texto ou foto de
nenhum restaurante real. Tudo em pt-BR e comentado para fins didáticos.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

# "Hoje" é o dia no fuso da casa — o servidor pode estar em UTC, e à noite
# isso rejeitaria reserva para o próprio dia.
FUSO_CASA = ZoneInfo("America/Sao_Paulo")

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Catálogo (preços em reais, por pessoa quando indicado)
# ---------------------------------------------------------------------------

CAPACIDADE_POR_HORARIO = 40  # lugares por horário na unidade padrão (Bangu)
ALIQUOTA_TAXA_SERVICO = Decimal("0.10")  # 10%

# ---------------------------------------------------------------------------
# Unidades fictícias (hub da página inicial)
# Cada unidade tem lotação própria por horário: encher Bangu não lota
# Campo Grande. Endereços são demonstrativos, criados para esta prévia.
# ---------------------------------------------------------------------------

UNIDADE_PADRAO = "bangu"

UNIDADES: dict[str, dict[str, Any]] = {
    "bangu": {
        "id": "bangu",
        "nome": "Unidade Bangu",
        "bairro": "Bangu",
        "endereco": "Rua das Palmeiras, 100 — Bangu, Rio de Janeiro (endereço fictício)",
        "descricao": "Salão da família com espaço kids e mesas para grupos grandes.",
        "capacidade_por_horario": 40,
        "funcionamento": "Terça a domingo, 17h às 23h",
    },
    "campo-grande": {
        "id": "campo-grande",
        "nome": "Unidade Campo Grande",
        "bairro": "Campo Grande",
        "endereco": "Avenida Central, 250 — Campo Grande, Rio de Janeiro (endereço fictício)",
        "descricao": "A maior das três: quintal coberto, ideal para aniversários.",
        "capacidade_por_horario": 60,
        "funcionamento": "Terça a domingo, 17h às 23h",
    },
    "realengo": {
        "id": "realengo",
        "nome": "Unidade Realengo",
        "bairro": "Realengo",
        "endereco": "Rua do Comércio, 75 — Realengo, Rio de Janeiro (endereço fictício)",
        "descricao": "Clima de casa de vó: salão menor e atendimento bem próximo.",
        "capacidade_por_horario": 30,
        "funcionamento": "Terça a domingo, 17h às 23h",
    },
}


def capacidade_da_unidade(unidade_id: str) -> int:
    """Lugares por horário da unidade (a lotação é por unidade + horário)."""
    return int(UNIDADES[unidade_id]["capacidade_por_horario"])

# Horários de reserva: das 17:00 às 23:00, de 30 em 30 minutos (13 horários).
HORARIOS: list[str] = [
    f"{17 + i // 2:02d}:{'30' if i % 2 else '00'}" for i in range(13)
]

DURACOES_H: list[int] = [2, 3, 4]

# horas_incluidas: tempo de mesa já incluído no pacote.
# hora_extra_por_pessoa: acréscimo por pessoa para cada hora além da incluída.
PACOTES: dict[str, dict[str, Any]] = {
    "essencial": {
        "id": "essencial",
        "nome": "Família Essencial",
        "preco_por_pessoa": 49,
        "descricao": "Petiscos para compartilhar e refrigerante, mesa por até 2h.",
        "inclui": ["Petiscos para compartilhar", "Refrigerante e suco", "Mesa por até 2h"],
        "horas_incluidas": 2,
        "hora_extra_por_pessoa": 6,
    },
    "gastrobar": {
        "id": "gastrobar",
        "nome": "Família Completa",
        "preco_por_pessoa": 79,
        "descricao": "Petiscos + prato principal para compartilhar, mesa por até 2h.",
        "inclui": [
            "Petiscos para compartilhar",
            "Prato principal da casa",
            "Refrigerante, suco e água",
            "Mesa por até 2h",
        ],
        "horas_incluidas": 2,
        "hora_extra_por_pessoa": 6,
    },
    "premium": {
        "id": "premium",
        "nome": "Família Premium",
        "preco_por_pessoa": 119,
        "descricao": "Menu completo da família com sobremesa, mesa por até 3h.",
        "inclui": [
            "Entradas + prato principal + sobremesa",
            "Bebidas não alcoólicas à vontade",
            "Espaço kids liberado",
            "Mesa por até 3h",
        ],
        "horas_incluidas": 3,
        "hora_extra_por_pessoa": 12,
    },
}

# tipo: "fixo" (valor único) ou "por_pessoa" (multiplica pelas pessoas).
EXTRAS: dict[str, dict[str, Any]] = {
    "bolo": {
        "id": "bolo",
        "nome": "Bolo personalizado",
        "preco": 120,
        "tipo": "fixo",
        "descricao": "Feito sob encomenda para a ocasião",
    },
    "vip": {
        "id": "vip",
        "nome": "Espaço reservado / área VIP",
        "preco": 250,
        "tipo": "fixo",
        "descricao": "Cantinho só do grupo, perto do bar",
    },
    "musica": {
        "id": "musica",
        "nome": "Música ao vivo",
        "preco": 400,
        "tipo": "fixo",
        "descricao": "Sujeito à agenda da casa",
    },
    "caipirinha": {
        "id": "caipirinha",
        "nome": "Rodada de caipirinha",
        "preco": 18,
        "tipo": "por_pessoa",
        "descricao": "Uma rodada para todo o grupo",
    },
}

STATUS_RESERVA = ("pendente", "confirmada", "cancelada")
# Reservas "ativas" ocupam lugares; cancelada libera o horário.
STATUS_ATIVOS = ("pendente", "confirmada")

# Tipo da reserva: comum (fluxo de 3 passos) ou aniversário (funil próprio).
TIPOS_RESERVA = ("comum", "aniversario")

# ---------------------------------------------------------------------------
# Pacotes de aniversário (funil próprio, preço transparente por pessoa)
# Ficam num catálogo separado para a tela de aniversário mostrar só eles —
# mas a estimativa e a reserva usam a mesma máquina de cálculo dos comuns.
# ---------------------------------------------------------------------------

PACOTES_ANIVERSARIO: dict[str, dict[str, Any]] = {
    "festa-familia": {
        "id": "festa-familia",
        "nome": "Festa Família",
        "preco_por_pessoa": 59,
        "descricao": "O básico bem feito para comemorar sem preocupação.",
        "inclui": [
            "Salgadinhos e petiscos para compartilhar",
            "Refrigerante, suco e água",
            "Mesa decorada com balões da casa",
            "Mesa por até 3h",
        ],
        "horas_incluidas": 3,
        "hora_extra_por_pessoa": 6,
        "minimo_pessoas": 10,
    },
    "festa-completa": {
        "id": "festa-completa",
        "nome": "Festa Completa",
        "preco_por_pessoa": 89,
        "descricao": "Comida, bebida e bolo: a família só chega e comemora.",
        "inclui": [
            "Salgadinhos, petiscos e prato principal",
            "Refrigerante, suco e água à vontade",
            "Bolo de aniversário incluso",
            "Mesa decorada + espaço kids",
            "Mesa por até 3h",
        ],
        "horas_incluidas": 3,
        "hora_extra_por_pessoa": 8,
        "minimo_pessoas": 15,
    },
    "festa-premium": {
        "id": "festa-premium",
        "nome": "Festa Premium",
        "preco_por_pessoa": 129,
        "descricao": "A festa inteira por nossa conta, com sobremesa e lembrancinha.",
        "inclui": [
            "Menu completo + sobremesa",
            "Bebidas não alcoólicas à vontade",
            "Bolo personalizado incluso",
            "Decoração temática + espaço kids com monitor",
            "Lembrancinha para o aniversariante",
            "Mesa por até 4h",
        ],
        "horas_incluidas": 4,
        "hora_extra_por_pessoa": 12,
        "minimo_pessoas": 20,
    },
}

# Todos os pacotes que a estimativa sabe precificar (comuns + aniversário).
TODOS_OS_PACOTES: dict[str, dict[str, Any]] = {**PACOTES, **PACOTES_ANIVERSARIO}

# ---------------------------------------------------------------------------
# Regras da casa — publicadas na página, sem letra miúda.
# Só prometemos o que o sistema realmente faz (nada de cobrança escondida:
# nesta prévia não há pagamento antecipado nem multa automática).
# ---------------------------------------------------------------------------

REGRAS: list[dict[str, str]] = [
    {
        "titulo": "Tolerância de 15 minutos",
        "texto": "Seguramos a mesa por 15 minutos após o horário reservado. "
        "Passou disso, a mesa pode ser liberada para a lista de espera.",
    },
    {
        "titulo": "Cancelamento sem custo até 24h antes",
        "texto": "Não cobramos nada para cancelar com pelo menos 24 horas de "
        "antecedência — é só avisar a unidade. Nesta prévia não há pagamento "
        "antecipado, então nenhum valor fica retido.",
    },
    {
        "titulo": "Taxa de serviço de 10%, sempre visível",
        "texto": "A taxa de serviço é de 10% sobre o subtotal, aparece separada "
        "na estimativa antes de você confirmar e pode ser desligada na tela. "
        "Sem taxa surpresa na conta.",
    },
    {
        "titulo": "Preço por pessoa, fechado na estimativa",
        "texto": "Pacote, hora extra e extras têm preço público nesta página. "
        "O total é recalculado pelo servidor e mostrado antes da confirmação; "
        "crianças até 5 anos não entram na conta de pessoas pagantes — avise "
        "na chegada para prepararmos a cadeirinha.",
    },
    {
        "titulo": "Lotação por unidade e horário",
        "texto": "Cada unidade tem um número de lugares por horário. Horário "
        "esgotado aparece riscado na tela — se o seu grupo não couber, tente "
        "outro horário, outra unidade ou a lista de espera do dia.",
    },
    {
        "titulo": "Lista de espera é só para hoje",
        "texto": "A fila vale para o dia de hoje, na unidade escolhida, por "
        "ordem de chegada. Chamamos pelo nome na porta (o WhatsApp está "
        "desativado nesta prévia).",
    },
    {
        "titulo": "Aniversário tem mínimo de pessoas",
        "texto": "Cada pacote de festa pede um mínimo de pessoas (mostrado no "
        "cartão do pacote). A reserva de aniversário nasce pendente e a casa "
        "confirma em seguida.",
    },
]

# ---------------------------------------------------------------------------
# Cardápio virtual (dados demonstrativos; editável pelo dono no painel)
# ---------------------------------------------------------------------------
CATEGORIAS_CARDAPIO = ("entradas","principais","pizzas-lanches","bebidas","sobremesas")
ROTULOS_CATEGORIA = {"entradas":"Para começar","principais":"Pratos para compartilhar","pizzas-lanches":"Pizzas e lanches","bebidas":"Bebidas","sobremesas":"Sobremesas"}
# id, nome, categoria, descrição, preço, ilustração, vegetariano, sem_glúten, picante(0-3), destaque
CARDAPIO_SEED = [
 ("bolinho-costela","Bolinho de costela","entradas","Seis unidades crocantes com maionese defumada da casa.",39,"img/prato.webp",False,False,1,True),
 ("batata-rustica","Batata rústica","entradas","Parmesão, alecrim e flor de sal, com aioli de alho assado.",32,"img/prato.webp",True,True,0,False),
 ("bruschetta-cogumelos","Bruschetta de cogumelos","entradas","Cogumelos salteados no tomilho sobre pão tostado.",34,"img/prato.webp",True,False,0,False),
 ("salada-casa","Salada da casa","entradas","Folhas, tomate confitado e molho de mostarda e mel.",28,"img/prato.webp",True,True,0,False),
 ("frango-casa","Frango da casa com farofa","principais","Frango assado lentamente, farofa crocante e vinagrete.",86,"img/prato.webp",False,False,0,True),
 ("costela-bafo","Costela no bafo","principais","Costela macia com mandioca cozida e couve refogada.",98,"img/prato.webp",False,True,1,True),
 ("risoto-camarao","Risoto de camarão","principais","Arroz arbóreo, camarões grelhados e raspas de limão.",79,"img/prato.webp",False,True,1,False),
 ("massa-ragu","Massa fresca ao ragu","principais","Massa da casa com ragu cozido lentamente por oito horas.",68,"img/hero.webp",False,False,0,False),
 ("moqueca-legumes","Moqueca de legumes","principais","Legumes da estação no leite de coco, arroz e farofa de dendê.",62,"img/prato.webp",True,True,2,False),
 ("pizza-margherita","Pizza margherita","pizzas-lanches","Molho de tomate, muçarela de búfala e manjericão fresco.",58,"img/hero.webp",True,False,0,True),
 ("pizza-calabresa","Pizza de calabresa","pizzas-lanches","Calabresa curada, cebola roxa e azeitonas pretas.",62,"img/hero.webp",False,False,2,False),
 ("mini-lanches","Mini lanches da casa","pizzas-lanches","Quatro mini hambúrgueres com batata rústica.",54,"img/bar.webp",False,False,0,False),
 ("suco-dia","Suco natural do dia","bebidas","Fruta da estação, feito na hora. 500 ml.",16,"img/bar.webp",True,True,0,False),
 ("refrigerante","Refrigerante lata","bebidas","Sabores variados, bem gelado.",8,"img/bar.webp",True,True,0,False),
 ("caipirinha-limao","Caipirinha de limão","bebidas","Cachaça artesanal, limão e açúcar. Só para adultos.",26,"img/bar.webp",True,True,0,False),
 ("pudim-vo","Pudim da vó","sobremesas","Pudim de leite condensado com calda de caramelo.",24,"img/prato.webp",True,True,0,True),
 ("petit-gateau","Petit gâteau de doce de leite","sobremesas","Servido quente com sorvete de creme.",34,"img/prato.webp",True,False,0,False),
 ("frutas-estacao","Frutas da estação","sobremesas","Seleção do dia com hortelã.",20,"img/prato.webp",True,True,0,False),
]
def normalizar_categoria(v):
    if v is None or (isinstance(v,str) and not v.strip()): return None
    if not isinstance(v,str): raise ValueError("categoria inválida")
    k=_sem_acento(v).replace(" ","-").replace("_","-")
    k={"para-comecar":"entradas","pratos":"principais","pizzas":"pizzas-lanches","lanches":"pizzas-lanches"}.get(k,k)
    if k not in CATEGORIAS_CARDAPIO: raise ValueError("categoria inválida")
    return k

STATUS_LISTA_ESPERA = ("aguardando", "chamado", "atendido", "removido")
# Quem ainda está na fila (posição conta só quem está "aguardando").
STATUS_FILA_ATIVOS = ("aguardando", "chamado")


def _sem_acento(texto: str) -> str:
    """Remove acentos e normaliza para comparar ids vindos do cliente."""
    normalizado = unicodedata.normalize("NFKD", texto.strip().lower())
    return "".join(c for c in normalizado if not unicodedata.combining(c))


def hoje_casa() -> date:
    """Hoje no fuso da casa (America/Sao_Paulo), não no fuso do servidor."""
    return datetime.now(FUSO_CASA).date()


def normalizar_unidade(valor: Any) -> str:
    """Aceita 'bangu', 'Campo Grande', 'campo_grande' etc. e devolve o id."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return UNIDADE_PADRAO
    if not isinstance(valor, str):
        raise ValueError("unidade inválida")
    chave = _sem_acento(valor).replace(" ", "-").replace("_", "-")
    if chave not in UNIDADES:
        raise ValueError(f"unidade inválida: {valor!r}")
    return chave


def normalizar_tipo(valor: Any) -> str:
    """Tipo da reserva: 'comum' (padrão) ou 'aniversario' (com ou sem acento)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return "comum"
    if not isinstance(valor, str):
        raise ValueError("tipo inválido")
    chave = _sem_acento(valor).replace(" ", "-")
    chave = {"aniversario": "aniversario", "festa": "aniversario"}.get(chave, chave)
    if chave not in TIPOS_RESERVA:
        raise ValueError(f"tipo inválido: {valor!r}")
    return chave


def normalizar_pacote(valor: Any) -> str:
    """Aceita id de pacote comum ou de aniversário e devolve o id do catálogo."""
    if not isinstance(valor, str):
        raise ValueError("pacote inválido")
    chave = _sem_acento(valor).replace(" ", "-")
    if chave not in TODOS_OS_PACOTES:
        raise ValueError(f"pacote inválido: {valor!r}")
    return chave


def validar_tipo_e_pacote(tipo: str, pacote_id: str, pessoas: int) -> None:
    """Reserva de aniversário exige pacote de festa (e vice-versa) + mínimo.

    Sem esta trava, dava para fechar "aniversário" com pacote comum (sem
    bolo/decoração) ou pacote de festa fora do funil, furando o mínimo de
    pessoas publicado no cartão do pacote.
    """
    eh_festa = pacote_id in PACOTES_ANIVERSARIO
    if tipo == "aniversario" and not eh_festa:
        raise ValueError(
            "reserva de aniversário precisa de um pacote de aniversário"
        )
    if tipo != "aniversario" and eh_festa:
        raise ValueError(
            "pacote de aniversário só pode ser usado em reserva de aniversário"
        )
    if eh_festa:
        minimo = int(PACOTES_ANIVERSARIO[pacote_id]["minimo_pessoas"])
        if pessoas < minimo:
            raise ValueError(
                f"o pacote {PACOTES_ANIVERSARIO[pacote_id]['nome']} pede "
                f"pelo menos {minimo} pessoas"
            )


def normalizar_extras(valores: Any) -> list[str]:
    """Valida a lista de extras, sem duplicar e mantendo a ordem do catálogo."""
    if valores is None:
        return []
    if not isinstance(valores, (list, tuple)):
        raise ValueError("extras deve ser uma lista")
    # Teto de tamanho (M6): a lista enviada, antes de deduplicar — sem
    # isso, 100 mil itens repetidos eram aceitos e queimavam CPU à toa.
    # O catálogo tem 4 extras; 10 já é folga de sobra para a tela.
    if len(valores) > 10:
        raise ValueError("extras deve ter no máximo 10 itens")
    escolhidos: set[str] = set()
    for valor in valores:
        if not isinstance(valor, str):
            raise ValueError("extra inválido")
        chave = _sem_acento(valor).replace(" ", "-")
        # Apelidos amigáveis que o front pode mandar.
        chave = {"musica-ao-vivo": "musica", "area-vip": "vip"}.get(chave, chave)
        if chave not in EXTRAS:
            raise ValueError(f"extra inválido: {valor!r}")
        escolhidos.add(chave)
    return [extra_id for extra_id in EXTRAS if extra_id in escolhidos]


def normalizar_telefone(valor: Any) -> str:
    """Deixa só os dígitos e remove o DDI 55 quando presente.

    Ex.: '+55 (21) 98765-4321' -> '21987654321'. Assim a consulta da reserva
    confere o telefone independentemente da formatação digitada.
    """
    if not isinstance(valor, str):
        raise ValueError("telefone inválido")
    digitos = re.sub(r"\D", "", valor)
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    if not 10 <= len(digitos) <= 11:
        raise ValueError("telefone deve ter DDD + número (10 ou 11 dígitos)")
    return digitos


def _reais(valor: Decimal) -> float:
    """Arredonda para centavos e devolve float para o JSON."""
    return float(valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def aliquota_taxa(taxa_servico: bool) -> Decimal:
    """Interpreta o campo taxa_servico: só ligado/desligado (M1).

    - True  -> 10% (padrão da casa)
    - False -> sem taxa

    Qualquer número (0.01, 10, 50...) é rejeitado: a tela só oferece
    ligado ou desligado, e aceitar alíquota do cliente deixava ele
    escolher quanto de taxa pagar, de 0% a 50%.
    """
    if not isinstance(taxa_servico, bool):
        raise ValueError("taxa_servico deve ser true ou false")
    return ALIQUOTA_TAXA_SERVICO if taxa_servico else Decimal("0")


def calcular_estimativa(
    pessoas: int,
    pacote_id: str,
    extras_ids: list[str],
    duracao_h: int,
    taxa_servico: bool = True,
    pre_pedido_detalhado: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Calcula a estimativa no servidor, a partir do catálogo.

    Regra (a mesma do estimador aprovado):
    pacote por pessoa + hora extra por pessoa além das horas incluídas
    + extras (fixos ou por pessoa); sobre o subtotal incide a taxa de
    serviço (10% por padrão), se incluída.
    """
    # Pacote comum ou de aniversário: a regra de cálculo é a mesma.
    pacote = TODOS_OS_PACOTES[pacote_id]
    linhas: list[dict[str, Any]] = []

    valor_pacote = Decimal(pacote["preco_por_pessoa"]) * pessoas
    linhas.append(
        {
            "rotulo": f"Pacote {pacote['nome']}",
            "label": f"Pacote {pacote['nome']}",
            "detalhe": f"{pessoas} × R$ {pacote['preco_por_pessoa']:.2f}",
            "detail": f"{pessoas} × R$ {pacote['preco_por_pessoa']:.2f}",
            "valor": _reais(valor_pacote),
            "amount": _reais(valor_pacote),
        }
    )

    horas_extras = max(0, duracao_h - pacote["horas_incluidas"])
    if horas_extras:
        valor_extra_hora = (
            Decimal(pacote["hora_extra_por_pessoa"]) * horas_extras * pessoas
        )
        linhas.append(
            {
                "rotulo": f"Tempo extra (+{horas_extras}h)",
                "label": f"Tempo extra (+{horas_extras}h)",
                "detalhe": (
                    f"{pessoas} × R$ "
                    f"{pacote['hora_extra_por_pessoa'] * horas_extras:.2f}"
                ),
                "detail": (
                    f"{pessoas} × R$ "
                    f"{pacote['hora_extra_por_pessoa'] * horas_extras:.2f}"
                ),
                "valor": _reais(valor_extra_hora),
                "amount": _reais(valor_extra_hora),
            }
        )

    for extra_id in extras_ids:
        extra = EXTRAS[extra_id]
        if extra["tipo"] == "por_pessoa":
            valor = Decimal(extra["preco"]) * pessoas
            detalhe = f"{pessoas} × R$ {extra['preco']:.2f}"
        else:
            valor = Decimal(extra["preco"])
            detalhe = "Valor fixo"
        linhas.append(
            {
                "rotulo": extra["nome"],
                "label": extra["nome"],
                "detalhe": detalhe,
                "detail": detalhe,
                "valor": _reais(valor),
                "amount": _reais(valor),
            }
        )

    # Pré-pedido do cardápio: preços já resolvidos pelo servidor a partir
    # do banco (nunca do cliente); aqui só entram como linhas da conta.
    pre_total = Decimal("0")
    for item in pre_pedido_detalhado or []:
        valor = Decimal(str(item["preco_unitario"])) * int(item["quantidade"])
        pre_total += valor
        linhas.append({"rotulo": f"Pré-pedido: {item['nome']}","label": f"Pré-pedido: {item['nome']}",
            "detalhe": f"{item['quantidade']} × R$ {float(item['preco_unitario']):.2f}",
            "detail": f"{item['quantidade']} × R$ {float(item['preco_unitario']):.2f}",
            "valor": _reais(valor), "amount": _reais(valor)})
    subtotal = sum(Decimal(str(linha["valor"])) for linha in linhas)
    aliquota = aliquota_taxa(taxa_servico)
    valor_taxa = (subtotal * aliquota).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    total = subtotal + valor_taxa

    return {
        "pessoas": pessoas,
        "pacote": pacote_id,
        "extras": list(extras_ids),
        "duracao_h": duracao_h,
        "horas_extras": horas_extras,
        "linhas": linhas,
        "itens": linhas,  # apelido: front/testes podem usar qualquer um
        "subtotal": _reais(subtotal),
        "taxa_servico": _reais(valor_taxa),
        "taxa_servico_valor": _reais(valor_taxa),
        "taxa_servico_aliquota": float(aliquota),
        "serviceFee": _reais(valor_taxa),
        "total": _reais(total),
        "por_pessoa": _reais(total / pessoas),
        "perPerson": _reais(total / pessoas),
        "pre_pedido": list(pre_pedido_detalhado or []),
        "pre_pedido_total": _reais(pre_total),
        "moeda": "BRL",
    }


def _pacote_publico(pacote: dict[str, Any]) -> dict[str, Any]:
    """Pacote com apelidos de campo que o front/testes podem usar."""
    return {
        **pacote,
        "preco": pacote["preco_por_pessoa"],
        "pricePerPerson": pacote["preco_por_pessoa"],
        "horas_incluidas": pacote["horas_incluidas"],
        "includedHours": pacote["horas_incluidas"],
        "hora_extra_por_pessoa": pacote["hora_extra_por_pessoa"],
        "extraHourPerPerson": pacote["hora_extra_por_pessoa"],
    }


def catalogo_publico() -> dict[str, Any]:
    """Catálogo no formato devolvido por GET /api/pacotes.

    Inclui unidades, pacotes de aniversário e as regras da casa, para a
    página mostrar preço e regra sem depender de texto escondido no front.
    """
    return {
        "unidades": list(UNIDADES.values()),
        "unidade_padrao": UNIDADE_PADRAO,
        "pacotes": [_pacote_publico(pacote) for pacote in PACOTES.values()],
        "pacotes_aniversario": [
            _pacote_publico(pacote) for pacote in PACOTES_ANIVERSARIO.values()
        ],
        "regras": REGRAS,
        "extras": [
            {
                **extra,
                "label": extra["nome"],
                "unit": "perPerson" if extra["tipo"] == "por_pessoa" else "fixed",
            }
            for extra in EXTRAS.values()
        ],
        "duracoes_h": DURACOES_H,
        "duracoes": DURACOES_H,
        "horarios": HORARIOS,
        "capacidade_por_horario": CAPACIDADE_POR_HORARIO,
        "taxa_servico_aliquota": float(ALIQUOTA_TAXA_SERVICO),
    }


# ---------------------------------------------------------------------------
# Modelos de entrada (validação pydantic)
# extra="ignore": campos a mais (ex.: um "total" forjado pelo cliente) são
# simplesmente ignorados — o servidor recalcula tudo.
# ---------------------------------------------------------------------------


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class PrePedidoItem(_Base):
    item_id: str = Field(min_length=1, max_length=80)
    quantidade: int = Field(ge=1, le=20)
    @field_validator("item_id", mode="before")
    @classmethod
    def _limpar(cls, v):
        if not isinstance(v,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", v.strip().lower()):
            raise ValueError("item do cardápio inválido")
        return v.strip().lower()

def normalizar_pre_pedido(valores):
    if valores is None: return []
    if not isinstance(valores,(list,tuple)): raise ValueError("pre_pedido deve ser uma lista")
    if len(valores)>30: raise ValueError("pre_pedido deve ter no máximo 30 itens")
    juntos={}
    for v in valores:
        item=v if isinstance(v,PrePedidoItem) else PrePedidoItem.model_validate(v)
        juntos[item.item_id]=juntos.get(item.item_id,0)+item.quantidade
        if juntos[item.item_id]>20: raise ValueError("quantidade máxima por item é 20")
    return [{"item_id":k,"quantidade":q} for k,q in juntos.items()]

class ItemCardapioEntrada(_Base):
    nome: str = Field(min_length=2, max_length=80)
    categoria: str
    descricao: str = Field(default="", max_length=240)
    preco: float = Field(ge=0, le=10000)
    vegetariano: bool = False
    sem_gluten: bool = False
    picante: int = Field(default=0, ge=0, le=3)
    destaque: bool = False
    disponivel: bool = True
    @field_validator("categoria", mode="before")
    @classmethod
    def _cat(cls,v):
        c=normalizar_categoria(v)
        if c is None: raise ValueError("categoria obrigatória")
        return c
    @field_validator("nome","descricao", mode="before")
    @classmethod
    def _txt(cls,v):
        return re.sub(r"\s+"," ",v).strip() if isinstance(v,str) else v

class ItemCardapioEdicao(_Base):
    nome: str | None = Field(default=None, min_length=2, max_length=80)
    categoria: str | None = None
    descricao: str | None = Field(default=None, max_length=240)
    preco: float | None = Field(default=None, ge=0, le=10000)
    vegetariano: bool | None = None
    sem_gluten: bool | None = None
    picante: int | None = Field(default=None, ge=0, le=3)
    destaque: bool | None = None
    disponivel: bool | None = None
    @field_validator("categoria", mode="before")
    @classmethod
    def _cat(cls,v): return normalizar_categoria(v) if v is not None else None

class EstimativaEntrada(_Base):
    pessoas: int = Field(ge=1, le=60)
    pacote: str
    extras: list[str] = Field(default_factory=list)
    duracao_h: int = 2
    taxa_servico: bool = True
    pre_pedido: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("pacote", mode="before")
    @classmethod
    def _validar_pacote(cls, valor: Any) -> str:
        return normalizar_pacote(valor)

    @field_validator("extras", mode="before")
    @classmethod
    def _validar_extras(cls, valor: Any) -> list[str]:
        return normalizar_extras(valor)

    @field_validator("duracao_h", mode="before")
    @classmethod
    def _validar_duracao(cls, valor: Any) -> int:
        # Aceita 2, 2.0 ou "2"; rejeita qualquer duração fora do catálogo.
        try:
            duracao = int(float(valor))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError("duracao_h inválida") from None
        if duracao not in DURACOES_H or float(valor) != duracao:  # type: ignore[arg-type]
            raise ValueError(f"duracao_h deve ser uma de {DURACOES_H}")
        return duracao

    @field_validator("pre_pedido", mode="before")
    @classmethod
    def _validar_pre(cls, valor: Any) -> list[dict[str, Any]]:
        return normalizar_pre_pedido(valor)

    @field_validator("taxa_servico", mode="before")
    @classmethod
    def _validar_taxa(cls, valor: Any) -> bool:
        # mode="before" + isinstance: sem isso o pydantic converteria
        # 1/0/"true" para bool e a alíquota numérica voltaria pela porta
        # dos fundos (M1). Só true/false de verdade entram.
        if not isinstance(valor, bool):
            raise ValueError("taxa_servico deve ser true ou false")
        return valor


class ReservaEntrada(EstimativaEntrada):
    nome: str = Field(min_length=2, max_length=80)
    telefone: str
    data: date
    horario: str
    ocasiao: str | None = Field(default=None, max_length=60)
    # Unidade do hub (padrão Bangu, para clientes antigos sem o campo) e
    # tipo: "comum" no fluxo de 3 passos, "aniversario" no funil de festa.
    unidade: str = UNIDADE_PADRAO
    tipo: str = "comum"

    @field_validator("unidade", mode="before")
    @classmethod
    def _validar_unidade(cls, valor: Any) -> str:
        return normalizar_unidade(valor)

    @field_validator("tipo", mode="before")
    @classmethod
    def _validar_tipo(cls, valor: Any) -> str:
        return normalizar_tipo(valor)

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar_nome(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return re.sub(r"\s+", " ", valor).strip()
        return valor

    @field_validator("telefone", mode="before")
    @classmethod
    def _validar_telefone(cls, valor: Any) -> str:
        return normalizar_telefone(valor)

    @field_validator("data")
    @classmethod
    def _validar_data(cls, valor: date) -> date:
        # Data futura (hoje ainda pode reservar para a noite) até 90 dias.
        hoje = hoje_casa()
        if valor < hoje:
            raise ValueError("data não pode ser no passado")
        if valor > hoje + timedelta(days=90):
            raise ValueError("data deve ser em até 90 dias")
        return valor

    @field_validator("horario", mode="before")
    @classmethod
    def _validar_horario(cls, valor: Any) -> str:
        if not isinstance(valor, str) or valor.strip() not in HORARIOS:
            raise ValueError(f"horario deve ser um de {HORARIOS}")
        return valor.strip()

    @field_validator("ocasiao", mode="before")
    @classmethod
    def _limpar_ocasiao(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return valor.strip() or None
        return valor


class LoginEntrada(_Base):
    email: str = Field(max_length=254)
    senha: str = Field(min_length=1, max_length=200)

    @field_validator("email", mode="before")
    @classmethod
    def _validar_email(cls, valor: Any) -> str:
        if not isinstance(valor, str):
            raise ValueError("e-mail inválido")
        email = valor.strip().lower()
        # Validação simples e suficiente para uso local (sem dependência extra).
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("e-mail inválido")
        return email


class StatusEntrada(_Base):
    status: str

    @field_validator("status", mode="before")
    @classmethod
    def _validar_status(cls, valor: Any) -> str:
        if not isinstance(valor, str) or valor.strip().lower() not in STATUS_RESERVA:
            raise ValueError(f"status deve ser um de {STATUS_RESERVA}")
        return valor.strip().lower()


class ListaEsperaEntrada(_Base):
    """Entrada na lista de espera de HOJE (a data é do servidor, não do cliente)."""

    nome: str = Field(min_length=2, max_length=80)
    telefone: str
    unidade: str = UNIDADE_PADRAO
    pessoas: int = Field(ge=1, le=60)
    observacao: str | None = Field(default=None, max_length=120)

    @field_validator("nome", mode="before")
    @classmethod
    def _limpar_nome(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return re.sub(r"\s+", " ", valor).strip()
        return valor

    @field_validator("telefone", mode="before")
    @classmethod
    def _validar_telefone(cls, valor: Any) -> str:
        return normalizar_telefone(valor)

    @field_validator("unidade", mode="before")
    @classmethod
    def _validar_unidade(cls, valor: Any) -> str:
        return normalizar_unidade(valor)

    @field_validator("observacao", mode="before")
    @classmethod
    def _limpar_observacao(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return valor.strip() or None
        return valor


class StatusListaEsperaEntrada(_Base):
    """Ação do dono na fila: chamar, atender, remover ou devolver p/ fila."""

    status: str

    @field_validator("status", mode="before")
    @classmethod
    def _validar_status(cls, valor: Any) -> str:
        if (
            not isinstance(valor, str)
            or valor.strip().lower() not in STATUS_LISTA_ESPERA
        ):
            raise ValueError(f"status deve ser um de {STATUS_LISTA_ESPERA}")
        return valor.strip().lower()
