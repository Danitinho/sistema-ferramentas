"""Vencidos da FRIOBOM de agosto/2026 em diante.

Universo: vencidos (nao excluidos) do fornecedor FRIOBOM (pelo fornecedor_id
do cadastro central ou pelo nome), registrados no sistema a partir de
DESDE. O mes de cada vencido e o do REGISTRO (`criado_em`), o mesmo da tela
/vencidos e do relatorio mensal. Valor = quantidade x custo.

Saidas em relatorios/saida/: vencidos_friobom.pdf e vencidos_friobom.xlsx.
"""
import sys
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from _base import RAIZ, ler, saida

sys.path.insert(0, RAIZ)
from scripts import relatorio_pdf as R  # noqa: E402  (so desenha, nao abre banco)
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle  # noqa: E402

FORNECEDOR = "FRIOBOM"
DESDE = "2026-08-01"
MESES_NOMES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

forn = ler("fornecedores", "SELECT id, nome, numero FROM fornecedores "
           "WHERE UPPER(nome) = ? AND excluido_em IS NULL", (FORNECEDOR,))
FID = forn[0]["id"] if forn else ""
NUM_RADGE = forn[0]["numero"] if forn else None

V = ler("vencidos", """
    SELECT id, produto, codigo_barras, quantidade, custo, foi_avisado, criado_em,
           baixa_status, baixa_tipo, baixa_ref, baixa_em, baixa_por,
           responsavel_entrega, registrado_por, obs
      FROM vencidos
     WHERE excluido_em IS NULL AND criado_em >= ?
       AND (fornecedor_id = ? OR UPPER(fornecedor) = ?)
     ORDER BY criado_em""", (DESDE, FID, FORNECEDOR))

AVISOS = ler("vencidos", """
    SELECT COUNT(*) AS n FROM avisos
     WHERE excluido_em IS NULL AND (fornecedor_id = ? OR UPPER(fornecedor) = ?)""",
             (FID, FORNECEDOR))[0]["n"]


def rot_mes(m):
    a, n = m.split("-")
    return f"{MESES_NOMES[int(n) - 1]}/{a}"


def data_br(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else ""


def situacao(v):
    if v["baixa_status"] != "baixado":
        return "Baixa pendente"
    return "Devolvido (troca)" if v["baixa_tipo"] == "devolucao" else "Perda"


def nota(v):
    if v["baixa_status"] != "baixado":
        return "—"
    return (v["baixa_ref"] or "").strip() or "sem nº registrado"


for v in V:
    v["valor"] = (v["quantidade"] or 0) * (v["custo"] or 0)
    v["mes"] = v["criado_em"][:7]
    v["situacao"] = situacao(v)
    v["nota"] = nota(v)
    v["setor"] = (v["obs"] or "").strip().title()

MESES = sorted({v["mes"] for v in V})
ULT = V[-1]["criado_em"] if V else DESDE
FAIXA = f"{data_br(DESDE)} a {data_br(ULT)}"
gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
CARIMBO = (f"Gerado em {gerado}. Vencidos registrados no sistema de {data_br(DESDE)} até hoje "
           f"(o último em {data_br(ULT)}); o mês é o do registro. Valor = quantidade × custo "
           f"informado no registro.")


def soma(lista, campo="valor"):
    return sum(x[campo] or 0 for x in lista)


tot_val, tot_und = soma(V), soma(V, "quantidade")
dev = [v for v in V if v["situacao"] == "Devolvido (troca)"]
per = [v for v in V if v["situacao"] == "Perda"]
pend = [v for v in V if v["situacao"] == "Baixa pendente"]
avisados = [v for v in V if v["foi_avisado"]]

por_mes = []
for m in MESES:
    vs = [v for v in V if v["mes"] == m]
    por_mes.append((m, len(vs), soma(vs, "quantidade"), soma(vs),
                    soma([v for v in vs if v in dev]), soma([v for v in vs if v in per]),
                    soma([v for v in vs if v in pend])))

g = defaultdict(lambda: {"n": 0, "und": 0.0, "val": 0.0, "cb": "", "meses": set()})
for v in V:
    p = g[v["produto"]]
    p["n"] += 1
    p["und"] += v["quantidade"] or 0
    p["val"] += v["valor"]
    p["cb"] = v["codigo_barras"] or ""
    p["meses"].add(v["mes"])
por_produto = sorted(g.items(), key=lambda t: (-t[1]["val"], -t[1]["und"]))

gn = defaultdict(lambda: {"n": 0, "und": 0.0, "val": 0.0, "datas": set()})
for v in V:
    k = v["nota"] if v["baixa_status"] == "baixado" else "Baixa pendente (sem nota)"
    gn[k]["n"] += 1
    gn[k]["und"] += v["quantidade"] or 0
    gn[k]["val"] += v["valor"]
    if v["baixa_em"]:
        gn[k]["datas"].add(v["baixa_em"][:10])
por_nota = sorted(gn.items(), key=lambda t: (t[0].startswith("Baixa"), min(t[1]["datas"] or {"9"})))

gs = defaultdict(lambda: {"n": 0, "val": 0.0})
for v in V:
    gs[v["setor"] or "Não informado"]["n"] += 1
    gs[v["setor"] or "Não informado"]["val"] += v["valor"]
por_setor = sorted(gs.items(), key=lambda t: -t[1]["val"])


# ── PDF ──────────────────────────────────────────────────────────────────────
def gerar_pdf(destino):
    R.verificar()
    f = R.registrar_fontes()
    est = R.estilos(f)
    s = []

    def tabela(cab, linhas, larg, texto_ate=1, total_linha=None):
        dados = [R.cabecalho_tabela(cab, est, texto_ate)]
        for ln in linhas:
            dados.append([Paragraph(R.esc(x), est["td"]) if i < texto_ate else x
                          for i, x in enumerate(ln)])
        if total_linha:
            dados.append(total_linha)
        t = Table(dados, colWidths=[w * mm for w in larg], repeatRows=1)
        e = R.estilo_tabela(f, texto_ate)
        for i in range(1, len(dados)):
            e.append(("LINEBELOW", (0, i), (-1, i), 0.3, colors.HexColor(R.LINHA)))
            if i % 2 == 0:
                e.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(R.ZEBRA)))
        if total_linha:
            e += [("FONTNAME", (0, -1), (-1, -1), f["b"]),
                  ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(R.NAVY_2)),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor(R.NAVY))]
        t.setStyle(TableStyle(e))
        return t

    sub = f"{FAIXA}" + (f" · fornecedor nº {NUM_RADGE} no RADGe" if NUM_RADGE else "")
    s += R.cabecalho_documento(f"Vencidos da {FORNECEDOR}", sub, CARIMBO, est)
    s.append(Spacer(1, 4 * mm))
    pct_av = len(avisados) / len(V) if V else 0
    s.append(R.cartoes_kpi([
        (R.brl(tot_val), "Valor vencido (custo)", f"{len(V)} registros · {R.num(tot_und)} unidades",
         R.NAVY),
        (R.brl(soma(dev)), "Devolvido (troca)", f"{len(dev)} registros", R.VERDE),
        (R.brl(soma(per) + soma(pend)), "Perda + pendente",
         f"perda {R.brl(soma(per))} · pendente {R.brl(soma(pend))}",
         R.VERM if per or pend else R.VERDE),
        (R.pt(f"{pct_av * 100:.0f}") + "%", "Avisado antes de vencer",
         f"{len(avisados)} de {len(V)} registros", R.VERM if pct_av < 0.5 else R.VERDE),
    ], est))
    s.append(Spacer(1, 4 * mm))
    caixas = []
    if pend:
        caixas.append((f"{len(pend)} com baixa pendente — {R.brl(soma(pend))}",
                       "Registrados em " + ", ".join(sorted({data_br(v['criado_em']) for v in pend}))
                       + ". Ainda não entraram em nota de vencido no ERP.",
                       R.AMBAR, R.AMBAR_BG))
    else:
        caixas.append(("Nenhuma baixa pendente", "Todos os vencidos do período já têm baixa.",
                       R.VERDE, R.VERDE_BG))
    if not avisados:
        caixas.append(("Nenhum vencido foi avisado antes",
                       f"Nenhum dos {len(V)} registros casou com aviso prévio de vencimento "
                       f"({AVISOS} avisos da {FORNECEDOR} no sistema). A troca depende de a "
                       "seção avisar com 30 dias.", R.VERM, R.VERM_BG))
    else:
        caixas.append((f"{len(avisados)} avisados antes", "Casaram com aviso prévio de vencimento.",
                       R.VERDE, R.VERDE_BG))
    s.append(R.alertas(caixas, est))

    s += [Spacer(1, 6 * mm), Paragraph("Mês a mês (mês do registro)", est["bloco"]), Spacer(1, 1.5 * mm)]
    s.append(tabela(["Mês", "Registros", "Unidades", "Valor", "Devolvido", "Perda", "Pendente"],
                    [[rot_mes(m), str(n), R.num(u), R.brl(val), R.brl(d), R.brl(p), R.brl(pe)]
                     for m, n, u, val, d, p, pe in por_mes],
                    [30, 20, 20, 28, 28, 28, 28],
                    total_linha=["Total", str(len(V)), R.num(tot_und), R.brl(tot_val),
                                 R.brl(soma(dev)), R.brl(soma(per)), R.brl(soma(pend))]))

    s += [Spacer(1, 6 * mm), Paragraph("Por nota de vencido no ERP", est["bloco"]), Spacer(1, 1.5 * mm)]
    s.append(tabela(["Nota", "Baixa em", "Registros", "Unidades", "Valor"],
                    [[k, ", ".join(data_br(d) for d in sorted(x["datas"])) or "—", str(x["n"]),
                      R.num(x["und"]), R.brl(x["val"])] for k, x in por_nota],
                    [62, 50, 22, 20, 28], texto_ate=2))
    s.append(Paragraph("“sem nº registrado” = baixa dada à mão, como devolução, sem a "
                       "referência da nota.", est["nota"]))

    s += [Spacer(1, 6 * mm), R.barra_secao("Produtos — do maior ao menor valor", est),
          Spacer(1, 3 * mm)]
    s.append(tabela(["Produto", "Código de barras", "Vezes", "Meses", "Unidades", "Valor"],
                    [[k, x["cb"], str(x["n"]), ", ".join(rot_mes(m) for m in sorted(x["meses"])),
                      R.num(x["und"]), R.brl(x["val"])] for k, x in por_produto],
                    [70, 28, 12, 34, 16, 22], texto_ate=2,
                    total_linha=["Total", "", str(len(V)), "", R.num(tot_und), R.brl(tot_val)]))

    s += [Spacer(1, 6 * mm), R.barra_secao("Todos os registros", est), Spacer(1, 3 * mm)]
    s.append(tabela(["Data", "Produto", "Qtd", "Custo un.", "Valor", "Situação", "Nota"],
                    [[data_br(v["criado_em"]), v["produto"], R.num(v["quantidade"]),
                      R.brl(v["custo"]), R.brl(v["valor"]), v["situacao"], v["nota"]] for v in V],
                    [17, 63, 10, 18, 19, 28, 27], texto_ate=2,
                    total_linha=["", "Total", R.num(tot_und), "", R.brl(tot_val), "", ""]))
    R.construir(destino, s, f"Vencidos {FORNECEDOR}", f"Vencidos {FORNECEDOR} — {FAIXA}", gerado)


# ── Excel ────────────────────────────────────────────────────────────────────
def gerar_excel(destino):
    wb = Workbook()
    MOEDA = '"R$" #,##0.00'

    def aba(ws, titulo, cab, linhas, moeda, larg):
        ws.append([titulo + " — " + CARIMBO])
        ws["A1"].font = Font(bold=True)
        ws.append(cab)
        for c in ws[2]:
            c.font = Font(bold=True)
        for ln in linhas:
            ws.append(ln)
        for col in moeda:
            for r in range(3, ws.max_row + 1):
                ws.cell(r, col).number_format = MOEDA
        for i, w in enumerate(larg, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = f"A2:{get_column_letter(len(cab))}{ws.max_row}"

    ws = wb.active
    ws.title = "Vencidos"
    linhas = [[datetime.strptime(v["criado_em"][:10], "%Y-%m-%d").date(), rot_mes(v["mes"]),
               v["produto"], v["codigo_barras"], v["quantidade"], v["custo"], v["valor"],
               v["situacao"], v["nota"],
               datetime.strptime(v["baixa_em"][:10], "%Y-%m-%d").date() if v["baixa_em"] else None,
               "Sim" if v["foi_avisado"] else "Não", v["setor"], v["responsavel_entrega"] or "",
               v["registrado_por"] or ""] for v in V]
    linhas.append([None, "TOTAL", "", "", tot_und, None, tot_val])
    aba(ws, f"Vencidos {FORNECEDOR}",
        ["Registrado em", "Mês", "Produto", "Código de barras", "Qtd", "Custo un.", "Valor",
         "Situação", "Nota", "Baixa em", "Avisado", "Setor", "Entregue por", "Registrado por"],
        linhas, [6, 7], [13, 10, 42, 16, 7, 11, 12, 18, 18, 12, 9, 12, 14, 16])
    for r in range(3, ws.max_row + 1):
        for col in (1, 10):
            ws.cell(r, col).number_format = "DD/MM/YYYY"
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.auto_filter.ref = f"A2:N{ws.max_row - 1}"

    aba(wb.create_sheet("Por produto"), "Por produto",
        ["Produto", "Código de barras", "Vezes", "Unidades", "Valor", "Meses"],
        [[k, x["cb"], x["n"], x["und"], x["val"], ", ".join(rot_mes(m) for m in sorted(x["meses"]))]
         for k, x in por_produto], [5], [42, 16, 8, 10, 12, 24])
    aba(wb.create_sheet("Mês a mês"), "Mês a mês (registro)",
        ["Mês", "Registros", "Unidades", "Valor", "Devolvido", "Perda", "Pendente"],
        [[rot_mes(m), n, u, val, d, p, pe] for m, n, u, val, d, p, pe in por_mes],
        [4, 5, 6, 7], [12, 10, 10, 12, 12, 12, 12])
    wb.save(destino)


if __name__ == "__main__":
    pdf, xls = saida("vencidos_friobom.pdf"), saida("vencidos_friobom.xlsx")
    gerar_pdf(pdf)
    gerar_excel(xls)
    print(FAIXA, "| registros", len(V), "| und", tot_und, "| R$", round(tot_val, 2),
          "| devolvido", round(soma(dev), 2), "| perda", round(soma(per), 2),
          "| pendente", len(pend), round(soma(pend), 2), "| avisados", len(avisados))
    for m in por_mes:
        print(m)
    for k, x in por_nota:
        print(k, x["n"], round(x["val"], 2), sorted(x["datas"]))
    print("PDF:", pdf)
    print("Excel:", xls)
