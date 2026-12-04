"""Notas do ERP para Débitos: o que entra na fila, as sugestões de mês e de
vendedor, registrar (débito e bonificação abatendo o mais antigo), ignorar, a
data de corte e a leitura pelo erp_sync. Nada fala com o ERP de verdade."""
import unittest
from datetime import date, datetime

from tests.ambiente import montar

CNPJ_A = "07.809.073/0001-78"      # empresa de vendedor único
CNPJ_B = "01.520.248/0001-46"      # empresa com duas vendedoras
CNPJ_FORA = "99.999.999/0001-99"   # não está em Débitos


def _linha(cod, tipo_nf, cnpj, valor, numero=None, entrada=(2026, 12, 2), dcpoa=None,
           cod_for=47, loja=3, nome="FORNECEDOR TESTE"):
    return {"Cod_Entrada": cod, "CodLoja": loja, "NumeroNF": numero or str(cod),
            "CodTipoNF": tipo_nf, "CodFor": cod_for, "NomeFor": nome, "CGC": cnpj,
            "Entrada": datetime(*entrada), "DataHoraFechado": datetime(*entrada, 15, 0),
            "ValorTotaldaNota": valor, "DCPOA": dcpoa}


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import debitos, debitos_erp
        cls.db, cls.de = debitos, debitos_erp
        cls.amb.criar_usuario("adm_erpn", papel="admin")
        cls.amb.criar_usuario("func_erpn")

    def setUp(self):
        conn = self.db._conn()
        try:
            conn.execute("DELETE FROM erp_notas")
            conn.execute("DELETE FROM config WHERE chave='erp_corte'")
            for t in ("alocacoes", "pagamentos", "debitos"):
                if t == "alocacoes":
                    conn.execute("DELETE FROM alocacoes WHERE debito_id IN (SELECT id FROM debitos"
                                 " WHERE cnpj IN (?, ?))", (CNPJ_A, CNPJ_B))
                else:
                    conn.execute(f"DELETE FROM {t} WHERE cnpj IN (?, ?)", (CNPJ_A, CNPJ_B))
            conn.execute("DELETE FROM empresas WHERE cnpj IN (?, ?)", (CNPJ_A, CNPJ_B))
            conn.commit()
        finally:
            conn.close()
        self.db.adicionar_empresa(CNPJ_A, "IREZ E SIQUEIRA (FRANCAL)")
        self.db.adicionar_empresa(CNPJ_B, "MARQUES E MELO")

    def notas(self, *linhas):
        return [n for n in (self.de.registro_nota(l) for l in linhas) if n]

    def situacao(self, loja, cod):
        conn = self.db._conn()
        try:
            r = conn.execute("SELECT situacao FROM erp_notas WHERE cod_loja=? AND cod_entrada=?",
                             (loja, cod)).fetchone()
        finally:
            conn.close()
        return r["situacao"] if r else None


class TestRegrasPuras(_Base):
    def test_mes_sugerido(self):
        m = self.de.mes_sugerido
        self.assertEqual(m("FRANCAL SETEMBRO/2026", "2026-09-01"), "2026-09")
        self.assertEqual(m("VANUSA JULHO", "2026-07-03"), "2026-07")
        self.assertEqual(m("VENCIDOS DA FABIOLA REF. JUNHO DE 2026", "2026-08-04"), "2026-06")
        self.assertEqual(m("perda vencidos 11/2026", "2026-12-04"), "2026-11")
        self.assertEqual(m("VENCIDOS NOVEMBRO", "2026-12-04"), "2026-11")
        self.assertEqual(m("Março", "2026-04-02"), "2026-03")
        # dia/mês sem ano não é mês; sem observação, o mês da entrada
        self.assertEqual(m("DEGUSTAÇÃO 14/11", "2026-11-16"), "2026-11")
        self.assertEqual(m(None, "2026-12-04"), "2026-12")
        # sem ano, mês depois da entrada = ano anterior
        self.assertEqual(m("DEZEMBRO", "2027-01-05"), "2026-12")
        # "MAIS ATACADISTA" não é "MAIO"
        self.assertEqual(m("MAIS ATACADISTA", "2026-09-03"), "2026-09")

    def test_vendedor_sugerido(self):
        v = self.de.vendedor_sugerido
        vend = ["FABIOLA", "VANUSA"]
        self.assertEqual(v("FABIOLA SETEMBRO/2026", vend), "FABIOLA")
        self.assertEqual(v("POSSIVELMENTE VANUSA", vend), "VANUSA")
        self.assertEqual(v("VANUSA E FABIOLA", vend), "")
        self.assertEqual(v("FRANCAL", vend), "")
        self.assertEqual(v("Fabíola agosto", ["Fabiola"]), "Fabiola")

    def test_registro_nota_filtra(self):
        r = self.de.registro_nota
        self.assertIsNone(r(_linha(1, 3, CNPJ_A, 0)))             # zerada
        self.assertIsNone(r(_linha(2, 1102, CNPJ_A, 100)))        # compra
        self.assertIsNone(r(_linha(3, 3, CNPJ_A, 100, cod_for=3100)))   # perda da loja
        self.assertIsNone(r(_linha(4, 3, "", 100)))
        n = r(_linha(5, 1910, CNPJ_A, 99.999, numero="000758874"))
        self.assertEqual((n["tipo"], n["numero"], n["valor"], n["cnpj_digitos"]),
                         ("bonificacao", "758874", 100.0, "07809073000178"))
        self.assertEqual(r(_linha(6, 3, CNPJ_A, 10))["tipo"], "vencido")


class TestImportar(_Base):
    def test_ja_digitada_nao_aparece_e_fora_do_modulo_avisa(self):
        self.db.adicionar_debito_vencimento(CNPJ_A, "3570", 595.17, periodo_tipo="mes",
                                            periodo_inicio="2026-08")
        self.db.adicionar_pagamento(CNPJ_A, 799.92, "bonificacao", "627461")
        res = self.de.importar(self.notas(
            _linha(3570, 3, CNPJ_A, 595.17),
            _linha(3692, 1910, CNPJ_A, 799.92, numero="0627461"),
            _linha(5192, 3, CNPJ_A, 1630.04, dcpoa="FRANCAL NOVEMBRO"),
            _linha(9000, 3, CNPJ_FORA, 50, nome="KL DISTRIBUICAO")))
        self.assertEqual((res["novas"], res["ja_registradas"], res["pendentes"]), (1, 2, 1))
        self.assertEqual(res["fora"], ["KL DISTRIBUICAO"])
        fora = self.de.vencidos_fora()
        self.assertEqual([(f["fornecedor"], f["notas"], f["cnpj_fmt"]) for f in fora],
                         [("KL DISTRIBUICAO", 1, CNPJ_FORA)])
        self.assertEqual(self.situacao(3, 3570), "registrada")
        self.assertEqual(self.situacao(3, 3692), "registrada")
        p = self.de.pendentes()
        self.assertEqual([x["numero"] for x in p], ["5192"])
        self.assertEqual(p[0]["mes_sugerido"], "2026-11")

    def test_pendente_que_sumiu_do_erp_sai_e_decisao_fica(self):
        self.de.importar(self.notas(_linha(1, 3, CNPJ_A, 10), _linha(2, 3, CNPJ_A, 20),
                                    _linha(3, 3, CNPJ_A, 30)))
        self.de.ignorar("3-2", usuario="adm_erpn", motivo="teste")
        self.de.registrar("3-3", usuario="adm_erpn")
        res = self.de.importar([])        # reabertas / antes do corte novo
        self.assertEqual(res["sumiram"], 1)
        self.assertIsNone(self.situacao(3, 1))
        self.assertEqual(self.situacao(3, 2), "ignorada")
        self.assertEqual(self.situacao(3, 3), "registrada")

    def test_digitada_a_mao_depois_sai_da_fila(self):
        self.de.importar(self.notas(_linha(4568, 3, CNPJ_A, 170.72)))
        self.db.adicionar_debito_vencimento(CNPJ_A, "4568", 170.72, periodo_tipo="mes",
                                            periodo_inicio="2026-09")
        self.de.importar(self.notas(_linha(4568, 3, CNPJ_A, 170.72)))
        self.assertEqual(self.situacao(3, 4568), "registrada")
        self.assertEqual(self.de.contar_pendentes()["n"], 0)

    def test_registro_excluido_em_debitos_volta_para_conferir(self):
        self.de.importar(self.notas(_linha(77, 3, CNPJ_A, 70)))
        self.de.registrar("3-77", usuario="adm_erpn")
        d = self.db.listar_debitos(CNPJ_A)[0]
        self.db.excluir_debito(d["id"], usuario="adm_erpn")
        self.de.importar(self.notas(_linha(77, 3, CNPJ_A, 70)))
        self.assertEqual(self.situacao(3, 77), "pendente")

    def test_parecido_com_numero_errado(self):
        self.db.adicionar_pagamento(CNPJ_A, 920.92, "bonificacao", "742526")
        self.de.importar(self.notas(_linha(3438, 1910, CNPJ_A, 920.92, numero="742426")))
        p = self.de.pendentes()[0]
        self.assertEqual(p["parecido"]["numero"], "742526")


class TestRegistrar(_Base):
    def test_vencido_vira_debito_com_mes_e_vendedor(self):
        self.db.adicionar_debito_vencimento(CNPJ_B, "1", 10, periodo_tipo="mes",
                                            periodo_inicio="2026-08", vendedor="FABIOLA")
        self.db.adicionar_debito_vencimento(CNPJ_B, "2", 10, periodo_tipo="mes",
                                            periodo_inicio="2026-08", vendedor="VANUSA")
        self.de.importar(self.notas(_linha(3987, 3, CNPJ_B, 40.95, dcpoa="FABIOLA SETEMBRO/2026",
                                           entrada=(2026, 9, 1))))
        p = self.de.pendentes()[0]
        self.assertEqual((p["vendedor_sugerido"], p["mes_sugerido"]), ("FABIOLA", "2026-09"))
        ok, msg = self.de.registrar(p["id"], usuario="adm_erpn", mes="2026-09", vendedor="FABIOLA")
        self.assertTrue(ok, msg)
        d = [x for x in self.db.listar_debitos(CNPJ_B) if x["nf_numero"] == "3987"][0]
        self.assertEqual((d["valor_total"], d["vendedor"], d["periodo_inicio"]),
                         (40.95, "FABIOLA", "2026-09-01"))
        self.assertIn("Do ERP", d["obs"])
        ok, msg = self.de.registrar(p["id"], usuario="adm_erpn")
        self.assertFalse(ok)
        self.assertIn("já foi conferida", msg)

    def test_bonificacao_abate_o_mais_antigo_pelo_periodo(self):
        # digitado primeiro o de NOVEMBRO, depois o de AGOSTO: o mais antigo é
        # o de agosto (período), não o primeiro digitado
        self.db.adicionar_debito_vencimento(CNPJ_A, "NOV", 100, periodo_tipo="mes",
                                            periodo_inicio="2026-11")
        self.db.adicionar_debito_vencimento(CNPJ_A, "AGO", 100, periodo_tipo="mes",
                                            periodo_inicio="2026-08")
        self.de.importar(self.notas(_linha(4912, 1910, CNPJ_A, 150, numero="650862")))
        ok, msg = self.de.registrar("3-4912", usuario="adm_erpn")
        self.assertTrue(ok, msg)
        debs = {d["nf_numero"]: d for d in self.db.listar_debitos(CNPJ_A)}
        self.assertAlmostEqual(debs["AGO"]["valor_pago"], 100)
        self.assertAlmostEqual(debs["NOV"]["valor_pago"], 50)
        pag = [p for p in self.db.listar_pagamentos(CNPJ_A) if p["referencia"] == "650862"][0]
        self.assertEqual(pag["tipo"], "bonificacao")

    def test_bonificacao_sem_debito_vira_credito(self):
        self.de.importar(self.notas(_linha(5, 1910, CNPJ_A, 60, numero="753")))
        ok, msg = self.de.registrar("3-5", usuario="adm_erpn")
        self.assertTrue(ok, msg)
        self.assertIn("crédito", msg)
        self.assertAlmostEqual(self.db.listar_creditos(CNPJ_A)[0]["disponivel"], 60)

    def test_ignorar_e_voltar(self):
        self.de.importar(self.notas(_linha(8, 1910, CNPJ_A, 23.91)))
        ok, _ = self.de.ignorar("3-8", usuario="adm_erpn", motivo="Bonificação da compra")
        self.assertTrue(ok)
        self.assertEqual(self.de.ignoradas()[0]["motivo"], "Bonificação da compra")
        self.assertEqual(self.de.contar_pendentes()["n"], 0)
        ok, _ = self.de.voltar_para_conferir("3-8", usuario="adm_erpn")
        self.assertTrue(ok)
        self.assertEqual(self.de.contar_pendentes()["n"], 1)


class TestCorte(_Base):
    def test_validacao(self):
        hoje = date(2026, 12, 4)
        self.assertFalse(self.de.definir_corte("31/02/2026", hoje=hoje)[0])
        self.assertFalse(self.de.definir_corte("05/12/2026", hoje=hoje)[0])
        ok, _ = self.de.definir_corte("01/12/2026", usuario="adm_erpn", hoje=hoje)
        self.assertTrue(ok)
        self.assertEqual(self.de.data_corte(), "2026-12-01")


class TestLeituraDoERP(_Base):
    def setUp(self):
        super().setUp()
        from scripts import erp_sql, erp_sync
        self.erp_sql, self.sync = erp_sql, erp_sync
        self._orig = (erp_sql.ler, erp_sql.configurado)
        self.consultas = []

        def ler(sql, params=(), conn=None):
            erp_sql._validar(sql)
            self.consultas.append((sql, params))
            return [_linha(10, 3, CNPJ_A, 385.66), _linha(11, 1102, CNPJ_A, 900)]
        erp_sql.ler = ler
        erp_sql.configurado = lambda: True

    def tearDown(self):
        self.erp_sql.ler, self.erp_sql.configurado = self._orig

    def test_sem_corte_nao_procura(self):
        res = self.sync.sincronizar_notas_debitos()
        self.assertTrue(res["ok"])
        self.assertEqual(self.consultas, [])
        self.assertIn("data de corte", res["msg"])

    def test_com_corte_le_e_importa(self):
        self.de.definir_corte("2026-12-01", hoje=date(2026, 12, 4))
        res = self.sync.sincronizar_notas_debitos(hoje=date(2026, 12, 4))
        self.assertTrue(res["ok"], res)
        sql, params = self.consultas[0]
        self.assertIn("FECHADO = 2", sql)
        self.assertEqual(params[0], datetime(2026, 12, 1))
        self.assertEqual(self.de.contar_pendentes()["n"], 1)
        self.assertIn("notas_debitos", self.sync.PARTES)


class TestTelas(_Base):
    def test_pagina_aviso_e_permissoes(self):
        self.de.importar(self.notas(_linha(20, 3, CNPJ_A, 12.5)))
        func = self.amb.cliente("func_erpn")
        self.assertEqual(func.get("/debitos/erp").status_code, 200)
        self.assertIn("para conferir", func.get("/debitos/").get_data(as_text=True))
        self.assertEqual(func.get("/debitos/erp/resumo").get_json()["n"], 1)
        # data de corte: só admin
        r = func.post("/debitos/erp/corte", json={"data": "01/12/2026"})
        self.assertEqual(r.status_code, 403)
        r = func.post("/debitos/erp/registrar", json={"itens": [{"id": "3-20", "mes": "2026-12"}]})
        self.assertTrue(r.get_json()["ok"], r.get_json())
        self.assertEqual(self.situacao(3, 20), "registrada")
        r = func.post("/debitos/erp/ignorar", json={"id": "3-20"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
