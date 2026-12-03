"""
scripts/estrutura_routes.py
Blueprint /estrutura: a árvore da estrutura merceológica e as alterações
(incluir, renomear, excluir, dividir subseção) — CLAUDE.md seção 25.

Ver é livre; alterar é só admin (`painel_aplicar`, `painel_confirmar_erp` em
ENDPOINTS_ADMIN). Toda alteração tem prévia (`painel_previa`, só lê).

A ordem de excluir/dividir importa e mora aqui:
  1. prévia da realocação — se algum produto afetado está sendo gravado pelo
     agente, recusa tudo antes de mexer em qualquer coisa;
  2. realoca (tira o destino) ANTES de alterar a estrutura: assim nenhum item
     com destino num lugar que vai sumir pode ser reservado no meio;
  3. altera a estrutura;
  4. na divisão, liga os produtos realocados à divisão criada.
"""
from flask import Blueprint, jsonify, render_template, request, session

from scripts import estrutura

estrutura_bp = Blueprint("estrutura", __name__, url_prefix="/estrutura")


def _usuario():
    return session.get("usuario") or ""


def _corpo():
    return request.get_json(silent=True) or {}


def _grupos_erp():
    """Grupos do ERP, ou None se o ERP não estiver configurado/acessível."""
    try:
        from scripts import erp_sql, erp_sync
        if not erp_sql.configurado():
            return None
        return erp_sync.ler_grupos_erp()
    except Exception:  # noqa: BLE001 — sem ERP, a tela segue (no_erp fica NULL)
        return None


def _situacao(nivel, codigo, grupos):
    if grupos is None:
        return None, None
    nome = grupos.get(int(nivel), {}).get(str(codigo))
    return (1 if nome is not None else 0), (nome or None)


def _banco():
    from scripts import reclassificacao
    return reclassificacao.banco()


def _dados_arvore():
    try:
        from scripts import catalogo
        cont_erp = catalogo.contagem_por_grupo()
    except Exception:  # noqa: BLE001
        cont_erp = {}
    try:
        cont_lote = _banco().contagem_por_destino()
    except Exception:  # noqa: BLE001
        cont_lote = {}
    return {"arvore": estrutura.arvore(cont_erp, cont_lote), "resumo": estrutura.resumo(),
            "divisoes": estrutura.divisoes_abertas()}


@estrutura_bp.route("/")
def pagina():
    return render_template("estrutura/index.html", dados=_dados_arvore(),
                           max_divisao=estrutura.MAX_DIVISAO)


@estrutura_bp.route("/api/arvore")
def painel_arvore():
    return jsonify(_dados_arvore())


@estrutura_bp.route("/api/codigo")
def painel_codigo():
    """O que o ERP tem com esse código, e os próximos livres (para sugerir)."""
    nivel = int(request.args.get("nivel", 3))
    codigo = (request.args.get("codigo") or "").strip()
    grupos = _grupos_erp()
    ocupados = set((grupos or {}).get(nivel, {}))
    out = {"erp_disponivel": grupos is not None,
           "sugestoes": estrutura.sugerir_codigo(nivel, ocupados,
                                                 int(request.args.get("quantos", 1) or 1))}
    if codigo:
        out["no_erp"], out["erp_nome"] = _situacao(nivel, codigo, grupos)
        out["ja_existe"] = estrutura.no(nivel, codigo) is not None
    return jsonify(out)


def _executar(d, aplicar):
    acao = d.get("acao")
    nivel = int(d.get("nivel") or 0)
    codigo = str(d.get("codigo") or "").strip()
    usuario = _usuario()

    if acao == "renomear":
        if not aplicar:
            return {"ok": True, "afetados": 0, "msg": "Só o nome muda; nenhum produto é afetado."}
        ok, msg = estrutura.renomear(nivel, codigo, d.get("nome"), usuario)
        return {"ok": ok, "msg" if ok else "erro": msg}

    if acao == "incluir":
        grupos = _grupos_erp()
        no_erp, erp_nome = _situacao(nivel, codigo, grupos)
        aviso = ""
        if no_erp == 0:
            aviso = ("Esse código ainda não existe no ERP: o grupo fica marcado 'falta "
                     "cadastrar no ERP' e não serve de destino até ser cadastrado no RADGe.")
        elif erp_nome and estrutura.normalizar(erp_nome) != estrutura.normalizar(d.get("nome")):
            aviso = (f"No ERP esse código se chama '{erp_nome}'. Confira se é o grupo certo: "
                     "o produto será gravado nesse código.")
        if not aplicar:
            return {"ok": True, "afetados": 0, "aviso": aviso, "no_erp": no_erp,
                    "erp_nome": erp_nome}
        ok, msg, no = estrutura.incluir(nivel, codigo, d.get("nome"), d.get("pai"), usuario,
                                        no_erp=no_erp, erp_nome=erp_nome)
        return {"ok": ok, "msg" if ok else "erro": msg, "aviso": aviso}

    if acao in ("excluir", "dividir"):
        if acao == "dividir":
            nivel = 3
        trios = estrutura.trios_abaixo(nivel, codigo)
        no = estrutura.no(nivel, codigo)
        if not no:
            return {"ok": False, "erro": "esse grupo não existe (atualize a página)"}
        rotulo = f"{estrutura.NIVEIS[nivel]} {codigo} {no['nome']}"
        motivo = (f"estrutura: {rotulo} excluída" if acao == "excluir"
                  else f"estrutura: {rotulo} dividida")
        banco = _banco()
        filhos = d.get("filhos") or []
        situacao = {}
        if acao == "dividir":
            ok, msg, _ = estrutura.validar_divisao(codigo, filhos)
            if not ok:
                return {"ok": False, "erro": msg}
            grupos = _grupos_erp()
            situacao = {str(f.get("codigo") or "").strip(): _situacao(3, f.get("codigo"), grupos)
                        for f in filhos}
        prev = banco.realocar(trios, motivo)
        if acao == "dividir":
            prev["sem_erp"] = [c for c, (n, _) in situacao.items() if n == 0]
        if not aplicar or not prev.get("ok"):
            return prev
        res = banco.realocar(trios, motivo, por=usuario, aplicar=True)
        if not res.get("ok"):
            return res
        if acao == "excluir":
            ok, msg, _ = estrutura.excluir(nivel, codigo, usuario)
            return {**res, "ok": ok, "msg" if ok else "erro": msg}
        ok, msg, info = estrutura.dividir(codigo, filhos, usuario, situacao)
        if not ok:
            # só por corrida (outra pessoa incluiu o mesmo código entre a
            # validação e aqui): os produtos ficam na curadoria, sem destino
            return {**res, "ok": False, "erro": msg}
        banco.marcar_divisao(res.get("cods", []), info["divisao_id"])
        return {**res, "ok": True, "msg": msg, "divisao_id": info["divisao_id"]}

    return {"ok": False, "erro": "ação desconhecida"}


@estrutura_bp.route("/api/previa", methods=["POST"])
def painel_previa():
    res = _executar(_corpo(), aplicar=False)
    res.pop("cods", None)
    return jsonify(res)


@estrutura_bp.route("/api/aplicar", methods=["POST"])
def painel_aplicar():
    res = _executar(_corpo(), aplicar=True)
    res.pop("cods", None)
    res.pop("amostra", None)
    return jsonify(res)


@estrutura_bp.route("/api/erp/conferir", methods=["POST"])
def painel_conferir_erp():
    grupos = _grupos_erp()
    if grupos is None:
        return jsonify({"ok": False, "erro": "ERP não configurado ou fora do ar — veja "
                                             "Sistema > Dados do ERP."})
    r = estrutura.atualizar_situacao_erp(grupos)
    r["msg"] = (f"Conferido com o ERP: {r['falta_no_erp']} grupo(s) faltando lá."
                if r["falta_no_erp"] else "Conferido: todos os grupos existem no ERP.")
    return jsonify(r)


@estrutura_bp.route("/api/erp/confirmar", methods=["POST"])
def painel_confirmar_erp():
    d = _corpo()
    ok = estrutura.confirmar_erp(d.get("nivel"), d.get("codigo"), _usuario())
    return jsonify({"ok": ok, "msg": "Marcado como cadastrado no ERP." if ok
                    else "grupo não encontrado"})
