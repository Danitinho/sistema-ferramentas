"""
scripts/debitos_routes.py
Blueprint Flask do módulo de débitos e bonificações.
"""
import io

from flask import (Blueprint, render_template, request, jsonify, redirect,
                   url_for, session, send_file)
from scripts import debitos as db
from scripts import debitos_relatorio as rel
from scripts import debitos_pdf as dpdf

debitos_bp = Blueprint("debitos", __name__, url_prefix="/debitos")


def _usuario():
    """Autor da ação para a auditoria (None enquanto não houver login)."""
    return session.get("usuario")


def _erp_pendentes(cnpj=None):
    """Quantas notas do ERP esperam conferência (o aviso das páginas)."""
    try:
        from scripts import debitos_erp
        return debitos_erp.contar_pendentes(cnpj)
    except Exception:  # noqa: BLE001 — o aviso não pode derrubar a página
        return {"n": 0, "total": 0}


# ── Páginas ───────────────────────────────────────────────────────────────────

@debitos_bp.route("/")
def index():
    return render_template("debitos/debitos_index.html", empresas=db.resumo_empresas(),
                           erp_pend=_erp_pendentes())


@debitos_bp.route("/empresa/<path:cnpj>")   # path: o CNPJ contém '/'
def empresa(cnpj):
    emp = db.buscar_empresa(cnpj)
    if not emp:
        return redirect(url_for("debitos.index"))
    mes = request.args.get("mes", "")
    vend = request.args.get("vendedor", "")
    return render_template(
        "debitos/debitos_empresa.html",
        emp=emp,
        saldo=db.calcular_saldo(cnpj, vendedor=vend),
        debitos=db.listar_debitos(cnpj, mes=mes, vendedor=vend),
        creditos=db.listar_creditos(cnpj, vendedor=vend),
        tipos=db.TIPOS_PAGAMENTO,
        ref_label=db.REF_LABEL,
        meses=db.meses_debitos(cnpj),
        mes_atual=mes,
        vendedores=db.vendedores_empresa(cnpj),
        vendedor_atual=vend,
        erp_pend=_erp_pendentes(cnpj),
    )


def _cnpjs_da_query():
    """`?cnpj=` pode vir repetido: nenhum = todas as empresas, um = só ela,
    vários = as empresas selecionadas. Um `cnpj` só continua funcionando como
    antes (os links da quebra do consolidado usam isso)."""
    return [c for c in request.args.getlist("cnpj") if c.strip()] or None


def _montar():
    return rel.montar_relatorio(request.args.get("mes"), _cnpjs_da_query())


@debitos_bp.route("/relatorio")
def relatorio():
    """Fechamento do mês: débitos do mês + do mês anterior (que são pagos ao
    longo dele) + os pagamentos que abateram uns e outros."""
    r = _montar()
    if r["selecao"]:
        # abrir o relatório com 2+ empresas guarda a seleção no histórico; o
        # PDF e o Excel saem desta mesma tela, então não precisam gravar de novo
        rel.registrar_selecao(r["cnpjs"], _usuario())
    return render_template(
        "debitos/debitos_relatorio.html",
        rel=r,
        empresas=db.listar_empresas(),
        meses=rel.meses_disponiveis(),
        selecoes=rel.listar_selecoes(),
    )


@debitos_bp.route("/api/relatorio/selecao/remover", methods=["POST"])
def api_remover_selecao():
    chave = (request.get_json(silent=True) or {}).get("chave") or ""
    if not rel.remover_selecao(chave, _usuario()):
        return jsonify({"erro": "Seleção não encontrada no histórico."}), 404
    return jsonify({"ok": True})


# Duas vistas do mesmo `montar_relatorio`: o PDF é o documento de apresentação
# (capa executiva + as 3 partes) e o Excel é a planilha de análise (4 abas
# planas com autofiltro).
def _nome_arquivo(r, ext):
    if r["todas_empresas"]:
        sufixo = ""
    elif r["selecao"]:
        sufixo = f"_selecao_{len(r['cnpjs'])}_empresas"
    else:
        sufixo = "_" + "".join(c for c in r["escopo"][:20] if c.isalnum())
    return f"debitos_{r['mes']}{sufixo}.{ext}"


def _entregar(buf, nome, mimetype):
    # Em memória: no Windows um temporário aberto pelo send_file não pode ser
    # apagado depois (ficaria lixo em %TEMP%).
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=nome, mimetype=mimetype)


@debitos_bp.route("/relatorio/pdf")
def relatorio_pdf():
    """Documento de apresentação, em PDF."""
    if not dpdf.DISPONIVEL:
        return ("<h3>Relatório em PDF indisponível</h3>"
                "<p>A biblioteca <code>reportlab</code> não está instalada neste "
                "servidor. Instale com o python do serviço:<br>"
                "<code>python -m pip install -r requirements.txt</code> "
                "e reinicie o serviço.</p>"
                f"<p><small>{dpdf.ERRO_IMPORT}</small></p>", 503)
    r = _montar()
    buf = io.BytesIO()
    dpdf.gerar_pdf_relatorio(r, buf)
    return _entregar(buf, _nome_arquivo(r, "pdf"), "application/pdf")


@debitos_bp.route("/relatorio/excel")
def relatorio_excel():
    """Planilha de análise: débitos, pagamentos aplicados, resumo e crédito."""
    r = _montar()
    buf = io.BytesIO()
    rel.gerar_excel_relatorio(r, buf)
    return _entregar(
        buf, _nome_arquivo(r, "xlsx"),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ── API — Empresas ────────────────────────────────────────────────────────────

@debitos_bp.route("/api/empresa", methods=["POST"])
def api_add_empresa():
    d = request.get_json()
    ok, msg = db.adicionar_empresa(d.get("cnpj", ""), d.get("razao_social", ""), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/empresa/<path:cnpj>", methods=["DELETE"])   # path: o CNPJ contém '/'
def api_del_empresa(cnpj):
    ok, msg = db.excluir_empresa(cnpj, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


# ── API — Débitos ─────────────────────────────────────────────────────────────

@debitos_bp.route("/api/debito/vencimento", methods=["POST"])
def api_add_vencimento():
    d = request.get_json()
    ok, msg = db.adicionar_debito_vencimento(
        cnpj=d.get("cnpj", ""), nf_numero=d.get("nf_numero", ""),
        valor_total=d.get("valor_total", 0), obs=d.get("obs", ""), usuario=_usuario(),
        periodo_tipo=d.get("periodo_tipo"), periodo_inicio=d.get("periodo_inicio"),
        periodo_fim=d.get("periodo_fim"), vendedor=d.get("vendedor", ""),
    )
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/debito/rebaxa", methods=["POST"])  # typo legado — não renomear
def api_add_rebaxa():
    d = request.get_json()
    ok, msg = db.adicionar_debito_rebaxa(
        cnpj=d.get("cnpj", ""), produto=d.get("produto", ""),
        quantidade=d.get("quantidade", 0), valor_unit=d.get("valor_unit", 0),
        obs=d.get("obs", ""), usuario=_usuario(),
        periodo_tipo=d.get("periodo_tipo"), periodo_inicio=d.get("periodo_inicio"),
        periodo_fim=d.get("periodo_fim"), vendedor=d.get("vendedor", ""),
    )
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/debito/<id_debito>/editar", methods=["POST"])
def api_edit_debito(id_debito):
    d = request.get_json() or {}
    ok, msg = db.editar_debito(
        id_debito,
        valor_total=d.get("valor_total"), nf_numero=d.get("nf_numero"),
        produto=d.get("produto"), quantidade=d.get("quantidade"),
        valor_unit=d.get("valor_unit"), obs=d.get("obs", ""),
        periodo_tipo=d.get("periodo_tipo"), periodo_inicio=d.get("periodo_inicio"),
        periodo_fim=d.get("periodo_fim"), usuario=_usuario(),
        vendedor=d.get("vendedor", ""),
    )
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/debito/<id_debito>", methods=["DELETE"])
def api_del_debito(id_debito):
    ok, msg = db.excluir_debito(id_debito, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


# ── API — Pagamentos (créditos: bonificações etc.) ───────────────────────────

@debitos_bp.route("/api/pagamento", methods=["POST"])
@debitos_bp.route("/api/bonificacao", methods=["POST"])  # alias legado
def api_add_pagamento():
    d = request.get_json() or {}
    # `referencia` é o campo novo; aceita `nf_numero` do frontend legado.
    referencia = d.get("referencia") or d.get("nf_numero") or ""
    ok, msg = db.adicionar_pagamento(
        cnpj=d.get("cnpj", ""), valor_total=d.get("valor_total", 0),
        tipo=d.get("tipo", "bonificacao"), referencia=referencia,
        obs=d.get("obs", ""), debito_id=d.get("debito_id"), usuario=_usuario(),
        vendedor=d.get("vendedor", ""),
    )
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/pagamento/<id_pag>", methods=["DELETE"])
@debitos_bp.route("/api/bonificacao/<id_pag>", methods=["DELETE"])  # alias legado
def api_del_pagamento(id_pag):
    ok, msg = db.excluir_pagamento(id_pag, usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


# ── API — Alocações (quitação de débito por pagamento) ───────────────────────

@debitos_bp.route("/api/alocar", methods=["POST"])
def api_alocar():
    d = request.get_json() or {}
    ok, msg = db.alocar(d.get("pagamento_id", ""), d.get("debito_id", ""),
                        d.get("valor", 0), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/alocar/auto", methods=["POST"])
def api_alocar_auto():
    d = request.get_json() or {}
    ok, msg = db.alocar_automatico(d.get("pagamento_id", ""), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


@debitos_bp.route("/api/desalocar", methods=["POST"])
def api_desalocar():
    d = request.get_json() or {}
    ok, msg = db.desalocar(d.get("alocacao_id", ""), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg})


# ── Notas do ERP para conferir (debitos_erp.py) ──────────────────────────────
# Endpoints `erp_*`, nunca `api_*` (regra da seção 26). A data de corte é só
# do admin (ENDPOINTS_ADMIN); registrar e ignorar, quem usa Débitos.

def _situacao_erp():
    """Como está a procura no ERP, para a página dizer de quando é a foto."""
    try:
        from scripts import erp_sync
        s = erp_sync.saude()
        return {"configurado": s["configurado"], "motivo": s.get("motivo", ""),
                **{k: s["partes"].get("notas_debitos", {}).get(k)
                   for k in ("ok", "msg", "ultimo_ok_fmt", "tentativa_fmt")}}
    except Exception as e:  # noqa: BLE001 — sem ERP a fila continua legível
        return {"configurado": False, "motivo": str(e)}


@debitos_bp.route("/erp")
def erp():
    from scripts import debitos_erp
    return render_template(
        "debitos/debitos_erp.html",
        notas=debitos_erp.pendentes(request.args.get("cnpj") or None),
        ignoradas=debitos_erp.ignoradas(),
        fora=debitos_erp.vencidos_fora(),
        corte=debitos_erp.data_corte(),
        situacao=_situacao_erp(),
        filtro=db.buscar_empresa(request.args.get("cnpj")) if request.args.get("cnpj") else None,
    )


@debitos_bp.route("/erp/registrar", methods=["POST"])
def erp_registrar():
    """{itens: [{id, mes?, vendedor?}]} — um ou vários (o "Registrar todos")."""
    from scripts import debitos_erp
    d = request.get_json(silent=True) or {}
    itens = d.get("itens") or ([d] if d.get("id") else [])
    if not itens:
        return jsonify({"ok": False, "erro": "Nenhuma nota escolhida."}), 400
    feitos, erros = [], []
    for it in itens:
        ok, msg = debitos_erp.registrar(it.get("id"), usuario=_usuario(),
                                        mes=it.get("mes"), vendedor=it.get("vendedor"))
        (feitos if ok else erros).append({"id": it.get("id"), "msg": msg})
    return jsonify({"ok": not erros, "feitos": feitos, "erros": erros,
                    "msg": " ".join(x["msg"] for x in feitos + erros)})


@debitos_bp.route("/erp/ignorar", methods=["POST"])
def erp_ignorar():
    from scripts import debitos_erp
    d = request.get_json(silent=True) or {}
    ok, msg = debitos_erp.ignorar(d.get("id"), usuario=_usuario(), motivo=d.get("motivo", ""))
    return jsonify({"ok": ok, "msg": msg, **({} if ok else {"erro": msg})}), (200 if ok else 400)


@debitos_bp.route("/erp/voltar", methods=["POST"])
def erp_voltar():
    from scripts import debitos_erp
    d = request.get_json(silent=True) or {}
    ok, msg = debitos_erp.voltar_para_conferir(d.get("id"), usuario=_usuario())
    return jsonify({"ok": ok, "msg": msg, **({} if ok else {"erro": msg})}), (200 if ok else 400)


@debitos_bp.route("/erp/resumo")
def erp_resumo():
    """Para a faixa "pendente" do menu."""
    return jsonify({"ok": True, **_erp_pendentes()})


@debitos_bp.route("/erp/procurar", methods=["POST"])
def erp_procurar():
    """Procura agora (sem esperar a volta de meia hora do agendador)."""
    from scripts import erp_sync
    res = erp_sync.sincronizar(["notas_debitos"], usuario=_usuario())
    return jsonify({"ok": res.get("ok", False), "msg": res.get("msg", "")})


@debitos_bp.route("/erp/corte", methods=["POST"])
def erp_corte():
    from scripts import debitos_erp, erp_sync
    d = request.get_json(silent=True) or {}
    ok, msg = debitos_erp.definir_corte(d.get("data", ""), usuario=_usuario())
    if not ok:
        return jsonify({"ok": False, "erro": msg, "msg": msg}), 400
    res = erp_sync.sincronizar(["notas_debitos"], usuario=_usuario())
    return jsonify({"ok": True, "msg": msg + " " + res.get("msg", "")})
