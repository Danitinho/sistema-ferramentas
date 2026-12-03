"""Estrutura merceológica editável (seção 25): cadastro, ERP e efeito nos produtos."""
import time
import unittest

from tests.ambiente import montar
from tests import dados_teste as dt

# lugares reais da semente (dados/estrutura_grupos.json)
DEP, SEC, SUB = "17", "57", "7"            # Perecíveis > Padaria e Confeitaria > Pães empacotados


def _lote(cod, estado="livre", destino=(DEP, SEC, SUB), pronto=1, atual=("", "", "")):
    from scripts import reclassificacao as R
    b = R.banco()
    with b.lock:
        b.con.execute(
            "INSERT OR REPLACE INTO itens (cod, produto, ativo, estado, dep_novo, sec_novo,"
            " sub_novo, dep_atual, sec_atual, sub_atual, pronto, confianca, ordem_conf,"
            " concluido_em, situacao) VALUES (?,?,1,?,?,?,?,?,?,?,?,'ALTA',0,?,?)",
            (cod, f"PRODUTO {cod}", estado, *destino, *atual, pronto,
             time.time() - 3600 if estado == "concluido" else None,
             "alterado" if estado == "concluido" else None))
        b.con.commit()


def _item(cod):
    from scripts import reclassificacao as R
    r = R.banco().con.execute("SELECT * FROM itens WHERE cod=?", (cod,)).fetchone()
    return dict(r) if r else None


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import estrutura, reclassificacao_estrutura as re_
        cls.e, cls.re = estrutura, re_

    def tearDown(self):
        from scripts import reclassificacao as R
        b = R.banco()
        with b.lock:
            b.con.execute("DELETE FROM itens WHERE cod LIKE '78900000009%'")
            b.con.commit()
        # cada teste começa da semente
        import os
        from scripts import db_util
        conn = self.e._conn()
        conn.close()
        try:
            os.remove(self.e.BANCO)
        except OSError:
            pass
        db_util.esquecer(self.e.BANCO)
        self.re.recarregar()


class TestCadastro(_Base):
    def test_semente_e_validacao(self):
        r = self.e.resumo()
        self.assertEqual((r["departamentos"], r["secoes"], r["subsecoes"]), (8, 35, 114))
        est = self.re.recarregar()
        self.assertEqual(est.origem, "estrutura.db")
        self.assertTrue(est.validar(DEP, SEC, SUB)[0])
        self.assertFalse(est.validar("7", "22", "22")[0])     # a armadilha dos códigos segue valendo

    def test_nome_diferente_so_quando_e_outro_grupo(self):
        eq = self.e.nomes_equivalentes
        for aqui, erp in (("Açúcar e Adoçantes", "AÇUCAR E ADOÇANTES"),
                          ("Utilidades Domésticas", "UTILIDADES DOMESTICA"),
                          ("Banho e Pós-Banho", "BANHO E POS BANHO"),
                          ("Automotivo (Carro e Moto)", "AUTOMOTIVO"),
                          ("Cervejas Especiais/Artesanais", "CERVEJAS ESPECIAIS"),
                          ("Hortifrúti (FLV)", "HORTFRUT"),
                          ("Inseticidas e Aromatizantes", "INCETICIDAS E AROMATIZANTES")):
            self.assertTrue(eq(aqui, erp), (aqui, erp))
        self.assertFalse(eq("Aves e Peixes", "SUINOS E AVES"))
        self.assertFalse(eq("Bebidas", "LIMPEZA"))

    def test_incluir_renomear_e_codigo_que_falta_no_erp(self):
        ok, msg, _ = self.e.incluir(3, "9001", "Pães sem glúten", SEC, "t", no_erp=0)
        self.assertTrue(ok, msg)
        est = self.re.estrutura()
        ok, motivo = est.validar(DEP, SEC, "9001")
        self.assertFalse(ok)                       # existe aqui, falta no RADGe: não é destino
        self.assertIn("não está cadastrada no ERP", motivo)
        self.assertNotIn("9001", [u["cod"] for d in est.arvore() for s in d["secoes"]
                                   if s["cod"] == SEC for u in s["subsecoes"]])
        self.e.atualizar_situacao_erp({1: {DEP: "X"}, 2: {SEC: "Y"}, 3: {SUB: "Z", "9001": "PAES SEM GLUTEN"}})
        self.assertTrue(self.re.estrutura().validar(DEP, SEC, "9001")[0])
        ok, _ = self.e.renomear(3, "9001", "Pães zero glúten", "t")
        self.assertTrue(ok)
        self.assertEqual(self.re.estrutura().nome_sub("9001"), "Pães zero glúten")
        # recusas
        self.assertFalse(self.e.incluir(3, "9001", "Outra", SEC)[0])        # código repetido
        self.assertFalse(self.e.incluir(3, "9002", "Outra", "99999")[0])    # seção inexistente
        self.assertFalse(self.e.incluir(2, "abc", "Outra", DEP)[0])         # código não numérico

    def test_excluir_em_cascata(self):
        subs = [t[2] for t in self.e.trios_abaixo(2, SEC)]
        self.assertIn(SUB, subs)
        ok, _, trios = self.e.excluir(2, SEC, "t")
        self.assertTrue(ok)
        self.assertEqual(sorted(t[2] for t in trios), sorted(subs))
        est = self.re.estrutura()
        self.assertFalse(est.validar(DEP, SEC, SUB)[0])
        self.assertIsNone(self.e.no(3, SUB))

    def test_dividir_valida_antes(self):
        self.assertFalse(self.e.validar_divisao(SUB, [{"codigo": "9101", "nome": "A"}])[0])
        self.assertFalse(self.e.validar_divisao(SUB, [{"codigo": SUB, "nome": "A"},
                                                      {"codigo": "9102", "nome": "B"}])[0])
        self.assertFalse(self.e.validar_divisao(SUB, [{"codigo": "9101", "nome": "A"},
                                                      {"codigo": "9101", "nome": "B"}])[0])
        ok, msg, info = self.e.dividir(SUB, [{"codigo": "9101", "nome": "Pães de forma"},
                                             {"codigo": "9102", "nome": "Bisnaguinhas"}], "t")
        self.assertTrue(ok, msg)
        self.assertEqual(info["novos"], [(DEP, SEC, "9101"), (DEP, SEC, "9102")])
        self.assertIsNone(self.e.no(3, SUB))
        self.assertEqual(self.e.divisao(info["divisao_id"])["sub_origem"], SUB)


class TestEfeitoNosProdutos(_Base):
    def test_excluir_manda_produtos_para_a_reclassificacao(self):
        from scripts import reclassificacao as R
        dt.produto("7890000000901", "PAO NO ERP FORA DO LOTE", 1.0, 2.0, "000901", dep=DEP)
        from scripts import catalogo
        conn = catalogo._conn()
        conn.execute("UPDATE produtos SET sec=?, sub=? WHERE codigo_barras='7890000000901'", (SEC, SUB))
        conn.commit(); conn.close()
        _lote("7890000000902", "livre", pronto=1)                 # confirmado, não gravado
        _lote("7890000000903", "concluido", pronto=1)             # já gravado ali
        _lote("7890000000904", "livre", destino=("12", "60", "1473"), pronto=1)  # outro lugar
        cli = self.amb.cliente("est_adm")
        prev = cli.post("/estrutura/api/previa", json={"acao": "excluir", "nivel": 3,
                                                       "codigo": SUB}).get_json()
        self.assertTrue(prev["ok"], prev)
        self.assertEqual((prev["voltam"], prev["entram"], prev["concluidos"]), (2, 1, 1))
        self.assertEqual(_item("7890000000902")["pronto"], 1)     # prévia não grava
        res = cli.post("/estrutura/api/aplicar", json={"acao": "excluir", "nivel": 3,
                                                       "codigo": SUB}).get_json()
        self.assertTrue(res["ok"], res)
        for cod in ("7890000000902", "7890000000903", "7890000000901"):
            it = _item(cod)
            self.assertEqual((it["estado"], it["pronto"], it["sub_novo"]), ("sem_destino", 0, None), cod)
            self.assertIn("excluída", it["base"])
        self.assertEqual(_item("7890000000904")["pronto"], 1)     # destino noutro lugar: intocado
        self.assertIsNone(self.e.no(3, SUB))
        b = R.banco()
        with b.lock:
            b.con.execute("DELETE FROM itens WHERE cod='7890000000901'")
            b.con.commit()

    def test_produto_sendo_gravado_bloqueia(self):
        _lote("7890000000905", "reservado", pronto=1)
        cli = self.amb.cliente("est_adm")
        res = cli.post("/estrutura/api/aplicar", json={"acao": "excluir", "nivel": 3,
                                                       "codigo": SUB}).get_json()
        self.assertFalse(res["ok"])
        self.assertIn("sendo gravados", res["erro"])
        self.assertIsNotNone(self.e.no(3, SUB))                   # nada mudou
        self.assertEqual(_item("7890000000905")["estado"], "reservado")

    def test_dividir_e_distribuir(self):
        _lote("7890000000906", "livre", pronto=1)
        _lote("7890000000907", "sem_destino", destino=(DEP, SEC, SUB), pronto=0)
        cli = self.amb.cliente("est_adm")
        corpo = {"acao": "dividir", "nivel": 3, "codigo": SUB,
                 "filhos": [{"codigo": "9201", "nome": "Pães de forma"},
                            {"codigo": "9202", "nome": "Bisnaguinhas"}]}
        res = cli.post("/estrutura/api/aplicar", json=corpo).get_json()
        self.assertTrue(res["ok"], res)
        div = res["divisao_id"]
        self.assertEqual(_item("7890000000906")["divisao_id"], div)
        pagina = cli.get(f"/reclassificacao/divisao/{div}")
        self.assertEqual(pagina.status_code, 200)
        itens = cli.get(f"/reclassificacao/divisao/{div}/api/itens").get_json()
        self.assertEqual((itens["feitos"], itens["total"]), (0, 2))
        # distribuir = curadoria comum, com o destino novo
        for cod, sub in (("7890000000906", "9201"), ("7890000000907", "9202")):
            r = cli.post("/reclassificacao/curadoria/api/curar",
                         json={"cods": [cod], "dep": DEP, "sec": SEC, "sub": sub}).get_json()
            self.assertEqual(r.get("aplicados"), 1, r)
        itens = cli.get(f"/reclassificacao/divisao/{div}/api/itens").get_json()
        self.assertEqual(itens["feitos"], 2)
        self.assertIsNotNone(self.e.divisao(div)["concluida_em"])
        # o lugar antigo não é mais destino
        r = cli.post("/reclassificacao/curadoria/api/curar",
                     json={"cods": ["7890000000906"], "dep": DEP, "sec": SEC, "sub": SUB}).get_json()
        self.assertFalse(r.get("ok", True))


class TestTela(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.amb.criar_usuario("est_adm", papel="admin")
        cls.amb.criar_usuario("est_user")

    def test_ver_livre_alterar_so_admin(self):
        cli = self.amb.cliente("est_user")
        self.assertEqual(cli.get("/estrutura/").status_code, 200)
        self.assertEqual(cli.get("/estrutura/api/arvore").status_code, 200)
        self.assertEqual(cli.post("/estrutura/api/previa", json={"acao": "excluir", "nivel": 3,
                                                                 "codigo": SUB}).status_code, 200)
        r = cli.post("/estrutura/api/aplicar", json={"acao": "renomear", "nivel": 3,
                                                     "codigo": SUB, "nome": "X"})
        self.assertEqual(r.status_code, 403)
        adm = self.amb.cliente("est_adm")
        r = adm.post("/estrutura/api/aplicar", json={"acao": "incluir", "nivel": 1,
                                                     "codigo": "990", "nome": "Novo dep"}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertIn("990", [d["codigo"] for d in adm.get("/estrutura/api/arvore").get_json()["arvore"]])


# os usuários de TestTela servem aos outros também
def setUpModule():
    amb = montar()
    for nome, papel in (("est_adm", "admin"), ("est_user", "usuario")):
        try:
            amb.criar_usuario(nome, papel=papel)
        except Exception:  # noqa: BLE001 — já existe
            pass


if __name__ == "__main__":
    unittest.main()
