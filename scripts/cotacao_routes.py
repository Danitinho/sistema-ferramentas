"""
scripts/cotacao_routes.py
Blueprint da cotação de compra (/cotacao): lista de cotações, a tela da
reunião (mapa item × fornecedor) e o fechamento.

Endpoints JSON são `painel_*`, nunca `api_*` (CLAUDE.md, seção 26).
"""
from flask import Blueprint, render_template, request, jsonify, session, send_file, abort

from scripts import cotacao as ct

cotacao_bp = Blueprint("cotacao", __name__, url_prefix="/cotacao")


def _usuario():
    return session.get("usuario")


def _corpo():
    return request.get_json(silent=True) or {}


@cotacao_bp.route("/")
def index():
    return render_template("cotacao/index.html", cotacoes=ct.listar(), hoje=ct._hoje())


@cotacao_bp.route("/<cid>")
def tela(cid):
    est = ct.estado(cid)
    if not est:
        abort(404)
    return render_template("cotacao/cotacao.html", est=est, cid=cid)


@cotacao_bp.route("/<cid>/excel")
def excel(cid):
    est = ct.estado(cid)
    if not est:
        abort(404)
    buf = ct.gerar_excel(est)
    return send_file(buf, as_attachment=True,
                     download_name=f"cotacao_{est['cotacao']['numero']}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ── JSON ──────────────────────────────────────────────────────────────────────
@cotacao_bp.route("/painel/nova", methods=["POST"])
def painel_criar():
    d = _corpo()
    ok, msg, cid = ct.criar(d.get("titulo"), d.get("data_reuniao"), d.get("obs"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "id": cid})


@cotacao_bp.route("/painel/<cid>/estado")
def painel_estado(cid):
    est = ct.estado(cid)
    if not est:
        return jsonify({"ok": False, "erro": "Cotação não encontrada."}), 404
    est["ok"] = True
    return jsonify(est)


@cotacao_bp.route("/painel/<cid>/editar", methods=["POST"])
def painel_editar(cid):
    d = _corpo()
    ok, msg = ct.editar(cid, d.get("titulo"), d.get("data_reuniao"), d.get("obs"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/<cid>/status", methods=["POST"])
def painel_status(cid):
    acao = _corpo().get("acao")
    fn = {"fechar": ct.fechar, "reabrir": ct.reabrir, "cancelar": ct.cancelar}.get(acao)
    if not fn:
        return jsonify({"ok": False, "msg": "Ação desconhecida."})
    ok, msg = fn(cid, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/<cid>/janela", methods=["POST"])
def painel_janela(cid):
    d = _corpo()
    ok, msg = ct.configurar(cid, d.get("meses_venda"), d.get("meses_compra"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/produtos")
def painel_produtos():
    """Busca no catálogo pelo nome (todas as palavras)."""
    return jsonify({"ok": True, "produtos": ct.buscar_produtos(request.args.get("q", ""))})


@cotacao_bp.route("/painel/<cid>/item", methods=["POST"])
def painel_item(cid):
    d = _corpo()
    ok, msg, iid = ct.adicionar_item(cid, d.get("codigo_barras"), d.get("produto"),
                                     d.get("quantidade"), d.get("unidade") or "un",
                                     d.get("embalagem"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "id": iid})


@cotacao_bp.route("/painel/<cid>/itens", methods=["POST"])
def painel_itens(cid):
    ok, msg, det = ct.adicionar_lista(cid, _corpo().get("codigos"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, **det})


@cotacao_bp.route("/painel/item/<iid>", methods=["POST", "DELETE"])
def painel_item_mudar(iid):
    if request.method == "DELETE":
        ok, msg = ct.excluir_item(iid, usuario=_usuario())
    else:
        d = _corpo()
        ok, msg = ct.editar_item(iid, d.get("quantidade"), d.get("unidade"), d.get("embalagem"),
                                 d.get("produto"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/item/<iid>/decidir", methods=["POST"])
def painel_decidir(iid):
    d = _corpo()
    ok, msg = ct.definir_vencedor(iid, d.get("oferta_id"), bool(d.get("sem_compra")),
                                  d.get("motivo"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/<cid>/melhores", methods=["POST"])
def painel_melhores(cid):
    ok, msg, n = ct.escolher_melhores(cid, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "n": n})


@cotacao_bp.route("/painel/<cid>/participante", methods=["POST"])
def painel_participante(cid):
    d = _corpo()
    ok, msg, pid = ct.adicionar_participante(cid, d.get("fornecedor_id"), d.get("vendedor"),
                                             usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "id": pid})


@cotacao_bp.route("/painel/participante/<pid>", methods=["POST", "DELETE"])
def painel_participante_mudar(pid):
    if request.method == "DELETE":
        ok, msg = ct.excluir_participante(pid, usuario=_usuario())
    else:
        d = _corpo()
        ok, msg = ct.editar_participante(pid, d.get("vendedor"), d.get("prazo_pagamento"),
                                         d.get("verba"), d.get("verba_desc"), d.get("obs"),
                                         usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/participante/<pid>/pedido", methods=["POST"])
def painel_pedido(pid):
    d = _corpo()
    ok, msg = ct.marcar_pedido(pid, d.get("referencia"), bool(d.get("desfazer")), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@cotacao_bp.route("/painel/participante/<pid>/debito", methods=["POST"])
def painel_debito(pid):
    ok, msg, cnpj = ct.gerar_debito(pid, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "cnpj": cnpj})


@cotacao_bp.route("/painel/oferta", methods=["POST"])
def painel_oferta():
    d = _corpo()
    ok, msg, oid = ct.registrar_oferta(d.get("item_id"), d.get("participante_id"), d.get("preco"),
                                       d.get("bonif_compra"), d.get("bonif_ganha"),
                                       d.get("bonif_valor"), d.get("beneficio"), d.get("obs"),
                                       usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, "id": oid})


@cotacao_bp.route("/painel/oferta/<oid>", methods=["DELETE"])
def painel_oferta_retirar(oid):
    ok, msg = ct.retirar_oferta(oid, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})
