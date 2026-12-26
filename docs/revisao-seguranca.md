# Revisão de segurança — Sistema de Reservas

Auditoria somente de leitura (nenhum código foi corrigido), nos 5 assuntos do
Miguel: **(1)** autenticação/controle de acesso, **(2)** dados de outros
usuários, **(3)** pagamento/preço/plano (aqui: preço/estimativa),
**(4)** segredos/exposição de arquivos, **(5)** injeção/conteúdo de terceiros.

Método: leitura de `backend/`, `frontend/`, `scripts/`, `README.md`,
`.env.example` e `docs/`, mais testes práticos contra uma cópia com banco
temporário em `/tmp` (TestClient + um `uvicorn` local descartável). Os números
citados ("testei e deu X") saíram desses testes.

**Premissa de gravidade:** hoje é prévia local demonstrativa; as gravidades
abaixo valem pensando no dia em que isso sair do `127.0.0.1` e ficar exposto
para cliente de verdade. Rodando só na máquina do Miguel, quase tudo cai um
degrau — menos o item A3 (`.gitignore`), que morde justamente na hora de
publicar o código.

Resumo: **nenhuma falha crítica** (sem bypass de login, sem SQL injection,
sem XSS explorável encontrado). **3 altas, 8 médias, 7 baixas.**

---

## 🔴 Alta

### A1. (1) Rate limit do login é furável em paralelo — e vira DoS de CPU
- **Onde:** `backend/main.py:270-283`, `backend/seguranca.py:146`
- **Erro:** o login confere o limite (`excedeu`), depois roda o Argon2 e só
  então registra a falha (`registrar`) — entre conferir e registrar não há
  trava, então requisições simultâneas passam todas juntas.
- **Exploração:** disparar centenas de logins errados ao mesmo tempo: todos
  passam na conferência antes de qualquer falha ser registrada, furando o
  limite de 10/5min; e como cada tentativa custa um Argon2 (~270 ms de CPU
  medidos), o lote também satura o processador e derruba o site para todo
  mundo. Testei: **20 logins errados em paralelo → 20× `401`, nenhum `429`,
  12 s de CPU** (em sequência, a 11ª tentativa barra, como o teste da equipe
  confirma).
- **Como o Miguel testa:** com o servidor de pé, rodar um script que dispara
  20 `POST /api/dono/login` simultâneos com senha errada (cada um com seu
  cookie `csrf` + header) e contar os status: se vier tudo `401` e nenhum
  `429`, a falha está lá.
- **Gravidade:** Alta (força bruta sem freio + negação de serviço barata).

### A2. (2/3) Qualquer um lota a casa inteira com reservas falsas
- **Onde:** `backend/main.py:203-209`, `backend/seguranca.py:147`,
  `backend/modelos.py:102-104` e `142-155`, `backend/db.py:259-275`
- **Erro:** reserva pública não verifica nada (telefone é só 10–11 dígitos
  quaisquer, sem código de confirmação, sem captcha), nasce `pendente` já
  ocupando lugar, nunca expira sozinha — e o limite é generoso: 90/min por IP.
- **Exploração:** uma reserva de 40 pessoas fecha um horário inteiro; são 13
  horários/dia × 91 dias = 1.183 reservas falsas para fechar a casa por 3
  meses, ou seja, ~14 minutos de script de um único IP dentro do próprio
  limite (menos ainda com IPs variados). Cliente de verdade só vê "lotado" e
  o dono tem que cancelar uma por uma na mão no painel.
- **Como o Miguel testa:** script criando reservas de 40 pessoas para todos
  os horários de amanhã com telefones inventados; depois abrir a tela
  pública e ver o dia inteiro lotado sem nenhuma reserva real.
- **Gravidade:** Alta para uso real (disponibilidade do negócio); na prévia
  local é só um incômodo.

### A3. (4) Sem `.gitignore`: banco, `.env` e `.venv` vão junto no primeiro commit
- **Onde:** raiz do projeto (arquivo ausente), `backend/db.py:71-76`,
  `.env.example:17-18`
- **Erro:** não existe `.gitignore`, e o padrão do sistema gera
  `reservas.db` (com nome+telefone dos clientes, hash Argon2 do dono e o
  segredo do HMAC na tabela `meta`) na raiz do projeto, ao lado do código.
- **Exploração:** `git add .` distraído (ou zip da pasta para mostrar a
  alguém) publica dado pessoal de cliente, o hash da senha do dono para
  ataque offline e o segredo das sessões — exatamente o que
  `docs/arquitetura.md:377` lista como passo futuro de deploy, mas que
  precisa existir **antes** do primeiro push, não depois. Hoje, conferi: não
  há `.git`, `.env` nem `reservas.db` na pasta — o risco é no próximo passo.
- **Como o Miguel testa:** `ls -a` na raiz e procurar `.gitignore`; depois
  imaginar o `git status` depois de rodar o sistema uma vez: `reservas.db`,
  `reservas.db-wal`, `.venv/` e `__pycache__/` aparecem como arquivos novos.
- **Gravidade:** Alta (condicional a publicar/compartilhar a pasta, que é o
  destino natural de um projeto de portfólio).

---

## 🟠 Média

### M1. (3) Cliente escolhe a alíquota da taxa de serviço: de 0% a 50%
- **Onde:** `backend/modelos.py:163-178` e `320-325`,
  `backend/main.py:210-216` e `230-231`
- **Erro:** o servidor recalcula o preço (certo), mas aceita do cliente
  qualquer `taxa_servico` numérica entre 0 e 50% — a tela só oferece
  ligado (10%) ou desligado, a API aceita o meio-termo que ninguém ofereceu.
- **Exploração:** `POST /api/reservas` com `"taxa_servico": 0.01` grava a
  reserva com taxa de 1% em vez de 10% (testei: Essencial p/ 10 pessoas
  gravou taxa R$ 4,90 e total R$ 494,90, contra R$ 539,00 com os 10%); com
  `50`, a estimativa cobra 50% de taxa (testei: R$ 1.185,00). O total
  manipulado fica gravado e é o que o painel mostra ao dono.
- **Como o Miguel testa:** `curl` na estimativa variando `taxa_servico`
  entre `true`, `false`, `0.01` e `50` e comparar `taxa_servico`/`total`
  da resposta; depois criar a reserva com `0.01` e ver o total no painel.
- **Gravidade:** Média (não há pagamento online, mas o valor "combinado"
  nasce errado e pode ser cobrado/honrado assim).

### M2. (3) Duração não bloqueia os horários seguintes: overbooking de 5× a casa
- **Onde:** `backend/db.py:252-263`, `backend/modelos.py:35-39`
- **Erro:** a lotação só conta o horário de início; uma reserva de 4h às
  17:00 não ocupa nada às 18:00, 19:00 e 20:00 no cálculo — e ainda dá
  para reservar 23:00 com 4h de mesa (até as 03:00, com a casa fechada) e
  horário de hoje que já passou.
- **Exploração:** testei e o sistema aceitou, para o mesmo dia, 40 pessoas
  às 17:00, 17:30, 18:00, 19:00 e 20:00 (todas 4h) mais 40 às 23:00 —
  200 pessoas "ao mesmo tempo" numa casa de 40 lugares, todas `201`.
  `docs/arquitetura.md:283-287` reconhece a simplificação; o registro aqui
  é que ela é explorável por qualquer visitante, não só um caso de borda.
- **Como o Miguel testa:** criar as reservas acima pela API (ou pela tela,
  variando horário/duração) e conferir no painel quantas pessoas a casa
  esperaria às 20:00.
- **Gravidade:** Média (o dono confirma na mão e pode recusar, mas as
  pendentes já bloqueiam o horário de quem reservaria de verdade).

### M3. (1) Trocar a senha não derruba as sessões abertas
- **Onde:** `backend/db.py:145-159`, `backend/seguranca.py:64`
- **Erro:** `criar_ou_atualizar_dono` troca o hash da senha mas não apaga as
  linhas de `sessoes`; sessão roubada continua válida por até 8h mesmo
  depois da troca de senha, que é justamente a reação a um vazamento.
- **Exploração:** testei: loguei, troquei a senha do dono pelo caminho do
  script e `GET /api/dono/eu` com o cookie antigo respondeu `200`. Também
  não há limite de sessões simultâneas nem "sair de todos os aparelhos".
- **Como o Miguel testa:** entrar no painel, rodar
  `scripts/criar_dono.py` trocando a senha e recarregar o painel já aberto:
  se continuar logado, confirmou.
- **Gravidade:** Média.

### M4. (1) Enumeração do e-mail do dono pelo tempo de resposta
- **Onde:** `backend/main.py:280-282`, `backend/seguranca.py:40-54`
- **Erro:** existe um hash dummy para igualar o tempo quando o e-mail não
  existe, mas o `if dono is None or not conferir_senha(...)` faz
  curto-circuito: com e-mail inexistente, `conferir_senha` nem é chamada e
  a defesa nunca roda.
- **Exploração:** medir o tempo do login: testei mediana de **5,6 ms** para
  e-mail inexistente contra **274 ms** para e-mail certo com senha errada —
  dá para confirmar qual é o e-mail do dono antes de começar a força bruta,
  apesar da mensagem genérica ("e-mail ou senha inválidos") estar correta.
- **Como o Miguel testa:** cronometrar 5 logins com e-mail inventado e 5
  com o e-mail real e senha errada (`curl -w "%{time_total}"`) e comparar.
- **Gravidade:** Média (o e-mail do dono costuma ser adivinhável, mas a
  defesa foi construída e está desligada por um detalhe).

### M5. (1/5) Limitador de taxa guarda chave para sempre: memória cresce sem teto
- **Onde:** `backend/seguranca.py:109-141`, `backend/main.py:270`
- **Erro:** cada chave do limitador (no login, `IP|email`, com e-mail
  controlado pelo atacante) fica no dicionário para sempre; a poda só roda
  quando a **mesma** chave volta, e nada limpa chaves velhas.
- **Exploração:** mandar falhas de login com milhões de e-mails únicos:
  cada um cria uma entrada permanente. Testei: 50 e-mails únicos = 50
  chaves novas retidas. É um vazamento de memória lento e sem teto,
  acionável sem autenticação.
- **Como o Miguel testa:** script com 1.000 logins de e-mails diferentes e
  acompanhar a memória do processo (`ps`/`top`) subindo e nunca descendo.
- **Gravidade:** Média (DoS lento; combina com o A1).

### M6. (5) Sem limite de tamanho de corpo/lista e rota pública sem rate limit
- **Onde:** `backend/modelos.py:320-335` e `123-139`,
  `backend/main.py:167-183`, `backend/db.py:79-90`
- **Erro:** não há teto de tamanho do JSON nem da lista `extras` (testei
  `extras` com 100 mil itens: aceito, `200`), e `GET /api/horarios` não tem
  rate limit nenhum — sendo que cada chamada abre conexão SQLite e roda o
  `CREATE TABLE IF NOT EXISTS` inteiro de novo, para qualquer data
  (1999 e 2999 respondem `200`).
- **Exploração:** payloads gigantes ou uma enxurrada de `GET /api/horarios`
  queimam CPU/IO do servidor sem autenticação e sem freio; é a mesma
  família do A1, por outra porta.
- **Como o Miguel testa:** `curl` com um JSON de `extras` repetido 100 mil
  vezes e um loop de 500 `GET /api/horarios?data=2999-01-01` medindo tempo
  e CPU do processo.
- **Gravidade:** Média (DoS; local, só trava a própria máquina).

### M7. (2/4) Telefone na URL da consulta vai parar no log do servidor
- **Onde:** `backend/main.py:241-262`, `frontend/index.js:412-413`,
  `backend/db.py:207-211` e `311-316`
- **Erro:** a consulta pública manda o telefone como query string
  (`?telefone=...`), e o `uvicorn` padrão (comando do `README.md:94`)
  registra a URL completa no access log — testei e a linha saiu com código
  **e telefone** em texto puro, contra a própria regra de
  `docs/arquitetura.md:258` ("não logar telefone completo"). De quebra, a
  resposta devolve a reserva inteira (`SELECT *`: nome, telefone, ocasião,
  valores, timestamps, id interno), quando a tela só usa status/data/total.
- **Exploração:** quem lê o log (backup, hospedagem, print de terminal)
  colhe telefone + código de todo mundo que consultou — e com os dois,
  consulta a reserva alheia completa, para sempre (não expira nem depois da
  data/cancelamento).
- **Como o Miguel testa:** subir com o comando do README, consultar uma
  reserva pela tela e olhar o terminal do servidor: o telefone está na
  linha do `GET`.
- **Gravidade:** Média (privacidade/LGPD).

### M8. (1/4) Senha fraca permitida, senha de exemplo pronta e senha no histórico do shell
- **Onde:** `scripts/criar_dono.py:40-42`, `.env.example:17-18`,
  `README.md:74-83`
- **Erro:** o mínimo da senha do dono é 6 caracteres, sem nenhuma outra
  exigência, para a conta que vê nome+telefone de todos os clientes; e o
  caminho documentado é colar `DONO_SENHA="troque-esta-senha"` no terminal,
  o que deixa a senha real no histórico do shell (e, se a pessoa não
  trocar o exemplo, a senha do painel é pública e conhecida).
- **Exploração:** força bruta online fica mais fácil com senha curta (ainda
  mais com o A1), e quem lê `~/.bash_history`/histórico do PowerShell lê a
  senha do dono. O script já sabe perguntar sem eco (`getpass`), mas a
  documentação empurra para o caminho inseguro.
- **Como o Miguel testa:** criar dono com senha `123456` (aceita) e depois
  procurar a senha usada no histórico do terminal.
- **Gravidade:** Média.

---

## 🟡 Baixa

### B1. (1/2) Se um segundo dono for criado, ele vê e mexe em tudo
- **Onde:** `backend/main.py:312-348`, `backend/db.py:319-337`
- **Erro:** reservas não têm dono; `listar_reservas` e o `PATCH` não filtram
  por quem está logado — o desenho assume um único dono, mas o script cria
  quantos e-mails forem pedidos, todos com poder total e sem registro de
  quem confirmou/cancelou o quê.
- **Exploração:** testei com dois donos: o segundo listou as mesmas 8
  reservas do primeiro. Se um dia houver gerente + garçom, todo mundo é
  gerente.
- **Como o Miguel testa:** criar um segundo dono com outro e-mail, logar
  com ele e ver a lista completa.
- **Gravidade:** Baixa hoje (um dono só); sobe se virar multiusuário.

### B2. (1/4) Cookie de sessão só ganha `Secure`/HSTS se lembrarem da variável
- **Onde:** `backend/seguranca.py:84-91` e `182-184`,
  `backend/main.py:96-105`, `.env.example:6-8`
- **Erro:** o padrão é inseguro (`RESERVAS_HTTPS=false`): sem a variável, o
  cookie `sessao` viaja também por HTTP e não há HSTS — conferi o
  `Set-Cookie` do login: `HttpOnly; SameSite=lax`, sem `Secure`. A
  documentação avisa, mas nada no sistema grita se ele for exposto assim.
- **Exploração:** num deploy atrás de HTTPS com a variável esquecida, um
  link `http://` ou rede aberta captura o cookie e sequestra o painel.
- **Como o Miguel testa:** DevTools → Application → Cookies após o login e
  procurar o atributo `Secure` no cookie `sessao`.
- **Gravidade:** Baixa na prévia local; Média no dia do deploy.

### B3. (5) CSP libera script inline sem necessidade + fontes de terceiro
- **Onde:** `backend/seguranca.py:160-170`, `frontend/index.html:8-10`,
  `frontend/painel.html:9-11`
- **Erro:** `script-src 'self' 'unsafe-inline'` anula boa parte da proteção
  da CSP contra XSS, mas o front não tem script inline nenhum (só
  `comum.js`/`index.js`/`painel.js` externos); e as fontes vêm do Google
  (CSS sem SRI), vazando IP/visita de cada cliente para terceiro.
- **Exploração:** se um dia entrar um XSS, o payload inline roda sem a CSP
  segurar; o Google fica sabendo quem visita a página de reserva e o
  painel do dono.
- **Como o Miguel testa:** ver o header `Content-Security-Policy` no
  DevTools → Network e conferir que nenhum `<script>` inline existe nos
  HTML.
- **Gravidade:** Baixa (defesa em profundidade enfraquecida, sem furo
  atual).

### B4. (2) Logout esconde a tela, mas não apaga as reservas do DOM
- **Onde:** `frontend/painel.js:83-87` e `183-186`
- **Erro:** sair do painel só alterna a visibilidade das telas; a lista de
  reservas (nome, telefone, valores) continua montada no HTML da página.
- **Exploração:** em computador compartilhado, depois do logout basta
  inspecionar o DOM (ou voltar pelo histórico/bfcache) para ler os dados
  dos clientes sem senha.
- **Como o Miguel testa:** logar, ver a lista, sair e procurar um nome de
  cliente no "Inspecionar elemento" da tela de login.
- **Gravidade:** Baixa.

### B5. (4) Metadados de geração de imagem servidos publicamente
- **Onde:** `frontend/img/media-generation-*.json:9` (3 arquivos),
  `backend/main.py:351-354`
- **Erro:** os JSON de bastidor da geração das imagens (com `media_handle`
  interno) ficaram dentro de `frontend/img/`, que é servido na raiz —
  testei: `GET /img/media-generation-....json` responde `200` para
  qualquer visitante.
- **Exploração:** exposição desnecessária de identificador interno da
  ferramenta de imagem; não é segredo do sistema, mas é arquivo que não
  deveria estar na vitrine (e o mesmo descuido com outro arquivo custaria
  mais).
- **Como o Miguel testa:** abrir a URL de um desses JSON no navegador sem
  estar logado.
- **Gravidade:** Baixa.

### B6. (2) Painel lista tudo, para sempre, sem paginação nem retenção
- **Onde:** `backend/main.py:312-327`, `backend/db.py:319-337`
- **Erro:** `GET /api/dono/reservas` sem filtro devolve todas as reservas
  já feitas, com nome e telefone, sem limite; e nada apaga/anonimiza
  reserva antiga.
- **Exploração:** uma sessão roubada baixa a base inteira de clientes num
  request só; com o tempo, a resposta cresce até pesar no painel — e dado
  pessoal guardado para sempre é passivo de LGPD.
- **Como o Miguel testa:** logar e chamar `/api/dono/reservas` sem
  parâmetros no navegador, contando quantos registros voltam.
- **Gravidade:** Baixa.

### B7. (3/5) Miudezas de validação que viram conteúdo estranho
- **Onde:** `backend/modelos.py:321`, `backend/modelos.py:361` e
  `393-398`, `frontend/painel.js:17`
- **Erro:** `pessoas: true` é aceito como 1 pessoa (testei: estimativa de
  R$ 86,90); e `ocasiao` é texto livre qualquer — com `"constructor"` ou
  `"__proto__"`, o `mapa[valor]` do painel devolve propriedade herdada do
  JavaScript e exibe coisas como `function Object() { [native code] }` no
  cartão da reserva.
- **Exploração:** não é XSS (o `esc()` segura, ver abaixo), é só reserva
  com dado torto e painel mostrando lixo — sinal de que a validação aceita
  mais do que a tela oferece, mesma família do M1.
- **Como o Miguel testa:** estimativa com `"pessoas": true` e reserva com
  `"ocasiao": "constructor"`, depois olhar o painel.
- **Gravidade:** Baixa.

---

## ✅ O que foi conferido e está certo

Para não ficar só o lado ruim — isto aqui foi testado/procurado e **não**
achou furo:

1. **Autenticação/acesso:** senha só como hash Argon2 com salt
   (`backend/seguranca.py:31-37`); sessão é token opaco aleatório com só o
   HMAC no banco (`backend/seguranca.py:67-74`, `backend/db.py:35-41`);
   cookie `httpOnly` + `SameSite=Lax`, 8h de validade conferida no servidor
   (`backend/main.py:96-105`, `backend/db.py:184-194`); CSRF double-submit
   em **toda** escrita, pública e autenticada — `PATCH` sem header deu
   `403`, lista sem login deu `401`; mensagem de login genérica; `/docs`,
   `/redoc` e `/openapi.json` desligados (`404` testado); rate limit **não**
   confia em `X-Forwarded-For` forjável (`backend/main.py:55-61`).
2. **Dados de outros:** consulta pública exige código + telefone e devolve
   o mesmo `404` para código inexistente e telefone errado
   (`backend/main.py:241-262`, testado); respostas de API com
   `Cache-Control: no-store`; painel só com sessão.
3. **Preço/estimativa:** o total é sempre recalculado no servidor a partir
   do catálogo — mandei `"total": 1` forjado e a resposta veio com o valor
   certo (R$ 1.001,00); pacote/extra/duração fora do catálogo são
   rejeitados, extra repetido não cobra duas vezes, `pessoas` negativo ou
   fracionário dá `422`, dinheiro calculado com `Decimal`
   (`backend/modelos.py:181-275`).
4. **Segredos/arquivos:** nenhum segredo escrito no código (busca por
   senha/token/chave só achou os exemplos marcados como exemplo); o
   servidor estático serve só `frontend/` — tentei `../reservas.db`,
   `%2e%2e/...`, `..%2f.env.example` e `backend/main.py`: tudo `404`;
   erro interno devolve mensagem genérica, sem stack trace
   (`backend/main.py:154-159`).
5. **Injeção/terceiros:** SQL todo parametrizado (os únicos `f-string` de
   SQL montam `?` e condições fixas, nunca dado do usuário —
   `backend/db.py:214-337`); todo `innerHTML` passa pelo `esc()` que cobre
   `&<>"'` (`frontend/comum.js:7-9`) — criei reserva com nome
   `<script>alert(1)</script>`: ficou gravado como texto e o painel escapa
   ao exibir (`frontend/painel.js:145`), ou seja, **sem XSS armazenado**;
   sem `eval`, sem upload, sem redirect aberto, sem chamada a URL do
   usuário (sem SSRF); `frame-ancestors 'none'` + `X-Frame-Options: DENY`
   contra clickjacking; sem CORS liberado.

## Ordem sugerida para atacar (quando forem corrigir)

1. **A3** (`.gitignore` antes de qualquer push) e **A1** (registrar a
   tentativa de login antes/ao mesmo tempo de conferir, com teto global).
2. **A2 + M2** (reserva falsa/overbooking: expiração de pendente, alguma
   verificação de telefone e duração ocupando os horários seguintes).
3. **M1** (taxa só `true/false`), **M4** (chamar `conferir_senha` mesmo sem
   dono), **M3** (trocar senha apaga sessões), **M7** (telefone fora da URL
   e resposta da consulta enxuta).
4. O resto na sequência, junto do checklist de deploy que
   `docs/arquitetura.md` seção 12 já lista.
