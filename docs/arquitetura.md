# Arquitetura — Sistema de Reservas

> Documento didático (pt-BR) baseado em [`ESPEC.md`](ESPEC.md).
> É uma **prévia demonstrativa local**: não é o sistema oficial de nenhum
> restaurante, o WhatsApp está desativado e nenhum dado aqui deve ser
> tratado como reserva real de cliente.

## 1. Visão geral

O sistema permite que um visitante veja horários livres, monte uma
estimativa de preço e faça uma reserva; e que o dono do estabelecimento
entre num painel para confirmar ou cancelar reservas.

```text
┌─────────────────────────────┐        ┌──────────────────────────────┐
│  Navegador                  │  HTTP  │  FastAPI (Python)            │
│                             │ ─────► │                              │
│  frontend/index.html        │  JSON  │  rotas /api/...              │
│  (reserva + estimador)      │ ◄───── │  validação (pydantic)        │
│                             │ cookie │  regras de negócio           │
│  frontend/painel.html       │        │  autenticação + CSRF         │
│  (login do dono + lista)    │        │  rate limit + headers        │
└─────────────────────────────┘        └──────────────┬───────────────┘
                                                      │ SQL
                                               ┌──────▼───────┐
                                               │   SQLite     │
                                               │  (1 arquivo) │
                                               └──────────────┘
```

Três camadas, propositalmente simples para estudar:

| Camada | Responsabilidade | Tecnologia |
|---|---|---|
| Frontend | Telas, formulário, estimador, painel. **Não decide preço nem lotação.** | HTML/CSS/JS puro (`frontend/`) |
| Backend | API, validação, regras de negócio, autenticação, segurança | Python + FastAPI (`backend/`) |
| Banco | Persistir reservas, dono e sessões | SQLite (arquivo local) |

### Princípio central: nunca confiar no cliente

Tudo que vem do navegador pode ser adulterado (DevTools, `curl`, Postman).
Por isso:

- O **preço é sempre recalculado no servidor** a partir de pacote, extras,
  pessoas e duração. Se o cliente mandar um total, ele é ignorado.
- A **lotação é conferida no servidor** no momento de gravar a reserva,
  não só quando a tela mostra os horários.
- A **validação acontece no servidor** (pydantic), mesmo que o formulário
  também valide no navegador para dar retorno rápido ao usuário.

A validação no front é conforto; a do back é a regra.

## 2. Decisões de arquitetura (e por quê)

| Decisão | Motivo | Alternativa descartada |
|---|---|---|
| **FastAPI** | Python (linguagem de estudo do Miguel), validação com pydantic integrada, documentação automática da API | Flask (mais manual), Django (pesado demais p/ 1 tela + painel) |
| **SQLite** | Zero instalação, um arquivo, perfeito para uso local e um único estabelecimento | PostgreSQL (exige servidor; só faz sentido com concorrência/escala) |
| **HTML/JS puro, sem framework** | A base visual aprovada já é HTML; sem build, sem `node_modules`, fácil de ler | React/Vue (complexidade sem ganho aqui) |
| **Sessão com cookie + token opaco** | O token não carrega dados; revogar = apagar a linha no banco. Simples de entender e de invalidar | JWT (não revoga fácil; expiração e rotação viram problema próprio) |
| **Só o HMAC do token no banco** | Se o banco vazar, os tokens de sessão não vazam junto (igual senha com hash) | Guardar o token puro |
| **Argon2 para a senha do dono** | Algoritmo atual recomendado para hash de senha (lento de propósito, resistente a força bruta) | MD5/SHA puro (rápidos demais = fáceis de quebrar) |
| **CSRF double-submit** | Como a autenticação vai em cookie, outro site poderia tentar forjar requisições; o token CSRF bloqueia isso | Só `SameSite=Lax` (ajuda, mas não é defesa completa) |
| **Rate limit em memória por IP** | Simples, sem dependência externa, suficiente local | Redis (só quando houver mais de um processo/servidor) |
| **Sem segredos no código** | Senha do dono e caminhos vêm de variáveis de ambiente | Senha escrita no `.py` (vaza no Git) |

## 3. Modelo de dados

Quatro tabelas (schema em `backend/db.py`): `reservas`, `donos`, `sessoes`
e `meta` (chave/valor interno — guarda, por exemplo, o segredo do HMAC
gerado localmente quando `RESERVAS_SEGREDO` não é definida).

### `reservas`

| Campo | Tipo | Observação |
|---|---|---|
| `id` | INTEGER PK | Identificador interno (usado no painel) |
| `codigo` | TEXT UNIQUE | Código público `ZG-XXXXXX` que o cliente guarda |
| `nome` | TEXT | Nome de quem reservou |
| `telefone` | TEXT | Usado também como "segunda chave" na consulta pública |
| `data` | TEXT `YYYY-MM-DD` | Data da reserva |
| `horario` | TEXT `HH:MM` | Um dos horários de 17:00 a 23:00, de 30 em 30 min |
| `pessoas` | INTEGER | 1 a 60 (ver limite honesto na seção 9) |
| `ocasiao` | TEXT | Ex.: aniversário, jantar a dois |
| `pacote` | TEXT | `essencial` \| `gastrobar` \| `premium` |
| `extras` | TEXT (JSON) | Lista de extras escolhidos |
| `duracao_h` | INTEGER | 2, 3 ou 4 |
| `subtotal`, `taxa_servico`, `total` | REAL | Calculados **no servidor** (com `Decimal`) no ato da reserva e congelados aqui |
| `status` | TEXT | `pendente` \| `confirmada` \| `cancelada` |
| `criado_em` / `atualizado_em` | TEXT (timestamp) | Criação e última mudança de status |

Índice `idx_reservas_data_horario` em `(data, horario, status)` — é a
consulta de lotação, feita toda vez que alguém abre a tela ou tenta reservar.

Decisões embutidas aqui:

- **`total` congelado na reserva**: se o preço do pacote mudar amanhã, a
  reserva de ontem continua valendo o que foi combinado.
- **`status` como texto** (não boolean): reserva tem ciclo de vida
  (`pendente → confirmada/cancelada`), não é sim/não.
- **Cancelar não apaga a linha**: muda o `status`. Histórico preservado e
  os lugares voltam a ficar livres automaticamente, porque a lotação só
  soma reservas **ativas** (`pendente` + `confirmada`).

### `donos` (usuário administrativo)

| Campo | Tipo | Observação |
|---|---|---|
| `id` | INTEGER PK | |
| `email` | TEXT UNIQUE | Login |
| `senha_hash` | TEXT | Hash **Argon2** — a senha pura nunca é gravada |
| `criado_em` | TEXT (timestamp) | |

Hoje é um único dono, criado pelo seed local `scripts/criar_dono.py`
(rodar de novo com o mesmo email troca a senha). Não há cadastro
público, recuperação de senha pela tela nem múltiplos usuários — de
propósito (ver limites).

### `sessoes`

| Campo | Tipo | Observação |
|---|---|---|
| `id` | INTEGER PK | |
| `dono_id` | INTEGER FK | De quem é a sessão |
| `token_hmac` | TEXT UNIQUE | HMAC do token que vai no cookie — nunca o token puro |
| `expira_em` | TEXT (timestamp) | Sessão vencida é recusada (e pode ser limpa) |
| `criado_em` | TEXT (timestamp) | |

Logout = apagar a linha da sessão. É por isso que sessão no banco é tão
simples de revogar, diferente de JWT.

## 4. Regras de negócio

- **Horários**: 17:00 às 23:00, de 30 em 30 minutos (13 horários).
- **Capacidade**: 40 lugares por horário. A ocupação é a **soma de
  `pessoas`** das reservas ativas (`pendente` + `confirmada`) naquele
  dia/horário. Cancelada não ocupa.
- **Data**: futura, no máximo 90 dias à frente.
- **Pessoas**: de 1 a 60 na validação.
- **Pacotes** (por pessoa): Essencial R$ 49, Gastrobar R$ 79, Premium R$ 119.
- **Extras**: bolo R$ 120, área VIP R$ 250, música ao vivo R$ 400,
  caipirinha R$ 18/pessoa. Repare: uns são preço fixo, um é por pessoa —
  é o tipo de detalhe que o cálculo no servidor precisa tratar item a item.
- **Durações**: 2h, 3h ou 4h.
- **Taxa de serviço**: 10% por padrão quando ligada (`taxa_servico`).
- **Estimativa** (`POST /api/estimativa`): recebe pessoas/pacote/extras/
  duração/taxa de serviço e devolve o detalhamento (breakdown) + total.
  É só uma simulação — nada é gravado.
- **Reserva nasce `pendente`**: quem confirma é o dono, no painel. O
  cliente consulta o andamento com código + telefone.

## 5. API

| Método e rota | Quem usa | O que faz | Respostas típicas |
|---|---|---|---|
| `GET /api/saude` | qualquer um | "Estou vivo?" — checagem rápida | `200` |
| `GET /api/horarios?data=YYYY-MM-DD` | visitante | Lista os 13 horários com `lugares_restantes` e `lotado` | `200`, `422` data inválida |
| `GET /api/pacotes` | visitante | Pacotes, extras e durações com preços | `200` |
| `POST /api/estimativa` | visitante | Breakdown + total, sem gravar nada | `200`, `422` |
| `POST /api/reservas` | visitante | Cria reserva `pendente`, devolve `codigo` e `total` | `201`, `409` lotado, `422`, `429` |
| `GET /api/reservas/{codigo}?telefone=` | cliente | Consulta status (exige o telefone conferir) | `200`, `404` |
| `POST /api/dono/login` | dono | Login (rate limit forte), cria sessão em cookie | `200`, `401`, `429` |
| `POST /api/dono/logout` | dono | Encerra a sessão | `200` |
| `GET /api/dono/eu` | dono | Quem está logado (o painel usa p/ saber se mostra login ou lista) | `200`, `401` |
| `GET /api/dono/reservas?data=&status=` | dono | Lista reservas com filtro de data/status | `200`, `401` |
| `PATCH /api/dono/reservas/{id}` | dono | Muda status: `confirmada`/`cancelada`/`pendente` | `200`, `401`, `403` sem CSRF |

Códigos que vale decorar: `201` criou, `401` não logado, `403` proibido
(ex.: CSRF inválido), `404` não achei, `409` conflito (lotado), `422`
dados inválidos (pydantic), `429` calma aí (rate limit).

## 6. Fluxo da reserva (visitante)

```text
1. Abre index.html
2. Escolhe a data ──► GET /api/horarios?data=...   (mostra lotação real)
3. Monta pacote/extras ──► POST /api/estimativa    (preço vem do servidor)
4. Preenche nome/telefone e envia
        │
        ▼
   POST /api/reservas
        ├─ valida campos (pydantic) ............ inválido → 422
        ├─ confere lotação do horário .......... sem lugar → 409
        ├─ recalcula o total no servidor
        ├─ grava status=pendente, gera código ZG-XXXXXX
        └─ 201 { codigo, status, total }
5. Cliente guarda o código e consulta depois:
   GET /api/reservas/ZG-XXXXXX?telefone=...  →  pendente/confirmada/...
```

Detalhe importante do passo 4: conferir lotação e gravar precisam ser
uma operação só do ponto de vista de concorrência. Se duas pessoas
reservarem o último lugar no mesmo instante, só uma pode conseguir —
em SQLite isso se resolve com transação de escrita (`BEGIN IMMEDIATE`),
que serializa quem grava — é o que `backend/db.py` faz ao criar a
reserva. Sem isso existiria uma janela de corrida ("conferi, tinha
lugar; gravei" × 2). Ótimo ponto para estudar no código e nos testes
(reserva + lotação → `409`).

## 7. Fluxo do painel (dono)

```text
1. Abre painel.html ──► GET /api/dono/eu
        ├─ 401 → mostra tela de login
        └─ 200 → já logado, mostra a lista
2. Login: POST /api/dono/login {email, senha}
        ├─ confere Argon2 contra o hash do banco
        ├─ gera token opaco, grava só o HMAC em `sessoes`
        └─ devolve cookie de sessão (httpOnly, SameSite=Lax)
           + cookie CSRF (legível pelo JS da própria página)
3. Lista do dia: GET /api/dono/reservas?data=hoje (filtro data/status)
4. Confirmar/cancelar: PATCH /api/dono/reservas/{id} {status}
   com header X-CSRF-Token (double-submit)
5. Logout: POST /api/dono/logout → apaga a sessão no banco e o cookie
```

## 8. Segurança

O que já está no desenho (e por quê):

- **Senha com Argon2**: hash lento e com salt; nem quem tem o banco
  descobre a senha — só consegue testar palpites, devagar.
- **Token de sessão opaco + HMAC no banco**: o cookie guarda um valor
  aleatório sem significado; o banco guarda só o HMAC dele. Vazou o
  banco ≠ vazaram as sessões.
- **Cookie `httpOnly`**: JavaScript da página não lê o cookie de sessão
  (mitiga roubo via XSS). **`SameSite=Lax`**: o cookie não viaja em
  requisições forjadas de outros sites na maioria dos casos. Com
  `RESERVAS_HTTPS` ligado, soma-se o atributo `Secure` (só HTTPS).
- **CSRF double-submit**: toda escrita (POST público e autenticado, e o
  PATCH do painel) exige o header `X-CSRF-Token` igual ao cookie `csrf`.
  Um site malicioso até faz o navegador enviar o cookie de sessão, mas
  não consegue ler o cookie `csrf` para montar o header.
- **Rate limit por IP em memória**, mais forte no login: freia força
  bruta de senha e spam de reservas. Responde `429`.
- **Headers de segurança + CSP**: a Content-Security-Policy limita de
  onde a página pode carregar script/estilo/imagem, reduzindo o estrago
  de um eventual XSS; headers como `X-Content-Type-Options` e proteção
  contra iframe (clickjacking) completam.
- **Validação pydantic em toda entrada**: tipo, faixa (pessoas 1–60,
  data até 90 dias), formato. Entrada inválida nem chega à regra de
  negócio: `422`.
- **Consulta pública exige código + telefone**: só o código não basta,
  para ninguém sair chutando códigos e vendo reserva alheia.
- **Sem segredos no código**: caminho do banco (`RESERVAS_DB`, padrão
  `reservas.db` na raiz), modo HTTPS (`RESERVAS_HTTPS`, que também liga
  HSTS), chave do HMAC (`RESERVAS_SEGREDO` — se vazia, uma é gerada e
  guardada na tabela `meta`, ok para local) e credenciais do seed
  (`DONO_EMAIL`/`DONO_SENHA`, só para criar o dono) vêm do ambiente.
  Ver `.env.example` — atenção: o app lê do ambiente do processo;
  copiar o arquivo para `.env` sozinho não carrega nada, é preciso
  exportar as variáveis no terminal (ou na hospedagem).
- **Erros genéricos no login**: "email ou senha inválidos", sem dizer
  qual dos dois errou (não entregar enumeração de usuário de graça).

Cuidados que continuam sendo responsabilidade de quem opera:

- **Não logar** senha, token, cookie nem telefone completo.
- **Banco é dado pessoal** (nome + telefone): tratar o arquivo SQLite
  como sensível — backup protegido, nada de subir para repositório
  público (LGPD vale mesmo em projeto pequeno).
- Em produção, **HTTPS é obrigatório** — sem ele, cookie e senha viajam
  em texto puro na rede.

## 9. Limites honestos

O que este sistema **não** faz (e não finge fazer):

1. **É local e demonstrativo.** Selo de prévia na tela, WhatsApp
   desativado, sem domínio, sem HTTPS, sem cliente real usando.
2. **SQLite = um escritor por vez.** Ótimo para um estabelecimento e
   pouco tráfego; não é banco para dezenas de requisições simultâneas
   gravando. Se crescer, o caminho é PostgreSQL.
3. **Rate limit em memória** zera a cada reinício e não é compartilhado
   entre processos. Com mais de um worker/servidor, precisa de um
   armazenamento comum (ex.: Redis).
4. **Um único dono**, sem recuperação de senha, sem 2FA, sem papéis
   (garçom vs. gerente). Esqueceu a senha = rodar o seed de novo.
5. **Sem notificações**: ninguém avisa o cliente que confirmou, nem o
   dono que chegou reserva nova. O cliente precisa consultar o código.
6. **Sem pagamento/sinal**, sem lista de espera, sem remarcação pelo
   cliente, sem bloqueio de datas especiais (feriado, evento fechado).
7. **Duração não bloqueia os horários seguintes**: a capacidade é
   contada no horário de início. Uma reserva de 4h às 19:00 ocupa
   lugares "das 19:00" no cálculo, mesmo seguindo até 23:00. É a regra
   da especificação atual — simples, mas é uma simplificação consciente
   a rever se virar produto.
8. **Pessoas até 60, capacidade 40**: um grupo de 41–60 passa na
   validação mas nunca cabe num horário (sempre `409`). Na prática,
   grupo grande precisa de tratamento próprio (fechar o salão, falar
   com a casa) — hoje a resposta é só o erro de lotação.
9. **Telefone como segunda chave é fraco**: quem souber código +
   telefone vê o status. Aceitável para status de reserva; não seria
   para dados sensíveis.
10. **Sem testes de carga, sem monitoramento, sem backup automático.**
    Os testes existentes são de comportamento (pytest + TestClient),
    não de performance nem de invasão.

## 10. Testes

`pytest` com `TestClient` do FastAPI (chama a API sem subir servidor de
verdade, rápido e isolado — banco temporário por teste):

- estimativa calcula breakdown e total certos;
- reserva criada + horário lotado responde `409`;
- consulta por código só funciona com o telefone certo;
- login errado é recusado, login certo cria sessão;
- painel sem autenticação responde `401`;
- confirmar reserva exige CSRF válido;
- headers de segurança presentes nas respostas.

Rodar: `python -m pytest -q` (ver README).

## 11. Roteiro de estudo para o Miguel (Python)

Ordem pensada para ler o projeto de fora para dentro, um conceito por vez.
Em cada passo: leia, rode, quebre de propósito, conserte.

1. **O mapa** — leia `docs/ESPEC.md` e este arquivo. Abra o site local e
   faça uma reserva de ponta a ponta antes de ler código.
   *Conceito: cliente × servidor, quem decide o quê.*
2. **A menor rota** — ache `GET /api/saude` no backend. Rode com
   `uvicorn --reload`, mude a resposta, veja recarregar.
   *Conceito: rota, método HTTP, JSON de resposta.*
3. **Validação com pydantic** — os modelos de entrada da estimativa e da
   reserva. Tente mandar `pessoas: 0`, `pessoas: "abc"`, data passada
   (pelo `/docs` do FastAPI ou `curl`) e leia o `422`.
   *Conceito: tipo, faixa de valor, erro de validação.*
4. **Regra de negócio pura** — o cálculo da estimativa (pacote × pessoas
   + extras fixos + extra por pessoa + taxa). Escreva à mão 3 exemplos e
   confira contra a API.
   *Conceito: função pura, fácil de testar; por que o servidor recalcula.*
5. **SQLite na mão** — abra o arquivo do banco (DB Browser ou
   `sqlite3`), veja as tabelas, faça `SELECT` nas reservas, some
   `pessoas` por horário com `GROUP BY`.
   *Conceito: tabela, chave primária/única, consulta agregada.*
6. **Lotação e o `409`** — encha um horário (40 lugares) e tente mais
   uma reserva. Depois cancele uma pelo painel e reserve de novo.
   *Conceito: estado (`status`), soma só dos ativos, conflito.*
7. **Autenticação** — login do dono: onde a senha vira Argon2, onde o
   token nasce, por que só o HMAC vai ao banco, o que o cookie carrega.
   Abra o DevTools → Application → Cookies e veja `httpOnly`/`SameSite`.
   *Conceito: hash ≠ criptografia, sessão, cookie.*
8. **CSRF na prática** — tente o `PATCH` de confirmar sem o header
   `X-CSRF-Token` (via `curl` com o cookie) e veja o `403`. Depois com
   o header certo.
   *Conceito: por que cookie sozinho não basta.*
9. **Rate limit e headers** — erre a senha várias vezes até o `429`;
   inspecione os headers de resposta (DevTools → Network) e ache a CSP.
   *Conceito: força bruta, defesa em camadas.*
10. **Testes** — leia `tests/`, rode `pytest -q`, depois mude uma regra
    (ex.: capacidade 40 → 10) e veja qual teste quebra. Escreva um teste
    novo: "cancelar libera lugar".
    *Conceito: teste como rede de segurança para mudar código.*

Exercícios para depois do roteiro (do menor para o maior):

- Adicionar um extra novo (ex.: "decoração R$ 150") só no backend e ver
  a tela acompanhar via `GET /api/pacotes`.
- Impedir reserva para o mesmo telefone/data/horário duplicada.
- Mostrar no painel o total de pessoas esperadas no dia.
- Expirar reservas `pendente` antigas automaticamente.
- Trocar o rate limit em memória por uma tabela no SQLite e comparar.

## 12. Próximos passos para deploy (quando deixar de ser prévia)

Nada disto está feito; é o caminho, em ordem:

1. **Decisão de negócio primeiro**: preços, capacidade, horários e a
   regra da duração (item 7 dos limites) confirmados com a casa real.
   Sem isso, deploy é só tecnologia.
2. **Hospedagem com HTTPS** (proxy reverso ou plataforma que termine
   TLS), `RESERVAS_HTTPS` ligado para cookie `Secure`, domínio próprio.
3. **Banco em volume persistente** + rotina de backup do SQLite
   (e teste de restauração — backup nunca testado não é backup).
4. **Segredos no ambiente da hospedagem**, nunca no repositório;
   `.gitignore` cobrindo banco, `.env` e `.venv`.
5. **Tirar o selo de prévia e ligar o WhatsApp** só com autorização e
   número reais da casa.
6. **Notificações** (confirmação para o cliente, aviso para o dono) e
   página de consulta amigável a partir do código.
7. **Observabilidade mínima**: log de erros sem dado pessoal, checagem
   de `/api/saude` por um monitor externo.
8. **LGPD**: aviso de privacidade simples, retenção definida para
   nome/telefone, quem acessa o painel.
9. **Se o tráfego crescer**: PostgreSQL, rate limit compartilhado,
   múltiplos usuários com papéis, recuperação de senha e 2FA.
10. **CI**: rodar `pytest` a cada push antes de publicar qualquer mudança.
