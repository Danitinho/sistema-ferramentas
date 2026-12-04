"""Marca Lastro: título das páginas, nome da loja (configuração, permissão,
auditoria) e a assinatura dos relatórios."""
import unittest

from tests.ambiente import montar


class TestMarca(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import auth, marca
        cls.auth, cls.marca = auth, marca
        cls.amb.criar_usuario("adm_marca", papel="admin")
        cls.amb.criar_usuario("func_marca")

    def tearDown(self):
        # o ambiente é compartilhado: não deixa nome de loja para os outros testes
        conn = self.auth._conn()
        try:
            conn.execute("DELETE FROM config WHERE chave='loja_nome'")
            conn.commit()
        finally:
            conn.close()
        self.marca.esquecer()

    def test_titulo_e_favicon_levam_a_marca(self):
        html = self.amb.cliente("adm_marca").get("/").get_data(as_text=True)
        self.assertIn("<title>Menu · Lastro</title>", html)
        self.assertIn('rel="icon"', html)
        # página sem a marca no próprio título ganha " · Lastro" (o agente
        # do ERP acha a janela por ela)
        html = self.amb.cliente("adm_marca").get("/sistema/usuarios").get_data(as_text=True)
        self.assertIn("· Lastro</title>", html)

    def test_login_sem_sessao_mostra_a_marca(self):
        html = self.amb.cliente().get("/login").get_data(as_text=True)
        self.assertIn("Lastro", html)
        self.assertNotIn("Sistema de Ferramentas", html)

    def test_validacoes_e_espacos(self):
        ok, msg = self.marca.salvar_loja("   ")
        self.assertFalse(ok)
        ok, _ = self.marca.salvar_loja("x" * (self.marca.LOJA_MAX + 1))
        self.assertFalse(ok)
        ok, _ = self.marca.salvar_loja("  Mercado   Bom  Preço ", por="adm_marca")
        self.assertTrue(ok)
        self.assertEqual(self.marca.nome_loja(), "Mercado Bom Preço")
        self.assertEqual(self.marca.assinatura(), "Lastro · Mercado Bom Preço")

    def test_sem_loja_assinatura_so_produto(self):
        self.assertEqual(self.marca.nome_loja(), "")
        self.assertEqual(self.marca.assinatura(), "Lastro")

    def test_troca_fica_na_auditoria(self):
        self.marca.salvar_loja("Loja A", por="adm_marca")
        self.marca.salvar_loja("Loja B", por="adm_marca")
        conn = self.auth._conn()
        try:
            r = conn.execute("SELECT usuario, detalhe FROM auditoria WHERE entidade='config'"
                             " AND entidade_id='loja_nome' ORDER BY id DESC LIMIT 1").fetchone()
        finally:
            conn.close()
        self.assertEqual(r["usuario"], "adm_marca")
        self.assertEqual(r["detalhe"], "Loja A -> Loja B")

    def test_so_admin_muda_e_a_barra_mostra(self):
        func = self.amb.cliente("func_marca")
        self.assertEqual(func.get("/sistema/loja").status_code, 403)
        r = func.post("/sistema/loja/salvar", json={"nome": "Invasor"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.marca.nome_loja(), "")

        adm = self.amb.cliente("adm_marca")
        self.assertEqual(adm.get("/sistema/loja").status_code, 200)
        r = adm.post("/sistema/loja/salvar", json={"nome": ""})
        self.assertEqual(r.status_code, 400)
        r = adm.post("/sistema/loja/salvar", json={"nome": "Supermercado Teste"}).get_json()
        self.assertTrue(r["ok"])
        html = adm.get("/").get_data(as_text=True)
        self.assertIn("Supermercado Teste", html)
        # o cartão do menu só aparece para o admin
        self.assertIn('href="/sistema/loja"', html)
        self.assertNotIn('href="/sistema/loja"', func.get("/").get_data(as_text=True))

    def test_restauracao_esquece_o_nome_guardado(self):
        self.marca.salvar_loja("Antes", por="adm_marca")
        self.assertEqual(self.marca.nome_loja(), "Antes")
        conn = self.auth._conn()        # como se o sistema.db tivesse sido trocado
        try:
            conn.execute("UPDATE config SET valor='Depois' WHERE chave='loja_nome'")
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.marca.nome_loja(), "Antes")   # ainda em memória
        self.marca.esquecer()
        self.assertEqual(self.marca.nome_loja(), "Depois")


class TestAgenteAceitaAsDuasMarcas(unittest.TestCase):
    def test_marca_titulo(self):
        from agente import erp
        self.assertIn("Lastro", erp.MARCA_TITULO)
        self.assertIn("Sistema de Ferramentas", erp.MARCA_TITULO)


if __name__ == "__main__":
    unittest.main()
