"""
scripts/auth_routes.py
Blueprint de autenticação: login, logout, primeiro acesso (setup) e
gerenciamento de usuários. Também instala a guarda global de sessão.
"""
from functools import wraps
from urllib.parse import urlsplit
from flask import (Blueprint, render_template, request, redirect, url_for,
                   session, jsonify, g)
from scripts import auth, marca

auth_bp = Blueprint("auth", __name__)

# Endpoints acessíveis sem login.
PUBLICOS = {"auth.login", "auth.logout", "auth.setup", "static",
            # certificado da CA da loja: público, não é segredo (ver certificado_routes)
            "certificado.pagina", "certificado.baixar", "certificado.ok"}

# Arquivos de /assets liberados sem login: só as FONTES, para a tela de login e
# o setup carregarem a fonte do sistema (ali ninguém tem sessão ainda). Nunca o
# endpoint `assets` inteiro — a pasta guarda também planilha de vendas da loja.
ASSETS_PUBLICOS = ("fonts/",)

# Endpoints que NAO usam sessao de navegador porque tem autenticacao propria.
# Caso concreto: o programa de mesa da reclassificacao roda na maquina do
# operador e se identifica por token no cabecalho X-Token; a guarda de sessao
# devolveria 401 para ele. Nao ponha aqui rota que so tenha o nome do usuario
# como identificacao - o prefixo isenta da sessao, entao a rota precisa checar
# credencial por conta propria.
PREFIXOS_PUBLICOS = ("reclassificacao.api_", "agente.api_")

# ── Papéis ────────────────────────────────────────────────────────────────────
# Só o admin: contas e tudo que decide QUEM (ou que máquina) fala com o agente.
ENDPOINTS_ADMIN = {
    "auth.api_criar_usuario", "auth.api_excluir_usuario", "auth.api_acesso_agente",
    "auth.api_redefinir_senha",
    # nome da loja: sai na barra, no login e em todo relatório
    "auth.loja", "auth.loja_salvar",
    # restaurar sobrescreve um banco inteiro (débitos, vencidos...): só admin
    "backup.api_restaurar",
    "agente.pareamento_aprovar", "agente.pareamento_recusar", "agente.maquina_revogar",
    "reclassificacao.revogar_operador",
    # refaz pelo ERP os meses de venda que vieram de PDF
    "erp.painel_vendas_todas",
    # a estrutura merceológica: incluir/excluir/dividir manda produtos de volta
    # para a reclassificação
    "estrutura.painel_aplicar", "estrutura.painel_confirmar_erp",
    # data de corte das notas do ERP em Débitos: decide o que é procurado
    "debitos.erp_corte",
    # protocolo semanal confirmado: reabrir muda o que o financeiro recebeu
    "protocolo.painel_reabrir",
}
# Módulos inteiros só do admin (página e APIs).
PREFIXOS_ADMIN = ()
# O painel de vendas mostra o faturamento, a margem e a venda por operador:
# admin e o usuário "só painel" (papel `painel`). O usuário comum, não.
PREFIXOS_PAINEL = ("painel_vendas.",)
# O que o usuário "só painel" alcança. Todo o resto o manda de volta para o
# painel (página) ou recebe 403 (API). Login, logout, estáticos e as fontes já
# são públicos e passam antes.
PERMITIDOS_SO_PAINEL = ("painel_vendas.",)
# Precisa de ACESSO AO AGENTE: o que manda o robô digitar no RADGe ou mexe no
# controle dele. O painel /agente inteiro (menos a API da máquina, que tem
# token próprio) e, nos outros módulos, só as ações — ver a página não.
ENDPOINTS_AGENTE = {
    "reclassificacao.agente_comando", "reclassificacao.agente_parametros",
    "reclassificacao.liberar", "reclassificacao.devolver", "reclassificacao.erp_mapa",
    "reclassificacao.rev_previa", "reclassificacao.rev_aplicar",
    "reclassificacao.inc_previa", "reclassificacao.inc_aplicar",
    "reclassificacao.conf_previa", "reclassificacao.conf_aplicar",
    "vencidos.rodada_abrir", "vencidos.rodada_incluir",
    "vencidos.rodada_perda_abrir", "vencidos.rodada_perda_incluir",
    "vencidos.rodada_criar", "vencidos.rodada_perda_criar",
}


def permissoes_atuais():
    """{papel, admin, agente} de quem está logado (cache por requisição)."""
    if "_perm" not in g:
        u = session.get("usuario")
        g._perm = auth.permissoes(u) if u else {"papel": "", "admin": False, "agente": False,
                                                "painel": False, "so_painel": False}
    return g._perm


def _exigencia(ep):
    if ep in ENDPOINTS_ADMIN or (PREFIXOS_ADMIN and ep.startswith(PREFIXOS_ADMIN)):
        return "admin"
    if ep.startswith(PREFIXOS_PAINEL):
        return "painel"
    if ep in ENDPOINTS_AGENTE or (ep.startswith("agente.") and ".api_" not in ep):
        return "agente"
    return None


def _negar(exige):
    msg = {"admin": "Só o administrador pode fazer isso.",
           "painel": "Seu usuário não tem acesso ao painel de vendas. Peça ao administrador.",
           }.get(exige, "Seu usuário não tem acesso ao agente do ERP. Peça ao administrador.")
    if "/api/" in request.path or request.is_json:
        return jsonify({"ok": False, "erro": msg, "msg": msg}), 403
    return render_template("sistema/sem_acesso.html", msg=msg), 403


def _so_painel():
    """Usuário "só painel" fora do painel: página volta para o painel; API
    recebe 403. Se o módulo do painel não carregou, diz isso em vez de
    redirecionar para uma rota que não existe."""
    msg = "Este usuário só tem acesso ao painel de vendas."
    if "/api/" in request.path or request.is_json:
        return jsonify({"ok": False, "erro": msg, "msg": msg}), 403
    try:
        return redirect(url_for("painel_vendas.pagina"))
    except Exception:  # noqa: BLE001 — BuildError: módulo fora do ar
        return ("O painel de vendas está fora do ar no momento. "
                "Avise o administrador."), 503


# ── Pedido de outro site (CSRF) ───────────────────────────────────────────────
METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}


def origem_confiavel():
    """Recusa o pedido que GRAVA vindo de outra página.

    Sem isto, um site qualquer aberto num aparelho logado conseguia mandar um
    formulário para cá — o do catálogo, por exemplo, que troca o catálogo
    inteiro. O navegador manda `Origin` (ou ao menos `Referer`) em todo POST;
    ele tem de apontar para este mesmo endereço. Pedido SEM os dois cabeçalhos
    passa: é o agente das máquinas (que se autentica por token) ou um
    programa, não um navegador sendo usado por outro site."""
    if request.method in METODOS_SEGUROS:
        return True
    origem = request.headers.get("Origin")
    if origem is None:
        origem = request.headers.get("Referer")
        if origem is None:
            return True
    if origem == "null":
        return False
    return urlsplit(origem).netloc.lower() == (request.host or "").lower()


# ── Guarda global ─────────────────────────────────────────────────────────────
def instalar_guarda(app):
    """Exige login para tudo, menos os endpoints públicos. Enquanto não houver
    nenhum usuário, redireciona para a tela de primeiro acesso."""
    @app.before_request
    def _guarda():
        ep = request.endpoint or ""
        if not origem_confiavel():
            msg = "Pedido vindo de outro site recusado."
            if "/api/" in request.path or request.is_json:
                return jsonify({"ok": False, "erro": msg, "msg": msg}), 403
            return msg, 403
        if ep in PUBLICOS:
            return None
        if ep == "assets":
            arquivo = (request.view_args or {}).get("filename", "")
            if (arquivo.startswith(ASSETS_PUBLICOS)
                    and ".." not in arquivo.replace("\\", "/").split("/")):
                return None
        if ep.startswith(PREFIXOS_PUBLICOS):
            return None
        if session.get("usuario"):
            try:
                existe = permissoes_atuais().get("existe", True)
            except Exception:              # banco fora: a regra de cada rota decide
                existe = True
            if not existe:
                # Conta excluída com a sessão ainda aberta num aparelho: sai.
                session.clear()
                if "/api/" in request.path:
                    return jsonify({"ok": False, "erro": "Não autenticado."}), 401
                return redirect(url_for("auth.login", next=request.path))
            try:
                so_painel = permissoes_atuais().get("so_painel")
            except Exception:              # sem como conferir: a regra de cada rota decide
                so_painel = False
            if so_painel and not ep.startswith(PERMITIDOS_SO_PAINEL):
                return _so_painel()
            exige = _exigencia(ep)
            if exige:
                try:
                    perm = permissoes_atuais()
                except Exception:          # sem como conferir = não libera
                    perm = {"admin": False, "agente": False, "painel": False}
                if not perm.get(exige):
                    return _negar(exige)
            return None
        if auth.contar_usuarios() == 0:
            return None if ep == "auth.setup" else redirect(url_for("auth.setup"))
        if "/api/" in request.path:
            return jsonify({"ok": False, "erro": "Não autenticado."}), 401
        return redirect(url_for("auth.login", next=request.path))

    @app.context_processor
    def _perm_nos_templates():
        # `perm.admin` / `perm.agente` para esconder o que o usuário não pode
        # usar. Esconder é conforto; quem barra de verdade é a guarda acima.
        try:
            return {"perm": permissoes_atuais()}
        except Exception:
            return {"perm": {"papel": "", "admin": False, "agente": False,
                             "painel": False, "so_painel": False}}


def login_obrigatorio(f):
    """Decorator opcional para proteger rotas específicas (a guarda global já
    cobre o sistema todo; útil se a guarda for desativada)."""
    @wraps(f)
    def wrap(*args, **kwargs):
        if not session.get("usuario"):
            if "/api/" in request.path:
                return jsonify({"ok": False, "erro": "Não autenticado."}), 401
            return redirect(url_for("auth.login", next=request.path))
        return f(*args, **kwargs)
    return wrap


def _destino_seguro(alvo):
    """Só aceita redirecionamento interno (evita open-redirect)."""
    if alvo and alvo.startswith("/") and not alvo.startswith("//"):
        return alvo
    return "/"


# ── Primeiro acesso ───────────────────────────────────────────────────────────
@auth_bp.route("/setup", methods=["GET", "POST"])
def setup():
    if auth.contar_usuarios() > 0:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        usuario = request.form.get("usuario", "")
        senha   = request.form.get("senha", "")
        nome    = request.form.get("nome", "")
        loja    = request.form.get("loja", "")
        if loja.strip():
            ok, msg = marca.salvar_loja(loja, por="setup")
            if not ok:
                return render_template("sistema/setup.html", erro=msg, loja=loja)
        ok, msg = auth.criar_usuario(usuario, senha, nome=nome, papel="admin",
                                     criado_por="setup")
        if ok:
            u = auth.verificar(usuario, senha)
            session.permanent = True
            session["usuario"] = u["usuario"]
            session["nome"] = u["nome"]
            return redirect("/")
        return render_template("sistema/setup.html", erro=msg, loja=loja)
    return render_template("sistema/setup.html", erro=None, loja="")


# ── Login / logout ────────────────────────────────────────────────────────────
@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if auth.contar_usuarios() == 0:
        return redirect(url_for("auth.setup"))
    if session.get("usuario"):
        return redirect("/")
    if request.method == "POST":
        usuario = request.form.get("usuario", "")
        senha   = request.form.get("senha", "")
        ip      = request.remote_addr or ""
        espera  = auth.bloqueio_restante(usuario, ip)
        if espera:
            minutos = max(1, round(espera / 60))
            return render_template(
                "sistema/login.html", proximo=request.form.get("next", "/"),
                erro=f"Muitas tentativas erradas. Tente de novo em {minutos} min."), 429
        u = auth.verificar(usuario, senha)
        if u:
            auth.limpar_falhas(usuario)
            session.clear()
            session.permanent = True
            session["usuario"] = u["usuario"]
            session["nome"] = u["nome"]
            if auth.permissoes(u["usuario"]).get("so_painel"):
                return _so_painel()          # o `next` não vale: só há o painel
            return redirect(_destino_seguro(request.form.get("next", "/")))
        auth.registrar_falha(usuario, ip)
        return render_template("sistema/login.html", erro="Usuário ou senha inválidos.",
                               proximo=request.form.get("next", "/"))
    return render_template("sistema/login.html", erro=None,
                           proximo=request.args.get("next", "/"))


@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


# ── Identificação da loja (só admin) ──────────────────────────────────────────
@auth_bp.route("/sistema/loja")
def loja():
    return render_template("sistema/loja.html", loja=marca.nome_loja(),
                           limite=marca.LOJA_MAX)


@auth_bp.route("/sistema/loja/salvar", methods=["POST"])
def loja_salvar():
    d = request.get_json(silent=True) or {}
    ok, msg = marca.salvar_loja(d.get("nome", ""), por=session.get("usuario"))
    if not ok:
        return jsonify({"ok": False, "erro": msg}), 400
    return jsonify({"ok": True, "msg": msg, "nome": marca.nome_loja()})


# ── Gerenciamento de usuários ─────────────────────────────────────────────────
@auth_bp.route("/sistema/usuarios")
def usuarios():
    return render_template("sistema/usuarios.html",
                           usuarios=auth.listar_usuarios(),
                           atual=session.get("usuario"))


@auth_bp.route("/sistema/usuarios/api/criar", methods=["POST"])
def api_criar_usuario():
    d = request.get_json(silent=True) or {}
    # Conta nova é `usuario` ou `painel` (só o painel de vendas). Nunca admin
    # pela tela: o único admin é definido pela migração (auth.ADMIN_INICIAL).
    papel = d.get("papel") if d.get("papel") in ("usuario", "painel") else "usuario"
    ok, msg = auth.criar_usuario(
        d.get("usuario", ""), d.get("senha", ""),
        nome=d.get("nome", ""), papel=papel,
        criado_por=session.get("usuario"))
    if ok and d.get("acesso_agente") and papel == "usuario":
        auth.definir_acesso_agente(d.get("usuario", ""), True, por=session.get("usuario"))
    return jsonify({"ok": ok, "msg": msg})


@auth_bp.route("/sistema/usuarios/api/acesso-agente", methods=["POST"])
def api_acesso_agente():
    d = request.get_json(silent=True) or {}
    ok, msg = auth.definir_acesso_agente(d.get("usuario", ""), bool(d.get("permitir")),
                                         por=session.get("usuario"))
    return jsonify({"ok": ok, "msg": msg})


@auth_bp.route("/sistema/usuarios/api/senha", methods=["POST"])
def api_alterar_senha():
    d = request.get_json(silent=True) or {}
    # cada um só altera a própria senha
    ok, msg = auth.alterar_senha(session.get("usuario"), d.get("senha", ""))
    return jsonify({"ok": ok, "msg": msg})


@auth_bp.route("/sistema/usuarios/api/redefinir-senha", methods=["POST"])
def api_redefinir_senha():
    """O admin define uma senha nova para outra conta (quem esqueceu a senha).
    Só admin — está em ENDPOINTS_ADMIN."""
    d = request.get_json(silent=True) or {}
    alvo = (d.get("usuario") or "").strip().lower()
    ok, msg = auth.alterar_senha(alvo, d.get("senha", ""), por=session.get("usuario"))
    if ok:
        auth.limpar_falhas(alvo)
        msg = "Senha redefinida. Passe a senha nova para a pessoa."
    return jsonify({"ok": ok, "msg": msg})


@auth_bp.route("/sistema/usuarios/api/excluir", methods=["POST"])
def api_excluir_usuario():
    d = request.get_json(silent=True) or {}
    alvo = (d.get("usuario") or "").strip().lower()
    if alvo == session.get("usuario"):
        return jsonify({"ok": False, "msg": "Você não pode excluir a si mesmo."})
    ok, msg = auth.excluir_usuario(alvo, por=session.get("usuario"))
    return jsonify({"ok": ok, "msg": msg})
