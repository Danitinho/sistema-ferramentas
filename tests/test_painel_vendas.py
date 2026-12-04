"""Painel de vendas (seção 28): conversões do ERP, histórico por dia, a conta
do painel (comparação até o mesmo horário, projeção, margem) e só-admin.

Nada fala com o SQL Server de verdade: `erp_sql.ler`/`conectar` são trocados
por um ERP de mentira que responde pelo texto da consulta.
"""
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from tests.ambiente import montar
from tests import dados_teste as dt


def _limpar(pv):
    conn = pv._conn()
    with conn:
        for t in ("cupons", "produtos_hora", "dias"):
            conn.execute(f"DELETE FROM {t}")
    conn.close()


def _cupom(num, hora, total, itens=3, op="ANA", loja=3):
    return {"loja": loja, "num_orc": num, "hora": hora, "cod_func": op, "operador": op,
            "itens": itens, "total": total}


def _prod(cod, valor, qtd=1.0, custo=None, hora=10):
    return {"cod": cod, "hora": hora, "descricao": "PRODUTO " + cod, "quantidade": qtd, "valor": valor,
            "custo": custo, "valor_custo": valor if custo is not None else None, "cupons": 1}


class ERPFalso:
    def __init__(self):
        self.dias = {}          # date -> (cupons, produtos) no formato do ERP
        self.consultas = []

    def ler(self, sql, params=(), conn=None):
        from scripts import erp_sql
        erp_sql._validar(sql)
        self.consultas.append((sql, params))
        dia = params[0]
        cup, prod = self.dias.get(dia, ([], []))
        if "FROM Orcamento o" in sql and "GROUP BY i.CodProd" in sql:
            return list(prod)
        if "FROM Orcamento o" in sql:
            return list(cup)
        raise AssertionError("consulta inesperada: " + sql[:60])


class TestConversoes(unittest.TestCase):
    def setUp(self):
        montar()
        from scripts import painel_vendas as pv
        self.pv = pv

    def test_cupom(self):
        r = self.pv.registro_cupom({"CodLoja": 3, "NumOrc": 991, "Hora": "7:05", "CodFunc": 101,
                                    "NomeFuncionario": "M FRANCISCA LJ3 ", "TotalOrc": Decimal("57264.38"),
                                    "Desconto": Decimal("51.03"), "Itens": 4}, date(2026, 12, 2))
        self.assertEqual(r["total"], 57213.35)            # TotalOrc - Desconto, como o BI
        self.assertEqual(r["hora"], "07:05")
        self.assertEqual(r["operador"], "M FRANCISCA LJ3")
        self.assertEqual((r["data"], r["itens"], r["cod_func"]), ("2026-12-02", 4, "101"))
        sem = self.pv.registro_cupom({"CodLoja": 3, "NumOrc": 1, "Hora": None, "CodFunc": 7,
                                      "TotalOrc": 10, "Desconto": None}, date(2026, 12, 2))
        self.assertEqual((sem["operador"], sem["hora"], sem["total"]), ("Operador 7", "00:00", 10))

    def test_produto(self):
        r = self.pv.registro_produto({"CodProd": " 012390 ", "H": "07", "Descricao": "CARNE", "Qtd": Decimal("1.0522"),
                                      "Valor": 29.45, "Custo": 15.78, "ValorComCusto": 29.45, "Cupons": 1},
                                     date(2026, 12, 2))
        self.assertEqual((r["cod"], r["hora"]), ("012390", 7))
        self.assertAlmostEqual(r["quantidade"], 1.0522)
        self.assertIsNone(self.pv.registro_produto({"CodProd": None}, date(2026, 12, 2)))

    def test_consultas_sao_so_leitura(self):
        from scripts import erp_sql
        erp_sql._validar(self.pv.sql_cupons())
        erp_sql._validar(self.pv.sql_produtos())
        self.assertIn("o.Fechado = 2", self.pv.sql_cupons())        # cancelado fica de fora
        self.assertIn("o.CodTipoVenda = 1", self.pv.sql_produtos())  # devolução fica de fora


class _ComERPFalso(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import erp_sql, painel_vendas as pv
        cls.erp_sql, cls.pv = erp_sql, pv
        cls._orig = (erp_sql.ler, erp_sql.conectar, erp_sql.configurado, pv.DESDE,
                     pv.PAUSA_ENTRE_DIAS_S)

    @classmethod
    def tearDownClass(cls):
        (cls.erp_sql.ler, cls.erp_sql.conectar, cls.erp_sql.configurado, cls.pv.DESDE,
         cls.pv.PAUSA_ENTRE_DIAS_S) = cls._orig
        _limpar(cls.pv)

    def setUp(self):
        _limpar(self.pv)
        self.erp = ERPFalso()
        self.erp_sql.ler = self.erp.ler
        self.erp_sql.conectar = lambda: type("C", (), {"close": lambda s: None})()
        self.erp_sql.configurado = lambda: True
        self.pv.PAUSA_ENTRE_DIAS_S = 0


class TestHistorico(_ComERPFalso):
    def _dia(self, d, n):
        cup = [{"CodLoja": 3, "NumOrc": d.toordinal() * 100 + i, "Hora": "10:00", "CodFunc": 1,
                "NomeFuncionario": "ANA", "TotalOrc": 10, "Desconto": 0, "Itens": 1} for i in range(n)]
        prod = [{"CodProd": "000101", "H": "10", "Descricao": "X", "Qtd": n, "Valor": 10 * n, "Custo": 6 * n,
                 "ValorComCusto": 10 * n, "Cupons": n}] if n else []
        self.erp.dias[d] = (cup, prod)

    def test_carrega_o_que_falta_e_limite(self):
        self.pv.DESDE = "2026-11-01"
        hoje = date(2026, 11, 11)
        for k in range(10):
            self._dia(date(2026, 11, 1) + timedelta(days=k), k)
        self.assertEqual(len(self.pv.dias_faltando(hoje)), 10)
        r = self.pv.sincronizar_historico(hoje, limite=4)
        self.assertEqual((r["dias"], r["faltam"]), (4, 6))
        # os mais recentes primeiro
        self.assertEqual(self.pv.dias_faltando(hoje)[-1], date(2026, 11, 6))
        r = self.pv.sincronizar_historico(hoje)
        self.assertEqual((r["dias"], r["faltam"]), (6, 0))
        self.assertEqual(self.pv.dias_faltando(hoje), [])
        r = self.pv.sincronizar_historico(hoje)
        self.assertEqual(r["dias"], 0)
        conn = self.pv._conn()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM cupons").fetchone()[0], sum(range(10)))
            # dia sem venda (1º/11, 0 cupons) conta como lido
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM dias WHERE completo=1").fetchone()[0], 10)
        finally:
            conn.close()

    def test_regravar_dia_troca_tudo(self):
        self.pv.DESDE = "2026-11-01"
        d = date(2026, 11, 1)
        self._dia(d, 5)
        self.pv.sincronizar_historico(date(2026, 11, 2))
        self._dia(d, 2)
        self.pv.gravar_dia(d, *self.pv.ler_dia_erp(d), completo=True)
        conn = self.pv._conn()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM cupons").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT quantidade FROM produtos_hora").fetchone()[0], 2)
        finally:
            conn.close()

    def test_hoje_ao_vivo_fica_incompleto_e_respeita_intervalo(self):
        self.pv.DESDE = "2026-11-01"
        hoje = date.today()
        self._dia(hoje, 3)
        self.pv._estado_hoje["lido"] = 0
        self.pv.atualizar_hoje()
        n = len(self.erp.consultas)
        self.assertEqual(n, 2)
        self.pv.atualizar_hoje()                     # dentro do intervalo: não relê
        self.assertEqual(len(self.erp.consultas), n)
        conn = self.pv._conn()
        try:
            r = conn.execute("SELECT completo, cupons FROM dias WHERE data=?", (hoje.isoformat(),)).fetchone()
        finally:
            conn.close()
        self.assertEqual((r[0], r[1]), (0, 3))
        # amanhã, o dia de hoje (incompleto) entra entre os que faltam
        self.assertIn(hoje, self.pv.dias_faltando(hoje + timedelta(days=1)))

    def test_parte_cupons_no_erp_sync(self):
        from scripts import erp_sync
        self.pv.DESDE = (date.today() - timedelta(days=2)).isoformat()
        r = erp_sync.sincronizar(["cupons"])
        self.assertTrue(r["ok"], r)
        self.assertTrue(erp_sync.saude()["partes"]["cupons"]["ok"])
        self.assertEqual(self.pv.dias_por_rodada(datetime(2026, 12, 4, 10)), self.pv.DIAS_POR_RODADA)
        self.assertIsNone(self.pv.dias_por_rodada(datetime(2026, 12, 4, 23)))


class TestPainel(unittest.TestCase):
    """Sexta, 04/12/2026, 15:00. As 4 sextas anteriores venderam 100 de manhã
    (10:00, só o 000101) e 100 à tarde (17:00); hoje, 120 até as 15:00."""

    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        dt.base_padrao()
        from scripts import painel_vendas as pv
        cls.pv = pv
        cls._desde = pv.DESDE
        pv.DESDE = "2026-10-01"
        _limpar(pv)
        cls.agora = datetime(2026, 12, 4, 15, 0)
        hoje = cls.agora.date()
        n = 1
        d = date(2026, 10, 1)
        while d < hoje:
            cup, prod = [], []
            if d.weekday() == 4:
                cup = [_cupom(n, "10:00", 100.0, op="ANA"), _cupom(n + 1, "17:00", 100.0, op="BIA")]
                prod = [_prod("000101", 100.0, 20, custo=60.0, hora=10),
                        _prod("000101", 50.0, 10, custo=30.0, hora=17),
                        _prod("000102", 50.0, 1.25, custo=None, hora=17)]
            elif d.weekday() != 6:
                cup = [_cupom(n, "09:00", 50.0)]
                prod = [_prod("000101", 50.0, 10, custo=30.0, hora=9)]
            n += 2
            pv.gravar_dia(d, cup, prod, completo=True)
            d += timedelta(days=1)
        pv.gravar_dia(hoje, [_cupom(n, "10:00", 70.0, itens=4, op="ANA"),
                             _cupom(n + 1, "14:50", 50.0, itens=2, op="BIA")],
                      [_prod("000101", 80.0, 16, custo=40.0, hora=10),
                       _prod("000103", 40.0, 40, custo=None, hora=14)],
                      completo=False)

    @classmethod
    def tearDownClass(cls):
        cls.pv.DESDE = cls._desde
        _limpar(cls.pv)

    def test_hoje_contra_media_de_4_sextas(self):
        p = self.pv.painel("hoje", agora=self.agora)
        self.assertEqual(p["comparacao"]["chave"], "media4")
        self.assertEqual(p["comparacao"]["usados"], 4)
        self.assertEqual(p["comparacao"]["opcoes"][0][1], "Média de 4 sextas")
        r = p["resumo"]
        self.assertEqual((r["vendido"], r["cupons"]), (120.0, 2))
        self.assertEqual(r["ref"]["vendido"], 100.0)           # só a manhã: até as 15:00
        self.assertEqual(r["ref"]["cupons"], 1)
        self.assertAlmostEqual(r["projecao"], 240.0)           # 120 × 200 / 100
        self.assertAlmostEqual(r["ticket"], 60.0)
        self.assertAlmostEqual(r["itens_cupom"], 3.0)
        self.assertAlmostEqual(r["margem"], 0.5)               # (80 - 40) / 80; o 000103 sem custo fica fora
        self.assertAlmostEqual(r["ref"]["margem"], 0.4)
        a = p["acumulado"]
        self.assertEqual(a["modo"], "hora")
        self.assertEqual(max(v for v in a["atual"] if v is not None), 120.0)
        self.assertEqual(a["ref"][-1], 200.0)
        self.assertAlmostEqual([v for v in a["proj"] if v is not None][-1], 240.0)
        self.assertEqual(a["agora"], 900)

    def test_produtos_operadores_e_faixas(self):
        p = self.pv.painel("hoje", agora=self.agora)
        prods = {x["cod"]: x for x in p["produtos"]}
        self.assertEqual(prods["000101"]["nome"], "IOGURTE TESTE 170G")      # nome do catálogo
        self.assertEqual(prods["000103"]["nome"], "PAO TESTE UN")
        # referência do produto: só o que ele vendeu nas sextas ATÉ as 15:00
        self.assertAlmostEqual(prods["000101"]["ref_valor"], 100.0)
        self.assertAlmostEqual(prods["000101"]["ref_qtd"], 20.0)
        self.assertEqual(len(prods["000101"]["spark"]), 14)
        self.assertEqual(prods["000101"]["spark"][-1], 80.0)
        ops = {o["operador"]: o for o in p["operadores"]}
        self.assertEqual(ops["BIA"]["ultimo_hora"], "14:50")
        self.assertTrue(ops["BIA"]["vendendo"])                 # 10 min atrás
        self.assertFalse(ops["ANA"]["vendendo"])                # 5 h atrás
        self.assertEqual(sum(f["cupons"] for f in p["faixas"]), 2)
        self.assertEqual([c["total"] for c in p["ultimos_cupons"]], [50.0, 70.0])
        self.assertAlmostEqual(sum(d["valor"] for d in p["departamentos"]), 120.0)

    def test_outras_comparacoes(self):
        p = self.pv.painel("hoje", cmp="semana", agora=self.agora)
        self.assertEqual((p["comparacao"]["chave"], p["comparacao"]["usados"]), ("semana", 1))
        self.assertIn("27/11", p["comparacao"]["rotulo"])
        p = self.pv.painel("hoje", cmp="mes", agora=self.agora)       # 04/11 = quarta
        self.assertEqual(p["resumo"]["ref"]["vendido"], 50.0)
        p = self.pv.painel("hoje", cmp="xyz", agora=self.agora)       # inválida = padrão
        self.assertEqual(p["comparacao"]["chave"], "media4")

    def test_comparacao_fora_do_historico_fica_de_fora(self):
        p = self.pv.painel("datas", de="2026-10-09", ate="2026-10-09", agora=self.agora)
        self.assertEqual(p["comparacao"]["usados"], 1)                 # só 02/10 está no histórico
        self.assertIsNone(p["resumo"]["projecao"])                     # período fechado

    def test_hora_em_andamento_entra_pela_fracao(self):
        p = self.pv.painel("hoje", agora=datetime(2026, 12, 4, 17, 30))
        prods = {x["cod"]: x for x in p["produtos"]}
        self.assertAlmostEqual(prods["000101"]["ref_valor"], 125.0)   # 100 + 50 × 30/60

    def test_periodos(self):
        for per in ("ontem", "7d", "mes"):
            p = self.pv.painel(per, agora=self.agora)
            self.assertTrue(p["ok"])
        p = self.pv.painel("7d", agora=self.agora)
        self.assertEqual((p["periodo"]["ini"], p["periodo"]["fim"]), ("2026-11-28", "2026-12-04"))
        self.assertEqual(p["comparacao"]["chave"], "anterior")
        self.assertEqual(p["acumulado"]["modo"], "dia")
        self.assertEqual(p["acumulado"]["atual"][-1], p["resumo"]["vendido"])
        p = self.pv.painel("mes", agora=self.agora)
        m = p["mes_atual"]
        self.assertEqual(m["vendido"], 270.0)                   # 1º a 3/12 (50 cada) + hoje
        self.assertIsNotNone(m["anterior_total"])
        self.assertEqual(p["meses"][-1]["parcial"], True)
        # datas: invertidas e no futuro são acertadas
        p = self.pv.painel("datas", de="2026-12-30", ate="2026-12-01", agora=self.agora)
        self.assertEqual((p["periodo"]["ini"], p["periodo"]["fim"]), ("2026-12-01", "2026-12-04"))

    def test_semanas_e_30_dias(self):
        p = self.pv.painel("hoje", agora=self.agora)
        s = p["semanas"]
        self.assertEqual(s["dias"], 56)
        self.assertEqual(s["media_dia"][4], 200.0)              # sexta
        self.assertEqual(s["media_dia"][6], 0.0)                # domingo sem venda
        u = p["ultimos_30"]
        self.assertEqual(len(u["dias"]), 30)
        self.assertTrue(u["dias"][-1]["parcial"])


class TestTelaSoAdmin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        cls.amb.criar_usuario("dono_pv", papel="admin")
        cls.amb.criar_usuario("caixa_pv")

    def test_so_admin(self):
        comum = self.amb.cliente("caixa_pv")
        self.assertEqual(comum.get("/painel-vendas/").status_code, 403)
        self.assertEqual(comum.get("/painel-vendas/api/dados").status_code, 403)
        self.assertNotIn("/painel-vendas/", comum.get("/").get_data(as_text=True))
        adm = self.amb.cliente("dono_pv")
        self.assertEqual(adm.get("/painel-vendas/").status_code, 200)
        r = adm.get("/painel-vendas/api/dados?periodo=7d")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ok"])
        self.assertIn("/painel-vendas/", adm.get("/").get_data(as_text=True))
        self.assertIn(self.amb.cliente().get("/painel-vendas/api/dados").status_code, (302, 401))


if __name__ == "__main__":
    unittest.main()
