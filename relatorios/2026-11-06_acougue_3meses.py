"""Vendas do acougue nos ultimos 3 meses completos, comparadas aos 3 anteriores.

Saidas em relatorios/saida/: acougue_3meses.pdf e acougue_3meses.xlsx.
Mesmo universo do relatorio do acougue (_acougue_dados.classificar).
"""
import sys
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from _acougue_dados import DIAS_MES, DEP_PERECIVEIS, SEC_ACOUGUE, montar, rot_mes
from _base import RAIZ, nome_sub, saida

sys.path.insert(0, RAIZ)
from scripts import relatorio_pdf as R  # noqa: E402  (so desenha, nao abre banco)
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle  # noqa: E402

d = montar()
P, V, RELAT = d["prods"], d["vendas"], d["relat"]
PER = d["meses_cheios"][-3:]          # ago, set, out
ANT = d["meses_cheios"][-6:-3]        # mai, jun, jul
gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
FAIXA = f"{rot_mes(PER[0])} a {rot_mes(PER[-1])}"
FAIXA_ANT = f"{rot_mes(ANT[0])} a {rot_mes(ANT[-1])}"

acoug = {c: p for c, p in P.items() if p["dep_ef"] == DEP_PERECIVEIS and p["sec_ef"] == SEC_ACOUGUE}


def sub_nome(p):
    return nome_sub(p["sub_ef"]) or "Sem subseção definida"


def val(c, meses, campo="valor"):
    return sum(V.get(c, {}).get(m, {}).get(campo, 0) for m in meses)


def pct(v, casas=1, sinal=False):
    if v is None:
        return "-"
    t = R.pt(f"{v * 100:.{casas}f}")
    if t.lstrip("-0,") == "":
        t = t.lstrip("-")
    return ("+" if sinal and v > 0 else "") + t + "%"


def var(a, b):
    """Variação de a (anterior) para b (atual); None quando não havia base."""
    return (b - a) / a if a else None


def brl_s(v):
    return ("+" if v > 0 else "−" if v < 0 else "") + R.brl(abs(v))


mes_ac = {m: sum(val(c, [m]) for c in acoug) for m in ANT + PER}
tot, tot_ant = sum(mes_ac[m] for m in PER), sum(mes_ac[m] for m in ANT)
loja = {m: RELAT[m]["total_geral"] for m in ANT + PER}
perec = {m: sum(val(c, [m]) for c, p in P.items() if p["dep_ef"] == DEP_PERECIVEIS)
         for m in PER}

sub_m = defaultdict(lambda: defaultdict(float))
for c, p in acoug.items():
    for m in ANT + PER:
        sub_m[sub_nome(p)][m] += val(c, [m])
subs = sorted(sub_m, key=lambda s: -sum(sub_m[s][m] for m in PER))

vendidos = sorted((c for c in acoug if val(c, PER) > 0), key=lambda c: -val(c, PER))
antes = {c for c in acoug if val(c, ANT) > 0}
novos = [c for c in vendidos if c not in antes]
sumiram = sorted(antes - set(vendidos), key=lambda c: -val(c, ANT))
movs = sorted(((val(c, PER) - val(c, ANT), c) for c in set(vendidos) & antes), key=lambda t: t[0])
quedas = [t for t in movs if t[0] < 0][:12]
altas = [t for t in reversed(movs) if t[0] > 0][:12]
acum, n80 = 0.0, 0
for c in vendidos:
    acum += val(c, PER)
    n80 += 1
    if acum >= 0.8 * tot:
        break
melhor = max(PER, key=lambda m: mes_ac[m])
carne1 = next((c for c in vendidos if P[c]["descricao"].strip() == "CARNE DE 1"), None)
foto = "/".join(d["foto_catalogo"][:10].split("-")[::-1])
CARIMBO = (f"Gerado em {gerado}. Vendas: Curva ABC importada no sistema. Produtos e "
           f"subseções: catálogo do ERP de {foto} + destinos do lote de reclassificação.")


# ── PDF ──────────────────────────────────────────────────────────────────────
def gerar_pdf(destino):
    R.verificar()
    f = R.registrar_fontes()
    est = R.estilos(f)
    s = []

    def nota(t):
        return Paragraph(t, est["nota"])

    def par(t):
        return Paragraph(t, est["td"])

    def tabela(cab, linhas, larg, texto_ate=1, total_linha=None, verde=()):
        dados = [R.cabecalho_tabela(cab, est, texto_ate)]
        for ln in linhas:
            dados.append([par(R.esc(x)) if i < texto_ate else x for i, x in enumerate(ln)])
        if total_linha:
            dados.append(total_linha)
        t = Table(dados, colWidths=[w * mm for w in larg], repeatRows=1)
        e = R.estilo_tabela(f, texto_ate)
        for i in range(1, len(dados)):
            e.append(("LINEBELOW", (0, i), (-1, i), 0.3, colors.HexColor(R.LINHA)))
            if i % 2 == 0:
                e.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(R.ZEBRA)))
        for col, lin in verde:
            e += [("FONTNAME", (col, lin), (col, lin), f["b"]),
                  ("TEXTCOLOR", (col, lin), (col, lin), colors.HexColor(R.VERDE))]
        if total_linha:
            e += [("FONTNAME", (0, -1), (-1, -1), f["b"]),
                  ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(R.NAVY_2)),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor(R.NAVY))]
        t.setStyle(TableStyle(e))
        return t

    v_tot = var(tot_ant, tot)
    s += R.cabecalho_documento("Açougue — vendas dos últimos 3 meses",
                               f"{FAIXA}, comparado com {FAIXA_ANT}", CARIMBO, est)
    s.append(Spacer(1, 4 * mm))
    s.append(R.cartoes_kpi([
        ("R$ " + R.pt(f"{tot / 1000:,.0f}") + " mil", "Venda no trimestre",
         f"média de {R.brl(tot / 3)} por mês", R.NAVY),
        (pct(v_tot, sinal=True), f"Contra {FAIXA_ANT}", f"{FAIXA_ANT}: {R.brl(tot_ant)}",
         R.VERDE if v_tot >= 0 else R.VERM),
        (pct(tot / sum(loja[m] for m in PER)), "Da venda da loja",
         f"{pct(tot / sum(perec.values()), 0)} dos perecíveis", R.NAVY),
        (str(len(vendidos)), "Produtos vendidos", f"{n80} deles fazem 80% da venda", R.NAVY),
    ], est))
    s.append(Spacer(1, 5 * mm))

    cab = ["Mês", "Venda", "Venda por dia", "% da loja", "vs. mês anterior", "vs. mesmo mês do trim. ant."]
    linhas, verde = [], []
    for i, m in enumerate(PER):
        dias = DIAS_MES[int(m[5:])]
        ant_m = (ANT + PER)[(ANT + PER).index(m) - 1]
        linhas.append([rot_mes(m), R.brl(mes_ac[m]), R.brl(mes_ac[m] / dias),
                       pct(mes_ac[m] / loja[m]), pct(var(mes_ac[ant_m], mes_ac[m]), sinal=True),
                       pct(var(mes_ac[ANT[i]], mes_ac[m]), sinal=True)
                       + f" ({rot_mes(ANT[i])[:3]})"])
        if m == melhor:
            verde.append((1, i + 1))
    total_linha = ["Trimestre", R.brl(tot), R.brl(tot / sum(DIAS_MES[int(m[5:])] for m in PER)),
                   pct(tot / sum(loja[m] for m in PER)), "", pct(v_tot, sinal=True)]
    s.append(Paragraph("Mês a mês", est["bloco"]))
    s.append(Spacer(1, 1.5 * mm))
    s.append(tabela(cab, linhas, [26, 30, 28, 22, 30, 46], total_linha=total_linha, verde=verde))
    s.append(Spacer(1, 2 * mm))
    s.append(par(f"<b>{rot_mes(melhor)} foi o melhor mês do trimestre</b> "
                 f"({R.brl(mes_ac[melhor])}); o mais fraco foi {rot_mes(min(PER, key=mes_ac.get))} "
                 f"({R.brl(min(mes_ac[m] for m in PER))}). O trimestre fechou "
                 f"{pct(v_tot, sinal=True)} sobre {FAIXA_ANT}."))
    s.append(Spacer(1, 5 * mm))

    cab = (["Subseção"] + [rot_mes(m)[:3] for m in PER] + ["Trimestre", "% açougue",
                                                            FAIXA_ANT.replace("/2026", ""), "Variação"])
    linhas = []
    for n in subs:
        t, a = sum(sub_m[n][m] for m in PER), sum(sub_m[n][m] for m in ANT)
        linhas.append([n] + [R.brl(sub_m[n][m]) for m in PER]
                      + [R.brl(t), pct(t / tot), R.brl(a), pct(var(a, t), sinal=True)])
    tl = (["Açougue"] + [R.brl(mes_ac[m]) for m in PER]
          + [R.brl(tot), "100%", R.brl(tot_ant), pct(v_tot, sinal=True)])
    s.append(KeepTogether([Paragraph("Por subseção", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(cab, linhas, [31, 21, 21, 21, 23, 15, 33, 17],
                                  total_linha=tl)]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota("Suínos inclui a \"Paleta bovina c/ osso\" (R$ " +
                  R.pt(f"{sum(val(c, PER) for c in acoug if 'PALETA BOVINA C/ OSSO' in P[c]['descricao']):,.0f}")
                  + " no trimestre), que está com destino Suínos no lote de reclassificação. "
                  "\"Sem subseção definida\" = açougue antigo ainda sem destino."))

    # ranking
    s += [PageBreak(), R.barra_secao(f"Ranking de vendas — {FAIXA}", est), Spacer(1, 3 * mm)]
    cab = ["#", "Produto", "Subseção"] + [rot_mes(m)[:3] for m in PER] + ["Total", "Qtd", "%", "vs. ant."]
    linhas = []
    for i, c in enumerate(vendidos[:60], 1):
        p = P[c]
        linhas.append([str(i), p["descricao"], sub_nome(p)]
                      + [R.num(val(c, [m]) / 1000, 1) if val(c, [m]) else "—" for m in PER]
                      + [R.brl(val(c, PER)), R.num(val(c, PER, "qtd")), pct(val(c, PER) / tot),
                         pct(var(val(c, ANT), val(c, PER)), 0, sinal=True)
                         if val(c, ANT) else "novo"])
    s.append(tabela(cab, linhas, [6, 48, 31, 10, 10, 10, 22, 13, 12, 20], texto_ate=3))
    s.append(Spacer(1, 2 * mm))
    s.append(nota(f"Os 60 primeiros de {len(vendidos)} que venderam (a lista inteira está no "
                  "Excel). Meses em R$ mil; Total em R$. Qtd em kg ou unidade, como o ERP vende. "
                  f"\"vs. ant.\" = total do trimestre contra {FAIXA_ANT}; \"novo\" = não vendeu "
                  "no trimestre anterior."))

    # movimentos
    s += [PageBreak(), R.barra_secao(f"O que mudou contra {FAIXA_ANT}", est), Spacer(1, 3 * mm)]

    def tab_mov(titulo, lista):
        cab = ["Produto", "Subseção", FAIXA_ANT.replace("/2026", ""), FAIXA.replace("/2026", ""),
               "Diferença"]
        ls = [[P[c]["descricao"], sub_nome(P[c]), R.brl(val(c, ANT)), R.brl(val(c, PER)),
               brl_s(dif)] for dif, c in lista]
        return KeepTogether([Paragraph(titulo, est["bloco"]), Spacer(1, 1.5 * mm),
                             tabela(cab, ls, [70, 30, 27, 27, 28], texto_ate=2)])

    s.append(tab_mov("Maiores altas", altas))
    s.append(Spacer(1, 4 * mm))
    s.append(tab_mov("Maiores quedas", quedas))
    if carne1:
        s.append(Spacer(1, 2 * mm))
        s.append(nota("Lembrete: \"Carne de 1\" vem absorvendo patinho, coxão mole, chã de fora e "
                      "paleta sem osso ao longo do ano (provável registro no código genérico no "
                      "balcão). Altas e quedas desses cortes devem ser lidas juntas."))
    s.append(Spacer(1, 4 * mm))
    cab = ["Produto", "Subseção", "Venda no trimestre"]
    ls = [[P[c]["descricao"], sub_nome(P[c]), R.brl(val(c, PER))] for c in novos]
    s.append(KeepTogether([
        Paragraph(f"Venderam agora e não tinham vendido em {FAIXA_ANT} ({len(novos)})", est["bloco"]),
        Spacer(1, 1.5 * mm),
        tabela(cab, ls, [110, 40, 32], texto_ate=2) if ls else par("Nenhum.")]))
    s.append(Spacer(1, 4 * mm))
    cab = ["Produto", "Subseção", f"Venda em {FAIXA_ANT.replace('/2026', '')}"]
    ls = [[P[c]["descricao"], sub_nome(P[c]), R.brl(val(c, ANT))] for c in sumiram]
    s.append(KeepTogether([
        Paragraph(f"Venderam em {FAIXA_ANT} e não venderam nada agora ({len(sumiram)})",
                  est["bloco"]),
        Spacer(1, 1.5 * mm),
        tabela(cab, ls, [110, 40, 32], texto_ate=2) if ls else par("Nenhum.")]))

    R.construir(destino, s, "Açougue — últimos 3 meses", f"Açougue — {FAIXA}", gerado)


# ── Excel ────────────────────────────────────────────────────────────────────
def gerar_excel(destino):
    wb = Workbook()
    MOEDA, PCT = '"R$" #,##0.00', "0.0%"

    def aba(ws, titulo, cab, linhas, fm, larg):
        ws.append([titulo + " — " + CARIMBO])
        ws.append(cab)
        for c in ws[2]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="EAF0F6")
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for ln in linhas:
            ws.append(ln)
        for col, fmt in fm.items():
            for r in range(3, ws.max_row + 1):
                ws.cell(r, col).number_format = fmt
        for i, w in enumerate(larg, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = f"A2:{get_column_letter(len(cab))}{ws.max_row}"

    ws = wb.active
    ws.title = "Ranking"
    cab = (["#", "Código", "Código de barras", "Descrição", "Subseção"]
           + [rot_mes(m) for m in PER] + ["Total R$", "Qtd", "% do açougue",
                                          f"Total {FAIXA_ANT}", "Variação", "Preço hoje"])
    linhas = []
    for i, c in enumerate(vendidos + sumiram, 1):
        p = P[c]
        linhas.append([i if c in vendidos else None, c, p["codigo_barras"], p["descricao"],
                       sub_nome(p)] + [round(val(c, [m]), 2) for m in PER]
                      + [round(val(c, PER), 2), val(c, PER, "qtd"), val(c, PER) / tot,
                         round(val(c, ANT), 2), var(val(c, ANT), val(c, PER)), p["venda"]])
    n = 6 + len(PER)
    fm = {6 + i: MOEDA for i in range(len(PER))}
    fm.update({n: MOEDA, n + 2: "0.00%", n + 3: MOEDA, n + 4: PCT, n + 5: MOEDA})
    aba(ws, f"Açougue, {FAIXA} (inclui no fim os que só venderam em {FAIXA_ANT})", cab, linhas,
        fm, [5, 9, 15, 42, 20] + [12] * len(PER) + [13, 10, 9, 14, 9, 10])

    ws = wb.create_sheet("Mês a mês")
    cab = ["Mês", "Venda açougue", "Venda por dia", "Venda da loja", "% da loja"] + subs
    linhas = [[rot_mes(m), round(mes_ac[m], 2), round(mes_ac[m] / DIAS_MES[int(m[5:])], 2),
               loja[m], mes_ac[m] / loja[m]] + [round(sub_m[s][m], 2) for s in subs]
              for m in ANT + PER]
    fm = {2: MOEDA, 3: MOEDA, 4: MOEDA, 5: PCT}
    fm.update({6 + i: MOEDA for i in range(len(subs))})
    aba(ws, f"Açougue, {FAIXA_ANT} e {FAIXA}", cab, linhas, fm, [12, 14, 13, 15, 9] + [16] * len(subs))
    wb.save(destino)


if __name__ == "__main__":
    pdf, xls = saida("acougue_3meses.pdf"), saida("acougue_3meses.xlsx")
    gerar_pdf(pdf)
    gerar_excel(xls)
    print(FAIXA, "| total", round(tot, 2), "| anterior", round(tot_ant, 2),
          "| vendidos", len(vendidos), "| novos", len(novos), "| sumiram", len(sumiram))
    print("PDF:", pdf)
    print("Excel:", xls)
