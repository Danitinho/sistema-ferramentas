"""
scripts/protocolo_routes.py
Blueprint do protocolo semanal (/protocolo). Lógica em scripts/protocolo.py.
Endpoints `painel_*`, nunca `api_*` (seção 26). Reabrir é só do admin.
"""
from datetime import date

from flask import (Blueprint, render_template, request, jsonify, redirect, url_for,
                   session, send_file)

from scripts import protocolo as pr

protocolo_bp = Blueprint("protocolo", __name__, url_prefix="/protocolo")


def _usuario():
    return session.get("usuario")


def _resp(ok, msg, **extra):
    return jsonify({"ok": ok, "msg": msg, **({} if ok else {"erro": msg}), **extra}), \
        (200 if ok else 400)


@protocolo_bp.route("/")
def index():
    protocolos = pr.listar()
    rascunho = next((p for p in protocolos if p["situacao"] == "rascunho"), None)
    return render_template("protocolo/index.html", protocolos=protocolos, rascunho=rascunho,
                           inicio=pr.inicio(), semanas=pr.semanas_para_gerar(protocolos),
                           erp_ok=_erp_configurado())


def _erp_configurado():
    try:
        from scripts import erp_sql
        return erp_sql.configurado()
    except Exception:  # noqa: BLE001
        return False


@protocolo_bp.route("/<int:pid>")
def ver(pid):
    rel = pr.montar(pid)
    if not rel:
        return redirect(url_for("protocolo.index"))
    return render_template("protocolo/ver.html", rel=rel, categorias=pr.CATEGORIAS,
                           rascunho=rel["situacao"] == "rascunho",
                           pode_reabrir=pr.listar()[0]["id"] == pid)


@protocolo_bp.route("/painel/gerar", methods=["POST"])
def painel_gerar():
    d = request.get_json(silent=True) or {}
    try:
        hoje = pr._data_txt(d.get("semana") or "")      # o sábado escolhido na tela
        ok, msg, pid = pr.gerar(usuario=_usuario(), desde=d.get("desde") or None,
                                hoje=date.fromisoformat(hoje) if hoje else None)
    except Exception as e:  # noqa: BLE001 — ERP fora do ar vira recado, não 500
        return _resp(False, f"Não consegui ler o ERP: {e}")
    return _resp(ok, msg, id=pid)


@protocolo_bp.route("/painel/<int:pid>/atualizar", methods=["POST"])
def painel_atualizar(pid):
    try:
        ok, msg = pr.atualizar(pid, usuario=_usuario())
    except Exception as e:  # noqa: BLE001
        return _resp(False, f"Não consegui ler o ERP: {e}")
    return _resp(ok, msg)


@protocolo_bp.route("/painel/<int:pid>/confirmar", methods=["POST"])
def painel_confirmar(pid):
    return _resp(*pr.confirmar(pid, usuario=_usuario()))


@protocolo_bp.route("/painel/<int:pid>/reabrir", methods=["POST"])
def painel_reabrir(pid):
    return _resp(*pr.reabrir(pid, usuario=_usuario()))


@protocolo_bp.route("/painel/<int:pid>/incluir", methods=["POST"])
def painel_incluir(pid):
    d = request.get_json(silent=True) or {}
    return _resp(*pr.adicionar_manual(
        pid, d.get("empresa"), d.get("numero"), d.get("valor"), d.get("parcelas") or [],
        d.get("obs", ""), d.get("categoria", "compra"), usuario=_usuario()))


@protocolo_bp.route("/painel/<int:pid>/verduras", methods=["POST"])
def painel_verduras(pid):
    d = request.get_json(silent=True) or {}
    return _resp(*pr.definir_verduras(pid, d.get("texto", ""), usuario=_usuario()))


@protocolo_bp.route("/painel/item/<int:item_id>/mover", methods=["POST"])
def painel_mover(item_id):
    d = request.get_json(silent=True) or {}
    return _resp(*pr.mover(item_id, d.get("secao", ""), usuario=_usuario()))


@protocolo_bp.route("/painel/item/<int:item_id>/obs", methods=["POST"])
def painel_obs(item_id):
    d = request.get_json(silent=True) or {}
    return _resp(*pr.editar_obs(item_id, d.get("obs", ""), usuario=_usuario()))


@protocolo_bp.route("/painel/item/<int:item_id>/parcelas", methods=["POST"])
def painel_parcelas(item_id):
    d = request.get_json(silent=True) or {}
    parcelas = None if d.get("do_erp") else (d.get("parcelas") or [])
    return _resp(*pr.editar_parcelas(item_id, parcelas, usuario=_usuario()))


@protocolo_bp.route("/painel/item/<int:item_id>/adiar", methods=["POST"])
def painel_adiar(item_id):
    d = request.get_json(silent=True) or {}
    return _resp(*pr.adiar(item_id, usuario=_usuario(), desfazer=bool(d.get("desfazer"))))


@protocolo_bp.route("/painel/item/<int:item_id>/excluir", methods=["POST"])
def painel_excluir(item_id):
    return _resp(*pr.excluir_manual(item_id, usuario=_usuario()))


def _baixar(pid, fmt):
    rel = pr.montar(pid)
    if not rel:
        return redirect(url_for("protocolo.index"))
    if fmt == "pdf":
        from scripts import protocolo_pdf, relatorio_pdf
        if not relatorio_pdf.DISPONIVEL:
            return ("O PDF precisa do pacote reportlab no servidor "
                    "(instale com o python do serviço e reinicie)."), 503
        import io
        buf = io.BytesIO()
        protocolo_pdf.gerar_pdf(rel, buf)
        buf.seek(0)
        return send_file(buf, mimetype="application/pdf", as_attachment=True,
                         download_name=rel["nome_arquivo"] + ".pdf")
    from scripts import marca
    buf = pr.gerar_excel(rel, nome_aba=marca.nome_loja() or "PROTOCOLO")
    return send_file(buf, as_attachment=True, download_name=rel["nome_arquivo"] + ".xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@protocolo_bp.route("/<int:pid>/pdf")
def pdf(pid):
    return _baixar(pid, "pdf")


@protocolo_bp.route("/<int:pid>/excel")
def excel(pid):
    return _baixar(pid, "excel")
