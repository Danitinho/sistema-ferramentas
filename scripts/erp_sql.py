"""
scripts/erp_sql.py
==================
Leitura do banco do ERP (RADGe, SQL Server 2019 na rede da loja) — SOMENTE
LEITURA.

O sistema não é ERP (CLAUDE.md, seção 1): ele LÊ o cadastro e as vendas do
RADGe para não depender de relatórios exportados à mão, e nunca escreve lá.
Essa garantia tem três camadas, de propósito — nenhuma depende das outras:

  1. O login (`opcao_leitura`) é só `db_datareader` no servidor: sem UPDATE,
     sem CREATE (conferido em 03/12/2026 com HAS_PERMS_BY_NAME).
  2. `ler` recusa qualquer coisa que não seja UM SELECT (`_validar`).
  3. A sessão abre com ApplicationIntent=ReadOnly.

Não atrapalhar quem está no caixa:
  • READ UNCOMMITTED: a leitura não pede trava compartilhada, então nunca
    segura uma gravação do ERP esperando. O preço é poder ler uma linha no
    meio de uma gravação — desprezível para uma foto de catálogo, que é
    refeita na rodada seguinte.
  • LOCK_TIMEOUT e DEADLOCK_PRIORITY LOW: se algo travar, quem desiste é esta
    leitura, nunca o ERP.
  • APP=SistemaFerramentas: quem olhar as sessões no servidor sabe de quem é.
  • As consultas pesadas (vendas) leem a tabela de BI do ERP, recalculada de
    madrugada, e não as tabelas do caixa.

Configuração (nada disso vai para o git):
  • `dados/erp_sql.json`: {"servidor", "porta", "banco", "usuario", "senha"}
    (todas opcionais; os padrões estão em PADRAO);
  • variáveis de ambiente ERP_SQL_SERVIDOR / _PORTA / _BANCO / _USUARIO /
    _SENHA vencem o arquivo (no serviço, `nssm set ... AppEnvironmentExtra`).
Sem senha em lugar nenhum = não configurado: o sistema segue com o que já tem
nos bancos locais e a tela diz por quê.

Driver: `pyodbc` + qualquer driver ODBC de SQL Server. O "SQL Server" que vem
com todo Windows basta (testado), então a máquina nova só precisa do pyodbc.
Sem pyodbc, DISPONIVEL=False e nada mais sai do ar.

Camada de lógica: NÃO importa Flask. Prints só em ASCII (seção 8).
"""
import json
import os
import re
import threading
import time

try:
    import pyodbc
    DISPONIVEL = True
except ImportError:          # pragma: no cover — depende da máquina
    pyodbc = None
    DISPONIVEL = False

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
CONFIG    = os.path.join(DADOS_DIR, "erp_sql.json")

PADRAO = {"servidor": "192.168.0.252", "porta": 51433,
          "banco": "ServidorSQL", "usuario": "opcao_leitura"}

# Do mais novo ao mais velho; o último vem com todo Windows.
DRIVERS = ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server",
           "ODBC Driver 13 for SQL Server", "ODBC Driver 11 for SQL Server",
           "SQL Server Native Client 11.0", "SQL Server")

TIMEOUT_CONEXAO_S = 10
TIMEOUT_CONSULTA_S = 180
LOCK_TIMEOUT_MS = 5000
LOTE = 5000


class ErroERP(Exception):
    """Falha ao falar com o banco do ERP (configuração, rede, consulta)."""


# ── Configuração ──────────────────────────────────────────────────────────────
def _ler_arquivo():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ErroERP(f"dados/erp_sql.json ilegível: {e}") from e


def _config():
    cfg = dict(PADRAO)
    cfg.update({k: v for k, v in _ler_arquivo().items() if v not in (None, "")})
    for chave in ("servidor", "porta", "banco", "usuario", "senha", "driver"):
        v = os.environ.get(f"ERP_SQL_{chave.upper()}")
        if v:
            cfg[chave] = v
    return cfg


def configuracao():
    """O que está configurado, SEM a senha — para a tela."""
    try:
        cfg = _config()
        erro = None
    except ErroERP as e:
        cfg, erro = dict(PADRAO), str(e)
    return {"servidor": cfg["servidor"], "porta": cfg["porta"], "banco": cfg["banco"],
            "usuario": cfg["usuario"], "tem_senha": bool(cfg.get("senha")),
            "pyodbc": DISPONIVEL, "erro": erro}


def configurado():
    c = configuracao()
    return c["pyodbc"] and c["tem_senha"] and not c["erro"]


# ── Conexão ───────────────────────────────────────────────────────────────────
_driver_escolhido = None


def _driver(cfg):
    global _driver_escolhido
    if cfg.get("driver"):
        return cfg["driver"]
    if _driver_escolhido is None:
        instalados = set(pyodbc.drivers())
        _driver_escolhido = next((d for d in DRIVERS if d in instalados), None)
        if not _driver_escolhido:
            raise ErroERP("Nenhum driver ODBC de SQL Server instalado nesta máquina.")
    return _driver_escolhido


def conectar():
    """Conexão de LEITURA, já com a sessão preparada para não travar o ERP."""
    if not DISPONIVEL:
        raise ErroERP("Falta o pacote pyodbc (pip install -r requirements.txt "
                      "com o python do serviço).")
    cfg = _config()
    if not cfg.get("senha"):
        raise ErroERP("Conexão com o ERP não configurada: falta a senha em "
                      "dados/erp_sql.json ou na variável ERP_SQL_SENHA.")
    cs = (f"DRIVER={{{_driver(cfg)}}};SERVER={cfg['servidor']},{cfg['porta']};"
          f"DATABASE={cfg['banco']};UID={cfg['usuario']};PWD={{{cfg['senha']}}};"
          "TrustServerCertificate=yes;ApplicationIntent=ReadOnly;APP=SistemaFerramentas")
    try:
        conn = pyodbc.connect(cs, timeout=TIMEOUT_CONEXAO_S, autocommit=True)
    except pyodbc.Error as e:
        raise ErroERP(f"Não conectei ao ERP em {cfg['servidor']},{cfg['porta']}: "
                      f"{_msg(e)}") from e
    conn.timeout = TIMEOUT_CONSULTA_S
    cur = conn.cursor()
    cur.execute("SET NOCOUNT ON; SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED; "
                f"SET LOCK_TIMEOUT {LOCK_TIMEOUT_MS}; SET DEADLOCK_PRIORITY LOW;")
    cur.close()
    return conn


def _msg(e):
    """Mensagem do driver sem o prefixo de estado ODBC e sem a senha."""
    s = str(e.args[1] if len(getattr(e, "args", ())) > 1 else e)
    s = re.sub(r"\[[^\]]*\]", "", s).strip()
    return s[:300]


# ── Só leitura ────────────────────────────────────────────────────────────────
_PROIBIDAS = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|exec|execute|grant|"
    r"revoke|deny|backup|restore|dbcc|shutdown|kill|reconfigure|openrowset|"
    r"opendatasource|openquery|bulk|into|waitfor|use)\b", re.I)


def _sem_literais(sql):
    """O SQL sem comentários e sem texto entre aspas (onde palavra proibida é
    só dado: 'DEVOLUÇÃO DE VENDA' não é um DELETE)."""
    s = re.sub(r"--[^\n]*", " ", sql)
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    return re.sub(r"'(?:[^']|'')*'", "''", s)


def _validar(sql):
    s = _sem_literais(sql).strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", s):
        raise ErroERP("Só consultas SELECT são permitidas no banco do ERP.")
    if ";" in s:
        raise ErroERP("Uma consulta por vez no banco do ERP.")
    m = _PROIBIDAS.search(s)
    if m:
        raise ErroERP(f"Palavra não permitida numa leitura do ERP: {m.group(1).upper()}.")


_lock = threading.Lock()     # uma leitura grande por vez: o ERP é da loja


def ler(sql, params=(), conn=None):
    """Lista de dicts. Recusa o que não for um SELECT."""
    _validar(sql)
    propria = conn is None
    with _lock:
        conn = conn or conectar()
        try:
            cur = conn.cursor()
            try:
                cur.execute(sql, params)
            except pyodbc.Error as e:
                raise ErroERP(f"Consulta ao ERP falhou: {_msg(e)}") from e
            nomes = [c[0] for c in cur.description]
            saida = []
            while True:
                bloco = cur.fetchmany(LOTE)
                if not bloco:
                    break
                saida.extend(dict(zip(nomes, r)) for r in bloco)
            cur.close()
            return saida
        finally:
            if propria:
                conn.close()


def testar():
    """Conecta e conta os produtos — o botão "Testar conexão"."""
    t = time.time()
    try:
        r = ler("SELECT COUNT(*) AS n, SYSDATETIME() AS agora FROM Produtos")
    except ErroERP as e:
        return {"ok": False, "msg": str(e)}
    cfg = _config()
    return {"ok": True, "produtos": r[0]["n"], "ms": int((time.time() - t) * 1000),
            "driver": _driver(cfg),
            "msg": f"Conectado ao ERP ({cfg['servidor']}): {r[0]['n']} produtos no cadastro."}
