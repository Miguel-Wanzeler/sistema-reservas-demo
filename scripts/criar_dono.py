"""Cria (ou atualiza a senha d)o dono que acessa o painel de reservas.

Uso local, a partir da raiz do projeto:

    DONO_EMAIL=dono@exemplo.com DONO_SENHA='senha-forte' \
        .venv/bin/python scripts/criar_dono.py

Sem as variáveis, o script pergunta no terminal (a senha é digitada sem
aparecer na tela, via getpass). A senha nunca é gravada em texto puro:
guardamos só o hash Argon2. Rodar de novo com o mesmo e-mail troca a senha.
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

# Permite importar o pacote backend/ rodando o script de qualquer pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import db, seguranca  # noqa: E402
from backend.modelos import LoginEntrada  # noqa: E402


def main() -> int:
    email = os.environ.get("DONO_EMAIL", "").strip()
    senha = os.environ.get("DONO_SENHA", "")

    if not email:
        email = input("E-mail do dono: ").strip()
    if not senha:
        senha = getpass.getpass("Senha do dono (mínimo 6 caracteres): ")
        confirmacao = getpass.getpass("Repita a senha: ")
        if senha != confirmacao:
            print("As senhas não conferem. Nada foi alterado.", file=sys.stderr)
            return 1

    if len(senha) < 6:
        print("Senha muito curta (mínimo 6 caracteres).", file=sys.stderr)
        return 1

    try:
        # Reaproveita a validação/normalização de e-mail da API.
        email = LoginEntrada(email=email, senha=senha).email
    except Exception:
        print("E-mail inválido. Nada foi alterado.", file=sys.stderr)
        return 1

    dono_id = db.criar_ou_atualizar_dono(email, seguranca.gerar_hash_senha(senha))
    print(f"Dono pronto: {email} (id {dono_id}) em {db.caminho_db()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
