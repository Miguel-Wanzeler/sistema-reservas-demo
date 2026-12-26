"""Cardápio virtual: busca/filtros, pré-pedido no servidor, editor do dono."""
from conftest import cabecalho_csrf, criar_reserva_ok, fazer_login, payload_reserva

def test_cardapio_seed_categorias_e_filtros(cliente):
    d = cliente.get("/api/cardapio").json()
    assert d["total_itens"] >= 15 and len(d["categorias"]) == 5
    assert all(i["preco"] > 0 and i["imagem"] for i in d["itens"])
    veg = cliente.get("/api/cardapio", params={"vegetariano": "true"}).json()["itens"]
    assert veg and all(i["vegetariano"] for i in veg)
    sg = cliente.get("/api/cardapio", params={"sem_gluten": "true"}).json()["itens"]
    assert sg and all(i["sem_gluten"] for i in sg)
    pic = cliente.get("/api/cardapio", params={"picante": "true"}).json()["itens"]
    assert pic and all(i["picante"] > 0 for i in pic)
    busca = cliente.get("/api/cardapio", params={"busca": "camarão"}).json()["itens"]
    assert [i["id"] for i in busca] == ["risoto-camarao"]
    cat = cliente.get("/api/cardapio", params={"categoria": "sobremesas"}).json()["itens"]
    assert cat and all(i["categoria"] == "sobremesas" for i in cat)
    assert cliente.get("/api/cardapio", params={"categoria": "x"}).status_code == 422

def test_pre_pedido_total_no_servidor_e_snapshot(cliente):
    pre = [{"item_id": "bolinho-costela", "quantidade": 2}, {"item_id": "pudim-vo", "quantidade": 1}]
    est = cliente.post("/api/estimativa", headers=cabecalho_csrf(cliente),
        json={"pessoas": 4, "pacote": "gastrobar", "extras": [], "duracao_h": 2,
              "taxa_servico": True, "pre_pedido": pre, "total": 1}).json()
    assert est["pre_pedido_total"] == 102.0  # 2x39 + 24, preço do banco
    assert est["total"] == round((4*79 + 102) * 1.1, 2)
    r = criar_reserva_ok(cliente, pre_pedido=pre)
    assert r["pre_pedido_total"] == 102.0 and r["total"] == est["total"]
    assert r["pre_pedido"][0]["nome"] == "Bolinho de costela"
    consulta = cliente.get(f"/api/reservas/{r['codigo']}", params={"telefone": "21987654321"}).json()
    assert consulta["pre_pedido_total"] == 102.0

def test_pre_pedido_invalido_e_indisponivel(cliente):
    base = {"pessoas": 2, "pacote": "essencial", "extras": [], "duracao_h": 2}
    for pre in ([{"item_id": "nao-existe", "quantidade": 1}],
                [{"item_id": "pudim-vo", "quantidade": 99}]):
        resp = cliente.post("/api/estimativa", headers=cabecalho_csrf(cliente), json={**base, "pre_pedido": pre})
        assert resp.status_code == 422, resp.text
    fazer_login(cliente)
    cliente.patch("/api/dono/cardapio/pudim-vo", headers=cabecalho_csrf(cliente), json={"disponivel": False})
    assert "pudim-vo" not in [i["id"] for i in cliente.get("/api/cardapio").json()["itens"]]
    resp = cliente.post("/api/reservas", headers=cabecalho_csrf(cliente),
        json=payload_reserva(pre_pedido=[{"item_id": "pudim-vo", "quantidade": 1}]))
    assert resp.status_code == 422

def test_editor_dono_exige_login_e_edita_preco(cliente):
    assert cliente.get("/api/dono/cardapio").status_code == 401
    assert cliente.patch("/api/dono/cardapio/pudim-vo", headers=cabecalho_csrf(cliente),
                         json={"preco": 1}).status_code == 401
    fazer_login(cliente)
    item = cliente.patch("/api/dono/cardapio/pudim-vo", headers=cabecalho_csrf(cliente),
                         json={"preco": 30, "nome": "Pudim da vó (novo)"}).json()
    assert item["preco"] == 30 and item["nome"].endswith("(novo)")
    novo = cliente.post("/api/dono/cardapio", headers=cabecalho_csrf(cliente),
        json={"nome": "Escondidinho de abóbora", "categoria": "principais", "preco": 55,
              "vegetariano": True, "sem_gluten": True})
    assert novo.status_code == 201, novo.text
    assert novo.json()["id"] == "escondidinho-de-abobora"
    # preço editado vale no pré-pedido seguinte
    est = cliente.post("/api/estimativa", headers=cabecalho_csrf(cliente),
        json={"pessoas": 1, "pacote": "essencial", "pre_pedido": [{"item_id": "pudim-vo", "quantidade": 2}]}).json()
    assert est["pre_pedido_total"] == 60.0
