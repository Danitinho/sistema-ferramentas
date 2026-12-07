"""Vendas do acougue nos DOIS ULTIMOS MESES FECHADOS, separando granel de empacotado.

Os meses saem dos dados a cada execucao (pedido do usuario, 07/12/2026): mes
fechado = anterior ao mes corrente e nao parcial (_acougue_dados.montar).
Rodado em dez/2026 -> out e nov/2026; em jan/2027 -> nov e dez/2026. Mesmo
relatorio de 2026-11-06_acougue_set_out.py; rotulos, dias do mes e notas saem
dos proprios meses.

Granel = codigo de barras de 4 digitos (codigo de balanca/PLU), regra do
usuario, sem excecao (ovos de 4 digitos tambem). O resto e empacotado. As listas
de produtos vendidos saem separadas: granel primeiro, depois empacotado. Saidas em relatorios/saida/: acougue_<mes1>_<mes2>.pdf
e .xlsx (ex.: acougue_out_nov). Mesmo universo do relatorio do acougue
(_acougue_dados.classificar).
"""
import calendar
import sys
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from _acougue_dados import DEP_PERECIVEIS, SEC_ACOUGUE, montar, rot_mes
from _base import RAIZ, nome_sub, saida

sys.path.insert(0, RAIZ)
from scripts import relatorio_pdf as R  # noqa: E402  (so desenha, nao abre banco)
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, Paragraph, Spacer, Table,  # noqa: E402
                                TableStyle)

GRANEL, EMPAC = "Granel", "Empacotado"

d = montar()
# fechado = antes do mês corrente E não parcial (montar já tira o último se a
# venda dele está muito abaixo da média, ex.: sincronização atrasada)
FECHADOS = [m for m in d["meses_cheios"] if m < datetime.now().strftime("%Y-%m")]
if len(FECHADOS) < 2:
    sys.exit("menos de dois meses fechados no banco de vendas")
MESES = FECHADOS[-2:]
M1, M2 = MESES
P, V, RELAT = d["prods"], d["vendas"], d["relat"]
gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
FAIXA = f"{rot_mes(M1)} e {rot_mes(M2)}"
NOMES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]
N1, N2 = (NOMES[int(m[5:]) - 1] for m in MESES)          # "outubro", "novembro"
D1, D2 = (calendar.monthrange(int(m[:4]), int(m[5:]))[1] for m in MESES)  # dias de cada mês
C1, C2 = (rot_mes(m)[:3] for m in MESES)                  # "out", "nov"
VS = f"{C2.capitalize()} × {C1}"                          # "Nov × out"


def tipo(p):
    """Código de barras de 4 dígitos = granel (pedido do usuário, 07/11/2026:
    todos, inclusive os ovos de código de balança)."""
    return GRANEL if len((p["codigo_barras"] or "").strip()) == 4 else EMPAC


def sub_nome(p):
    return nome_sub(p["sub_ef"]) or "Sem subseção definida"


BOVINO, FRANGO, SUINO, EMBUT, OUTROS = "Bovino", "Frango", "Suíno", "Embutidos", "Ovos e outros"
GRUPOS = (BOVINO, FRANGO, SUINO, EMBUT, OUTROS)
GRUPO_DA_SUB = {"22": BOVINO, "242": FRANGO, "23": SUINO, "243": EMBUT}
CORTE_BOVINO = ("BOVIN", " BV ", "CHAMBARI", "PALETA SEM OSSO", "CARNE SOL", "COSTELA GAUCHA")


def grupo(p):
    """Grupo pela subseção, com as correções que a descrição deixa óbvias: a
    classificação do lote tem erros (paleta bovina em Suínos, picanha suína em
    Aves) e o açougue antigo ainda tem cortes sem subseção (chambari)."""
    desc = f" {(p['descricao'] or '').upper()} "
    g = GRUPO_DA_SUB.get(p["sub_ef"] or "", OUTROS)
    if g == SUINO and "BOVIN" in desc:
        return BOVINO
    if g == FRANGO and "SUIN" in desc:
        return SUINO
    if g == EMBUT and desc.startswith(" LINGUA "):
        return BOVINO
    if not p["sub_ef"] and any(k in desc for k in CORTE_BOVINO):
        return BOVINO
    return g


def val(c, meses=MESES, campo="valor"):
    return sum(V.get(c, {}).get(m, {}).get(campo, 0) for m in meses)


def pct(v, casas=1, sinal=False):
    if v is None:
        return "-"
    t = R.pt(f"{v * 100:.{casas}f}")
    if t.lstrip("-0,") == "":
        t = t.lstrip("-")
    return ("+" if sinal and v > 0 else "") + t + "%"


def var(a, b):
    return (b - a) / a if a else None


def brl_s(v):
    return ("+" if v > 0 else "−" if v < 0 else "") + R.brl(abs(v))


# Cadastrados no açougue antigo por engano, fora do relatório (pedido do usuário, 07/11/2026)
FORA = {"126725": "KIT 10 PORCAS E ARRUELAS (peça de metal)"}
acoug = {c: p for c, p in P.items()
         if p["dep_ef"] == DEP_PERECIVEIS and p["sec_ef"] == SEC_ACOUGUE and c not in FORA}
vendidos = {t: sorted((c for c, p in acoug.items() if tipo(p) == t and val(c) > 0),
                      key=lambda c: -val(c)) for t in (GRANEL, EMPAC)}
por = {t: {m: sum(val(c, [m]) for c in vendidos[t]) for m in MESES} for t in vendidos}
tot_m = {m: por[GRANEL][m] + por[EMPAC][m] for m in MESES}
tot = sum(tot_m.values())
tot_t = {t: sum(por[t].values()) for t in por}
loja = {m: RELAT[m]["total_geral"] for m in MESES}

sub_t = defaultdict(lambda: defaultdict(float))       # (sub, tipo) -> mes -> valor
for t, cods in vendidos.items():
    for c in cods:
        for m in MESES:
            sub_t[(sub_nome(P[c]), t)][m] += val(c, [m])
subs = sorted({s for s, _ in sub_t}, key=lambda s: -sum(sum(sub_t[(s, t)].values())
                                                        for t in (GRANEL, EMPAC)))


def movimentos(t):
    ms = sorted(((val(c, [M2]) - val(c, [M1]), c) for c in vendidos[t]), key=lambda x: x[0])
    return [x for x in reversed(ms) if x[0] > 0][:10], [x for x in ms if x[0] < 0][:10]


so_um = {t: [c for c in vendidos[t] if not (val(c, [M1]) and val(c, [M2]))] for t in vendidos}
por_grupo = {g: sorted((c for t in vendidos for c in vendidos[t] if grupo(P[c]) == g),
                       key=lambda c: (-val(c, campo="qtd"), -val(c))) for g in GRUPOS}  # quantidade; empate pelo R$
listas = {(t, g): [c for c in por_grupo[g] if tipo(P[c]) == t]   # mesma ordem, separado por tipo
         for t in (GRANEL, EMPAC) for g in GRUPOS}
mudou_grupo = sorted((c for g in GRUPOS for c in por_grupo[g]
                      if GRUPO_DA_SUB.get(P[c]["sub_ef"] or "", OUTROS) != g), key=lambda c: -val(c))

# série mensal do ano (meses cheios) para o gráfico do fim
ANO = FECHADOS[-12:]   # até 12 meses fechados (as vendas começam em jan/2026)
FORA_GRAF = [m for m in d["meses"] if m > M2]   # mês corrente/parcial, fora do gráfico
# notas que dependem do que vendeu no período
BOV_EM_SUINOS = [c for t in vendidos for c in vendidos[t]
                 if P[c]["sub_ef"] == "23" and "BOVIN" in (P[c]["descricao"] or "").upper()]
PEIXE = ("PEIXE", "TILAP", "SARDINHA", "MERLUZA", "PESCADA", "SALMAO", "CAMARAO", "BACALHAU",
         "PANGA", "CACAO")
PEIXES = [c for c in por_grupo[FRANGO] if any(k in (P[c]["descricao"] or "").upper() for k in PEIXE)]
serie = {t: {m: sum(val(c, [m]) for c, p in acoug.items() if tipo(p) == t) for m in ANO}
         for t in (GRANEL, EMPAC)}
foto = "/".join(d["foto_catalogo"][:10].split("-")[::-1])
CARIMBO = (f"Gerado em {gerado}. Vendas: banco de vendas do sistema, lido do ERP. Produtos e subseções: "
           f"catálogo do ERP de {foto} + destinos do lote de reclassificação. Granel = código "
           "de barras de 4 dígitos (código de balança); empacotado = os demais. Fora do "
           "relatório, por estarem no açougue por erro de cadastro: "
           + ", ".join(f"{d} (cód. {c})" for c, d in FORA.items()) + ".")


class GraficoMeses(Flowable):
    """Barras verticais, um mês por barra, escala própria (um eixo só). Os meses
    do relatório na cor cheia, os demais num tom claro da mesma cor; valor escrito
    só nos meses destacados e no maior do ano."""

    def __init__(self, titulo, valores, cor, cor_clara, destaque, fontes, largura, altura=62 * mm):
        super().__init__()
        self.titulo, self.valores, self.cor, self.cor_clara = titulo, valores, cor, cor_clara
        self.destaque, self.f, self.largura, self.altura = destaque, fontes, largura, altura

    def wrap(self, *_):
        return self.largura, self.altura

    def draw(self):
        c, f = self.canv, self.f
        meses = list(self.valores)
        maximo = max(self.valores.values()) or 1
        passo = 10 ** len(str(int(maximo))) / 10
        for p in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):           # topo "redondo" da escala
            if passo * p >= maximo:
                topo = passo * p
                break
        x0, y0 = 16 * mm, 9 * mm
        larg, alt = self.largura - x0, self.altura - y0 - 9 * mm
        c.setFont(f["b"], 9)
        c.setFillColor(colors.HexColor(R.INK))
        c.drawString(0, self.altura - 4 * mm, self.titulo)
        # grade recessiva + rótulos do eixo
        c.setFont(f["n"], 6.8)
        div = 4 if (topo / 4) % (passo / 2) == 0 else 5   # marcas em valores redondos
        for i in range(div + 1):
            v = topo * i / div
            y = y0 + alt * i / div
            c.setStrokeColor(colors.HexColor(R.LINHA))
            c.setLineWidth(0.4 if i else 0.8)
            c.line(x0, y, self.largura, y)
            c.setFillColor(colors.HexColor(R.MUTED))
            c.drawRightString(x0 - 2 * mm, y - 2, "R$ " + R.pt(f"{v / 1000:,.0f}") + " mil")
        slot = larg / len(meses)
        bw = slot * 0.62
        maior = max(meses, key=self.valores.get)
        for i, m in enumerate(meses):
            v = self.valores[m]
            h = alt * v / topo
            x = x0 + i * slot + (slot - bw) / 2
            forte = m in self.destaque
            c.setFillColor(colors.HexColor(self.cor if forte else self.cor_clara))
            r = min(1.4 * mm, h / 2)
            c.roundRect(x, y0, bw, h, r, stroke=0, fill=1)
            if h > r:                            # base reta, só o topo arredondado
                c.rect(x, y0, bw, min(h, r), stroke=0, fill=1)
            c.setFillColor(colors.HexColor(R.INK if forte else R.MUTED))
            c.setFont(f["b"] if forte else f["n"], 7.2)
            c.drawCentredString(x + bw / 2, y0 - 4 * mm, rot_mes(m)[:3])
            if forte or m == maior:
                c.setFont(f["b"] if forte else f["n"], 6.8)
                c.setFillColor(colors.HexColor(R.INK if forte else R.MUTED))
                c.drawCentredString(x + bw / 2, y0 + h + 1.5 * mm,
                                    R.pt(f"{v / 1000:,.1f}") + " mil")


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

    def tabela(cab, linhas, larg, texto_ate=1, total_linha=None, negrito=()):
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
        for lin in negrito:
            e += [("FONTNAME", (0, lin), (-1, lin), f["b"]),
                  ("LINEABOVE", (0, lin), (-1, lin), 0.6, colors.HexColor(R.NAVY))]
        if total_linha:
            e += [("FONTNAME", (0, -1), (-1, -1), f["b"]),
                  ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(R.NAVY_2)),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor(R.NAVY))]
        t.setStyle(TableStyle(e))
        return t

    # capa
    s += R.cabecalho_documento(f"Açougue — vendas de {N1} e {N2}",
                               f"{FAIXA}, granel e empacotado separados", CARIMBO, est)
    s.append(Spacer(1, 4 * mm))
    v_out = var(tot_m[M1], tot_m[M2])
    def mil(v):
        return "R$ " + R.pt(f"{v / 1000:,.1f}") + " mil"

    def abre(m):
        return (f"{R.brl(tot_m[m])} · granel {mil(por[GRANEL][m])}, "
                f"empacotado {mil(por[EMPAC][m])}")

    s.append(R.cartoes_kpi([
        (mil(tot_m[M1]), f"Total de {rot_mes(M1)}", abre(M1), R.NAVY),
        (mil(tot_m[M2]), f"Total de {rot_mes(M2)}", abre(M2), R.NAVY),
        (mil(tot), "Soma dos dois meses",
         f"{R.brl(tot)} · {pct(tot / sum(loja.values()))} da venda da loja", R.NAVY),
        (pct(v_out, sinal=True), f"{N2.capitalize()} contra {N1}",
         f"por dia: {pct(var(tot_m[M1] / D1, tot_m[M2] / D2), sinal=True)}",
         R.VERDE if v_out >= 0 else R.VERM),
    ], est, altura=30 * mm))
    s.append(Spacer(1, 2 * mm))
    s.append(R.cartoes_kpi([
        (pct(tot_t[GRANEL] / tot, 0), "Granel nos dois meses",
         f"{len(vendidos[GRANEL])} produtos, {R.brl(tot_t[GRANEL])}", R.NAVY),
        (pct(tot_t[EMPAC] / tot, 0), "Empacotado nos dois meses",
         f"{len(vendidos[EMPAC])} produtos, {R.brl(tot_t[EMPAC])}", R.AMBAR),
    ], est, altura=20 * mm))
    s.append(Spacer(1, 5 * mm))

    cab = ["", rot_mes(M1), rot_mes(M2), VS, "Total", "% do açougue"]
    linhas = []
    for t in (GRANEL, EMPAC):
        linhas.append([t, R.brl(por[t][M1]), R.brl(por[t][M2]),
                       pct(var(por[t][M1], por[t][M2]), sinal=True), R.brl(tot_t[t]),
                       pct(tot_t[t] / tot)])
    linhas.append(["Açougue", R.brl(tot_m[M1]), R.brl(tot_m[M2]), pct(v_out, sinal=True),
                   R.brl(tot), "100%"])
    linhas.append(["Venda por dia", R.brl(tot_m[M1] / D1), R.brl(tot_m[M2] / D2),
                   pct(var(tot_m[M1] / D1, tot_m[M2] / D2), sinal=True), "", ""])
    linhas.append(["% da loja", pct(tot_m[M1] / loja[M1]), pct(tot_m[M2] / loja[M2]), "",
                   pct(tot / sum(loja.values())), ""])
    s.append(Paragraph("Mês a mês", est["bloco"]))
    s.append(Spacer(1, 1.5 * mm))
    s.append(tabela(cab, linhas, [36, 30, 30, 24, 34, 28], negrito=(3,)))
    s.append(Spacer(1, 2 * mm))
    s.append(nota((f"{N1.capitalize()} tem {D1} dias e {N2} {D2}: a \"venda por dia\" desconta essa "
                   "diferença. " if D1 != D2 else f"Os dois meses têm {D1} dias. ")
                  + "Todo código de 4 dígitos (balança) conta como granel, "
                  "inclusive os ovos (cartela 6001, meia cartela 6002...)."))
    s.append(Spacer(1, 5 * mm))

    cab = ["Subseção", f"Granel {rot_mes(M1)[:3]}", f"Granel {rot_mes(M2)[:3]}",
           f"Empac. {rot_mes(M1)[:3]}", f"Empac. {rot_mes(M2)[:3]}", "Total", "% granel"]
    linhas = []
    for sb in subs:
        g = sub_t[(sb, GRANEL)]
        e_ = sub_t[(sb, EMPAC)]
        t_ = sum(g.values()) + sum(e_.values())
        linhas.append([sb] + [R.brl(g[m]) if g[m] else "—" for m in MESES]
                      + [R.brl(e_[m]) if e_[m] else "—" for m in MESES]
                      + [R.brl(t_), pct(sum(g.values()) / t_, 0)])
    tl = (["Açougue"] + [R.brl(por[GRANEL][m]) for m in MESES] + [R.brl(por[EMPAC][m]) for m in MESES]
          + [R.brl(tot), pct(tot_t[GRANEL] / tot, 0)])
    s.append(KeepTogether([Paragraph("Por subseção", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(cab, linhas, [34, 25, 25, 23, 23, 30, 22], total_linha=tl)]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota((f"Suínos inclui {', '.join(chr(34) + P[c]['descricao'].capitalize() + chr(34) for c in BOV_EM_SUINOS)}, "
                   "com destino Suínos no lote de reclassificação. " if BOV_EM_SUINOS else "")
                  + "\"Sem subseção definida\" = açougue antigo ainda sem destino."))

    # rankings por grupo
    cab = ["Grupo", rot_mes(M1), rot_mes(M2), VS, "Total", "% do açougue", "Produtos"]
    linhas = []
    for g in GRUPOS:
        a, b = sum(val(c, [M1]) for c in por_grupo[g]), sum(val(c, [M2]) for c in por_grupo[g])
        linhas.append([g, R.brl(a), R.brl(b), pct(var(a, b), sinal=True), R.brl(a + b),
                       pct((a + b) / tot), str(len(por_grupo[g]))])
    s += [Spacer(1, 6 * mm), CondPageBreak(45 * mm), R.barra_secao(f"Mais vendidos por grupo — {FAIXA}", est), Spacer(1, 3 * mm),
          tabela(cab, linhas, [32, 28, 28, 22, 30, 24, 18],
                 total_linha=["Açougue", R.brl(tot_m[M1]), R.brl(tot_m[M2]),
                              pct(var(tot_m[M1], tot_m[M2]), sinal=True), R.brl(tot), "100%",
                              str(sum(len(v) for v in por_grupo.values()))]),
          Spacer(1, 2 * mm),
          nota("Grupo pela subseção, com correções pela descrição: "
               + "; ".join(f"{P[c]['descricao'].title()} ({sub_nome(P[c])} → {grupo(P[c])})"
                           for c in mudou_grupo)
               + ". Frango = subseção Aves e Peixes ("
               + (f"inclui {len(PEIXES)} peixe(s): " + ", ".join(P[c]["descricao"].title() for c in PEIXES)
                  if PEIXES else "nenhum peixe vendeu no período") + "). "
               "As listas saem separadas: primeiro todo o granel (kg), depois todo o "
               "empacotado (unidade/pacote), cada grupo do mais ao menos vendido em quantidade.")]
    for t in (GRANEL, EMPAC):
        s += [Spacer(1, 6 * mm), CondPageBreak(60 * mm),
              R.barra_secao(f"{t} — produtos vendidos em {FAIXA}", est), Spacer(1, 1 * mm),
              nota(f"{len(vendidos[t])} produtos, {R.brl(tot_t[t])}. "
                   + ("Granel = código de barras de 4 dígitos (balança); quantidade em kg (ovos: cartela/unidade)."
                      if t == GRANEL else
                      "Empacotado = os demais códigos; quantidade em unidade/pacote "
                      "(um pacote de 1 kg conta 1)."))]
        for g in GRUPOS:
            cods = listas[(t, g)]
            if not cods:
                continue
            tg = sum(val(c) for c in cods)
            em_kg = t == GRANEL and g != OUTROS          # ovo de balança vende por cartela/unidade
            cab = ["#", "Produto", "Código", f"{rot_mes(M1)[:3]} (R$)", f"{rot_mes(M2)[:3]} (R$)",
                   "Total (R$)", "Qtd (kg)" if em_kg else "Qtd (un)", "% do grupo",
                   VS]
            n = lambda v: R.pt(f"{v:,.2f}")  # noqa: E731  (o R$ fica no cabeçalho)
            linhas = []
            for i, c in enumerate(cods, 1):
                p = P[c]
                a, b = val(c, [M1]), val(c, [M2])
                linhas.append([str(i), p["descricao"], p["codigo_barras"]]
                              + [n(x) if x else "—" for x in (a, b)]
                              + [n(a + b), R.num(val(c, campo="qtd")), pct((a + b) / tg),
                                 pct(var(a, b), 0, sinal=True) if a and b else
                                 (f"só {C1}" if a else f"só {C2}")])
            tl = ["", f"Total {g.lower()} ({t.lower()})", "",
                  n(sum(val(c, [M1]) for c in cods)), n(sum(val(c, [M2]) for c in cods)),
                  n(tg), R.num(sum(val(c, campo="qtd") for c in cods)) if em_kg else "",
                  "100%", ""]
            s += [Spacer(1, 5 * mm), CondPageBreak(45 * mm),
                  Paragraph(f"{g} — {t.lower()} ({len(cods)} produtos)", est["bloco"]),
                  Spacer(1, 1.5 * mm),
                  tabela(cab, linhas, [6, 57, 25, 18, 18, 19, 13, 13, 13], texto_ate=3,
                         total_linha=tl),
                  Spacer(1, 1 * mm),
                  nota("Do maior para o menor em quantidade. % do grupo = parte de cada produto "
                       f"na venda em R$ do {g.lower()} {t.lower()}.")]

    # o que mudou
    s += [Spacer(1, 6 * mm), CondPageBreak(45 * mm), R.barra_secao(f"O que mudou de {rot_mes(M1)} para {rot_mes(M2)}", est),
          Spacer(1, 3 * mm)]
    for t in (GRANEL, EMPAC):
        altas, quedas = movimentos(t)
        for titulo, lista in ((f"{t}: maiores altas", altas), (f"{t}: maiores quedas", quedas)):
            cab = ["Produto", "Subseção", rot_mes(M1), rot_mes(M2), "Diferença"]
            ls = [[P[c]["descricao"], sub_nome(P[c]), R.brl(val(c, [M1])), R.brl(val(c, [M2])),
                   brl_s(dif)] for dif, c in lista]
            s.append(KeepTogether([Paragraph(titulo, est["bloco"]), Spacer(1, 1.5 * mm),
                                   tabela(cab, ls, [72, 32, 26, 26, 26], texto_ate=2)
                                   if ls else par("Nenhum.")]))
            s.append(Spacer(1, 4 * mm))
    s.append(nota("\"Carne de 1\" (granel) vem absorvendo patinho, coxão mole, chã de fora e paleta "
                  "sem osso ao longo do ano — provável registro no código genérico no balcão. "
                  "Altas e quedas desses cortes devem ser lidas juntas."))

    s += [Spacer(1, 6 * mm), CondPageBreak(160 * mm), R.barra_secao(f"Venda por mês — {rot_mes(ANO[0])} a {rot_mes(ANO[-1])}", est),
          Spacer(1, 4 * mm)]
    for t, cor, clara in ((GRANEL, R.NAVY, "#B7C4D4"), (EMPAC, R.AMBAR, "#E2CFA8")):
        s.append(GraficoMeses(f"{t} — {len(vendidos[t])} produtos venderam em {FAIXA}",
                              serie[t], cor, clara, MESES, f, R.UTIL))
        s.append(Spacer(1, 6 * mm))
    vg = var(sum(serie[GRANEL][m] for m in ANO[:3]), sum(serie[GRANEL][m] for m in ANO[-3:]))
    ve = var(sum(serie[EMPAC][m] for m in ANO[:3]), sum(serie[EMPAC][m] for m in ANO[-3:]))
    s.append(par(f"Comparando {rot_mes(ANO[0])[:3]}–{rot_mes(ANO[2])[:3]} com "
                 f"{rot_mes(ANO[-3])[:3]}–{rot_mes(ANO[-1])[:3]}: granel {pct(vg, 0, sinal=True)}, "
                 f"empacotado {pct(ve, 0, sinal=True)}."))
    s.append(Spacer(1, 2 * mm))
    s.append(nota("Cada gráfico tem a sua escala: o empacotado é cerca de "
                  f"{pct(tot_t[EMPAC] / tot, 0)} do açougue e, na escala do granel, as barras "
                  "dele ficariam achatadas. Em destaque, os meses deste "
                  "relatório. "
                  + (f"{', '.join(rot_mes(m).capitalize() for m in FORA_GRAF)} fica de fora por "
                     "estar incompleto. " if FORA_GRAF else "")
                  + "Produtos e tipo "
                  "(granel/empacotado) são os de hoje, aplicados a todos os meses."))
    R.construir(destino, s, f"Açougue — {N1} e {N2}", f"Açougue — {FAIXA}", gerado)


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
    ws.title = "Produtos"
    cab = ["Tipo", "Grupo", "#", "Código", "Código de barras", "Descrição", "Subseção", rot_mes(M1),
           rot_mes(M2), "Total R$", "Qtd", "% do tipo", "% do açougue", VS, "Preço hoje"]
    linhas = []
    for (t, g), cods in listas.items():
        for i, c in enumerate(cods, 1):
            p = P[c]
            a, b = val(c, [M1]), val(c, [M2])
            linhas.append([t, g, i, c, p["codigo_barras"], p["descricao"], sub_nome(p), round(a, 2),
                           round(b, 2), round(a + b, 2), val(c, campo="qtd"), (a + b) / tot_t[t],
                           (a + b) / tot, var(a, b) if a and b else None, p["venda"]])
    aba(ws, f"Açougue, {FAIXA}: granel primeiro, depois empacotado (# = posição dentro do tipo e grupo)", cab, linhas,
        {8: MOEDA, 9: MOEDA, 10: MOEDA, 12: "0.00%", 13: "0.00%", 14: PCT, 15: MOEDA},
        [12, 12, 5, 9, 15, 42, 20, 13, 13, 13, 10, 9, 10, 9, 10])

    ws = wb.create_sheet("Resumo")
    cab = ["Subseção", "Tipo", rot_mes(M1), rot_mes(M2), "Total", VS]
    linhas = []
    for sb in subs:
        for t in (GRANEL, EMPAC):
            x = sub_t[(sb, t)]
            if sum(x.values()):
                linhas.append([sb, t, round(x[M1], 2), round(x[M2], 2), round(sum(x.values()), 2),
                               var(x[M1], x[M2])])
    for t in (GRANEL, EMPAC):
        linhas.append(["Açougue (total)", t, round(por[t][M1], 2), round(por[t][M2], 2),
                       round(tot_t[t], 2), var(por[t][M1], por[t][M2])])
    aba(ws, f"Açougue por subseção e tipo, {FAIXA}", cab, linhas,
        {3: MOEDA, 4: MOEDA, 5: MOEDA, 6: PCT}, [24, 12, 14, 14, 14, 10])
    wb.save(destino)


if __name__ == "__main__":
    pdf, xls = saida(f"acougue_{C1}_{C2}.pdf"), saida(f"acougue_{C1}_{C2}.xlsx")
    gerar_pdf(pdf)
    gerar_excel(xls)
    for t in (GRANEL, EMPAC):
        print(t, len(vendidos[t]), {m: round(por[t][m], 2) for m in MESES}, "so um mes:", len(so_um[t]))
    print("PDF:", pdf)
    print("Excel:", xls)
