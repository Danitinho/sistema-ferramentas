"""
scripts/painel_vendas_routes.py
Blueprint /painel-vendas: o painel de vendas ao vivo (seção 28).

O módulo inteiro é do admin e do usuário "só painel" (papel `painel`,
`PREFIXOS_PAINEL` em auth_routes): mostra o faturamento, a margem e a venda
por operador. O usuário "só painel" não sai daqui (a guarda o traz de volta). Endpoints da tela se chamam
`painel_*` — nunca `api_*` (CLAUDE.md, seção 10-B).
"""
from flask import Blueprint, jsonify, render_template, request

from scripts import painel_vendas as pv

painel_vendas_bp = Blueprint("painel_vendas", __name__, url_prefix="/painel-vendas")


@painel_vendas_bp.route("/")
def pagina():
    return render_template("painel_vendas/index.html", intervalo_s=pv.INTERVALO_S)


@painel_vendas_bp.route("/api/dados")
def painel_dados():
    """?periodo=hoje|ontem|7d|mes|datas&cmp=...&de=AAAA-MM-DD&ate=AAAA-MM-DD"""
    a = request.args
    periodo = a.get("periodo", "hoje")
    ini, fim, _, _ = pv.resolver_periodo(periodo, a.get("de"), a.get("ate"))
    if fim == pv.date.today():
        pv.atualizar_hoje()          # relê hoje do ERP se passou 1 minuto
    return jsonify(pv.painel(periodo, a.get("cmp"), a.get("de"), a.get("ate")))
