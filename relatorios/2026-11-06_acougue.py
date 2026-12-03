"""Relatorio do acougue (com visao geral dos pereciveis), vendas desde janeiro.

Saidas em relatorios/saida/: acougue.pdf (apresentacao) e acougue.xlsx (analise).

Universo: todo produto do catalogo cuja classificacao EFETIVA na estrutura nova
e Pereciveis > Acougue (ver _acougue_dados.classificar): o ERP quando o trio ja
e valido, senao o destino do lote de reclassificacao.
"""
import os
import sys
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from _acougue_dados import DIAS_MES, DEP_PERECIVEIS, SEC_ACOUGUE, montar, rot_mes
from _base import RAIZ, nome_sec, nome_sub, saida

# a base visual de PDF do sistema so desenha (reportlab), nao toca em banco
sys.path.insert(0, RAIZ)
from scripts import relatorio_pdf as R  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle  # noqa: E402

POUCO = 500.0          # "vende pouco": menos que isso no periodo inteiro
NAO_PRODUTO = ("ELAS.", "LAMINA", "AVENTAL", "FACA ", "LUVA", "BOBINA", "ETIQUETA",
               "DISCO ", "SERRA ", "ENGR.", "GANCHO", "TABUA")

d = montar()
P, V = d["prods"], d["vendas"]
MESES, CHEIOS, RELAT = d["meses"], d["meses_cheios"], d["relat"]
ULT = MESES[-1]
gerado = datetime.now().strftime("%d/%m/%Y %H:%M")


def sub_nome(p):
    return nome_sub(p["sub_ef"]) or "Sem subseção definida"


def total(cod, campo="valor", meses=None):
    return sum(x[campo] for m, x in V.get(cod, {}).items() if meses is None or m in meses)


def margem(p):
    if p["venda"] and p["custo"] and p["venda"] > 0:
        return (p["venda"] - p["custo"]) / p["venda"]
    return None


def mil(v):
    return R.pt(f"{(v or 0) / 1000:,.1f}")


def pct(v, casas=1):
    if v is None:
        return "-"
    if v < -1:
        return "abaixo de -100%"
    t = R.pt(f"{v * 100:.{casas}f}")
    return (t[1:] if t.lstrip("-0,") == "" else t) + "%"


def brl_s(v):
    """Diferença com sinal: +R$ 1,00 / −R$ 1,00."""
    return ("+" if v > 0 else "−" if v < 0 else "") + R.brl(abs(v))


# ── números ──────────────────────────────────────────────────────────────────
perec = [p for p in P.values() if p["dep_ef"] == DEP_PERECIVEIS]
acoug = [p for p in perec if p["sec_ef"] == SEC_ACOUGUE]
cods_ac = {p["codigo_interno"] for p in acoug}

sec_mes = defaultdict(lambda: defaultdict(float))
for c, ms in V.items():
    for m, x in ms.items():
        sec_mes[P[c]["sec_ef"]][m] += x["valor"]
secoes = sorted(sec_mes, key=lambda s: -sum(sec_mes[s].values()))

ac_mes = sec_mes[SEC_ACOUGUE]
loja_mes = {m: RELAT[m]["total_geral"] for m in MESES}
venda_ac = sum(ac_mes.values())
venda_ac_cheio = sum(ac_mes[m] for m in CHEIOS)
part_loja = venda_ac_cheio / sum(loja_mes[m] for m in CHEIOS)
perec_cheio = sum(sec_mes[s][m] for s in secoes for m in CHEIOS)
melhor = max(CHEIOS, key=lambda m: ac_mes[m])
pior = min(CHEIOS, key=lambda m: ac_mes[m])
melhor_dia = max(CHEIOS, key=lambda m: ac_mes[m] / DIAS_MES[int(m[5:])])

sub_mes = defaultdict(lambda: defaultdict(float))
for c in cods_ac & V.keys():
    for m, x in V[c].items():
        sub_mes[sub_nome(P[c])][m] += x["valor"]
subs = sorted(sub_mes, key=lambda s: -sum(sub_mes[s].values()))

vendidos = sorted((c for c in cods_ac if c in V), key=lambda c: -total(c))
acum, n80 = 0.0, 0
for c in vendidos:
    acum += total(c)
    n80 += 1
    if acum >= 0.8 * venda_ac:
        break

INI, FIM = CHEIOS[:3], CHEIOS[-3:]
tend = []
for c in vendidos:
    a, b = total(c, meses=INI) / 3, total(c, meses=FIM) / 3
    tend.append((b - a, a, b, c))
em_alta = sorted([t for t in tend if t[0] > 0], key=lambda t: -t[0])[:10]
em_queda = sorted([t for t in tend if t[0] < 0], key=lambda t: t[0])[:10]

RECENTES = set(MESES[-3:])          # set, out, nov (parcial)


def situacao(p):
    c = p["codigo_interno"]
    if c not in V:
        e, cad = p["ultima_entrada"] or "", p["data_cadastro"] or ""
        if e >= "2026-01":
            return "Sem venda, mas com entrada em 2026"
        if cad >= "2026-01":
            return "Sem venda, cadastrado em 2026"
        if e >= "2025-01":
            return "Sem venda, última entrada em 2025"
        if e:
            return "Sem venda, última entrada antes de 2025"
        return "Sem venda e sem entrada registrada"
    if not (set(V[c]) & RECENTES):
        return "Parou de vender (última venda em " + rot_mes(max(V[c])) + ")"
    if total(c) < POUCO:
        return "Vende pouco (menos de R$ 500 no período)"
    return "Vendendo"


for p in acoug:
    p["situacao"] = situacao(p)

sem_venda = [p for p in acoug if p["codigo_interno"] not in V]
grupos_sem = defaultdict(list)
for p in sem_venda:
    grupos_sem[p["situacao"]].append(p)
parou = sorted([p for p in acoug if p["situacao"].startswith("Parou")],
               key=lambda p: -total(p["codigo_interno"]))
pouco = [p for p in acoug if p["situacao"].startswith("Vende pouco")]
entrada_sem_venda = sorted(grupos_sem["Sem venda, mas com entrada em 2026"],
                           key=lambda p: p["ultima_entrada"], reverse=True)

# pontos de atenção do cadastro
abaixo_custo = sorted([p for p in acoug if p["codigo_interno"] in V and p["venda"] and p["custo"]
                       and p["venda"] < p["custo"]], key=lambda p: -total(p["codigo_interno"]))
preco_estranho = [p for p in acoug if p["venda"] and p["custo"] and p["venda"] > 4 * p["custo"]]
custos_bov = defaultdict(list)
for c in vendidos:
    if P[c]["sub_ef"] == "22" and P[c]["custo"]:
        custos_bov[P[c]["custo"]].append(P[c])
custo_repetido = max(custos_bov.items(), key=lambda kv: len(kv[1]))


def classif_suspeita(p):
    desc = (p["descricao"] or "").upper()
    sub = p["sub_ef"]
    if any(k in desc for k in NAO_PRODUTO):
        return "não parece produto de açougue"
    if "BOVIN" in desc and sub in ("23", "242"):
        return "bovino classificado em " + nome_sub(sub)
    if ("SUIN" in desc or "PERNIL" in desc) and sub in ("22", "242"):
        return "suíno classificado em " + nome_sub(sub)
    if ("FRANGO" in desc or " FGO" in desc) and sub in ("22", "23"):
        return "frango classificado em " + nome_sub(sub)
    return None


suspeitos = sorted([(p, classif_suspeita(p)) for p in acoug if classif_suspeita(p)],
                   key=lambda t: -total(t[0]["codigo_interno"]))
origem_lote = sum(1 for p in acoug if p["origem"].startswith("lote"))
sem_preco = sum(1 for p in acoug if not p["venda"])

carne1 = next((c for c in vendidos if P[c]["descricao"].strip() == "CARNE DE 1"), None)

ESCOPO = (f"Vendas de {rot_mes(MESES[0])} a {rot_mes(ULT)}"
          + (f" ({rot_mes(ULT)} parcial, só os primeiros dias)" if d["parcial"] else ""))
CARIMBO = (f"Gerado em {gerado}. Vendas: Curva ABC importada no sistema. Produtos, preço e "
           f"custo: foto do catálogo do ERP de {'/'.join(d['foto_catalogo'][:10].split('-')[::-1])}.")


# ── PDF ──────────────────────────────────────────────────────────────────────
def gerar_pdf(destino):
    R.verificar()
    f = R.registrar_fontes()
    est = R.estilos(f)
    txt = est["td"]
    s = []

    def par(t, estilo=None):
        return Paragraph(t, estilo or est["td"])

    def tabela(cab, linhas, larg, texto_ate=1, destaque=None, total_linha=None):
        dados = [R.cabecalho_tabela(cab, est, texto_ate)]
        for ln in linhas:
            dados.append([par(R.esc(c)) if i < texto_ate else c for i, c in enumerate(ln)])
        if total_linha:
            dados.append(total_linha)
        t = Table(dados, colWidths=[w * mm for w in larg], repeatRows=1)
        estilo = R.estilo_tabela(f, texto_ate)
        for i in range(1, len(dados)):
            estilo.append(("LINEBELOW", (0, i), (-1, i), 0.3, colors.HexColor(R.LINHA)))
            if i % 2 == 0:
                estilo.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(R.ZEBRA)))
        for (col, lin) in (destaque or []):
            estilo += [("FONTNAME", (col, lin), (col, lin), f["b"]),
                       ("TEXTCOLOR", (col, lin), (col, lin), colors.HexColor(R.VERDE))]
        if total_linha:
            estilo += [("FONTNAME", (0, -1), (-1, -1), f["b"]),
                       ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(R.NAVY_2)),
                       ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor(R.NAVY))]
        t.setStyle(TableStyle(estilo))
        return t

    def nota(t):
        return Paragraph(t, est["nota"])

    # capa
    s += R.cabecalho_documento("Açougue", "Vendas, destaques e produtos parados — com visão "
                               "geral dos perecíveis", CARIMBO, est)
    s.append(Spacer(1, 4 * mm))
    s.append(R.cartoes_kpi([
        ("R$ " + R.pt(f"{venda_ac / 1e6:.2f}") + " mi", "Venda do açougue", ESCOPO.split(" (")[0], R.NAVY),
        (pct(part_loja), "Da venda da loja", f"{rot_mes(CHEIOS[0])} a {rot_mes(CHEIOS[-1])}; "
         f"{pct(venda_ac_cheio / perec_cheio, 0)} dos perecíveis", R.NAVY),
        (rot_mes(melhor), "Melhor mês", R.brl(ac_mes[melhor]), R.VERDE),
        (f"{len(vendidos)} de {len(acoug)}", "Produtos que venderam",
         f"{len(sem_venda)} cadastros sem nenhuma venda", R.VERM),
    ], est))
    s.append(Spacer(1, 5 * mm))
    cores = [R.NAVY, "#5B7FA6", R.AMBAR, "#B9895A", R.VERDE, R.MUTED]
    s.append(Paragraph("Para onde vai a venda do açougue (por subseção)", est["bloco"]))
    s.append(Spacer(1, 1.5 * mm))
    # a legenda da barra só comporta 4 itens na largura da página
    segs = [(n, sum(sub_mes[n].values())) for n in subs]
    if len(segs) > 4:
        segs = segs[:3] + [("Demais", sum(v for _, v in segs[3:]))]
    s.append(R.BarraEmpilhada([(n, v, cores[i]) for i, (n, v) in enumerate(segs)], R.UTIL, f))
    s.append(Spacer(1, 1 * mm))
    s.append(nota("Demais = " + ", ".join(f"{n} ({R.brl(sum(sub_mes[n].values()))})"
                                          for n in subs[3:]) + "."))
    s.append(Spacer(1, 5 * mm))
    s.append(R.alertas([
        (f"{len(sem_venda)} produtos sem venda desde janeiro",
         f"{len(grupos_sem['Sem venda e sem entrada registrada'])} nunca tiveram entrada (cadastro "
         f"morto). {len(entrada_sem_venda)} tiveram entrada em 2026 e não venderam: estes pedem "
         f"conferência (página de produtos parados).", R.VERM, R.VERM_BG),
        (f"{len(abaixo_custo)} produtos vendendo abaixo do custo",
         "Preço de venda menor que o custo no catálogo de hoje, entre os que venderam. "
         f"Além disso, {len(custo_repetido[1])} cortes bovinos têm o mesmo custo "
         f"({R.brl(custo_repetido[0])}): a margem por corte não é confiável.",
         R.AMBAR, R.AMBAR_BG),
    ], est))
    s.append(Spacer(1, 5 * mm))
    top10 = [(P[c]["descricao"], R.brl(total(c)), pct(total(c) / venda_ac))
             for c in vendidos[:10]]
    rk1 = R.tabela_ranking("Os 10 que mais venderam", ["Produto", "Venda", "% açougue"],
                           top10, [52, 30, 18], est)
    per_rk = [(nome_sec(sc), R.brl(sum(sec_mes[sc][m] for m in CHEIOS)),
               pct(sum(sec_mes[sc][m] for m in CHEIOS) / perec_cheio))
              for sc in secoes]
    rk2 = R.tabela_ranking(f"Perecíveis por seção ({rot_mes(CHEIOS[0])} a {rot_mes(CHEIOS[-1])})",
                           ["Seção", "Venda", "%"], per_rk, [36, 26, 12], est)
    lado = Table([[rk1, rk2]], colWidths=[106 * mm, 76 * mm])
    lado.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (0, 0), 6 * mm)]))
    s.append(lado)
    s.append(Spacer(1, 4 * mm))
    s.append(nota(
        f"<b>Quais produtos são do açougue.</b> Os {len(acoug)} produtos cuja classificação na "
        f"estrutura nova é Perecíveis &gt; Açougue. {origem_lote} deles ainda estão em "
        "departamentos antigos no ERP e foram contados pelo destino do lote de reclassificação; "
        f"os demais já estão no açougue no próprio ERP. <b>Mês parcial:</b> {rot_mes(ULT)} tem só "
        "os primeiros dias e fica fora das comparações entre meses. <b>Margem</b> = (venda − "
        "custo) ÷ venda, com preço e custo de hoje no catálogo, não os do mês da venda."))

    # parte 1 — perecíveis
    s += [PageBreak(), R.barra_secao("Parte 1 — Perecíveis: venda por seção, mês a mês", est),
          Spacer(1, 3 * mm)]
    cab = ["Seção"] + [rot_mes(m)[:3] for m in MESES] + ["Total"]
    linhas = [[nome_sec(sc)] + [mil(sec_mes[sc][m]) for m in MESES]
              + [mil(sum(sec_mes[sc].values()))] for sc in secoes]
    tot = (["Perecíveis"] + [mil(sum(sec_mes[sc][m] for sc in secoes)) for m in MESES]
           + [mil(sum(sum(sec_mes[sc].values()) for sc in secoes))])
    linhas.append(["% da loja"] + [pct(sum(sec_mes[sc][m] for sc in secoes) / loja_mes[m], 0)
                                   for m in MESES] + [""])
    larg = [30] + [12.4] * len(MESES) + [15.6]
    s.append(tabela(cab, linhas, larg, total_linha=tot))
    s.append(Spacer(1, 2 * mm))
    s.append(nota("Valores em R$ mil. " + (f"{rot_mes(ULT)}: parcial. " if d["parcial"] else "")
                  + "A linha \"% da loja\" é a fatia dos perecíveis no total de cada mês."))
    s.append(Spacer(1, 4 * mm))
    cresc = []
    for sc in secoes:
        a = sum(sec_mes[sc][m] for m in INI) / 3
        b = sum(sec_mes[sc][m] for m in FIM) / 3
        cresc.append(f"{nome_sec(sc)} {'+' if b >= a else ''}{pct((b - a) / a, 0)}")
    s.append(par(f"<b>Ritmo:</b> comparando a média mensal de {rot_mes(INI[0])}–{rot_mes(INI[-1])} "
                 f"com a de {rot_mes(FIM[0])}–{rot_mes(FIM[-1])}: " + "; ".join(cresc) + ". "
                 f"O açougue sozinho é {pct(venda_ac_cheio / perec_cheio, 0)} da venda de perecíveis "
                 "— mais que todas as outras seções juntas."))

    # parte 2 — açougue mês a mês
    s += [Spacer(1, 6 * mm), R.barra_secao("Parte 2 — Açougue: que mês vendeu mais", est),
          Spacer(1, 3 * mm)]
    cab = ["Mês", "Venda", "Dias", "Venda por dia", "% da loja", "vs. mês anterior"]
    linhas, ant, dest = [], None, []
    for i, m in enumerate(MESES):
        dias = DIAS_MES[int(m[5:])]
        parc = d["parcial"] and m == ULT
        var = "" if ant is None or parc else pct((ac_mes[m] - ant) / ant, 1)
        linhas.append([rot_mes(m) + (" (parcial)" if parc else ""), R.brl(ac_mes[m]),
                       "-" if parc else str(dias), "-" if parc else R.brl(ac_mes[m] / dias),
                       pct(ac_mes[m] / loja_mes[m]), var])
        ant = ac_mes[m]
        if m == melhor:
            dest.append((1, i + 1))
        if m == melhor_dia:
            dest.append((3, i + 1))
    s.append(tabela(cab, linhas, [40, 32, 16, 32, 26, 36], destaque=dest))
    s.append(Spacer(1, 3 * mm))
    s.append(par(
        f"<b>{rot_mes(melhor)} foi o melhor mês</b> ({R.brl(ac_mes[melhor])})"
        + (f", e também o de maior venda por dia ({R.brl(ac_mes[melhor_dia] / 31)})."
           if melhor == melhor_dia else
           f"; por dia, o melhor foi {rot_mes(melhor_dia)}.")
        + f" O mais fraco foi {rot_mes(pior)} ({R.brl(ac_mes[pior])}). A venda cresceu ao longo do "
        f"ano: a média mensal de {rot_mes(FIM[0])}–{rot_mes(FIM[-1])} é "
        f"{pct(sum(ac_mes[m] for m in FIM) / sum(ac_mes[m] for m in INI) - 1, 0)} maior que a de "
        f"{rot_mes(INI[0])}–{rot_mes(INI[-1])}. Maio, julho e outubro são os picos; vale cruzar "
        "com o calendário de ofertas e de pagamento antes de atribuir a causa."))
    s.append(Spacer(1, 5 * mm))
    cab = ["Subseção"] + [rot_mes(m)[:3] for m in MESES] + ["Total"]
    linhas = [[n] + [mil(sub_mes[n][m]) for m in MESES] + [mil(sum(sub_mes[n].values()))]
              for n in subs]
    s.append(KeepTogether([Paragraph("Por subseção (R$ mil)", est["bloco"]), Spacer(1, 1.5 * mm),
                           tabela(cab, linhas, larg)]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota(
        "Suínos quase triplicou no ano, mas parte disso é a \"Paleta bovina c/ osso\", que está "
        "com destino Suínos no lote de reclassificação (ver Parte 5). Ovos caiu desde o pico de "
        "março–maio. \"Sem subseção definida\" são produtos do açougue antigo que ainda não "
        "têm destino na reclassificação."))

    # parte 3 — destaques
    s += [PageBreak(), R.barra_secao("Parte 3 — Produtos de destaque", est), Spacer(1, 3 * mm)]
    s.append(par(f"<b>Concentração:</b> {n80} produtos fazem 80% da venda do açougue, de "
                 f"{len(vendidos)} que venderam alguma coisa. Os três primeiros — moída, carne de "
                 f"1 e carne de 2 — são sozinhos "
                 f"{pct(sum(total(c) for c in vendidos[:3]) / venda_ac, 0)}."))
    s.append(Spacer(1, 3 * mm))
    cab = ["#", "Produto", "Subseção", "Qtd", "Venda", "% aç.", "Meses", "Preço hoje", "Margem"]
    linhas = []
    for i, c in enumerate(vendidos[:30], 1):
        p = P[c]
        linhas.append([str(i), p["descricao"], sub_nome(p), R.num(total(c, "qtd")),
                       R.brl(total(c)), pct(total(c) / venda_ac), str(len(V[c])),
                       R.brl(p["venda"]) if p["venda"] else "-", pct(margem(p), 0)])
    t = tabela(cab, linhas, [6, 54, 31, 14, 23, 12, 10, 17, 15], texto_ate=3)
    s.append(KeepTogether([Paragraph("Os 30 que mais venderam", est["bloco"]),
                           Spacer(1, 1.5 * mm), t]))
    s.append(nota(f"Qtd em kg ou unidade, como o ERP vende. Meses = em quantos dos {len(MESES)} "
                  "meses o produto vendeu."))
    s.append(Spacer(1, 5 * mm))

    def tab_tend(titulo, lista):
        cab = ["Produto", f"Média {rot_mes(INI[0])[:3]}–{rot_mes(INI[-1])[:3]}",
               f"Média {rot_mes(FIM[0])[:3]}–{rot_mes(FIM[-1])[:3]}", "Diferença/mês"]
        ls = [[P[c]["descricao"], R.brl(a), R.brl(b), brl_s(dif)]
              for dif, a, b, c in lista]
        return KeepTogether([Paragraph(titulo, est["bloco"]), Spacer(1, 1.5 * mm),
                             tabela(cab, ls, [86, 32, 32, 32])])

    s.append(tab_tend("Em alta (média mensal, início × fim do ano)", em_alta))
    s.append(Spacer(1, 4 * mm))
    s.append(tab_tend("Em queda", em_queda))
    s.append(Spacer(1, 3 * mm))
    if carne1:
        s.append(par(
            f"<b>Atenção ao ler as duas listas.</b> \"Carne de 1\" saiu de "
            f"{R.brl(V[carne1].get(MESES[0], {}).get('valor', 0))} em {rot_mes(MESES[0])} para "
            f"{R.brl(V[carne1].get(CHEIOS[-1], {}).get('valor', 0))} em {rot_mes(CHEIOS[-1])}, "
            "enquanto patinho, coxão mole, chã de fora e paleta sem osso caíram até quase zero. "
            "O mais provável é que o balcão tenha passado a registrar esses cortes no código "
            "genérico de \"carne de primeira\", e não uma troca de preferência do cliente. Se "
            "for isso, o sistema perdeu a visão de qual corte vende — vale confirmar com o "
            "açougue."))

    # parte 4 — parados
    s += [PageBreak(), R.barra_secao("Parte 4 — Produtos que não vendem", est), Spacer(1, 3 * mm)]
    cab = ["Situação", "Produtos"]
    ordem = ["Sem venda, mas com entrada em 2026", "Sem venda, cadastrado em 2026",
             "Sem venda, última entrada em 2025", "Sem venda, última entrada antes de 2025",
             "Sem venda e sem entrada registrada"]
    linhas = [[o, str(len(grupos_sem[o]))] for o in ordem]
    linhas += [[f"Venderam, mas nada em {', '.join(rot_mes(m)[:3] for m in MESES[-3:])}",
                str(len(parou))],
               ["Vendem pouco (menos de R$ 500 no período)", str(len(pouco))]]
    s.append(tabela(cab, linhas, [150, 32]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota(
        "Sem entrada registrada = o produto existe no cadastro mas nunca foi comprado: é "
        "cadastro morto, candidato a inativar. A lista completa, produto por produto, está "
        "no Excel (aba Produtos, coluna Situação)."))
    s.append(Spacer(1, 5 * mm))
    cab = ["Produto", "Subseção", "Últ. entrada", "Preço", "Custo"]
    linhas = [[p["descricao"], sub_nome(p),
               "/".join(p["ultima_entrada"][:10].split("-")[::-1]),
               R.brl(p["venda"]) if p["venda"] else "sem preço",
               R.brl(p["custo"]) if p["custo"] else "-"] for p in entrada_sem_venda]
    s.append(KeepTogether([Paragraph(f"Tiveram entrada em 2026 e não venderam nada "
                                     f"({len(entrada_sem_venda)})", est["bloco"]),
                           Spacer(1, 1.5 * mm), tabela(cab, linhas, [80, 32, 24, 24, 22], 2)]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota(
        "Aqui há três casos diferentes: (1) item de compra, sem preço de venda (ex.: dianteiro "
        "bovino, bucho, mocotó — entram inteiros e saem como cortes ou com outro código); "
        "(2) produto que pode estar sendo vendido por outro código de balança; (3) produto "
        "que está de fato parado na câmara. Os casos 2 e 3 pedem conferência no açougue."))
    s.append(Spacer(1, 5 * mm))
    cab = ["Produto", "Subseção", "Última venda", "Vendeu no período"]
    linhas = [[p["descricao"], sub_nome(p), rot_mes(max(V[p["codigo_interno"]])),
               R.brl(total(p["codigo_interno"]))] for p in parou[:20]]
    s.append(KeepTogether([Paragraph(f"Pararam de vender — os 20 que mais vendiam antes "
                                     f"(de {len(parou)})", est["bloco"]),
                           Spacer(1, 1.5 * mm), tabela(cab, linhas, [96, 32, 24, 30], 2)]))

    # parte 5 — atenção
    s += [PageBreak(), R.barra_secao("Parte 5 — Pontos de atenção no cadastro", est),
          Spacer(1, 3 * mm)]
    cab = ["Produto", "Venda no período", "Preço hoje", "Custo hoje", "Margem"]
    linhas = [[p["descricao"], R.brl(total(p["codigo_interno"])), R.brl(p["venda"]),
               R.brl(p["custo"]), pct(margem(p), 0)] for p in abaixo_custo]
    s.append(KeepTogether([Paragraph(f"Preço abaixo do custo ({len(abaixo_custo)})", est["bloco"]),
                           Spacer(1, 1.5 * mm), tabela(cab, linhas, [86, 26, 22, 22, 26])]))
    s.append(Spacer(1, 2 * mm))
    s.append(nota("Preço e custo são os do catálogo de hoje. Pode ser oferta em andamento, custo "
                  "desatualizado ou preço errado — o relatório não tem como saber qual. Margem "
                  "abaixo de -100% (ex.: picadão, ovos vermelho) indica custo "
                  "lançado na unidade de compra (caixa/fardo), não na de venda."))
    if preco_estranho:
        s.append(Spacer(1, 4 * mm))
        linhas = [[p["descricao"], R.brl(total(p["codigo_interno"])), R.brl(p["venda"]),
                   R.brl(p["custo"]), R.pt(f"{p['venda'] / p['custo']:,.1f}") + "×"]
                  for p in preco_estranho]
        s.append(KeepTogether([
            Paragraph("Preço mais de 4 vezes o custo (provável erro de digitação)", est["bloco"]),
            Spacer(1, 1.5 * mm),
            tabela(["Produto", "Venda no período", "Preço hoje", "Custo hoje", "Preço ÷ custo"],
                   linhas, [78, 26, 26, 24, 28])]))
    s.append(Spacer(1, 4 * mm))
    s.append(par(
        f"<b>Custo igual em vários cortes.</b> {len(custo_repetido[1])} cortes bovinos que venderam "
        f"têm exatamente o mesmo custo, {R.brl(custo_repetido[0])} (moída, carne de 2, ossada, "
        "fígado, file mignon...). Parece o custo médio da carcaça lançado em todos. Com isso a "
        "margem por corte da tabela da Parte 3 não diz nada: a ossada aparece com prejuízo e o "
        "file mignon com 69%. Para analisar margem do açougue, o certo é a margem da carcaça "
        "inteira (compra × soma da venda dos cortes)."))
    s.append(Spacer(1, 4 * mm))
    cab = ["Produto", "Classificação (destino)", "Por que chama atenção"]
    linhas = [[p["descricao"], sub_nome(p), motivo] for p, motivo in suspeitos]
    s.append(KeepTogether([
        Paragraph(f"Classificação suspeita ({len(suspeitos)})", est["bloco"]), Spacer(1, 1.5 * mm),
        tabela(cab, linhas, [86, 36, 60], texto_ate=3)]))
    s.append(Spacer(1, 2 * mm))
    n_lote = sum(1 for p, _ in suspeitos if p["origem"].startswith("lote"))
    s.append(nota(f"Achados por palavra na descrição (não é uma revisão completa). {n_lote} dos "
                  f"{len(suspeitos)} vêm do destino do lote de reclassificação: enquanto não "
                  "forem gravados, dá para corrigir na curadoria."))
    s.append(Spacer(1, 4 * mm))
    s.append(par(
        "<b>Qualidade dos dados.</b> A leitura dos PDFs da Curva ABC tem erros conhecidos em "
        "alguns produtos de bazar e automotivo (ex.: um capacete com R$ 640 mil em janeiro); "
        "conferido linha a linha contra o percentual do próprio relatório, <b>nenhuma linha dos "
        "perecíveis foi afetada</b>. Perdas e vencidos do açougue praticamente não aparecem no "
        "sistema (só 2 vencidos registrados em 2026, R$ 266); se o açougue tem quebra, ela não "
        "está sendo registrada aqui."))

    R.construir(destino, s, "Açougue — relatório de vendas",
                f"Açougue — {rot_mes(MESES[0])} a {rot_mes(ULT)}", gerado)


# ── Excel ────────────────────────────────────────────────────────────────────
def gerar_excel(destino):
    wb = Workbook()
    neg = Font(bold=True)
    cinza = PatternFill("solid", fgColor="EAF0F6")
    MOEDA, PCT = '"R$" #,##0.00', "0.0%"

    def aba(ws, titulo, cab, linhas, formatos=None, larguras=None):
        ws.append([titulo + " — " + CARIMBO])
        ws.append(cab)
        for c in ws[2]:
            c.font, c.fill = neg, cinza
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for ln in linhas:
            ws.append(ln)
        for col, fmt in (formatos or {}).items():
            for r in range(3, ws.max_row + 1):
                ws.cell(r, col).number_format = fmt
        for i, w in enumerate(larguras or [], 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = f"A2:{get_column_letter(len(cab))}{ws.max_row}"

    ws = wb.active
    ws.title = "Produtos"
    cab = (["Código", "Código de barras", "Descrição", "Subseção", "Classificação vem de",
            "Situação", "Preço hoje", "Custo hoje", "Margem hoje", "Última entrada",
            "Cadastro"] + [rot_mes(m) for m in MESES] + ["Total R$", "Total qtd",
                                                         "Meses com venda", "% do açougue"])
    linhas = []
    for p in sorted(acoug, key=lambda p: -total(p["codigo_interno"])):
        c = p["codigo_interno"]
        linhas.append([c, p["codigo_barras"], p["descricao"], sub_nome(p), p["origem"],
                       p["situacao"], p["venda"], p["custo"], margem(p),
                       (p["ultima_entrada"] or "")[:10], (p["data_cadastro"] or "")[:10]]
                      + [round(V.get(c, {}).get(m, {}).get("valor", 0), 2) for m in MESES]
                      + [round(total(c), 2), total(c, "qtd"), len(V.get(c, {})),
                         total(c) / venda_ac])
    n0 = 12
    fm = {7: MOEDA, 8: MOEDA, 9: PCT, n0 + len(MESES): MOEDA, n0 + len(MESES) + 3: "0.00%"}
    fm.update({n0 + i: MOEDA for i in range(len(MESES))})
    aba(ws, "Produtos do açougue", cab, linhas, fm,
        [9, 15, 42, 18, 22, 34, 11, 11, 9, 11, 11] + [11] * len(MESES) + [13, 10, 8, 9])

    ws = wb.create_sheet("Açougue mês a mês")
    cab = ["Mês", "Venda açougue", "Dias", "Venda por dia", "Venda da loja", "% da loja"] + subs
    linhas = []
    for m in MESES:
        parc = d["parcial"] and m == ULT
        dias = DIAS_MES[int(m[5:])]
        linhas.append([rot_mes(m) + (" (parcial)" if parc else ""), round(ac_mes[m], 2),
                       None if parc else dias, None if parc else round(ac_mes[m] / dias, 2),
                       loja_mes[m], ac_mes[m] / loja_mes[m]]
                      + [round(sub_mes[n][m], 2) for n in subs])
    fm = {2: MOEDA, 4: MOEDA, 5: MOEDA, 6: PCT}
    fm.update({7 + i: MOEDA for i in range(len(subs))})
    aba(ws, "Açougue mês a mês", cab, linhas, fm, [16, 15, 6, 14, 15, 9] + [16] * len(subs))

    ws = wb.create_sheet("Perecíveis por seção")
    cab = ["Seção"] + [rot_mes(m) for m in MESES] + ["Total"]
    linhas = [[nome_sec(sc)] + [round(sec_mes[sc][m], 2) for m in MESES]
              + [round(sum(sec_mes[sc].values()), 2)] for sc in secoes]
    linhas.append(["Loja inteira"] + [loja_mes[m] for m in MESES] + [sum(loja_mes.values())])
    aba(ws, "Perecíveis por seção", cab, linhas,
        {i: MOEDA for i in range(2, len(MESES) + 3)}, [24] + [13] * (len(MESES) + 1))

    ws = wb.create_sheet("Atenção")
    cab = ["Tipo", "Código", "Descrição", "Subseção", "Detalhe", "Preço hoje", "Custo hoje",
           "Venda no período"]
    linhas = []
    for p in abaixo_custo:
        linhas.append(["Preço abaixo do custo", p["codigo_interno"], p["descricao"], sub_nome(p),
                       "", p["venda"], p["custo"], round(total(p["codigo_interno"]), 2)])
    for p in preco_estranho:
        linhas.append(["Preço > 4× o custo", p["codigo_interno"], p["descricao"], sub_nome(p),
                       "", p["venda"], p["custo"], round(total(p["codigo_interno"]), 2)])
    for p in custo_repetido[1]:
        linhas.append(["Custo repetido nos cortes", p["codigo_interno"], p["descricao"],
                       sub_nome(p), "", p["venda"], p["custo"], round(total(p["codigo_interno"]), 2)])
    for p, motivo in suspeitos:
        linhas.append(["Classificação suspeita", p["codigo_interno"], p["descricao"], sub_nome(p),
                       motivo, p["venda"], p["custo"], round(total(p["codigo_interno"]), 2)])
    aba(ws, "Pontos de atenção", cab, linhas, {6: MOEDA, 7: MOEDA, 8: MOEDA},
        [24, 9, 42, 18, 32, 11, 11, 14])
    wb.save(destino)


if __name__ == "__main__":
    pdf, xls = saida("acougue.pdf"), saida("acougue.xlsx")
    gerar_pdf(pdf)
    gerar_excel(xls)
    print("acougue:", len(acoug), "produtos;", len(vendidos), "com venda;", "melhor mes", melhor)
    print("PDF:", pdf)
    print("Excel:", xls)
