"""Leitura do banco do ERP: só SELECT, conversões, catálogo, vendas, fornecedores.

Nada aqui fala com o SQL Server de verdade: `erp_sql.ler`/`conectar` são
trocados por um ERP de mentira que responde pelo texto da consulta.
"""
import sqlite3
import unittest
from datetime import date, datetime
from decimal import Decimal

from tests.ambiente import montar
from tests import dados_teste as dt


class ERPFalso:
    """Responde às consultas do erp_sync pelo texto do SQL."""

    def __init__(self):
        self.produtos, self.vendas, self.fornecedores = [], {}, []
        self.ultimo_dia, self.falhar = {}, False
        self.consultas = []

    def ler(self, sql, params=(), conn=None):
        from scripts import erp_sql
        erp_sql._validar(sql)                 # a trava de verdade continua valendo
        self.consultas.append(sql)
        if self.falhar:
            raise erp_sql.ErroERP("servidor fora do ar")
        if "FROM Produtos p" in sql and "OUTER APPLY" in sql:
            return list(self.produtos)
        if "SUM(v.Qtde)" in sql:
            return list(self.vendas.get(params[0].strftime("%Y-%m"), []))
        if "TOP 1 v.Data" in sql:
            d = self.ultimo_dia.get(params[0].strftime("%Y-%m"))
            return [{"Data": datetime.combine(d, datetime.min.time()),
                     "Empresa": "LOJA TESTE"}] if d else []
        if "FROM Fornecedores" in sql:
            return list(self.fornecedores)
        raise AssertionError("consulta inesperada: " + sql[:60])


class _ComERPFalso(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import erp_sql, erp_sync
        cls.erp_sql, cls.sync = erp_sql, erp_sync
        cls._orig = (erp_sql.ler, erp_sql.conectar, erp_sql.configurado)

    @classmethod
    def tearDownClass(cls):
        cls.erp_sql.ler, cls.erp_sql.conectar, cls.erp_sql.configurado = cls._orig
        # o catálogo e os meses de venda dos outros testes voltam ao que eram
        dt._feito.discard("base")
        dt.base_padrao()

    def setUp(self):
        self.erp = ERPFalso()
        self.erp_sql.ler = self.erp.ler
        self.erp_sql.conectar = lambda: type("C", (), {"close": lambda s: None})()
        self.erp_sql.configurado = lambda: True


def _produto(cod, cb, desc, venda, custo, **k):
    base = {"CodProd": cod, "Barra1": cb, "Barra2": None, "Barra3": None, "BARRA4": None,
            "Descricao": desc, "UN": "UN", "VendaTab1": venda, "PrecoNormalTab1": venda,
            "PromocaoTab1": None, "FimPromocaoTab1": None,
            "PrecoCustoAquisicao": custo, "PrecoKit": venda, "CodGrp1": 6, "CodGrp2": 51,
            "CodGrp3": 203, "NCM": "17019900", "DataUltimaEntrada": datetime(2026, 12, 1, 9),
            "DataUltimaEntrada_ant": None, "DataCadastro": datetime(2021, 1, 28),
            "Atualizado": datetime(2026, 12, 1), "Descontinuado": False,
            "NomeGrupo1": "MERCEARIA", "NomeGrupo2": "BASICA", "NomeGrupo3": "ACUCAR",
            "CodFor": 15}
    base.update(k)
    return base


class TestSomenteLeitura(unittest.TestCase):
    def setUp(self):
        montar()
        from scripts import erp_sql
        self.v = erp_sql._validar
        self.Erro = erp_sql.ErroERP

    def test_select_passa(self):
        self.v("SELECT COUNT(*) FROM Produtos")
        self.v("  with x as (select 1 a) select a from x  ")
        self.v("SELECT * FROM t WHERE TipoVenda = 'DEVOLUÇÃO DE VENDA' OR x = 'DELETE'")
        self.v("SELECT 1;")      # ponto e vírgula final é tolerado

    def test_escrita_recusada(self):
        for sql in ("DELETE FROM Produtos", "UPDATE Produtos SET Descricao='x'",
                    "SELECT 1; DELETE FROM Produtos", "SELECT * INTO copia FROM Produtos",
                    "EXEC sp_who", "SELECT 1 -- nada\n; DROP TABLE x",
                    "SELECT 1 /* */; TRUNCATE TABLE x", "insert into t values (1)",
                    "SELECT * FROM OPENROWSET('x','y','z')", "MERGE t USING s ON 1=1"):
            with self.assertRaises(self.Erro, msg=sql):
                self.v(sql)

    def test_sem_senha_nao_configurado(self):
        from scripts import erp_sql, erp_sync
        self.assertFalse(erp_sql.configuracao()["tem_senha"])
        r = erp_sync.sincronizar()
        self.assertFalse(r["ok"])
        s = erp_sync.saude()
        self.assertFalse(s["configurado"])
        self.assertFalse(s["atrasado"])        # não configurado não é atraso


class TestConversoes(unittest.TestCase):
    def setUp(self):
        montar()
        from scripts import erp_sync
        self.s = erp_sync

    def test_registro_catalogo(self):
        r = self.s.registro_catalogo(_produto("009525", "7898051680028", "ACUCAR 2KG",
                                              Decimal("7.4900"), Decimal("0.0000"),
                                              NCM="2071100", Barra2="17898051680025",
                                              Descontinuado=True))
        self.assertEqual(r["venda"], 7.49)
        self.assertIsNone(r["custo"])               # zero = sem custo, nunca 0,00
        self.assertEqual(r["ncm"], "02071100")      # o zero que o ERP corta
        self.assertEqual((r["dep"], r["sec"], r["sub"]), ("6", "51", "203"))
        self.assertEqual(r["ultima_entrada"], "2026-12-01")
        self.assertEqual(r["codigo_interno"], "009525")
        self.assertEqual(r["extras"]["Barra2"], "17898051680025")
        self.assertEqual(r["extras"]["Descontinuado"], "SIM")
        self.assertEqual(r["extras"]["CodFor"], "15")
        self.assertNotIn("Promocao", r["extras"])

    def test_preco_da_tabela_1_com_promocao(self):
        r = self.s.registro_catalogo(_produto("037099", "7891000000001", "KIT KAT 41,5G",
                                              Decimal("6.49"), Decimal("4.10"),
                                              PrecoNormalTab1=Decimal("7.49"), PromocaoTab1="S",
                                              FimPromocaoTab1=datetime(2026, 12, 15)))
        self.assertEqual(r["venda"], 6.49)          # o que o caixa cobra hoje
        self.assertEqual(r["extras"]["Promocao"], "SIM")
        self.assertEqual(r["extras"]["PrecoNormal"], "7.49")
        self.assertEqual(r["extras"]["FimPromocao"], "2026-12-15")
        # marca 'S' com o mesmo preço (o ERP deixa assim, com fim em 2099): não é promoção
        r = self.s.registro_catalogo(_produto("009525", "7898051680028", "ACUCAR 2KG",
                                              Decimal("7.49"), Decimal("5.79"),
                                              PrecoNormalTab1=Decimal("7.49"), PromocaoTab1="S",
                                              FimPromocaoTab1=datetime(2099, 12, 31)))
        self.assertNotIn("Promocao", r["extras"])

    def test_montar_mes_abc_e_periodo(self):
        linhas = [{"CodProd": "1", "Barra1": "111", "descricao": "A", "qtd": 10.5, "valor": 700},
                  {"CodProd": "2", "Barra1": "222", "descricao": "B", "qtd": 3, "valor": 200},
                  {"CodProd": "3", "Barra1": "333", "descricao": "C", "qtd": 1, "valor": 60},
                  {"CodProd": "4", "Barra1": "444", "descricao": "D", "qtd": 1, "valor": 40},
                  {"CodProd": "5", "Barra1": None, "descricao": "Z", "qtd": 0, "valor": 0}]
        d = self.s.montar_mes("2026-10", linhas, None, "LOJA", hoje=date(2026, 12, 3))
        self.assertEqual(d["periodo"], "01/10/2026 a 31/10/2026")
        self.assertEqual(d["total_geral"], 1000)
        self.assertEqual([p["Código"] for p in d["produtos"]], ["1", "2", "3", "4"])
        # classe por QUANTIDADE de itens (20% A, 30% B, 50% C), como o RADGe
        self.assertEqual([p["Classe"] for p in d["produtos"]], ["A", "B", "C", "C"])
        dez = [{"CodProd": str(n), "Barra1": str(n), "descricao": "", "qtd": 1, "valor": 100 - n}
               for n in range(10)]
        classes = [p["Classe"] for p in self.s.montar_mes("2026-10", dez, hoje=date(2026, 12, 3))
                   ["produtos"]]
        self.assertEqual(classes, ["A"] * 2 + ["B"] * 3 + ["C"] * 5)
        self.assertEqual([p["Intervalo"] for p in d["produtos"]], [1, 2, 3, 4])
        self.assertEqual(d["produtos"][0]["Perc %"], 70.0)
        self.assertEqual(d["produtos"][0]["Qtd"], 10.5)    # kg fracionado fica
        # mês corrente: vai até o último dia com venda (ritmo por dia coberto)
        d = self.s.montar_mes("2026-12", linhas, date(2026, 12, 2), "", hoje=date(2026, 12, 3))
        self.assertEqual(d["periodo"], "01/12/2026 a 02/12/2026")

    def test_meses_para_sincronizar(self):
        hoje = date(2026, 3, 10)
        m = self.s.meses_para_sincronizar({"2026-01": "pdf", "2026-02": "pdf"}, hoje,
                                          desde="2026-01")
        self.assertEqual(m, ["2026-02", "2026-03"])     # corrente e anterior sempre
        m = self.s.meses_para_sincronizar({"2026-02": "pdf"}, hoje, desde="2026-01")
        self.assertEqual(m, ["2026-01", "2026-02", "2026-03"])   # o que falta também
        m = self.s.meses_para_sincronizar({}, date(2026, 1, 5), desde="2025-11", todos=True)
        self.assertEqual(m, ["2025-11", "2025-12", "2026-01"])


class TestCatalogo(_ComERPFalso):
    def test_substitui_catalogo_e_registra_origem(self):
        from scripts import catalogo
        self.erp.produtos = [
            _produto("1", "7890000000017", "IOGURTE ERP", Decimal("4.99"), Decimal("2.10")),
            _produto("2", "0007891", "SEM PRECO", None, Decimal("1")),
            _produto("3", "0007891", "COM PRECO", Decimal("3.50"), Decimal("1")),
            _produto("4", None, "SEM BARRA", Decimal("1"), Decimal("1")),
        ]
        r = self.sync.sincronizar(["catalogo"])
        self.assertTrue(r["ok"], r)
        c = catalogo.consultar("7890000000017")
        self.assertEqual((c["descricao"], c["venda"], c["custo"]), ("IOGURTE ERP", 4.99, 2.1))
        self.assertEqual(catalogo.consultar("0007891")["descricao"], "COM PRECO")
        st = catalogo.status()
        self.assertEqual(st["total"], 2)
        self.assertEqual(st["ultima"]["arquivo"], catalogo.ORIGEM_ERP)
        self.assertEqual((st["ultima"]["ignorados"], st["ultima"]["conflitos"]), (1, 1))
        s = self.sync.saude()
        self.assertTrue(s["partes"]["catalogo"]["ok"])
        self.assertFalse(s["atrasado"])

    def test_falha_mantem_catalogo_e_acusa_atraso(self):
        from scripts import catalogo
        self.erp.produtos = [_produto("1", "7890000000099", "FICA", Decimal("1"), Decimal("1"))]
        self.assertTrue(self.sync.sincronizar(["catalogo"])["ok"])
        self.erp.falhar = True
        r = self.sync.sincronizar(["catalogo"])
        self.assertFalse(r["ok"])
        self.assertEqual(catalogo.consultar("7890000000099")["descricao"], "FICA")
        s = self.sync.saude()
        self.assertTrue(s["atrasado"])
        self.assertIn("catálogo falhou", s["motivo_atraso"])
        self.assertIn("ultimo_ok", s["partes"]["catalogo"])   # a última boa continua lá

    def test_erp_vazio_nao_apaga_catalogo(self):
        from scripts import catalogo
        self.erp.produtos = [_produto("1", "7890000000088", "ANTES", Decimal("1"), Decimal("1"))]
        self.sync.sincronizar(["catalogo"])
        self.erp.produtos = []
        self.assertFalse(self.sync.sincronizar(["catalogo"])["ok"])
        self.assertTrue(catalogo.consultar("7890000000088")["encontrado"])


class TestVendas(_ComERPFalso):
    def test_grava_meses_no_formato_da_curva_abc(self):
        from scripts import relatorios_vendas as rv
        self.erp.vendas = {
            "2025-03": [{"CodProd": "000101", "Barra1": "7890000000123", "descricao": "X",
                         "qtd": Decimal("12.250"), "valor": Decimal("100.00")}],
            "2025-04": [{"CodProd": "000101", "Barra1": "7890000000123", "descricao": "X",
                         "qtd": 4, "valor": 30}],
        }
        self.erp.ultimo_dia = {"2025-04": date(2025, 4, 10)}
        r = self.sync.sincronizar_vendas(meses=["2025-03", "2025-04", "2025-05"],
                                         hoje=date(2025, 4, 11))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["meses"], ["2025-03", "2025-04"])
        self.assertEqual(r["vazios"], ["2025-05"])       # mês sem venda não vira mês vazio
        gravados = rv.meses_gravados()
        self.assertEqual(gravados["2025-03"], self.sync.ORIGEM_VENDAS)
        q = rv.consultar_codigos(["7890000000123"], meses=["2025-03", "2025-04"])
        self.assertEqual(q["linhas"][0]["qtds"], {"2025-03": 12.25, "2025-04": 4})
        conn = sqlite3.connect(rv.BANCO)
        try:
            per = conn.execute("SELECT periodo, loja, total_geral FROM relatorios WHERE mes='2025-04'"
                               ).fetchone()
        finally:
            conn.close()
        self.assertEqual(per, ("01/04/2025 a 10/04/2025", "LOJA TESTE", 30.0))
        # os parâmetros do filtro de loja/tipo vão para o servidor, não ficam no texto
        self.assertTrue(any("v.CodLoja IN (?,?)" in s for s in self.erp.consultas))
        self.assertEqual(self.sync.VENDAS_LOJAS, (1, 3))     # a loja 2 nunca entra


class TestFornecedores(_ComERPFalso):
    def test_preenche_so_quem_nao_tem_e_casa_uma_vez(self):
        from scripts import fornecedores as f
        ok, _, a = f.criar("ERP TESTE A LTDA", "11.111.111/0001-11", usuario="t")
        ok2, _, b = f.criar("ERP TESTE B LTDA", "22.222.222/0001-22", usuario="t")
        ok3, _, c = f.criar("ERP TESTE C LTDA", "33.333.333/0001-33", usuario="t")
        self.assertTrue(ok and ok2 and ok3)
        f.definir_numero(c["id"], "999", usuario="t")
        self.erp.fornecedores = [
            {"CodFor": 501, "NomeFor": "A", "CGC": "11111111000111"},
            {"CodFor": 601, "NomeFor": "B1", "CGC": "22.222.222/0001-22"},
            {"CodFor": 602, "NomeFor": "B2", "CGC": "22222222000122"},
            {"CodFor": 701, "NomeFor": "C", "CGC": "33333333000133"},
        ]
        r = self.sync.sincronizar(["fornecedores"])
        self.assertTrue(r["ok"], r)
        nums = {x["id"]: x["numero"] for x in f.listar_todos()}
        self.assertEqual(nums[a["id"]], "501")
        self.assertIsNone(nums[b["id"]])          # dois cadastros no ERP: não chuta
        self.assertEqual(nums[c["id"]], "999")    # número digitado nunca é trocado


class TestTela(_ComERPFalso):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.amb.criar_usuario("erp_adm", papel="admin")
        cls.amb.criar_usuario("erp_user")

    def test_pagina_e_permissoes(self):
        cli = self.amb.cliente("erp_user")
        self.assertEqual(cli.get("/sistema/erp/").status_code, 200)
        self.assertEqual(cli.get("/sistema/erp/api/saude").status_code, 200)
        self.assertEqual(cli.post("/sistema/erp/api/vendas/todas", json={}).status_code, 403)
        self.erp.produtos = [_produto("1", "7890000000077", "TELA", Decimal("1"), Decimal("1"))]
        r = cli.post("/sistema/erp/api/sincronizar", json={"partes": ["catalogo"]}).get_json()
        self.assertTrue(r["ok"], r)
        adm = self.amb.cliente("erp_adm")
        self.assertEqual(adm.post("/sistema/erp/api/vendas/todas", json={}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
