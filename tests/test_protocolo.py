"""Protocolo semanal: semana de segunda a sábado, só nota fechada, nenhuma
nota fora (a lançada depois entra no seguinte), adiar, parcelas corrigidas,
linha sem nota no ERP, confirmar/reabrir, PDF e Excel. ERP de mentira."""
import io
import unittest
from datetime import date

from tests.ambiente import montar

SEG, SAB = date(2026, 11, 16), date(2026, 11, 21)      # semana do exemplo real


def nota(cod, entrada, valor=100.0, tipo=2102, fechada=True, parcelas=None, empresa="EMPRESA",
         cod_for=47):
    return {"cod_loja": 3, "cod_entrada": cod, "numero": str(1000 + cod), "tipo_nf": tipo,
            "cod_for": cod_for,
            "categoria": __import__("scripts.protocolo", fromlist=["x"]).categoria(tipo),
            "empresa": empresa, "cnpj": "", "entrada": entrada.isoformat(), "fechada": fechada,
            "valor": valor, "parcelas": parcelas if parcelas is not None
            else [{"valor": valor, "venc": "2026-12-05"}]}


class ERPFalso:
    def __init__(self):
        self.notas = []

    def __call__(self, desde, ate):
        return [n for n in self.notas if desde.isoformat() <= n["entrada"] <= ate.isoformat()]


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import protocolo
        cls.pr = protocolo
        cls.amb.criar_usuario("adm_prot", papel="admin")
        cls.amb.criar_usuario("func_prot")

    def setUp(self):
        conn = self.pr._conn()
        try:
            for t in ("itens", "protocolos", "config"):
                conn.execute(f"DELETE FROM {t}")
            conn.commit()
        finally:
            conn.close()
        self.erp = ERPFalso()
        self._orig = self.pr.ler_erp
        self.pr.ler_erp = self.erp

    def tearDown(self):
        self.pr.ler_erp = self._orig

    def gerar(self, hoje, **k):
        ok, msg, pid = self.pr.gerar(usuario="adm_prot", hoje=hoje, **k)
        self.assertTrue(ok, msg)
        return pid

    def numeros(self, pid):
        return sorted(i["numero"] for i in self.pr.montar(pid)["itens"])


class TestDatas(_Base):
    def test_semana_e_nome(self):
        self.assertEqual(self.pr.semana_de(date(2026, 11, 16)), (SEG, SAB))   # segunda
        self.assertEqual(self.pr.semana_de(date(2026, 11, 21)), (SEG, SAB))   # sábado
        self.assertEqual(self.pr.semana_de(date(2026, 11, 22)), (SEG, SAB))   # domingo: a que acabou
        self.assertEqual(self.pr.nome_arquivo("2026-11-21"), "PROTOCOLO GERAL 2111_2026")
        self.assertEqual(self.pr.categoria(1910), "bonificacao")
        self.assertEqual(self.pr.categoria(2556), "uso_consumo")


class TestSemanas(_Base):
    def test_semana_passada_so_se_nao_houver_protocolo(self):
        seg = self.pr.semanas_para_gerar([], hoje=date(2026, 11, 23))   # segunda
        self.assertEqual([(s["sabado"], s["padrao"]) for s in seg],
                         [("2026-11-21", True), ("2026-11-28", False)])
        sab = self.pr.semanas_para_gerar([], hoje=date(2026, 11, 28))   # sábado
        self.assertEqual([s["padrao"] for s in sab], [False, True])
        feito = self.pr.semanas_para_gerar([{"semana_fim": "2026-11-21"}], hoje=date(2026, 11, 23))
        self.assertEqual([s["sabado"] for s in feito], ["2026-11-28"])

    def test_rota_gera_a_semana_escolhida(self):
        self.erp.notas = [nota(1, date(2026, 11, 20))]
        r = self.amb.cliente("func_prot").post(
            "/protocolo/painel/gerar", json={"semana": "2026-11-21", "desde": "16/11/2026"}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.pr.montar(r["id"])["semana_fim"], "2026-11-21")
        self.assertEqual(self.numeros(r["id"]), ["1001"])


class TestGerar(_Base):
    def test_so_fechada_secoes_e_bonificacao(self):
        self.erp.notas = [
            nota(1, date(2026, 11, 16)),
            nota(2, date(2026, 11, 18), tipo=1910, parcelas=[]),
            nota(3, date(2026, 11, 18), tipo=1556, valor=880.79,
                 parcelas=[{"valor": 440.39, "venc": "2026-12-07"}, {"valor": 440.40, "venc": "2026-12-28"}]),
            nota(4, date(2026, 11, 20), fechada=False, empresa="ABERTA LTDA"),
        ]
        pid = self.gerar(date(2026, 11, 21))
        rel = self.pr.montar(pid)
        self.assertEqual(self.pr.inicio(), "2026-11-16")
        self.assertEqual(self.numeros(pid), ["1001", "1002", "1003"])
        self.assertEqual([a["empresa"] for a in rel["abertas"]], ["ABERTA LTDA"])
        geral, uso = rel["secoes"]
        self.assertEqual([i["numero"] for i in uso["itens"]], ["1003"])
        bon = [i for i in geral["itens"] if i["numero"] == "1002"][0]
        self.assertEqual((bon["obs"], bon["parcelas_rotulo"], bon["sem_parcela"]),
                         ("BONIFICAÇÃO", "--", False))
        self.assertEqual(uso["itens"][0]["parcelas_rotulo"], "2X")
        self.assertEqual(rel["resumo"]["a_pagar"], round(100 + 880.79, 2))

    def test_outro_tipo_de_entrada_so_com_boleto(self):
        # 5109 SERTAO ALIMENTOS (tipo 5) = a linha "PEDIDO" da planilha de 21/11
        boleto = [{"valor": 308.26, "venc": "2026-12-14"}]
        self.erp.notas = [
            nota(5109, date(2026, 11, 17), tipo=5, valor=2715.02, empresa="SERTAO ALIMENTOS LTDA",
                 parcelas=boleto),
            nota(4247, date(2026, 11, 18), tipo=5, cod_for=3100, empresa="MIX COM BOLETO",
                 parcelas=boleto),
            nota(5094, date(2026, 11, 16), tipo=5, empresa="AJUSTE SEM BOLETO", parcelas=[]),
            nota(5095, date(2026, 11, 16), tipo=1949, empresa="OUTRA SEM BOLETO", parcelas=[]),
            nota(5096, date(2026, 11, 16), tipo=1949, empresa="OUTRA COM BOLETO", parcelas=boleto),
            nota(5097, date(2026, 11, 19), tipo=5, empresa="ABERTA SEM BOLETO", parcelas=[],
                 fechada=False),
        ]
        pid = self.gerar(SAB)
        rel = self.pr.montar(pid)
        it = {i["empresa"]: i for i in rel["itens"]}
        self.assertEqual(sorted(it), ["MIX COM BOLETO", "OUTRA COM BOLETO", "SERTAO ALIMENTOS LTDA"])
        self.assertTrue(it["SERTAO ALIMENTOS LTDA"]["sem_nf"])
        self.assertEqual(it["SERTAO ALIMENTOS LTDA"]["obs"], "SEM NOTA FISCAL")
        self.assertTrue(it["OUTRA COM BOLETO"]["outra_entrada"])
        self.assertEqual(rel["abertas"], [])          # sem boleto não aparece nem como aberta

    def test_nota_lancada_depois_entra_no_seguinte(self):
        # sábado 21/11: protocolo gerado e confirmado de manhã...
        self.erp.notas = [nota(1, date(2026, 11, 17))]
        p1 = self.gerar(date(2026, 11, 21))
        self.assertTrue(self.pr.confirmar(p1, "adm_prot")[0])
        # ...à tarde lançam mais uma com entrada no próprio sábado, e uma que
        # era de quinta mas só foi fechada agora
        self.erp.notas += [nota(2, date(2026, 11, 21)), nota(3, date(2026, 11, 19))]
        ok, msg, _ = self.pr.gerar("adm_prot", hoje=date(2026, 11, 21))
        self.assertFalse(ok)                        # a semana já foi confirmada
        self.assertIn("semana que vem", msg)
        self.erp.notas.append(nota(4, date(2026, 11, 24)))
        p2 = self.gerar(date(2026, 11, 28))
        self.assertEqual(self.numeros(p2), ["1002", "1003", "1004"])
        rel = self.pr.montar(p2)
        anteriores = sorted(i["numero"] for i in rel["itens"] if i["semana_anterior"])
        self.assertEqual(anteriores, ["1002", "1003"])
        self.assertEqual(self.numeros(p1), ["1001"])        # o confirmado não mudou

    def test_nota_de_depois_do_sabado_fica_para_a_proxima(self):
        self.erp.notas = [nota(1, date(2026, 11, 21)), nota(2, date(2026, 11, 23))]
        pid = self.gerar(date(2026, 11, 22))                # gerado no domingo
        self.assertEqual(self.numeros(pid), ["1001"])

    def test_limite_para_tras_e_um_rascunho_so(self):
        self.erp.notas = [nota(1, date(2026, 11, 10)), nota(2, date(2026, 11, 13)),
                          nota(3, date(2026, 11, 17))]
        pid = self.gerar(date(2026, 11, 18), desde="12/11/2026")
        self.assertEqual(self.numeros(pid), ["1002", "1003"])
        ok, msg, outro = self.pr.gerar("adm_prot", hoje=date(2026, 11, 18))
        self.assertEqual(outro, pid)                        # devolve o rascunho que existe


class TestEdicao(_Base):
    def test_atualizar_mantem_o_que_a_pessoa_fez(self):
        self.erp.notas = [nota(1, SEG), nota(2, SEG)]
        pid = self.gerar(SAB)
        it = {i["numero"]: i for i in self.pr.montar(pid)["itens"]}
        self.pr.editar_obs(it["1001"]["id"], "FALTA BOLETOS", "adm_prot")
        self.pr.editar_parcelas(it["1001"]["id"], [{"valor": "50,00", "venc": "05/12/2026"},
                                                   {"valor": "50", "venc": "2026-12-12"}], "adm_prot")
        # no ERP: a 1 mudou de valor, a 2 foi reaberta, entrou a 3
        self.erp.notas = [nota(1, SEG, valor=120), nota(2, SEG, fechada=False), nota(3, SEG)]
        ok, msg = self.pr.atualizar(pid, "adm_prot")
        self.assertTrue(ok, msg)
        rel = self.pr.montar(pid)
        it = {i["numero"]: i for i in rel["itens"]}
        self.assertEqual(sorted(it), ["1001", "1003"])
        self.assertEqual((it["1001"]["valor"], it["1001"]["obs"], it["1001"]["n_parcelas"]),
                         (120, "FALTA BOLETOS", 2))
        self.assertTrue(it["1001"]["parcelas_editadas"])
        self.assertTrue(it["1001"]["soma_difere"])          # 100 em parcelas, nota de 120
        self.assertEqual(len(rel["abertas"]), 1)
        self.pr.editar_parcelas(it["1001"]["id"], None, "adm_prot")     # volta a do ERP
        self.assertEqual(self.pr.montar(pid)["itens"][0]["soma_parcelas"], 120)

    def test_parcela_invalida_e_sem_parcela(self):
        self.erp.notas = [nota(1, SEG, parcelas=[])]
        pid = self.gerar(SAB)
        it = self.pr.montar(pid)["itens"][0]
        self.assertTrue(it["sem_parcela"])
        self.assertFalse(self.pr.editar_parcelas(it["id"], [{"valor": "0", "venc": "01/12/2026"}])[0])
        self.assertFalse(self.pr.editar_parcelas(it["id"], [{"valor": "10", "venc": "31/02/2026"}])[0])

    def test_adiar_vai_para_o_proximo(self):
        self.erp.notas = [nota(1, SEG), nota(2, SEG)]
        p1 = self.gerar(SAB)
        it = {i["numero"]: i for i in self.pr.montar(p1)["itens"]}
        self.assertTrue(self.pr.adiar(it["1002"]["id"], "adm_prot")[0])
        self.pr.atualizar(p1, "adm_prot")                   # não volta sozinha
        self.assertEqual(self.numeros(p1), ["1001"])
        self.assertEqual(len(self.pr.montar(p1)["adiados"]), 1)
        self.pr.confirmar(p1, "adm_prot")
        p2 = self.gerar(date(2026, 11, 28))
        self.assertEqual(self.numeros(p2), ["1002"])

    def test_linha_manual(self):
        self.erp.notas = [nota(1, SEG)]
        pid = self.gerar(SAB)
        self.assertFalse(self.pr.adicionar_manual(pid, "", "PEDIDO", "10")[0])
        ok, msg = self.pr.adicionar_manual(
            pid, "SERTAO NORTE ALIMENTOS", "PEDIDO", "2.774,62",
            [{"valor": "924,87", "venc": "14/12/2026"}], obs="", usuario="adm_prot")
        self.assertTrue(ok, msg)
        rel = self.pr.montar(pid)
        man = [i for i in rel["itens"] if i["origem"] == "manual"][0]
        self.assertEqual((man["valor"], man["numero"]), (2774.62, "PEDIDO"))
        self.assertFalse(self.pr.adiar(man["id"])[0])
        erp_item = [i for i in rel["itens"] if i["origem"] == "erp"][0]
        self.assertFalse(self.pr.excluir_manual(erp_item["id"])[0])
        self.assertTrue(self.pr.excluir_manual(man["id"], "adm_prot")[0])
        self.pr.atualizar(pid, "adm_prot")
        self.assertEqual(self.numeros(pid), ["1001"])

    def test_confirmado_nao_muda_e_reabrir_so_o_ultimo(self):
        self.erp.notas = []
        p1 = self.gerar(SAB)
        self.assertFalse(self.pr.confirmar(p1)[0])          # vazio
        self.erp.notas = [nota(1, SEG)]
        self.pr.atualizar(p1)
        self.assertTrue(self.pr.confirmar(p1, "adm_prot")[0])
        item = self.pr.montar(p1)["itens"][0]["id"]
        self.assertFalse(self.pr.editar_obs(item, "x")[0])
        self.assertFalse(self.pr.atualizar(p1)[0])
        self.erp.notas.append(nota(2, date(2026, 11, 24)))
        p2 = self.gerar(date(2026, 11, 28))
        self.pr.confirmar(p2, "adm_prot")
        self.assertFalse(self.pr.reabrir(p1, "adm_prot")[0])
        self.assertTrue(self.pr.reabrir(p2, "adm_prot")[0])


class TestVerdurasESecao(_Base):
    def test_verduras_no_topo_na_ordem_digitada(self):
        self.erp.notas = [nota(1, SEG), nota(2, SEG), nota(3, date(2026, 11, 17)),
                          nota(4, date(2026, 11, 18), tipo=1556)]
        pid = self.gerar(SAB)
        ok, msg = self.pr.definir_verduras(pid, "1003, 001002\n9999 1004", "adm_prot")
        self.assertTrue(ok, msg)
        rel = self.pr.montar(pid)
        geral, uso = rel["secoes"]
        # 1004 era uso e consumo, mas verdura é sempre nota normal, no topo
        self.assertEqual([i["numero"] for i in geral["itens"]], ["1003", "1002", "1004", "1001"])
        self.assertEqual(uso["itens"], [])
        self.assertEqual(rel["verduras"]["nao_encontradas"], ["9999"])
        self.assertEqual(rel["verduras"]["no_topo"], 3)
        self.pr.atualizar(pid, "adm_prot")                  # a lista não se perde
        self.assertEqual(self.pr.montar(pid)["secoes"][0]["itens"][0]["numero"], "1003")
        from openpyxl import load_workbook
        ws = load_workbook(self.pr.gerar_excel(self.pr.montar(pid))).active
        self.assertEqual([ws.cell(r, 2).value for r in range(3, 6)], [1003, 1002, 1004])
        self.pr.confirmar(pid, "adm_prot")
        self.assertFalse(self.pr.definir_verduras(pid, "1001")[0])

    def test_mover_entre_secoes_sobrevive_ao_erp(self):
        self.erp.notas = [nota(1, SEG), nota(2, SEG, tipo=2556)]
        pid = self.gerar(SAB)
        it = {i["numero"]: i for i in self.pr.montar(pid)["itens"]}
        self.assertTrue(self.pr.mover(it["1001"]["id"], "uso_consumo", "adm_prot")[0])
        self.assertTrue(self.pr.mover(it["1002"]["id"], "geral", "adm_prot")[0])
        self.assertFalse(self.pr.mover(it["1001"]["id"], "outra")[0])
        self.pr.atualizar(pid, "adm_prot")
        geral, uso = self.pr.montar(pid)["secoes"]
        self.assertEqual([i["numero"] for i in geral["itens"]], ["1002"])
        self.assertEqual([i["numero"] for i in uso["itens"]], ["1001"])
        self.assertTrue(uso["itens"][0]["movida"])
        self.pr.mover(it["1001"]["id"], "geral", "adm_prot")       # voltar = sem marca
        self.assertFalse([i for i in self.pr.montar(pid)["itens"] if i["numero"] == "1001"][0]["movida"])

    def test_banco_antigo_ganha_as_colunas(self):
        import os, sqlite3, tempfile
        from scripts import db_util
        caminho = os.path.join(tempfile.mkdtemp(), "protocolo_antigo.db")
        c = sqlite3.connect(caminho)
        c.execute("CREATE TABLE protocolos (id INTEGER PRIMARY KEY, semana_inicio TEXT, semana_fim TEXT,"
                  " situacao TEXT, abertas TEXT, lido_erp_em TEXT, criado_em TEXT, criado_por TEXT,"
                  " confirmado_em TEXT, confirmado_por TEXT, excluido_em TEXT, excluido_por TEXT)")
        c.execute("CREATE TABLE itens (id INTEGER PRIMARY KEY, protocolo_id INTEGER, origem TEXT,"
                  " cod_loja INTEGER, cod_entrada INTEGER, categoria TEXT, tipo_nf INTEGER, empresa TEXT,"
                  " cnpj TEXT, numero TEXT, entrada TEXT, valor REAL, parcelas_erp TEXT,"
                  " parcelas_manual TEXT, obs TEXT, adiado INTEGER, criado_em TEXT, criado_por TEXT,"
                  " excluido_em TEXT, excluido_por TEXT)")
        c.commit(); c.close()
        original = self.pr.BANCO
        try:
            self.pr.BANCO = caminho
            conn = self.pr._conn()
            cols_p = {r[1] for r in conn.execute("PRAGMA table_info(protocolos)")}
            cols_i = {r[1] for r in conn.execute("PRAGMA table_info(itens)")}
            conn.close()
        finally:
            self.pr.BANCO = original
            db_util.esquecer(caminho)
        self.assertIn("verduras", cols_p)
        self.assertIn("secao_manual", cols_i)


class TestTelasEArquivos(_Base):
    def test_paginas_arquivos_e_permissao(self):
        self.erp.notas = [nota(1, SEG, empresa="DOCE & CIA"), nota(2, SEG, tipo=1910, parcelas=[])]
        pid = self.gerar(SAB)
        func, adm = self.amb.cliente("func_prot"), self.amb.cliente("adm_prot")
        self.assertEqual(func.get("/protocolo/").status_code, 200)
        self.assertIn("DOCE &amp; CIA", func.get(f"/protocolo/{pid}").get_data(as_text=True))
        r = func.get(f"/protocolo/{pid}/excel")
        self.assertEqual(r.status_code, 200)
        self.assertIn("PROTOCOLO GERAL 2111_2026.xlsx", r.headers["Content-Disposition"])
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(r.data)).active
        self.assertEqual(ws["C1"].value, "DATA: 21/11/2026")
        self.assertEqual(ws["A2"].value, "EMPRESAS")
        from scripts import relatorio_pdf
        if relatorio_pdf.DISPONIVEL:
            r = func.get(f"/protocolo/{pid}/pdf")
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.data.startswith(b"%PDF"))
        r = func.post(f"/protocolo/painel/{pid}/confirmar", json={})
        self.assertTrue(r.get_json()["ok"])
        self.assertEqual(func.post(f"/protocolo/painel/{pid}/reabrir", json={}).status_code, 403)
        self.assertTrue(adm.post(f"/protocolo/painel/{pid}/reabrir", json={}).get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
