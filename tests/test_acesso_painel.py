"""Usuário "só o painel de vendas" (papel `painel`): entra direto no painel,
qualquer outra página volta para ele, API de outra tela dá 403, não ganha
acesso ao agente; o usuário comum continua sem o painel."""
import unittest

from tests.ambiente import montar


class TestSoPainel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import auth
        cls.auth = auth
        cls.amb.criar_usuario("adm_sp", papel="admin")
        cls.amb.criar_usuario("comum_sp")
        cls.amb.criar_usuario("tv_sp", papel="painel")

    def test_so_ve_o_painel(self):
        tv = self.amb.cliente("tv_sp")
        self.assertEqual(tv.get("/painel-vendas/").status_code, 200)
        self.assertEqual(tv.get("/painel-vendas/api/dados?periodo=7d").status_code, 200)
        for url in ("/", "/debitos/", "/sistema/usuarios", "/protocolo/", "/vencidos/",
                    "/agente/", "/sistema/backup/", "/pagina-que-nao-existe"):
            r = tv.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.headers["Location"].endswith("/painel-vendas/"), url)
        # API de outra tela: 403, nunca um redirecionamento para HTML
        r = tv.post("/debitos/api/empresa", json={"cnpj": "1", "razao_social": "X"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("painel de vendas", r.get_json()["erro"])
        self.assertEqual(tv.get("/debitos/erp/resumo").status_code, 302)
        # sair continua funcionando
        self.assertEqual(tv.get("/logout").status_code, 302)

    def test_barra_sem_menu_e_sem_link_de_usuarios(self):
        html = self.amb.cliente("tv_sp").get("/painel-vendas/").get_data(as_text=True)
        self.assertNotIn('id="appnav"', html)
        self.assertNotIn('href="/sistema/usuarios"', html)
        self.assertNotIn("Menu principal", html)

    def test_login_vai_direto_para_o_painel(self):
        cli = self.amb.cliente()
        r = cli.post("/login", data={"usuario": "tv_sp", "senha": "segredo1", "next": "/debitos/"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/painel-vendas/"))

    def test_comum_continua_sem_painel_e_admin_ve_tudo(self):
        comum, adm = self.amb.cliente("comum_sp"), self.amb.cliente("adm_sp")
        self.assertEqual(comum.get("/painel-vendas/").status_code, 403)
        self.assertEqual(comum.get("/debitos/").status_code, 200)
        self.assertEqual(adm.get("/painel-vendas/").status_code, 200)
        self.assertEqual(adm.get("/debitos/").status_code, 200)

    def test_sem_agente_e_criacao_pela_tela(self):
        ok, msg = self.auth.definir_acesso_agente("tv_sp", True, por="adm_sp")
        self.assertFalse(ok)
        self.assertFalse(self.auth.permissoes("tv_sp")["agente"])
        adm = self.amb.cliente("adm_sp")
        r = adm.post("/sistema/usuarios/api/criar", json={
            "usuario": "tv2_sp", "senha": "segredo1", "papel": "painel", "acesso_agente": True})
        self.assertTrue(r.get_json()["ok"], r.get_json())
        p = self.auth.permissoes("tv2_sp")
        self.assertEqual((p["papel"], p["so_painel"], p["agente"]), ("painel", True, False))
        # pela tela nunca nasce admin
        adm.post("/sistema/usuarios/api/criar", json={
            "usuario": "esperto_sp", "senha": "segredo1", "papel": "admin"})
        self.assertEqual(self.auth.permissoes("esperto_sp")["papel"], "usuario")
        # e o usuário comum não cria conta nenhuma
        r = self.amb.cliente("comum_sp").post("/sistema/usuarios/api/criar", json={
            "usuario": "x_sp", "senha": "segredo1", "papel": "painel"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
