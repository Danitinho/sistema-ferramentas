"""Pneus de moto para Titan/Fan: os mais vendidos nos 3 ultimos meses completos.

Universo: produto cuja descricao (no catalogo ou nas vendas) tem "PNEU" e
"TITAN" ou "FAN" (inclui "TIT/FAN"). Periodo: os 3 ultimos meses completos do
banco de vendas; o mes corrente, importado pela metade, fica de fora.
Comparacao com os 3 meses anteriores.

Saidas em relatorios/saida/: pneus_titan_fan.pdf e pneus_titan_fan.xlsx.
"""
import re
import sys
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from _base import RAIZ, foto_catalogo, ler, saida

sys.path.insert(0, RAIZ)
from scripts import relatorio_pdf as R  # noqa: E402  (so desenha, nao abre banco)
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle  # noqa: E402

MESES_NOMES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
RE_PNEU = re.compile(r"\bPNEU")
RE_MODELO = re.compile(r"TITAN|\bFAN\b")
MEDIDAS_TITAN = ("2.75-18", "80/100-18", "90/90-18", "100/90-18")
MARCAS = [  # (trecho na descricao, marca) — a primeira que casar
    ("RINALD", "Rinaldi"), ("WH-21", "Rinaldi"), ("LEVORIN", "Levorin"), ("VIPAL", "Vipal"),
    ("MAGGION", "Maggion"), ("MAGG", "Maggion"), (" MAG ", "Maggion"), ("RED PANDA", "Maggion"),
    ("PANDA", "Maggion"), (" MA$", "Maggion"), ("PIR", "Pirelli"), ("IRA", "Iratire"),
    ("SERV", "Servis"), ("CHEETAH", "Servis"), ("CRUISER", "Servis"), ("XBRI", "Xbri"),
    ("TECHNIC", "Technic"), ("TIGER", "Technic"), ("COLLI", "Colli"),
]


def rot_mes(m):
    a, n = m.split("-")
    return f"{MESES_NOMES[int(n) - 1]}/{a}"


def medida(desc):
    d = desc.upper().replace(",", ".")
    if re.search(r"2\.?75", d):
        return "2.75-18"
    if re.search(r"100[-/ ]?90", d):
        return "100/90-18"
    if re.search(r"80[-/ ]?100", d):
        return "80/100-14" if re.search(r"(?<!\d)14(?!\d)", d) else "80/100-18"
    if re.search(r"90[-/ ]?90", d):
        return "90/90-19" if re.search(r"90[-/ ]?90[-/X ]?19", d) else "90/90-18"
    if re.search(r"2\.?25", d):
        return "2.25-17"
    return "?"


def posicao(desc, med):
    d = desc.upper()
    if "DIAN" in d:
        return "Dianteiro"
    if "TRAS" in d or d.startswith("PNEU T "):
        return "Traseiro"
    return {"2.75-18": "Dianteiro", "80/100-18": "Dianteiro",
            "90/90-18": "Traseiro", "100/90-18": "Traseiro"}.get(med, "?")


def marca(desc):
    d = desc.upper()
    for trecho, nome in MARCAS:
        if trecho.endswith("$"):
            if d.endswith(trecho[:-1]):
                return nome
        elif trecho in d:
            return nome
    return "Não informada"


# ── dados ────────────────────────────────────────────────────────────────────
relat = {r["mes"]: r for r in ler("vendas", "SELECT mes, periodo, total_geral FROM relatorios")}
meses = sorted(relat)
hoje = datetime.now().strftime("%Y-%m")
cheios = [m for m in meses if m < hoje]
PER, ANT = cheios[-3:], cheios[-6:-3]
PARCIAL = [m for m in meses if m >= hoje]
FAIXA = f"{rot_mes(PER[0])} a {rot_mes(PER[-1])}"
FAIXA_ANT = f"{rot_mes(ANT[0])} a {rot_mes(ANT[-1])}"

cat = {p["codigo_interno"]: p for p in ler(
    "catalogo", "SELECT codigo_interno, codigo_barras, descricao, custo, venda "
                "FROM produtos WHERE UPPER(descricao) LIKE '%PNEU%'")}

V = defaultdict(lambda: defaultdict(lambda: {"qtd": 0.0, "valor": 0.0}))
desc_venda = {}
for r in ler("vendas", "SELECT mes, codigo, codigo_barras, descricao, qtd, valor_total "
                       "FROM vendas WHERE UPPER(descricao) LIKE '%PNEU%' ORDER BY mes"):
    V[r["codigo"]][r["mes"]]["qtd"] += r["qtd"] or 0
    V[r["codigo"]][r["mes"]]["valor"] += r["valor_total"] or 0
    desc_venda[r["codigo"]] = (r["descricao"], r["codigo_barras"])  # o mais recente fica

P = {}
for c in set(cat) | set(desc_venda):
    p = cat.get(c)
    desc = (p["descricao"] if p else desc_venda[c][0]).strip()
    alvo = " ".join({desc.upper(), desc_venda.get(c, ("",))[0].upper()})
    if not (RE_PNEU.search(alvo) and RE_MODELO.search(alvo)):
        continue
    med = medida(desc)
    P[c] = {"codigo": c, "descricao": desc,
            "codigo_barras": p["codigo_barras"] if p else desc_venda[c][1],
            "custo": p["custo"] if p else None, "venda": p["venda"] if p else None,
            "no_catalogo": bool(p), "medida": med, "posicao": posicao(desc, med),
            "marca": marca(desc)}


# A Curva ABC as vezes traz quantidade 0 com valor vendido (ex.: Servis Cheetah,
# R$ 342,98 = 2 x R$ 171,49). Nesses meses a quantidade e estimada pelo preco de
# hoje e marcada com * no relatorio.
ESTIMADO = set()
for c, p in P.items():
    for m, x in V.get(c, {}).items():
        if not x["qtd"] and x["valor"] > 0 and p["venda"]:
            x["qtd"] = max(1, round(x["valor"] / p["venda"]))
            ESTIMADO.add((c, m))


def val(c, ms, campo="valor"):
    return sum(V.get(c, {}).get(m, {}).get(campo, 0) for m in ms)


def margem(p):
    if p["custo"] and p["venda"]:
        return (p["venda"] - p["custo"]) / p["venda"]
    return None


def pct(v, casas=0, sinal=False):
    if v is None:
        return "—"
    t = R.pt(f"{v * 100:.{casas}f}")
    return ("+" if sinal and v > 0 else "") + t + "%"


vendidos = sorted((c for c in P if val(c, PER, "qtd") > 0),
                  key=lambda c: (-val(c, PER, "qtd"), -val(c, PER)))
parados = sorted((c for c in P if c not in vendidos and P[c]["no_catalogo"]),
                 key=lambda c: (-val(c, ANT, "qtd"), P[c]["descricao"]))
und, fat = sum(val(c, PER, "qtd") for c in P), sum(val(c, PER) for c in P)
und_ant, fat_ant = sum(val(c, ANT, "qtd") for c in P), sum(val(c, ANT) for c in P)
mes_und = {m: sum(val(c, [m], "qtd") for c in P) for m in ANT + PER}
mes_pos = {pos: {m: sum(val(c, [m], "qtd") for c in P if P[c]["posicao"] == pos)
                 for m in ANT + PER} for pos in ("Dianteiro", "Traseiro")}
mes_fat = {m: sum(val(c, [m]) for c in P) for m in ANT + PER}


def agrupar(chave):
    g = defaultdict(lambda: {"und": 0.0, "fat": 0.0, "und_ant": 0.0, "n": 0})
    for c, p in P.items():
        k = chave(p)
        g[k]["und"] += val(c, PER, "qtd")
        g[k]["fat"] += val(c, PER)
        g[k]["und_ant"] += val(c, ANT, "qtd")
        g[k]["n"] += 1 if val(c, PER, "qtd") > 0 else 0
    return sorted(((k, v) for k, v in g.items() if v["und"] or v["und_ant"]),
                  key=lambda t: (-t[1]["und"], -t[1]["fat"]))


por_pos = agrupar(lambda p: f'{p["posicao"]} {p["medida"]}')
por_marca = agrupar(lambda p: p["marca"])

# mesma medida da Titan/Fan, mas sem "Titan"/"Fan" na descricao (ficam fora do ranking)
mesma_medida = []
for c in set(cat) | set(desc_venda):
    if c in P:
        continue
    desc = (cat[c]["descricao"] if c in cat else desc_venda[c][0]).strip()
    if not RE_PNEU.search(desc.upper()) or "CAR" in desc.upper().split()[1:2]:
        continue
    med = medida(desc)
    if med in MEDIDAS_TITAN and val(c, PER, "qtd") > 0:
        mesma_medida.append((c, desc, med, val(c, PER, "qtd"), val(c, PER)))
mesma_medida.sort(key=lambda t: -t[3])

gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
fc = foto_catalogo()
foto = "/".join(fc[:10].split("-")[::-1]) if fc else "?"
parcial_txt = (f" {rot_mes(PARCIAL[0])} está importado só pelo começo e ficou de fora."
               if PARCIAL else "")
CARIMBO = (f"Gerado em {gerado}. Vendas: Curva ABC importada no sistema ({FAIXA}).{parcial_txt} "
           f"Preço e custo de hoje: catálogo do ERP de {foto}.")


# ── PDF ──────────────────────────────────────────────────────────────────────
def gerar_pdf(destino):
    R.verificar()
    f = R.registrar_fontes()
    est = R.estilos(f)
    s = []

    def par(t):
        return Paragraph(t, est["td"])

    def nota(t):
        return Paragraph(t, est["nota"])

    def tabela(cab, linhas, larg, texto_ate=1, total_linha=None):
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
        if total_linha:
            e += [("FONTNAME", (0, -1), (-1, -1), f["b"]),
                  ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(R.NAVY_2)),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor(R.NAVY))]
        t.setStyle(TableStyle(e))
        return t

    v_und = (und - und_ant) / und_ant if und_ant else None
    dian = sum(v["und"] for k, v in por_pos if k.startswith("Dianteiro"))
    tras = sum(v["und"] for k, v in por_pos if k.startswith("Traseiro"))
    s += R.cabecalho_documento("Pneus de moto Titan/Fan — mais vendidos",
                               f"{FAIXA}, comparado com {FAIXA_ANT}", CARIMBO, est)
    s.append(Spacer(1, 4 * mm))
    s.append(R.cartoes_kpi([
        (R.num(und), "Pneus vendidos", f"média de {R.num(und / 3, 1)} por mês", R.NAVY),
        (R.brl(fat), "Faturamento", f"preço médio {R.brl(fat / und if und else 0)}", R.NAVY),
        (pct(v_und, sinal=True), f"Unidades contra {FAIXA_ANT}",
         f"{FAIXA_ANT}: {R.num(und_ant)} pneus",
         R.VERDE if (v_und or 0) >= 0 else R.VERM),
        (f"{R.num(dian)} × {R.num(tras)}", "Dianteiro × traseiro",
         f"{len(vendidos)} modelos venderam", R.NAVY),
    ], est))
    s.append(Spacer(1, 5 * mm))

    D, T = mes_pos["Dianteiro"], mes_pos["Traseiro"]
    cab = ["Mês", "Dianteiros", "Traseiros", "Pneus", "Faturamento", "Preço médio"]
    linhas = [[rot_mes(m), R.num(D[m]), R.num(T[m]), R.num(mes_und[m]), R.brl(mes_fat[m]),
               R.brl(mes_fat[m] / mes_und[m]) if mes_und[m] else "—"] for m in ANT + PER]
    tl = [f"Total {FAIXA}", R.num(sum(D[m] for m in PER)), R.num(sum(T[m] for m in PER)),
          R.num(und), R.brl(fat), R.brl(fat / und if und else 0)]
    s.append(KeepTogether([Paragraph("Mês a mês", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(cab, linhas, [44, 24, 24, 22, 34, 34], total_linha=tl)]))
    s.append(Spacer(1, 1.5 * mm))
    s.append(nota(f"Os três primeiros meses ({FAIXA_ANT}) aparecem para comparação; o total "
                  f"é só de {FAIXA}."))
    s.append(Spacer(1, 5 * mm))

    cab = ["Posição e medida", "Modelos que venderam", "Pneus", "Faturamento", FAIXA_ANT[:3] + "–"
           + FAIXA_ANT.split(" a ")[1][:3] + " (pneus)"]
    linhas = [[k, str(v["n"]), R.num(v["und"]), R.brl(v["fat"]), R.num(v["und_ant"])]
              for k, v in por_pos]
    s.append(KeepTogether([Paragraph("Por posição e medida", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(cab, linhas, [56, 32, 24, 34, 36])]))
    s.append(Spacer(1, 5 * mm))
    linhas = [[k, str(v["n"]), R.num(v["und"]), R.brl(v["fat"]), R.num(v["und_ant"])]
              for k, v in por_marca]
    s.append(KeepTogether([Paragraph("Por marca", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(["Marca"] + cab[1:], linhas, [56, 32, 24, 34, 36])]))
    s.append(Spacer(1, 1.5 * mm))
    s.append(nota("Posição, medida e marca foram lidas da descrição do produto (ex.: \"TRAS\", "
                  "\"90/90-18\", \"RINALDI\"). Sem posição escrita, vale a medida: 2.75-18 e "
                  "80/100-18 são dianteiros; 90/90-18 e 100/90-18, traseiros."))

    s += [PageBreak(), R.barra_secao(f"Ranking por unidades — {FAIXA}", est), Spacer(1, 3 * mm)]
    cab = (["#", "Produto", "Pos."] + [rot_mes(m)[:3] for m in PER]
           + ["Pneus", "Faturamento", "Preço hoje", "Margem", "Ant."])
    linhas = []
    for i, c in enumerate(vendidos, 1):
        p = P[c]
        linhas.append([str(i), p["descricao"], p["posicao"][:4] + "."]
                      + [(R.num(val(c, [m], "qtd")) + ("*" if (c, m) in ESTIMADO else ""))
                         if val(c, [m], "qtd") else "—" for m in PER]
                      + [R.num(val(c, PER, "qtd")) + ("*" if any((c, m) in ESTIMADO for m in PER)
                                                       else ""), R.brl(val(c, PER)),
                         R.brl(p["venda"]) if p["venda"] else "—", pct(margem(p)),
                         R.num(val(c, ANT, "qtd")) if val(c, ANT, "qtd") else "—"])
    s.append(tabela(cab, linhas, [6, 58, 10, 9, 9, 9, 12, 22, 18, 15, 14], texto_ate=3,
                    total_linha=["", "Total", ""] + [R.num(mes_und[m]) for m in PER]
                    + [R.num(und), R.brl(fat), "", "", R.num(und_ant)]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota(f"Meses em unidades. Faturamento = valor vendido no período (Curva ABC). Preço "
                  f"hoje e margem sobre a venda vêm do catálogo de {foto}. \"Ant.\" = pneus "
                  f"vendidos em {FAIXA_ANT}. Desempate por faturamento."
                  + (" * = a Curva ABC trouxe quantidade 0 com valor vendido; a quantidade foi "
                     "estimada dividindo o valor pelo preço de hoje." if ESTIMADO else "")))

    if parados:
        s.append(Spacer(1, 5 * mm))
        cab = ["Produto", "Pos.", "Preço hoje", "Custo", f"Pneus em {FAIXA_ANT}"]
        ls = [[P[c]["descricao"], P[c]["posicao"][:4] + ".",
               R.brl(P[c]["venda"]) if P[c]["venda"] else "sem preço",
               R.brl(P[c]["custo"]) if P[c]["custo"] else "—",
               R.num(val(c, ANT, "qtd")) if val(c, ANT, "qtd") else "—"] for c in parados]
        s.append(Paragraph(f"No catálogo e sem venda em {FAIXA} ({len(parados)})", est["bloco"]))
        s.append(Spacer(1, 1.5 * mm))
        s.append(tabela(cab, ls, [92, 12, 24, 22, 32], texto_ate=2))
        s.append(Spacer(1, 2 * mm))
        s.append(nota("O catálogo não diz se há estoque: parte destes pode ser cadastro antigo, "
                      "sem mercadoria na loja."))

    if mesma_medida:
        s.append(Spacer(1, 5 * mm))
        cab = ["Produto", "Medida", "Pneus", "Faturamento"]
        ls = [[d, med, R.num(q), R.brl(v)] for _c, d, med, q, v in mesma_medida]
        s.append(KeepTogether([
            Paragraph("Fora do relatório: mesma medida da Titan/Fan, sem \"Titan\" ou \"Fan\" "
                      "no nome", est["bloco"]), Spacer(1, 1.5 * mm),
            tabela(cab, ls, [110, 24, 18, 30], texto_ate=2), Spacer(1, 2 * mm),
            nota("Vendidos no mesmo período. Podem servir na Titan/Fan, mas a busca foi pelos "
                 "termos do nome, como pedido; não entraram nos totais acima.")]))

    R.construir(destino, s, "Pneus Titan/Fan", f"Pneus Titan/Fan — {FAIXA}", gerado)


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
    cab = (["#", "Código", "Código de barras", "Descrição", "Posição", "Medida", "Marca"]
           + [f"{rot_mes(m)} (pneus)" for m in PER]
           + ["Pneus", "Faturamento", f"Pneus {FAIXA_ANT}", "Preço hoje", "Custo hoje",
              "Margem s/ venda", "Observação"])
    linhas = []
    for i, c in enumerate(vendidos + parados, 1):
        p = P[c]
        linhas.append([i if c in vendidos else None, c, p["codigo_barras"], p["descricao"],
                       p["posicao"], p["medida"], p["marca"]]
                      + [val(c, [m], "qtd") for m in PER]
                      + [val(c, PER, "qtd"), round(val(c, PER), 2), val(c, ANT, "qtd"),
                         p["venda"], p["custo"], margem(p),
                         "qtd estimada pelo preço em " + ", ".join(rot_mes(m) for m in PER + ANT
                                                                   if (c, m) in ESTIMADO)
                         if any((c, m) in ESTIMADO for m in PER + ANT) else None])
    n = 8 + len(PER)
    aba(ws, f"Pneus Titan/Fan, {FAIXA} (no fim, os sem venda no período)", cab, linhas,
        {n + 1: MOEDA, n + 3: MOEDA, n + 4: MOEDA, n + 5: PCT},
        [5, 9, 15, 52, 11, 11, 12] + [11] * len(PER) + [8, 13, 12, 11, 11, 10, 30])

    ws = wb.create_sheet("Mês a mês")
    aba(ws, "Pneus Titan/Fan por mês",
        ["Mês", "Dianteiros", "Traseiros", "Pneus", "Faturamento"],
        [[rot_mes(m), mes_pos["Dianteiro"][m], mes_pos["Traseiro"][m], mes_und[m],
          round(mes_fat[m], 2)] for m in ANT + PER],
        {5: MOEDA}, [12, 11, 11, 10, 14])

    ws = wb.create_sheet("Mesma medida")
    aba(ws, f"Mesma medida, sem Titan/Fan no nome, {FAIXA}",
        ["Código", "Descrição", "Medida", "Pneus", "Faturamento"],
        [[c, d, med, q, round(v, 2)] for c, d, med, q, v in mesma_medida],
        {5: MOEDA}, [9, 52, 11, 8, 13])
    wb.save(destino)


if __name__ == "__main__":
    pdf, xls = saida("pneus_titan_fan.pdf"), saida("pneus_titan_fan.xlsx")
    gerar_pdf(pdf)
    gerar_excel(xls)
    print(FAIXA, "| pneus", und, "| R$", round(fat, 2), "| anterior", und_ant,
          "| produtos", len(P), "| venderam", len(vendidos), "| parados", len(parados))
    for i, c in enumerate(vendidos, 1):
        print(i, P[c]["descricao"], "|", P[c]["posicao"], P[c]["medida"], P[c]["marca"],
              "|", [val(c, [m], "qtd") for m in PER], val(c, PER, "qtd"), round(val(c, PER), 2))
    print("mesma medida:", [(d, q) for _c, d, _m, q, _v in mesma_medida])
    print("PDF:", pdf)
    print("Excel:", xls)
