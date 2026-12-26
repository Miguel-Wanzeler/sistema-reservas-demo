# Sistema de Reservas — Zero Grau Restaurante da Família

Sistema local e didático de reservas para restaurante familiar, com
estrutura inspirada nos sites de reserva por unidade (hub de unidades,
fluxo em passos, lista de espera do dia e funil de aniversário) — mas com
**identidade própria** (azul-marinho + amarelo), marca, textos e dados
fictícios criados para esta prévia. Nada foi copiado de nenhum
restaurante real e nada está publicado.

> **Prévia demonstrativa** — roda só na sua máquina, com selo de prévia na
> tela, unidades/endereços fictícios e WhatsApp desativado. Não é o
> sistema oficial de nenhum estabelecimento e as reservas feitas aqui não
> valem para cliente real.

**Stack:** Python + FastAPI + SQLite, frontend em HTML/CSS/JS puro.
Senha do dono com Argon2, sessão em cookie `httpOnly`, proteção CSRF e
rate limit. Detalhes e motivos de cada escolha em
[`docs/arquitetura.md`](docs/arquitetura.md); a especificação original
está em [`docs/ESPEC.md`](docs/ESPEC.md).

## O que esta versão tem

- **Hub por unidade** na página inicial: 3 unidades fictícias (Bangu,
  Campo Grande e Realengo), cada uma com 4 ações grandes — **Reservar**,
  **Lista de espera hoje**, **Aniversário** e **WhatsApp (desativado)**.
  Cada unidade tem lotação própria por horário (40/60/30 lugares).
- **Reserva em 3 passos**: (1) unidade + data + pessoas, (2) horário com
  os **esgotados visíveis e riscados** (lotação real do backend, por
  unidade), (3) dados + pacote + confirmação com código `ZG-XXXXXX`.
- **Lista de espera do dia**: entrar na fila de hoje na unidade, receber
  código `LE-XXXXXX` e posição na hora, consultar a posição depois; no
  painel, o dono vê a fila, chama, marca atendido ou remove.
- **Aniversário com funil próprio**: 3 pacotes de festa transparentes
  (preço por pessoa, o que inclui, mínimo de pessoas, hora extra) e
  formulário que cria reserva do tipo `aniversario`.
- **Preço, cardápio e regras na página**: tabelas de pacotes comuns, de
  aniversário e de extras, cardápio ilustrativo e regras sem letra miúda
  (tolerância de 15 min, cancelamento sem custo até 24h antes, taxa de
  serviço de 10% visível e desligável, criança até 5 anos não paga).
- **Cardápio virtual**: 18 itens demonstrativos em 5 categorias, busca,
  filtros vegetariano/sem glúten/picante, foto ilustrativa, preço e
  descrição; pré-pedido opcional somado à reserva com total recalculado
  no servidor (snapshot salvo na reserva). Dono edita nome/preço/
  descrição/disponibilidade e adiciona itens no painel
  (`GET /api/cardapio`, `GET/POST/PATCH /api/dono/cardapio`).
- **Painel do dono**: reservas com filtro por data/unidade/tipo/status
  (aniversário ganha selo) + seção da fila de hoje com chamar/atender/
  remover.
- **Migração segura**: bancos antigos ganham as colunas `unidade`/`tipo`
  com padrão `bangu`/`comum` na primeira conexão, sem perder reservas.

Screenshots desta versão (Chromium headless, servidor local temporário
com dados demonstrativos): [`fantastico-hub.png`](fantastico-hub.png)
(hub de unidades), [`fantastico-desktop.png`](fantastico-desktop.png)
(passo 2, com horário esgotado riscado) e
[`fantastico-mobile.png`](fantastico-mobile.png) (mobile).

## Estrutura

```text
sistema-reservas/
├── backend/            # API FastAPI, regras de negócio, banco, segurança
│   ├── modelos.py      # catálogo: unidades, pacotes, festa, regras
│   ├── db.py           # SQLite + migração + fila da lista de espera
│   ├── main.py         # rotas da API
│   └── seguranca.py    # Argon2, sessão, CSRF, rate limit, headers
├── frontend/
│   ├── index.html      # hub, reserva em 3 passos, fila, aniversário, preços
│   ├── painel.html     # login do dono + reservas + fila de hoje
│   └── img/            # imagens da prévia
├── scripts/
│   └── criar_dono.py   # seed local do dono (cria ou troca a senha)
├── tests/              # testes pytest (TestClient)
├── docs/
│   ├── ESPEC.md        # especificação
│   └── arquitetura.md  # arquitetura, decisões, limites, roteiro de estudo
├── fantastico-*.png    # screenshots hub / desktop / mobile
├── .env.example        # variáveis de ambiente (referência)
└── requirements.txt    # dependências Python (versões fixadas)
```

## Como rodar local

Pré-requisito: **Python 3.11+** instalado (`python --version`).

### 1. Criar o ambiente virtual e instalar as dependências

Linux/macOS:

```bash
cd sistema-reservas
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
cd sistema-reservas
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

O `venv` isola as bibliotecas deste projeto das do resto da máquina.
Sempre ative o ambiente (`source .venv/bin/activate` ou o `.ps1`) antes
de rodar qualquer comando abaixo — o terminal mostra `(.venv)` quando
está ativo.

### 2. Criar o usuário dono (uma vez)

O dono não se cadastra pela tela: ele é criado por um script local de
seed, com email e senha vindos de variáveis de ambiente (nada de senha
escrita no código):

Linux/macOS:

```bash
DONO_EMAIL="dono@exemplo.com" DONO_SENHA="troque-esta-senha" \
  python scripts/criar_dono.py
```

Windows (PowerShell):

```powershell
$env:DONO_EMAIL = "dono@exemplo.com"
$env:DONO_SENHA = "troque-esta-senha"
python scripts/criar_dono.py
```

Sem as variáveis, o script pergunta email e senha no terminal (a senha
não aparece na tela). Mínimo de 6 caracteres; rodar de novo com o mesmo
email troca a senha. Ela é gravada no banco só como hash Argon2 — use
uma senha sua, mesmo local, e nunca a mesma de outros serviços.

### 3. Subir o servidor

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

- `--reload` reinicia sozinho quando você salva um arquivo do backend
  (ótimo para estudar; não se usa em produção).
- Para parar: `Ctrl+C` no terminal.

### 4. Abrir no navegador

| Endereço | O quê |
|---|---|
| <http://127.0.0.1:8000/> | Hub de unidades + reserva, fila, aniversário, preços |
| <http://127.0.0.1:8000/painel.html> | Painel do dono (login do passo 2) |
| <http://127.0.0.1:8000/api/saude> | Checagem rápida: a API está viva? |
| <http://127.0.0.1:8000/api/unidades> | Unidades fictícias do hub |

Fluxo para testar de ponta a ponta: no hub, clique em **Reservar** numa
unidade, complete os 3 passos e guarde o código `ZG-XXXXXX`; depois
entre na **lista de espera de hoje** de outra unidade e veja sua
posição; por fim, abra o painel, confirme a reserva e chame a fila.

## API (resumo)

| Rota | Para quê |
|---|---|
| `GET /api/unidades` | Unidades do hub (lotação por horário de cada uma) |
| `GET /api/pacotes` | Pacotes, pacotes de aniversário, extras e regras |
| `GET /api/horarios?data=&unidade=` | Horários com lugares restantes (esgotado = `lotado`) |
| `POST /api/estimativa` | Estimativa calculada no servidor |
| `POST /api/reservas` | Reserva comum ou `tipo: "aniversario"` (409 se lotado) |
| `GET /api/reservas/{codigo}?telefone=` | Consulta pelo código + telefone |
| `POST /api/lista-espera` | Entra na fila de hoje → código + posição |
| `GET /api/lista-espera/{codigo}?telefone=` | Posição atual na fila |
| `GET/PATCH /api/dono/reservas` | Painel: listar (filtros) e confirmar/cancelar |
| `GET/PATCH /api/dono/lista-espera` | Painel: ver a fila e chamar/atender/remover |

Escritas exigem CSRF (cookie + header `X-CSRF-Token`); rotas do dono
exigem sessão. Sem `unidade` na reserva/horários, vale a padrão (Bangu).

## Variáveis de ambiente

| Variável | Para quê | Padrão |
|---|---|---|
| `RESERVAS_DB` | Caminho do arquivo SQLite | `reservas.db` na raiz do projeto |
| `RESERVAS_HTTPS` | `true` quando atrás de HTTPS (cookie `Secure` + HSTS) | `false` (local) |
| `RESERVAS_SEGREDO` | Chave do HMAC dos tokens de sessão | gerada e guardada no banco (ok local) |
| `DONO_EMAIL` / `DONO_SENHA` | Só para o seed que cria o dono (passo 2) | — |

Referência completa em [`.env.example`](.env.example). Atenção: o app lê
as variáveis do **ambiente do processo** — copiar para `.env` sozinho
não carrega nada; exporte no terminal antes de subir o servidor.

## Testes

Com o `venv` ativo:

```bash
python -m pytest -q
```

São **113 testes**: os 89 originais (estimativa, reserva + lotação
`409`, consulta por código + telefone, login, painel sem autenticação
`401`, CSRF e headers de segurança) mais 20 novos em
`tests/test_unidades_lista_espera_aniversario.py` (unidades e lotação
separada, migração de banco antigo, lista de espera com posição/
duplicado/painel, aniversário com travas de pacote e mínimo). Os testes
usam banco temporário — não mexem nas suas reservas locais.

## Regras resumidas

- Horários de 17:00 a 23:00, de 30 em 30 min; lugares por horário por
  unidade: **Bangu 40 · Campo Grande 60 · Realengo 30** (soma das
  pessoas das reservas pendentes + confirmadas daquela unidade).
- Data futura, até 90 dias; grupos de 1 a 60 pessoas pagantes (criança
  até 5 anos não entra na conta).
- Pacotes por pessoa: Família Essencial R$ 49 · Família Completa R$ 79 ·
  Família Premium R$ 119. Aniversário: Festa Família R$ 59 (mín. 10) ·
  Festa Completa R$ 89 (mín. 15) · Festa Premium R$ 129 (mín. 20).
- Extras: bolo R$ 120 · espaço reservado R$ 250 · música ao vivo R$ 400 ·
  caipirinha R$ 18/pessoa. Durações de 2h, 3h ou 4h. Taxa de serviço
  de 10% quando ligada, sempre mostrada antes de confirmar.
- Tolerância de 15 minutos; cancelamento sem custo até 24h antes (sem
  pagamento antecipado nesta prévia).
- Lista de espera só para hoje, por unidade, por ordem de chegada;
  chamam pelo nome na porta (WhatsApp desativado).
- O preço é **sempre recalculado no servidor**; a reserva nasce
  `pendente` e o dono confirma no painel.

## Limites honestos

É uma prévia local: SQLite de um arquivo (um escritor por vez), rate
limit em memória, um único dono sem recuperação de senha, sem
notificações, sem pagamento e sem HTTPS. A lista completa — e o caminho
para um deploy de verdade — está em
[`docs/arquitetura.md`](docs/arquitetura.md) (seções 9 e 12), junto com
um **roteiro de estudo em Python** usando este projeto (seção 11).
