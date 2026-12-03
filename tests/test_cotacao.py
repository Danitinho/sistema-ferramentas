"""Cotação de compra: conta do custo efetivo, lances, decisão, fechamento,
pedido no ERP e o acordo indo para Débitos."""
import io
import unittest

from tests.ambiente import montar
from tests import dados_teste as dt


class TestCustoEfetivo(unittest.TestCase):
    def setUp(self):
        montar()
        from scripts import cotacao as ct
        self.ct = ct

    def test_conta(self):
        ce = self.ct.custo_efetivo
        self.assertEqual(ce(50), 50)
        self.assertEqual(ce(50, 10, 1), round(50 * 10 / 11, 4))       # 10 + 1 na nota
        self.assertEqual(ce(50, None, None, 100, 20), 45)             # R$ 100 à parte em 20 cx
        self.assertEqual(ce(50, None, None, 100, None), 50)           # sem qtd: não entra
        self.assertEqual(ce(55, 10, 1, 50, 10), 45)                   # 50 - 5


class TestFluxo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        dt.base_padrao()
        cls.amb.criar_usuario("comprador")
        from scripts import cotacao as ct, fornecedores as f, compras
        cls.ct, cls.f = ct, f
        dt.produto("7890000009991", "ARROZ COTACAO 5KG", 20.00, 27.90, "009991")
        dt.produto("7890000009992", "FEIJAO COTACAO 1KG", 6.00, 8.99, "009992")
        compras.substituir([{"codigo_interno": "009991", "data": "2026-11-10", "cod_for": "7501",
                             "fornecedor": "ALFA", "tipo": "compra", "quantidade": 10,
                             "embalagem": 1, "custo_un": 21.00}], desde="2025-11-01")
        ok, _, cls.alfa = f.criar("ALFA COTACAO LTDA", "44.444.444/0001-44", usuario="t")
        f.definir_numero(cls.alfa["id"], "7501", usuario="t")
        ok2, _, cls.beta = f.criar("BETA COTACAO LTDA", usuario="t")   # sem CNPJ
        assert ok and ok2

    def _nova(self):
        ok, msg, cid = self.ct.criar("Mercearia teste", "2026-12-03", usuario="comprador")
        self.assertTrue(ok, msg)
        ok, msg, arroz = self.ct.adicionar_item(cid, "7890000009991", quantidade="20",
                                                unidade="fd", embalagem="1", usuario="comprador")
        self.assertTrue(ok, msg)
        ok, msg, feijao = self.ct.adicionar_item(cid, "7890000009992", quantidade="10",
                                                 usuario="comprador")
        self.assertTrue(ok, msg)
        ok, msg, pa = self.ct.adicionar_participante(cid, self.alfa["id"], "Marcos", usuario="comprador")
        self.assertTrue(ok, msg)
        ok, msg, pb = self.ct.adicionar_participante(cid, self.beta["id"], usuario="comprador")
        self.assertTrue(ok, msg)
        return cid, arroz, feijao, pa, pb

    def test_lista(self):
        cid, arroz, *_ = self._nova()
        ok, msg, _ = self.ct.adicionar_item(cid, "7890000009991", usuario="comprador")
        self.assertFalse(ok)                                    # repetido
        ok, msg, _ = self.ct.adicionar_item(cid, "7899999999999", usuario="comprador")
        self.assertFalse(ok)                                    # fora do catálogo sem nome
        ok, msg, _ = self.ct.adicionar_item(cid, produto="AÇÚCAR AVULSO", usuario="comprador")
        self.assertTrue(ok, msg)
        ok, msg, det = self.ct.adicionar_lista(cid, "7890000000017\n7890000009991", usuario="comprador")
        self.assertEqual((det["incluidos"], len(det["recusados"])), (1, 1))
        est = self.ct.estado(cid)
        it = next(i for i in est["itens"] if i["id"] == arroz)
        self.assertEqual(it["ref"]["ultimo"], 21.00)            # do histórico do ERP
        self.assertEqual(it["custo"], 20.00)                    # do catálogo

    def test_lances_decisao_e_fechamento(self):
        ct = self.ct
        cid, arroz, feijao, pa, pb = self._nova()
        self.assertTrue(ct.registrar_oferta(arroz, pa, "22,00", usuario="comprador")[0])
        ok, _, ob = ct.registrar_oferta(arroz, pb, "21,50", usuario="comprador")
        self.assertTrue(ok)
        # Alfa cobre: 22 com 10 + 1 na nota = 20,00
        ok, msg, oa = ct.registrar_oferta(arroz, pa, "22", bonif_compra="10", bonif_ganha="1",
                                          usuario="comprador")
        self.assertTrue(ok, msg)
        self.assertFalse(ct.registrar_oferta(arroz, pa, "22", bonif_compra="10", usuario="c")[0])
        est = ct.estado(cid)
        it = next(i for i in est["itens"] if i["id"] == arroz)
        self.assertEqual(it["melhor_pid"], pa)
        self.assertEqual(it["ofertas"][pa]["lances"], 2)        # o anterior ficou guardado
        self.assertEqual(it["ultimos_part"][pa]["custo"], 21.00)  # Alfa vendeu a 21 (cod_for 501)
        # Beta não é o menor: exige motivo
        ok, msg = ct.definir_vencedor(arroz, ob, usuario="comprador")
        self.assertFalse(ok)
        self.assertTrue(ct.definir_vencedor(arroz, ob, motivo="prazo 60 dias", usuario="c")[0])
        # fechar exige todos os itens decididos
        ok, msg = ct.fechar(cid, usuario="comprador")
        self.assertFalse(ok)
        self.assertIn("FEIJAO", msg)
        ct.registrar_oferta(feijao, pa, "5,80", bonif_valor="10", usuario="comprador")
        ok, msg, n = ct.escolher_melhores(cid, usuario="comprador")
        self.assertEqual(n, 1)
        # Alfa ganha o feijão: 10 × 5,80 = 58; R$ 10 à parte; verba de 100
        self.assertTrue(ct.editar_participante(pa, verba="100,00", verba_desc="tabloide",
                                               prazo_pagamento="28 dias", usuario="c")[0])
        self.assertTrue(ct.fechar(cid, usuario="comprador")[0])
        # fechada: lance e item travados
        self.assertFalse(ct.registrar_oferta(feijao, pb, "1", usuario="c")[0])
        self.assertFalse(ct.excluir_item(feijao, usuario="c")[0])
        est = ct.estado(cid)
        ra = next(r for r in est["resumo"] if r["participante_id"] == pa)
        rb = next(r for r in est["resumo"] if r["participante_id"] == pb)
        self.assertEqual((ra["total"], ra["bonif_a_parte"], ra["a_receber"]), (58.0, 10.0, 110.0))
        self.assertEqual(rb["total"], 20 * 21.5)
        self.assertIn("Total do pedido", ra["texto"])
        # pedido no ERP
        self.assertFalse(ct.marcar_pedido(pa, "", usuario="c")[0])
        self.assertTrue(ct.marcar_pedido(pa, "PC-123", usuario="c")[0])
        # débito: Beta sem CNPJ não vai; Alfa vai uma vez só
        ok, msg, _ = ct.gerar_debito(pb, usuario="c")
        self.assertFalse(ok)
        ok, msg, cnpj = ct.gerar_debito(pa, usuario="c")
        self.assertTrue(ok, msg)
        self.assertFalse(ct.gerar_debito(pa, usuario="c")[0])
        from scripts import debitos
        acordos = [d for d in debitos.listar_debitos(cnpj=cnpj) if d["tipo"] == "acordo"]
        self.assertEqual(len(acordos), 1)
        self.assertEqual((acordos[0]["valor_total"], acordos[0]["vendedor"]), (110.0, "Marcos"))
        self.assertEqual(acordos[0]["periodo_inicio"], "2026-12-01")
        # reabrir bloqueado com pedido/débito
        self.assertFalse(ct.reabrir(cid, usuario="c")[0])
        # Excel abre
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(ct.gerar_excel(ct.estado(cid)).getvalue()))
        self.assertEqual(wb.sheetnames, ["Mapa", "Por fornecedor"])

    def test_lance_retirado_desfaz_vencedor(self):
        ct = self.ct
        cid, arroz, feijao, pa, pb = self._nova()
        ok, _, oa = ct.registrar_oferta(arroz, pa, "20", usuario="c")
        ct.definir_vencedor(arroz, oa, usuario="c")
        # vencedor melhora o próprio lance: continua vencedor
        ok, _, oa2 = ct.registrar_oferta(arroz, pa, "19,50", usuario="c")
        est = ct.estado(cid)
        self.assertEqual(next(i for i in est["itens"] if i["id"] == arroz)["vencedor_pid"], pa)
        self.assertFalse(ct.excluir_participante(pa, usuario="c")[0])   # é vencedor
        self.assertTrue(ct.retirar_oferta(oa2, usuario="c")[0])
        est = ct.estado(cid)
        self.assertFalse(next(i for i in est["itens"] if i["id"] == arroz)["decidido"])
        self.assertTrue(ct.excluir_participante(pa, usuario="c")[0])
        # verba de quem não ganhou nada não vira "a receber"
        ct.editar_participante(pb, verba="50", usuario="c")
        self.assertEqual(ct.estado(cid)["totais"]["a_receber"], 0)
        self.assertTrue(ct.cancelar(cid, usuario="c")[0])

    def test_telas(self):
        cid, arroz, feijao, pa, pb = self._nova()
        self.ct.registrar_oferta(arroz, pa, "20", usuario="c")
        cli = self.amb.cliente("comprador")
        self.assertEqual(cli.get("/cotacao/").status_code, 200)
        self.assertEqual(cli.get(f"/cotacao/{cid}").status_code, 200)
        self.assertEqual(cli.get("/cotacao/naoexiste").status_code, 404)
        r = cli.get(f"/cotacao/painel/{cid}/estado").get_json()
        self.assertTrue(r["ok"])
        r = cli.post("/cotacao/painel/oferta", json={"item_id": feijao, "participante_id": pb,
                                                     "preco": "6,10"}).get_json()
        self.assertTrue(r["ok"], r)
        r = cli.get("/cotacao/painel/produtos?q=arroz cotacao").get_json()
        self.assertEqual(r["produtos"][0]["codigo_barras"], "7890000009991")
        self.assertEqual(cli.get(f"/cotacao/{cid}/excel").status_code, 200)
        r = cli.post("/cotacao/painel/nova", json={"titulo": "Via tela"}).get_json()
        self.assertTrue(r["ok"], r)
        # sem login não entra
        self.assertIn(self.amb.cliente().get("/cotacao/").status_code, (302, 401))


class TestHistoricoItem(unittest.TestCase):
    """Item a item: compras da janela, aviso de sem compra, última entrada,
    vendas mês a mês e as últimas vendas registradas."""

    @classmethod
    def setUpClass(cls):
        cls.amb = montar()
        from scripts import cotacao as ct, compras, catalogo
        cls.ct = ct
        cls.amb.criar_usuario("comprador_h")
        dt.produto("7890000008881", "CAFE HIST 500G", 15.00, 21.90, "008881")
        dt.produto("7890000008882", "SAL HIST 1KG", 1.50, 2.49, "008882")
        conn = catalogo._conn()
        conn.execute("UPDATE produtos SET ultima_entrada = '2025-03-10' WHERE codigo_barras = '7890000008882'")
        conn.commit()
        conn.close()
        hoje = ct._hoje()
        recente = ct._dia_n_meses_atras(1)
        antiga = ct._dia_n_meses_atras(10)
        compras.substituir([
            {"codigo_interno": "008881", "data": recente, "cod_for": "9001", "fornecedor": "CAFEZAL",
             "tipo": "compra", "quantidade": 24, "embalagem": 12, "custo_un": 15.0, "nf": "77"},
            {"codigo_interno": "008881", "data": recente, "cod_for": "9001", "fornecedor": "CAFEZAL",
             "tipo": "compra", "quantidade": 12, "embalagem": 12, "custo_un": 15.5, "nf": "70"},
            {"codigo_interno": "008881", "data": recente, "cod_for": "9001", "fornecedor": "CAFEZAL",
             "tipo": "compra", "quantidade": 2, "embalagem": 1, "custo_un": 180.0, "nf": "77"},
            {"codigo_interno": "008881", "data": hoje, "cod_for": "9002", "fornecedor": "GRAO BOM",
             "tipo": "bonificacao", "quantidade": 12, "embalagem": 12, "custo_un": 14.0, "nf": "78"},
            {"codigo_interno": "008882", "data": antiga, "cod_for": "9003", "fornecedor": "SALINA",
             "tipo": "compra", "quantidade": 50, "embalagem": 50, "custo_un": 1.4, "nf": "5"},
        ], desde="2025-11-01", ultimas=[
            # do histórico completo do ERP: o óleo não é comprado há anos
            {"codigo_interno": "008883", "data": "2023-05-02", "cod_for": "9004", "fornecedor": "OLEOSA",
             "quantidade": 40, "embalagem": 20, "custo_un": 5.2, "nf": "900"},
            {"codigo_interno": "008883", "data": "2022-11-10", "cod_for": "9005", "fornecedor": "GIRASSOL",
             "quantidade": 20, "embalagem": 20, "custo_un": 4.9, "nf": "800"},
        ])
        dt.produto("7890000008883", "OLEO HIST 900ML", 5.5, 7.99, "008883")
        meses = ct._meses_ate_hoje(14)
        # café vende nos 2 últimos meses fechados; sal só vendeu há 12 meses
        dt.vendas(meses[-2], [("008881", "7890000008881", "CAFE HIST 500G", 30, 657.0)], 657.0)
        dt.vendas(meses[-3], [("008881", "7890000008881", "CAFE HIST 500G", 18, 394.2)], 394.2)
        dt.vendas(meses[-13], [("008882", "7890000008882", "SAL HIST 1KG", 40, 99.6)], 99.6)
        ok, _, cls.cid = ct.criar("Histórico", usuario="t")
        _, _, cls.cafe = ct.adicionar_item(cls.cid, "7890000008881", quantidade="5", unidade="cx",
                                           embalagem="12", usuario="t")
        _, _, cls.sal = ct.adicionar_item(cls.cid, "7890000008882", usuario="t")
        _, _, cls.oleo = ct.adicionar_item(cls.cid, "7890000008883", unidade="cx", embalagem="20",
                                           usuario="t")

    def _item(self, iid):
        return next(i for i in self.ct.estado(self.cid)["itens"] if i["id"] == iid)

    def test_compras_na_janela(self):
        H = self._item(self.cafe)["hist"]
        self.assertFalse(H["sem_compra"])
        self.assertEqual(H["fornecedores"], ["CAFEZAL"])
        normal = next(c for c in H["compras"] if c["tipo"] == "compra" and not c["fora_da_curva"])
        self.assertEqual((normal["custo_neg"], normal["qtd_neg"]), (180.0, 2.0))   # 15/un × cx de 12
        self.assertTrue(any(c["fora_da_curva"] for c in H["compras"]))           # caixa lançada como 1 un
        self.assertTrue(any(c["tipo"] == "bonificacao" for c in H["compras"]))
        self.assertEqual((H["menor_neg"], H["maior_neg"]), (180.0, 186.0))       # fora da curva não entra

    def test_sem_compra_avisa_e_mostra_ultimas_vendas(self):
        H = self._item(self.sal)["hist"]
        self.assertTrue(H["sem_compra"])                       # compra de 10 meses atrás, janela de 6
        self.assertEqual(H["compras_anteriores"][0]["fornecedor"], "SALINA")
        self.assertEqual(H["compras_anteriores"][0]["custo_neg"], 1.4)
        self.assertEqual(H["ultima_entrada"], "10/03/2025")    # do cadastro do ERP
        self.assertTrue(H["sem_venda_janela"])
        self.assertEqual([m["qtd"] for m in H["ultimas_vendas"]], [40])
        # janela de compras de 12 meses: a compra entra
        self.assertTrue(self.ct.configurar(self.cid, meses_compra=12, usuario="t")[0])
        self.assertFalse(self._item(self.sal)["hist"]["sem_compra"])
        self.ct.configurar(self.cid, meses_compra=6, usuario="t")

    def test_ultimas_compras_de_todo_o_historico(self):
        H = self._item(self.oleo)["hist"]
        self.assertTrue(H["sem_compra"])
        ant = H["compras_anteriores"]
        self.assertEqual([c["fornecedor"] for c in ant], ["OLEOSA", "GIRASSOL"])
        self.assertEqual([c["custo_neg"] for c in ant], [104.0, 98.0])    # × cx de 20
        self.assertEqual(ant[0]["data"], "02/05/2023")
        # de quem compramos: os dois, há mais de um ano, com o último valor
        pf = H["por_fornecedor"]
        self.assertEqual([(f["fornecedor"], f["ultimo_neg"], f["so_antigo"]) for f in pf],
                         [("OLEOSA", 104.0, True), ("GIRASSOL", 98.0, True)])
        self.assertEqual(len(H["ultimas_compras"]), 2)
        # café: CAFEZAL no período (último e menor), GRAO BOM só bonificou
        pf = self._item(self.cafe)["hist"]["por_fornecedor"]
        caf = next(f for f in pf if f["fornecedor"] == "CAFEZAL")
        self.assertEqual((caf["compras"], caf["menor_neg"], caf["so_antigo"]), (2, 180.0, False))
        self.assertEqual(next(f for f in pf if f["fornecedor"] == "GRAO BOM")["bonificado_neg"], 1)
        # com compra na janela, a lista de anteriores não aparece
        self.assertEqual(self._item(self.cafe)["hist"]["compras_anteriores"], [])

    def test_vendas_configuraveis(self):
        H = self._item(self.cafe)["hist"]
        self.assertEqual(len(H["vendas"]), 6)
        self.assertTrue(H["vendas"][-1]["parcial"])
        self.assertEqual([m["qtd"] for m in H["vendas"][-3:-1]], [18, 30])
        self.ct.configurar(self.cid, meses_venda=3, usuario="t")
        self.assertEqual(len(self._item(self.cafe)["hist"]["vendas"]), 3)
        self.assertFalse(self.ct.configurar(self.cid, meses_venda=0)[0])
        cli = self.amb.cliente("comprador_h")
        r = cli.post(f"/cotacao/painel/{self.cid}/janela", json={"meses_venda": 12}).get_json()
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.ct.estado(self.cid)["janela"]["meses_venda"], 12)


if __name__ == "__main__":
    unittest.main()
