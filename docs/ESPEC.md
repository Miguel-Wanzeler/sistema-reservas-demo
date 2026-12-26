# Sistema de Reservas — especificação (local, didático pt-BR)
Base visual aprovada: workspace/prospeccao/preview-zero-grau/index.html (copiar/adaptar para frontend/index.html, imagens em frontend/img/)
Stack: Python/FastAPI + SQLite, Argon2, sessão cookie httpOnly+SameSite=Lax (token opaco, só HMAC no banco), CSRF double-submit (cookie csrf + header X-CSRF-Token em POST autenticado e público), rate limit por IP em memória, headers segurança+CSP, validação pydantic, sem segredos no código (env: RESERVAS_DB, RESERVAS_HTTPS, DONO_EMAIL/DONO_SENHA só p/ seed local via script).
API:
- GET /api/saude
- GET /api/horarios?data=YYYY-MM-DD -> [{horario, lugares_restantes, lotado}] 17:00-23:00 cada 30min, capacidade 40 lugares/horário (soma pessoas reservas ativas)
- GET /api/pacotes -> pacotes Essencial 49, Gastrobar 79, Premium 119 /pessoa; extras bolo120 vip250 musica400 caipirinha18/pessoa; durações 2/3/4h
- POST /api/estimativa {pessoas,pacote,extras[],duracao_h,taxa_servico} -> breakdown+total (servidor calcula, nunca confiar no cliente)
- POST /api/reservas {nome,telefone,data,horario,pessoas,ocasiao,pacote,extras,duracao_h} -> 201 {codigo ZG-XXXXXX,status pendente,total}; 409 se lotado; validação data futura <=90d, pessoas 1-60
- GET /api/reservas/{codigo}?telefone= -> status (exige telefone confere)
- POST /api/dono/login {email,senha} rate limit forte; POST /api/dono/logout; GET /api/dono/eu
- GET /api/dono/reservas?data=&status= (auth) ; PATCH /api/dono/reservas/{id} {status: confirmada|cancelada|pendente} (auth+CSRF)
Front: index.html (reserva real via API, horários com lotação, estimador), painel.html (login dono, lista reservas dia, confirmar/cancelar, filtro data/status). Design aprovado mantido, selo prévia demonstrativa, WhatsApp desativado.
Testes pytest TestClient: estimativa, reserva+lotação409, consulta código+telefone, login errado/certo, painel sem auth 401, confirmar com CSRF, headers.
