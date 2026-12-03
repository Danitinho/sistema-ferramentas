"""
scripts/estrutura.py
====================
Estrutura merceológica (departamento > seção > subseção) — o cadastro.

Até 03/12/2026 a estrutura era o arquivo `dados/estrutura_grupos.json`, fixo.
Agora mora aqui, em `dados/estrutura.db`, e se edita pela tela `/estrutura`:
incluir, renomear, excluir e dividir (só subseção). O JSON virou a SEMENTE:
é lido uma vez, quando o banco nasce vazio.

O ERP NÃO guarda a hierarquia (conferido em 03/12/2026): as tabelas
`SubGrupo1/2/3` do RADGe são três listas soltas de códigos — as colunas que
ligariam a subseção à seção (`CODGRP2`) e a seção ao departamento (`CODGRP1`)
estão vazias. A árvore só existe aqui; o ERP só guarda o CÓDIGO de cada nível
no produto. Por isso:

  • o CÓDIGO é a identidade do nó e não se edita (é o que o agente digita no
    RADGe). Renomear muda só o nome; mudar de lugar = incluir + excluir;
  • código é único por nível (no ERP também: `SubGrupo3.CodGrp3` é chave);
  • um nó só serve de DESTINO quando o código existe no ERP (`no_erp`):
    incluído aqui com código que o RADGe não conhece, fica "falta cadastrar
    no ERP" e `Estrutura.validar` o recusa — o agente nunca digita um código
    que o ERP não conhece. `no_erp` NULL = nunca conferido (ERP não
    configurado): vale, como antes. A conferência roda a cada leitura do
    catálogo (`erp_sync`) e no botão da tela.

Os produtos afetados por excluir/dividir vão para a reclassificação
(`reclassificacao.FilaBanco.realocar`) — quem chama os dois é a camada de
rotas, que decide a ordem (ver `estrutura_routes`).

Convenções da seção 6: datas ISO, soft-delete, auditoria (`alteracoes`).
Camada de lógica: NÃO importa Flask.
"""
import difflib
import json
import os
import re
import sqlite3
import unicodedata
from datetime import datetime

from scripts import db_util

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
BANCO     = os.path.join(DADOS_DIR, "estrutura.db")
SEMENTE   = os.path.join(DADOS_DIR, "estrutura_grupos.json")

NIVEIS = {1: "departamento", 2: "seção", 3: "subseção"}
MAX_DIVISAO = 12


# ── Banco ─────────────────────────────────────────────────────────────────────
def _conn():
    os.makedirs(os.path.dirname(BANCO), exist_ok=True)
    conn = sqlite3.connect(BANCO)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    db_util.preparar(conn, BANCO, _init_schema)
    return conn


def _init_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS nos (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            nivel         INTEGER NOT NULL,       -- 1 dep, 2 seção, 3 subseção
            codigo        TEXT NOT NULL,          -- o CodGrp do ERP
            nome          TEXT NOT NULL,
            pai           TEXT,                   -- código do nó de nível-1
            no_erp        INTEGER,                -- 1 existe · 0 falta · NULL não conferido
            erp_nome      TEXT,
            erp_conferido_em TEXT,
            divisao_id    INTEGER,                -- nasceu de uma divisão
            criado_em     TEXT NOT NULL,
            criado_por    TEXT,
            atualizado_em TEXT,
            excluido_em   TEXT,
            excluido_por  TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_nos_ativo
            ON nos(nivel, codigo) WHERE excluido_em IS NULL;
        CREATE INDEX IF NOT EXISTS ix_nos_pai ON nos(nivel, pai);

        CREATE TABLE IF NOT EXISTS alteracoes (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            quando   TEXT NOT NULL,
            usuario  TEXT,
            acao     TEXT NOT NULL,
            nivel    INTEGER,
            codigo   TEXT,
            detalhe  TEXT
        );

        CREATE TABLE IF NOT EXISTS divisoes (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            quando       TEXT NOT NULL,
            usuario      TEXT,
            dep          TEXT, sec TEXT,
            sub_origem   TEXT NOT NULL,
            nome_origem  TEXT,
            filhos       TEXT NOT NULL,          -- JSON [{codigo, nome}]
            concluida_em TEXT
        );
    """)
    if not conn.execute("SELECT 1 FROM nos LIMIT 1").fetchone():
        _semear(conn)
    conn.commit()


def _semear(conn):
    """Primeira vez: a estrutura do JSON (8 · 35 · 114 em 03/12/2026)."""
    try:
        with open(SEMENTE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return                       # sem semente: nasce vazia, a tela permite incluir
    agora, linhas = _agora(), []
    for cod, nome in d.get("departamentos", {}).items():
        linhas.append((1, str(cod), nome, None))
    for cod, s in d.get("secoes", {}).items():
        linhas.append((2, str(cod), s["nome"], str(s["dep"])))
    for cod, s in d.get("subsecoes", {}).items():
        linhas.append((3, str(cod), s["nome"], str(s["sec"])))
    conn.executemany("INSERT INTO nos (nivel, codigo, nome, pai, criado_em, criado_por)"
                     " VALUES (?,?,?,?,?, 'semente')", [(*l, agora) for l in linhas])
    conn.execute("INSERT INTO alteracoes (quando, usuario, acao, detalhe) VALUES"
                 " (?, 'semente', 'semear', ?)",
                 (agora, f"{len(linhas)} nós de {os.path.basename(SEMENTE)}"))


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt(s):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", s or "")
    return f"{m[3]}/{m[2]}/{m[1]} {m[4]}:{m[5]}" if m else ""


def _auditar(conn, usuario, acao, nivel=None, codigo=None, detalhe=""):
    conn.execute("INSERT INTO alteracoes (quando, usuario, acao, nivel, codigo, detalhe)"
                 " VALUES (?,?,?,?,?,?)", (_agora(), usuario, acao, nivel, codigo,
                                           str(detalhe)[:1000]))


def normalizar(nome):
    """'Açúcar e Adoçantes' == 'ACUCAR E ADOCANTES' (o ERP grava sem acento)."""
    s = unicodedata.normalize("NFKD", str(nome or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().upper()


_PARADAS = {"E", "DE", "DA", "DO", "DAS", "DOS", "A", "O", "EM", "PARA", "P", "C", "COM"}


def _palavras(nome):
    s = re.sub(r"\([^)]*\)", " ", normalizar(nome))      # o que está entre parênteses é detalhe
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return [p[:-1] if len(p) > 3 and p.endswith("S") else p
            for p in s.split() if p not in _PARADAS]


def nomes_equivalentes(a, b):
    """O nome daqui e o do ERP dizem a mesma coisa? Tolera o que o RADGe faz
    com os nomes (conferido nos 157 grupos em 03/12/2026): acento e caixa,
    plural ("DOMESTICA"), hífen e barra ("POS BANHO"), "e"/"a" a mais ou a
    menos, complemento entre parênteses ("AUTOMOTIVO" × "Automotivo (Carro e
    Moto)"), um nome contido no outro ("CERVEJAS ESPECIAIS") e abreviação ou
    erro de digitação ("HORTFRUT", "INCETICIDAS" — semelhança >= 0,8). Sobra
    só o que é outro grupo: o 242 é "Aves e Peixes" aqui e "SUINOS E AVES" lá."""
    pa, pb = _palavras(a), _palavras(b)
    if not pa or not pb:
        return normalizar(a) == normalizar(b)
    if pa == pb or set(pa) <= set(pb) or set(pb) <= set(pa):
        return True
    return difflib.SequenceMatcher(None, " ".join(pa), " ".join(pb)).ratio() >= 0.8


# ── Leitura ───────────────────────────────────────────────────────────────────
def _ativos(conn):
    return conn.execute("SELECT * FROM nos WHERE excluido_em IS NULL").fetchall()


def ativos():
    """A estrutura válida no formato que `reclassificacao_estrutura` usa:
    {departamentos: {cod: nome}, secoes: {cod: {nome, dep}},
     subsecoes: {cod: {nome, sec, dep}}, sem_erp: {(nivel, cod)}}."""
    conn = _conn()
    try:
        nos = _ativos(conn)
    finally:
        conn.close()
    deps = {n["codigo"]: n["nome"] for n in nos if n["nivel"] == 1}
    secs = {n["codigo"]: {"nome": n["nome"], "dep": n["pai"]} for n in nos if n["nivel"] == 2}
    subs = {n["codigo"]: {"nome": n["nome"], "sec": n["pai"],
                          "dep": (secs.get(n["pai"]) or {}).get("dep")}
            for n in nos if n["nivel"] == 3}
    sem_erp = {(n["nivel"], n["codigo"]) for n in nos if n["no_erp"] == 0}
    return {"departamentos": deps, "secoes": secs, "subsecoes": subs, "sem_erp": sem_erp}


def no(nivel, codigo):
    conn = _conn()
    try:
        r = conn.execute("SELECT * FROM nos WHERE nivel=? AND codigo=? AND excluido_em IS NULL",
                         (int(nivel), str(codigo))).fetchone()
        return dict(r) if r else None
    finally:
        conn.close()


def caminho(nivel, codigo):
    """(dep, sec, sub) até o nó — sub/sec vazios acima do nível."""
    a = ativos()
    codigo = str(codigo)
    if int(nivel) == 3:
        s = a["subsecoes"].get(codigo)
        return (s["dep"], s["sec"], codigo) if s else None
    if int(nivel) == 2:
        s = a["secoes"].get(codigo)
        return (s["dep"], codigo, "") if s else None
    return (codigo, "", "") if codigo in a["departamentos"] else None


def trios_abaixo(nivel, codigo):
    """Todos os trios (dep, sec, sub) de subseções no nó e abaixo dele — os
    lugares que deixam de existir se o nó sair."""
    a = ativos()
    nivel, codigo = int(nivel), str(codigo)
    saida = []
    for sub, s in a["subsecoes"].items():
        if ((nivel == 3 and sub == codigo) or (nivel == 2 and s["sec"] == codigo)
                or (nivel == 1 and s["dep"] == codigo)):
            saida.append((s["dep"] or "", s["sec"] or "", sub))
    return saida


def arvore(contagem_erp=None, contagem_lote=None):
    """A árvore inteira para a tela, com as contagens por trio:
    `contagem_erp` {(dep,sec,sub): produtos hoje no ERP}, `contagem_lote`
    {(dep,sec,sub): itens do lote com destino ali, ainda não gravados}."""
    contagem_erp, contagem_lote = contagem_erp or {}, contagem_lote or {}
    conn = _conn()
    try:
        nos = _ativos(conn)
        divs = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM divisoes")}
    finally:
        conn.close()

    def base(n):
        return {"nivel": n["nivel"], "codigo": n["codigo"], "nome": n["nome"],
                "no_erp": n["no_erp"], "erp_nome": n["erp_nome"] or "",
                "erp_difere": bool(n["erp_nome"]) and not nomes_equivalentes(n["nome"], n["erp_nome"]),
                "divisao_id": n["divisao_id"], "produtos_erp": 0, "no_lote": 0}

    chave = lambda n: normalizar(n["nome"])          # noqa: E731
    deps = [base(n) for n in sorted((n for n in nos if n["nivel"] == 1), key=chave)]
    for d in deps:
        d["secoes"] = []
        for s in sorted((n for n in nos if n["nivel"] == 2 and n["pai"] == d["codigo"]), key=chave):
            sec = base(s)
            sec["subsecoes"] = []
            for u in sorted((n for n in nos if n["nivel"] == 3 and n["pai"] == s["codigo"]), key=chave):
                sub = base(u)
                trio = (d["codigo"], s["codigo"], u["codigo"])
                sub["produtos_erp"] = contagem_erp.get(trio, 0)
                sub["no_lote"] = contagem_lote.get(trio, 0)
                if u["divisao_id"] and u["divisao_id"] in divs:
                    sub["divisao_origem"] = divs[u["divisao_id"]]["nome_origem"]
                sec["subsecoes"].append(sub)
            sec["produtos_erp"] = sum(x["produtos_erp"] for x in sec["subsecoes"])
            sec["no_lote"] = sum(x["no_lote"] for x in sec["subsecoes"])
            d["secoes"].append(sec)
        d["produtos_erp"] = sum(x["produtos_erp"] for x in d["secoes"])
        d["no_lote"] = sum(x["no_lote"] for x in d["secoes"])
    return deps


def resumo():
    conn = _conn()
    try:
        n = {k: conn.execute("SELECT COUNT(*) FROM nos WHERE nivel=? AND excluido_em IS NULL",
                             (k,)).fetchone()[0] for k in NIVEIS}
        falta = conn.execute("SELECT COUNT(*) FROM nos WHERE no_erp=0 AND excluido_em IS NULL"
                             ).fetchone()[0]
        conf = conn.execute("SELECT MAX(erp_conferido_em) FROM nos").fetchone()[0]
        ult = conn.execute("SELECT * FROM alteracoes ORDER BY id DESC LIMIT 15").fetchall()
    finally:
        conn.close()
    return {"departamentos": n[1], "secoes": n[2], "subsecoes": n[3], "falta_no_erp": falta,
            "erp_conferido_fmt": _fmt(conf),
            "alteracoes": [{**dict(r), "quando_fmt": _fmt(r["quando"])} for r in ult]}


def divisao(div_id):
    conn = _conn()
    try:
        r = conn.execute("SELECT * FROM divisoes WHERE id=?", (int(div_id),)).fetchone()
    finally:
        conn.close()
    if not r:
        return None
    d = dict(r)
    d["filhos"] = json.loads(d["filhos"])
    d["quando_fmt"] = _fmt(d["quando"])
    return d


def divisoes_abertas():
    conn = _conn()
    try:
        rs = conn.execute("SELECT id FROM divisoes WHERE concluida_em IS NULL ORDER BY id"
                          ).fetchall()
    finally:
        conn.close()
    return [divisao(r["id"]) for r in rs]


def concluir_divisao(div_id):
    conn = _conn()
    try:
        conn.execute("UPDATE divisoes SET concluida_em=? WHERE id=? AND concluida_em IS NULL",
                     (_agora(), int(div_id)))
        conn.commit()
    finally:
        conn.close()


# ── Validação de entrada ──────────────────────────────────────────────────────
def _limpar_codigo(codigo):
    c = str(codigo or "").strip()
    if not re.fullmatch(r"\d{1,5}", c):
        return None
    return str(int(c))               # sem zero à esquerda: o ERP guarda número


def _limpar_nome(nome):
    return re.sub(r"\s+", " ", str(nome or "")).strip()


def _checar_novo(conn, nivel, codigo, nome, pai):
    """(codigo, nome, pai, erro)."""
    if nivel not in NIVEIS:
        return None, None, None, "nível inválido"
    cod = _limpar_codigo(codigo)
    if not cod:
        return None, None, None, f"código da {NIVEIS[nivel]} deve ser um número (até 5 dígitos)"
    nome = _limpar_nome(nome)
    if not nome:
        return None, None, None, f"informe o nome da {NIVEIS[nivel]}"
    if conn.execute("SELECT 1 FROM nos WHERE nivel=? AND codigo=? AND excluido_em IS NULL",
                    (nivel, cod)).fetchone():
        return None, None, None, f"já existe {NIVEIS[nivel]} com o código {cod}"
    if nivel > 1:
        pai = str(pai or "").strip()
        if not conn.execute("SELECT 1 FROM nos WHERE nivel=? AND codigo=? AND excluido_em IS NULL",
                            (nivel - 1, pai)).fetchone():
            return None, None, None, f"{NIVEIS[nivel - 1]} {pai or '?'} não existe"
    else:
        pai = None
    return cod, nome, pai, None


def sugerir_codigo(nivel, ocupados_erp=(), quantos=1):
    """Os próximos códigos livres AQUI e no ERP (o ERP tem centenas de grupos
    antigos fora da estrutura: reaproveitar um código desses gravaria o
    produto num grupo que, no RADGe, tem outro nome)."""
    conn = _conn()
    try:
        aqui = {r[0] for r in conn.execute("SELECT codigo FROM nos WHERE nivel=?", (int(nivel),))}
    finally:
        conn.close()
    usados = {int(c) for c in aqui | {str(c) for c in ocupados_erp} if str(c).isdigit()}
    prox, saida = (max(usados) + 1 if usados else 1), []
    while len(saida) < quantos:
        if prox not in usados:
            saida.append(str(prox))
        prox += 1
    return saida


# ── Alterações ────────────────────────────────────────────────────────────────
def _depois():
    """A estrutura em memória (validação) passa a refletir o banco."""
    try:
        from scripts import reclassificacao_estrutura
        reclassificacao_estrutura.recarregar()
    except Exception:  # noqa: BLE001
        pass


def incluir(nivel, codigo, nome, pai=None, usuario=None, no_erp=None, erp_nome=None):
    """(ok, msg, nó)."""
    nivel = int(nivel)
    conn = _conn()
    try:
        cod, nome, pai, erro = _checar_novo(conn, nivel, codigo, nome, pai)
        if erro:
            return False, erro, None
        conn.execute("INSERT INTO nos (nivel, codigo, nome, pai, no_erp, erp_nome,"
                     " erp_conferido_em, criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?,?)",
                     (nivel, cod, nome, pai, no_erp, erp_nome,
                      _agora() if no_erp is not None else None, _agora(), usuario))
        _auditar(conn, usuario, "incluir", nivel, cod,
                 f"{NIVEIS[nivel]} {cod} {nome}" + (f" em {pai}" if pai else ""))
        conn.commit()
    finally:
        conn.close()
    _depois()
    return True, f"{NIVEIS[nivel].capitalize()} {cod} — {nome} incluída.", no(nivel, cod)


def renomear(nivel, codigo, nome, usuario=None):
    nivel, nome = int(nivel), _limpar_nome(nome)
    if not nome:
        return False, "informe o nome"
    conn = _conn()
    try:
        r = conn.execute("SELECT nome FROM nos WHERE nivel=? AND codigo=? AND excluido_em IS NULL",
                         (nivel, str(codigo))).fetchone()
        if not r:
            return False, f"{NIVEIS.get(nivel, 'nó')} {codigo} não existe"
        if r["nome"] == nome:
            return True, "Nada mudou."
        conn.execute("UPDATE nos SET nome=?, atualizado_em=? WHERE nivel=? AND codigo=?"
                     " AND excluido_em IS NULL", (nome, _agora(), nivel, str(codigo)))
        _auditar(conn, usuario, "renomear", nivel, str(codigo), f"{r['nome']} -> {nome}")
        conn.commit()
    finally:
        conn.close()
    _depois()
    return True, "Nome alterado. O código não muda — renomeie também no ERP, se quiser o mesmo nome lá."


def excluir(nivel, codigo, usuario=None, motivo="excluir"):
    """Exclui o nó e tudo abaixo dele (soft-delete). (ok, msg, trios_que_sairam)."""
    nivel, codigo = int(nivel), str(codigo)
    trios = trios_abaixo(nivel, codigo)
    conn = _conn()
    try:
        if not conn.execute("SELECT 1 FROM nos WHERE nivel=? AND codigo=? AND excluido_em IS NULL",
                            (nivel, codigo)).fetchone():
            return False, f"{NIVEIS.get(nivel, 'nó')} {codigo} não existe", []
        agora = _agora()
        alvos = [(nivel, codigo)]
        if nivel == 1:
            secs = [r[0] for r in conn.execute("SELECT codigo FROM nos WHERE nivel=2 AND pai=?"
                                               " AND excluido_em IS NULL", (codigo,))]
            alvos += [(2, s) for s in secs]
            alvos += [(3, u) for s in secs for (u,) in conn.execute(
                "SELECT codigo FROM nos WHERE nivel=3 AND pai=? AND excluido_em IS NULL", (s,))]
        elif nivel == 2:
            alvos += [(3, u) for (u,) in conn.execute(
                "SELECT codigo FROM nos WHERE nivel=3 AND pai=? AND excluido_em IS NULL", (codigo,))]
        for nv, cd in alvos:
            conn.execute("UPDATE nos SET excluido_em=?, excluido_por=? WHERE nivel=? AND codigo=?"
                         " AND excluido_em IS NULL", (agora, usuario, nv, cd))
        _auditar(conn, usuario, motivo, nivel, codigo,
                 f"{len(alvos)} nó(s) fora da estrutura ({len(trios)} subseção(ões))")
        conn.commit()
    finally:
        conn.close()
    _depois()
    return True, f"{len(alvos)} nó(s) excluído(s).", trios


def validar_divisao(sub, filhos):
    """(ok, msg, filhos_limpos) — sem gravar nada. A rota chama ANTES de tirar
    o destino dos produtos: uma divisão recusada depois disso deixaria os
    produtos sem destino à toa."""
    sub = str(sub)
    filhos = list(filhos or [])
    if not 2 <= len(filhos) <= MAX_DIVISAO:
        return False, f"divida em 2 a {MAX_DIVISAO} subseções", None
    if not caminho(3, sub):
        return False, f"subseção {sub} não existe", None
    conn = _conn()
    try:
        limpos, vistos, nomes = [], set(), set()
        for f in filhos:
            cod, nome = _limpar_codigo(f.get("codigo")), _limpar_nome(f.get("nome"))
            if not cod or not nome:
                return False, "cada subseção nova precisa de código (número) e nome", None
            if cod == sub:
                return False, ("a subseção dividida sai da estrutura; as novas precisam de "
                               f"códigos diferentes de {sub}"), None
            if cod in vistos:
                return False, f"código {cod} repetido na divisão", None
            if normalizar(nome) in nomes:
                return False, f"nome '{nome}' repetido na divisão", None
            if conn.execute("SELECT 1 FROM nos WHERE nivel=3 AND codigo=? AND excluido_em IS NULL",
                            (cod,)).fetchone():
                return False, f"já existe subseção com o código {cod}", None
            vistos.add(cod)
            nomes.add(normalizar(nome))
            limpos.append({"codigo": cod, "nome": nome})
    finally:
        conn.close()
    return True, "", limpos


def dividir(sub, filhos, usuario=None, situacao_erp=None):
    """Troca a subseção `sub` por N novas (N >= 2) na MESMA seção.
    `filhos` = [{codigo, nome}]; `situacao_erp` = {codigo: (no_erp, erp_nome)}.
    (ok, msg, {divisao_id, trio_origem, novos: [trio]})."""
    sub = str(sub)
    ok, msg, limpos = validar_divisao(sub, filhos)
    if not ok:
        return False, msg, None
    dep, sec, _ = caminho(3, sub)
    situacao_erp = situacao_erp or {}
    conn = _conn()
    try:
        origem = conn.execute("SELECT nome FROM nos WHERE nivel=3 AND codigo=? AND excluido_em IS NULL",
                              (sub,)).fetchone()
        agora = _agora()
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute("INSERT INTO divisoes (quando, usuario, dep, sec, sub_origem,"
                           " nome_origem, filhos) VALUES (?,?,?,?,?,?,?)",
                           (agora, usuario, dep, sec, sub, origem["nome"],
                            json.dumps(limpos, ensure_ascii=False)))
        div_id = cur.lastrowid
        conn.execute("UPDATE nos SET excluido_em=?, excluido_por=? WHERE nivel=3 AND codigo=?"
                     " AND excluido_em IS NULL", (agora, usuario, sub))
        for f in limpos:
            no_erp, erp_nome = situacao_erp.get(f["codigo"], (None, None))
            conn.execute("INSERT INTO nos (nivel, codigo, nome, pai, no_erp, erp_nome,"
                         " erp_conferido_em, divisao_id, criado_em, criado_por)"
                         " VALUES (3,?,?,?,?,?,?,?,?,?)",
                         (f["codigo"], f["nome"], sec, no_erp, erp_nome,
                          agora if no_erp is not None else None, div_id, agora, usuario))
        _auditar(conn, usuario, "dividir", 3, sub,
                 f"{origem['nome']} -> " + ", ".join(f"{f['codigo']} {f['nome']}" for f in limpos))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    _depois()
    return True, (f"Subseção {sub} — {origem['nome']} dividida em {len(limpos)}."), {
        "divisao_id": div_id, "trio_origem": (dep, sec, sub),
        "novos": [(dep, sec, f["codigo"]) for f in limpos]}


# ── ERP ───────────────────────────────────────────────────────────────────────
def atualizar_situacao_erp(grupos):
    """`grupos` = {1: {cod: nome}, 2: {...}, 3: {...}} lidos de SubGrupo1/2/3.
    Marca cada nó ativo: existe no ERP (1) ou falta cadastrar (0)."""
    agora, mudou = _agora(), 0
    conn = _conn()
    try:
        for n in _ativos(conn):
            nomes = grupos.get(n["nivel"], {})
            existe = 1 if n["codigo"] in nomes else 0
            erp_nome = (nomes.get(n["codigo"]) or "").strip() or None
            if existe != n["no_erp"]:
                mudou += 1
                _auditar(conn, "conferência com o ERP", "erp", n["nivel"], n["codigo"],
                         "passou a existir no ERP" if existe else "não existe no ERP")
            conn.execute("UPDATE nos SET no_erp=?, erp_nome=?, erp_conferido_em=? WHERE id=?",
                         (existe, erp_nome, agora, n["id"]))
        conn.commit()
        falta = conn.execute("SELECT COUNT(*) FROM nos WHERE no_erp=0 AND excluido_em IS NULL"
                             ).fetchone()[0]
    finally:
        conn.close()
    _depois()
    return {"ok": True, "mudaram": mudou, "falta_no_erp": falta}


def confirmar_erp(nivel, codigo, usuario=None):
    """Para quando o ERP não está acessível: alguém afirma que o código já
    foi cadastrado no RADGe. A próxima conferência automática corrige se não."""
    conn = _conn()
    try:
        cur = conn.execute("UPDATE nos SET no_erp=1, erp_conferido_em=? WHERE nivel=? AND codigo=?"
                           " AND excluido_em IS NULL", (_agora(), int(nivel), str(codigo)))
        if cur.rowcount:
            _auditar(conn, usuario, "confirmar_erp", int(nivel), str(codigo),
                     "confirmado à mão que existe no ERP")
        conn.commit()
    finally:
        conn.close()
    _depois()
    return bool(cur.rowcount)
