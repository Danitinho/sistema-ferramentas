"""Base dos relatorios avulsos: leitura SOMENTE dos bancos do sistema.

Nada aqui importa o app nem os modulos de scripts/ (importar o app roda
migracoes). Os bancos sao abertos com `mode=ro`: o SQLite recusa qualquer
escrita, entao um relatorio nao tem como alterar dado da loja.

Uso, dentro de um relatorio em relatorios/:

    from _base import ler, conectar, saida, nome_dep
    linhas = ler("catalogo", "SELECT * FROM produtos WHERE dep = ?", ("6",))
"""
import json
import os
import sqlite3
from datetime import datetime

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS = os.path.join(RAIZ, "dados")
PASTA_SAIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saida")

BANCOS = {
    "catalogo": os.path.join(DADOS, "catalogo.db"),          # produtos (foto do ERP)
    "vendas": os.path.join(DADOS, "relatorios", "vendas.db"),  # Curva ABC mes a mes
    "vencidos": os.path.join(DADOS, "vencidos.db"),          # avisos, vencidos, rebaixas
    "perdas": os.path.join(DADOS, "perdas.db"),
    "debitos": os.path.join(DADOS, "debitos.db"),
    "fornecedores": os.path.join(DADOS, "fornecedores.db"),
    "reclassificacao": os.path.join(DADOS, "reclassificacao.db"),
    "agente": os.path.join(DADOS, "agente.db"),
}


def conectar(banco):
    """Conexao somente leitura (linhas como dict-like sqlite3.Row)."""
    caminho = BANCOS[banco]
    if not os.path.exists(caminho):
        raise FileNotFoundError(f"banco nao encontrado: {caminho}")
    uri = "file:" + caminho.replace("\\", "/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    return conn


def ler(banco, sql, params=()):
    """Executa uma consulta e devolve lista de dicts."""
    with conectar(banco) as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def anexar(conn, apelido, banco):
    """Anexa outro banco (tambem so leitura) para JOIN entre bancos.

    Ex.: conn = conectar("vendas"); anexar(conn, "cat", "catalogo")
         ... JOIN cat.produtos p ON p.codigo_interno = v.codigo
    """
    uri = "file:" + BANCOS[banco].replace("\\", "/") + "?mode=ro"
    conn.execute("ATTACH DATABASE ? AS " + apelido, (uri,))


# --- estrutura merceologica (nomes de departamento/secao/subsecao) ---------
_estrutura = None


def estrutura():
    """A estrutura de hoje: `dados/estrutura.db` (editavel em /estrutura desde
    03/12/2026), lida em mode=ro; sem ele, o JSON que foi a semente."""
    global _estrutura
    if _estrutura is None:
        caminho = os.path.join(DADOS, "estrutura.db")
        if os.path.exists(caminho):
            conn = sqlite3.connect("file:" + caminho.replace("\\", "/") + "?mode=ro", uri=True)
            try:
                nos = conn.execute("SELECT nivel, codigo, nome, pai FROM nos"
                                   " WHERE excluido_em IS NULL").fetchall()
            finally:
                conn.close()
            secs = {c: {"nome": n, "dep": p} for nv, c, n, p in nos if nv == 2}
            _estrutura = {
                "departamentos": {c: n for nv, c, n, p in nos if nv == 1},
                "secoes": secs,
                "subsecoes": {c: {"nome": n, "sec": p, "dep": (secs.get(p) or {}).get("dep")}
                              for nv, c, n, p in nos if nv == 3}}
        else:
            with open(os.path.join(DADOS, "estrutura_grupos.json"), encoding="utf-8") as f:
                _estrutura = json.load(f)
    return _estrutura


def nome_dep(cod):
    return estrutura()["departamentos"].get(str(cod or ""), "")


def nome_sec(cod):
    return (estrutura()["secoes"].get(str(cod or "")) or {}).get("nome", "")


def nome_sub(cod):
    return (estrutura()["subsecoes"].get(str(cod or "")) or {}).get("nome", "")


# --- saida -----------------------------------------------------------------
def saida(nome_arquivo):
    """Caminho em relatorios/saida/ (criada se faltar), prefixado com a data."""
    os.makedirs(PASTA_SAIDA, exist_ok=True)
    return os.path.join(PASTA_SAIDA, datetime.now().strftime("%Y-%m-%d_") + nome_arquivo)


def foto_catalogo():
    """Data da ultima importacao do catalogo (o relatorio deve dizer de quando e)."""
    r = ler("catalogo", "SELECT MAX(quando) AS em FROM importacoes")
    return r[0]["em"] if r else None


def brl(v):
    if v is None:
        return "-"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s
