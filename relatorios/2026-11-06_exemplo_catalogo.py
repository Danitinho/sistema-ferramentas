"""Exemplo: produtos ativos (com venda) por departamento, com margem media.

Serve de modelo para os proximos relatorios. Saida: relatorios/saida/*.xlsx
"""
from collections import defaultdict

from openpyxl import Workbook

from _base import brl, foto_catalogo, ler, nome_dep, saida

# Cruzamento em memoria: o catalogo nao tem indice em codigo_interno e, so
# leitura, nao da para criar um -- JOIN via ATTACH leva minutos.
cat = {r["codigo_interno"]: r for r in ler(
    "catalogo", "SELECT codigo_interno, dep, custo, venda FROM produtos")}

ultimo_mes = ler("vendas", "SELECT MAX(mes) AS m FROM relatorios")[0]["m"]
grupos = defaultdict(lambda: {"produtos": set(), "venda": 0.0, "margens": []})
for v in ler("vendas", "SELECT codigo, valor_total FROM vendas WHERE mes = ?", (ultimo_mes,)):
    p = cat.get(v["codigo"])
    if not p:
        continue
    g = grupos[p["dep"]]
    if v["codigo"] not in g["produtos"] and (p["venda"] or 0) > 0 and (p["custo"] or 0) > 0:
        g["margens"].append((p["venda"] - p["custo"]) / p["venda"])
    g["produtos"].add(v["codigo"])
    g["venda"] += v["valor_total"] or 0

linhas = sorted(({"dep": d, "produtos": len(g["produtos"]), "venda": g["venda"],
                  "margem": sum(g["margens"]) / len(g["margens"]) if g["margens"] else None}
                 for d, g in grupos.items()), key=lambda r: -r["venda"])

wb = Workbook()
ws = wb.active
ws.title = "Por departamento"
ws.append([f"Vendas de {ultimo_mes} por departamento - catalogo de {foto_catalogo()}"])
ws.append(["Departamento", "Produtos vendidos", "Venda (R$)", "Margem media s/ venda"])
for r in linhas:
    nome = nome_dep(r["dep"]) or f"(dep {r['dep']} fora da estrutura nova)"
    ws.append([nome, r["produtos"], round(r["venda"] or 0, 2),
               round(r["margem"], 4) if r["margem"] is not None else None])
    print(f"{nome[:40]:40} {r['produtos']:6} {brl(r['venda']):>18}")

arq = saida("exemplo_catalogo.xlsx")
wb.save(arq)
print("salvo em", arq)
