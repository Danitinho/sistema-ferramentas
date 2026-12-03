"""Dados do relatorio do acougue (so leitura). Usado por 2026-11-06_acougue.py."""
from collections import defaultdict

from _base import estrutura, foto_catalogo, ler, nome_sec, nome_sub

DEP_PERECIVEIS = "17"
SEC_ACOUGUE = "13"
MESES_NOMES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS_MES = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def rot_mes(m):
    a, n = m.split("-")
    return f"{MESES_NOMES[int(n) - 1]}/{a}"


def _trio_valido(dep, sec, sub):
    s = estrutura()["subsecoes"].get(str(sub or ""))
    return bool(s) and s["sec"] == str(sec) and s["dep"] == str(dep)


def classificar():
    """Classificacao EFETIVA de cada produto do catalogo na estrutura nova.

    1. trio do ERP ja valido na estrutura nova -> vale o ERP;
    2. senao, destino do lote de reclassificacao (o que vai ser gravado);
    3. senao, departamento/secao do ERP se ja forem da estrutura nova
       (subsecao fica "nao definida"); o acougue antigo (secao 13 no dep 1)
       tambem conta como acougue.
    Devolve {codigo_interno: produto + dep_ef/sec_ef/sub_ef/origem}.
    """
    lote = {}
    for r in ler("reclassificacao",
                 "SELECT cod, dep_novo, sec_novo, sub_novo, estado FROM itens "
                 "WHERE estado != 'descartado'"):
        if r["dep_novo"]:
            lote[r["cod"].lstrip("0")] = r
    secoes = estrutura()["secoes"]
    out = {}
    for p in ler("catalogo", "SELECT * FROM produtos"):
        dep, sec, sub = p["dep"], p["sec"], p["sub"]
        if _trio_valido(dep, sec, sub):
            ef, origem = (dep, sec, sub), "ERP"
        elif (p["codigo_barras"] or "").lstrip("0") in lote:
            r = lote[p["codigo_barras"].lstrip("0")]
            ef, origem = (r["dep_novo"], r["sec_novo"], r["sub_novo"]), "lote de reclassificacao"
        elif dep == DEP_PERECIVEIS and (secoes.get(str(sec)) or {}).get("dep") == dep:
            ef, origem = (dep, sec, None), "ERP (sem subsecao valida)"
        elif dep == "1" and sec == SEC_ACOUGUE:
            ef, origem = (DEP_PERECIVEIS, SEC_ACOUGUE, None), "secao acougue antiga, sem destino"
        else:
            continue
        p["dep_ef"], p["sec_ef"], p["sub_ef"] = ef
        p["origem"] = origem
        out[p["codigo_interno"]] = p
    return out


def montar():
    prods = classificar()
    relat = {r["mes"]: r for r in ler("vendas", "SELECT * FROM relatorios ORDER BY mes")}
    meses = [m for m in relat if m >= "2026-01"]
    ultimo = meses[-1]
    # mes parcial: total muito abaixo da media dos outros
    media = sum(relat[m]["total_geral"] for m in meses[:-1]) / max(1, len(meses) - 1)
    parcial = relat[ultimo]["total_geral"] < 0.6 * media
    meses_cheios = meses[:-1] if parcial else meses

    vendas = defaultdict(dict)       # codigo -> {mes: {qtd, valor}}
    suspeitas = []
    for v in ler("vendas", "SELECT * FROM vendas WHERE mes >= '2026-01'"):
        p = prods.get(v["codigo"])
        if not p or p["dep_ef"] != DEP_PERECIVEIS:
            continue
        esperado = (v["perc"] or 0) * relat[v["mes"]]["total_geral"] / 100
        tol = 0.00006 * relat[v["mes"]]["total_geral"] + 1
        if abs((v["valor_total"] or 0) - esperado) > tol:
            suspeitas.append({**v, "esperado": esperado})
        vendas[v["codigo"]][v["mes"]] = {"qtd": v["qtd"] or 0, "valor": v["valor_total"] or 0}

    return {"prods": prods, "relat": relat, "meses": meses, "meses_cheios": meses_cheios,
            "parcial": parcial, "vendas": vendas, "suspeitas": suspeitas,
            "foto_catalogo": foto_catalogo()}
