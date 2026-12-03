"""Dados dos relatorios de pneus de moto (so leitura). Usado por 2026-11-10_pneus_moto_aro.py.

Universo: produto cuja descricao comeca com PNEU (ou Z-PNEU/PNEUS) e tem uma
medida de moto (ex.: 90/90-18, 2.75-18, 18-90/90, 80-100-14, 90/90X19).
Ficam de fora carro/caminhonete (medida com R: 175/70R14), remold, carrinho de
mao/carretinha (3.25X8), charrete, bicicleta e o que so cita pneu (botina,
limpa-pneu...).
"""
import re
from collections import defaultdict
from datetime import datetime

from _base import foto_catalogo, ler

MESES_NOMES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

INICIO = re.compile(r"^(Z-)?PNEUS?\b")
NAO_MOTO = re.compile(r"\b(CAR|CARRO|CMT|RADIAL|REMOLD\w*|CARRINHO|CARRETIN\w*|INDUSTRIAL|"
                      r"MAO|CHARRETE|MTB|BICICLETA|USADO|TRACMAX|ARO)\b")
MEDIDA_CARRO = re.compile(r"\d{3}\s*[/-]\s*\d{2}\s*Z?R")
# largura/perfil-aro: 90/90-18, 80-100-14, 110/90X17, 90/90 -18, 80.100-14
R1 = re.compile(r"(?<![\d.])(\d{2,3})\s*[/.-]\s*(\d{2,3})\s*[-X/ ]\s*(1[0-9]|21)(?!\d)")
# polegada-aro: 2.75-18, 2,75-18R, 2.5-17, 410X18
R2 = re.compile(r"(?<![\d./])(\d)\.?(\d{1,2})\s*[-X]\s*(1[0-9]|21)(?!\d)")
# aro primeiro: 18-90/90, 18-275, 14-80/100, 17-60/100 (inclusive grudado: MAGIGON14-80/100)
R3 = re.compile(r"(?<![\d.])(1[0-9]|21)\s*-\s*(\d{2,3})(?:/(\d{2,3}))?(?!\d)")
# so o aro, ultimo recurso: 2.1-4-17
R4 = re.compile(r"-(1[4-9]|21)(?!\d)")

DIANT_MEDIDAS = {"60/100-17", "2.50-17", "2.25-17", "2.75-18", "80/100-18", "90/90-19",
                 "80/90-21", "90/90-21"}
MARCAS = [  # (trecho, marca) — a primeira que casar
    ("XBRI", "Xbri"), ("RINALD", "Rinaldi"), ("WH-21", "Rinaldi"), ("STEEL HORSE", "Rinaldi"),
    ("LEVORI", "Levorin"), ("VIPAL", "Vipal"), ("MICHE", "Michelin"), ("KENDA", "Kenda"),
    ("PIRE", "Pirelli"), (" PIR ", "Pirelli"), ("IRA", "Iratire"), ("MAGG", "Maggion"),
    ("MAGI", "Maggion"), (" MAG ", "Maggion"), ("PANDA", "Maggion"), ("WINNER", "Maggion"),
    ("PREDATOR", "Maggion"), ("SERV", "Servis"), ("CHEETAH", "Servis"), ("CRUISER", "Servis"),
    ("RAVO", "Servis"), ("TECHNIC", "Technic"), ("TIGER", "Technic"), ("T&C", "Technic"),
    ("COLLI", "Colli"),
]
MOTOS = [  # (trecho na descricao, nome) — para dizer a que moto o aro serve
    (r"TITAN|\bTIT/|\bFAN\b|\bCG\s?1", "Titan/Fan"), (r"\bYBR\b|\bYES\b|FACTOR", "YBR/Yes/Factor"),
    (r"\bBIZ", "Biz"), (r"\bPOP\b", "Pop"), (r"DREAM|CRYPTON|\bCRY\b", "Dream/Crypton"),
    (r"BROS", "Bros"), (r"\bNXR\b|\bNX\b", "NXR/NX"), (r"\bXLR\b|\bXLX\b|\bXR\b", "XLR/XLX"),
    (r"XTZ", "XTZ"), (r"FALCON", "Falcon"), (r"INTUDER|INTRUDER", "Intruder"),
]


def rot_mes(m):
    a, n = m.split("-")
    return f"{MESES_NOMES[int(n) - 1]}/{a}"


def medida(desc):
    """(medida normalizada, aro) ou (None, None)."""
    d = desc.upper().replace(",", ".")
    m = R1.search(d)
    if m:
        return f"{int(m.group(1))}/{int(m.group(2))}-{m.group(3)}", m.group(3)
    m = R3.search(d)
    if m:
        aro, a, b = m.group(1), m.group(2), m.group(3)
        if b:
            return f"{int(a)}/{int(b)}-{aro}", aro
        return f"{a[0]}.{a[1:]}-{aro}", aro           # 275 -> 2.75
    m = R2.search(d)
    if m:
        return f"{m.group(1)}.{m.group(2).ljust(2, '0')}-{m.group(3)}", m.group(3)
    m = R4.search(d)
    if m:
        return f"?-{m.group(1)}", m.group(1)
    return None, None


def posicao(desc, med):
    d = desc.upper()
    if "DIAN" in d or re.search(r"\bDT\b|\bTT F\b", d):
        return "Dianteiro"
    if "TRAS" in d or re.search(r"^(Z-)?PNEU T\b|\bTZ\b|\bTT R\b", d):
        return "Traseiro"
    if med is None or med.startswith("?"):
        return "?"
    return "Dianteiro" if med in DIANT_MEDIDAS else "Traseiro"


def marca(desc):
    d = " " + desc.upper() + " "
    for trecho, nome in MARCAS:
        if trecho in d:
            return nome
    if d.rstrip().endswith(" MA"):
        return "Maggion"
    return "Não informada"


def motos(desc):
    d = desc.upper()
    return [nome for rx, nome in MOTOS if re.search(rx, d)]


def eh_moto(desc):
    d = desc.upper().strip()
    return bool(INICIO.search(d)) and not NAO_MOTO.search(d) and not MEDIDA_CARRO.search(d)


def montar():
    relat = {r["mes"]: r for r in ler("vendas", "SELECT mes, periodo, total_geral FROM relatorios")}
    meses = sorted(relat)
    hoje = datetime.now().strftime("%Y-%m")
    cheios = [m for m in meses if m < hoje]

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
        if not eh_moto(desc):
            continue
        med, aro = medida(desc)
        if aro is None and c in desc_venda:   # nome da venda as vezes traz a medida
            med, aro = medida(desc_venda[c][0])
        P[c] = {"codigo": c, "descricao": desc,
                "codigo_barras": p["codigo_barras"] if p else desc_venda[c][1],
                "custo": p["custo"] if p else None, "venda": p["venda"] if p else None,
                "no_catalogo": bool(p), "medida": med or "?", "aro": aro,
                "posicao": posicao(desc, med), "marca": marca(desc), "motos": motos(desc)}

    # A Curva ABC as vezes traz quantidade 0 com valor vendido: em descricao longa a
    # quantidade gruda no nome ("LEVOR2IN"). Nesses meses ela e estimada pelo preco
    # de hoje (marcada com * no relatorio). Nao se mexe na extracao (curva_abc.py).
    estimado = set()
    for c, p in P.items():
        for m, x in V.get(c, {}).items():
            if not x["qtd"] and x["valor"] > 0 and p["venda"]:
                x["qtd"] = max(1, round(x["valor"] / p["venda"]))
                estimado.add((c, m))

    fc = foto_catalogo()
    return {"P": P, "V": V, "estimado": estimado, "relat": relat,
            "PER": cheios[-3:], "ANT": cheios[-6:-3],
            "parcial": [m for m in meses if m >= hoje],
            "foto": "/".join(fc[:10].split("-")[::-1]) if fc else "?"}
