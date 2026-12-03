"""
scripts/erp_routes.py
Blueprint /sistema/erp: a situação da leitura do banco do ERP (catálogo,
vendas, fornecedores, compras) e os botões para sincronizar agora.

Endpoints da tela se chamam `painel_*` — nunca `api_*` (CLAUDE.md, seção 10-B).
Reimportar TODOS os meses de venda substitui os meses que vieram de PDF: só
admin (`ENDPOINTS_ADMIN` em auth_routes).
"""
from flask import Blueprint, jsonify, render_template, request, session

from scripts import erp_sql, erp_sync

erp_bp = Blueprint("erp", __name__, url_prefix="/sistema/erp")


def _usuario():
    return session.get("usuario")


@erp_bp.route("/")
def pagina():
    from scripts import catalogo, relatorios_vendas as rv
    return render_template("sistema/erp.html", saude=erp_sync.saude(),
                           catalogo=catalogo.status(), meses=rv.meses_gravados(),
                           rotulo_mes=rv.rotulo_mes, origem_erp=erp_sync.ORIGEM_VENDAS)


@erp_bp.route("/api/saude")
def painel_saude():
    return jsonify(erp_sync.saude())


@erp_bp.route("/api/testar", methods=["POST"])
def painel_testar():
    if not erp_sql.configurado():
        return jsonify({"ok": False, "msg": erp_sync.saude().get("motivo", "")})
    return jsonify(erp_sql.testar())


@erp_bp.route("/api/sincronizar", methods=["POST"])
def painel_sincronizar():
    """{partes: [catalogo|vendas|fornecedores|compras]} — vazio = todas."""
    partes = (request.get_json(silent=True) or {}).get("partes") or list(erp_sync.PARTES)
    partes = [p for p in partes if p in erp_sync.PARTES]
    res = erp_sync.sincronizar(partes, usuario=_usuario())
    res["saude"] = erp_sync.saude()
    return jsonify(res)


@erp_bp.route("/api/vendas/todas", methods=["POST"])
def painel_vendas_todas():
    """Refaz todos os meses de venda desde ERP_VENDAS_DESDE pelo ERP."""
    res = erp_sync.sincronizar(["vendas"], todos_meses=True, usuario=_usuario())
    res["saude"] = erp_sync.saude()
    return jsonify(res)
