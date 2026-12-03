"""
scripts/compras.py
==================
Espelho LOCAL do histórico de compras do ERP (notas de entrada do RADGe):
quanto a loja pagou, a quem e quando, por produto. Alimentado pelo `erp_sync`
uma vez por dia (parte "compras"); quem consome é a cotação (/cotacao), que
põe ao lado de cada oferta o último preço pago e o menor do período.

Como o catálogo, é uma FOTO do ERP, não um fato histórico da loja: sem
soft-delete, refeita inteira a cada leitura (`substituir`, transação única).
ERP vazio ou fora do ar mantém a foto anterior. Toda consulta devolve
`atualizado_em`.

O que entra (conferido no ERP em 03/12/2026):
  • notas com `CodTipoNF` de COMPRA (1102, 2102, 1403, 2403) e de
    BONIFICAÇÃO (1910, 2910); devolução (5xxx), transferência e os tipos
    internos ficam de fora. Nota cancelada também.
  • custo por UNIDADE = (ValorTotal + IPI + ST) / (QtdCx × QtdEmbalag).
    `ValorCaixa / QtdEmbalag` bate com o custo do cadastro (ex.: 135/12 =
    11,25). O `CustoLiquido` do ERP vem vazio nas notas recentes.
  • só as lojas de `erp_sync.VENDAS_LOJAS` (a mesma decisão das vendas).
  • ARMADILHA (medida em 03/12/2026): há notas em que a caixa entra como 1
    unidade (`QtdEmbalag` = 1 e o preço da caixa: 6 un a R$ 125 de um item
    que sai a R$ 5/un). Por isso "último" e "menor" ignoram o custo mais de
    `FORA_DA_CURVA` vezes acima/abaixo da mediana do produto — o hortifrúti
    sazonal (1,35 com mediana 3,60) continua valendo. Ignorado ≠ apagado: a
    linha fica no banco e conta em `fora_da_curva`.

Camada de lógica: NÃO importa Flask.
"""
import os
import sqlite3
import statistics
from datetime import datetime

from scripts import db_util

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
BANCO = os.path.join(DADOS_DIR, "compras.db")

TIPOS_COMPRA = (1102, 2102, 1403, 2403)
TIPOS_BONIFICACAO = (1910, 2910)
FORA_DA_CURVA = 3.0


def _conn():
    os.makedirs(os.path.dirname(BANCO), exist_ok=True)
    conn = sqlite3.connect(BANCO)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    db_util.preparar(conn, BANCO, _init_schema)
    return conn


def _init_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS itens (
            codigo_interno TEXT NOT NULL,     -- CodProd (= catalogo.codigo_interno)
            data           TEXT NOT NULL,     -- AAAA-MM-DD (entrada da nota)
            nf             TEXT,
            cod_for        TEXT,              -- CodFor (= fornecedores.numero)
            fornecedor     TEXT,              -- nome no ERP (fantasia, se houver)
            tipo           TEXT NOT NULL,     -- compra | bonificacao
            quantidade     REAL,              -- em UNIDADES (QtdCx x QtdEmbalag)
            embalagem      REAL,              -- unidades por caixa na nota
            custo_un       REAL,              -- (total + IPI + ST) / unidades
            loja           TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_compra_cod ON itens(codigo_interno, data);
        -- as últimas compras de cada produto em TODO o histórico do ERP (não
        -- só na janela de `itens`): de quem e por quanto foi a última compra
        -- do produto que não é comprado há mais de um ano
        CREATE TABLE IF NOT EXISTS ultimas (
            codigo_interno TEXT NOT NULL,
            data           TEXT NOT NULL,
            nf             TEXT,
            cod_for        TEXT,
            fornecedor     TEXT,
            quantidade     REAL,
            embalagem      REAL,
            custo_un       REAL,
            loja           TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_ult_cod ON ultimas(codigo_interno, data);
        CREATE TABLE IF NOT EXISTS importacoes (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            quando   TEXT NOT NULL,
            usuario  TEXT,
            desde    TEXT,
            linhas   INTEGER,
            gravados INTEGER
        );
    """)
    conn.commit()


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt_dt(s):
    try:
        return datetime.strptime((s or "")[:16], "%Y-%m-%d %H:%M").strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return s or ""


def substituir(registros, desde=None, usuario=None, ultimas=None):
    """Troca a foto inteira numa transação. Lista vazia NÃO apaga a foto
    anterior (ERP sem resposta não pode zerar o histórico). `ultimas` (as
    últimas compras de cada produto em todo o histórico) só é trocada quando
    vem com linhas."""
    regs = [r for r in registros if r.get("codigo_interno") and r.get("data")]
    if not regs:
        return {"ok": False, "msg": "O ERP não devolveu nenhuma compra; o histórico anterior foi mantido."}
    conn = _conn()
    try:
        with conn:
            conn.execute("DELETE FROM itens")
            conn.executemany(
                "INSERT INTO itens (codigo_interno, data, nf, cod_for, fornecedor, tipo, quantidade,"
                " embalagem, custo_un, loja) VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(r["codigo_interno"], r["data"], r.get("nf"), r.get("cod_for"), r.get("fornecedor"),
                  r.get("tipo") or "compra", r.get("quantidade"), r.get("embalagem"),
                  r.get("custo_un"), r.get("loja")) for r in regs])
            ult = [u for u in (ultimas or []) if u.get("codigo_interno") and u.get("data")]
            if ult:
                conn.execute("DELETE FROM ultimas")
                conn.executemany(
                    "INSERT INTO ultimas (codigo_interno, data, nf, cod_for, fornecedor, quantidade,"
                    " embalagem, custo_un, loja) VALUES (?,?,?,?,?,?,?,?,?)",
                    [(u["codigo_interno"], u["data"], u.get("nf"), u.get("cod_for"), u.get("fornecedor"),
                      u.get("quantidade"), u.get("embalagem"), u.get("custo_un"), u.get("loja"))
                     for u in ult])
            conn.execute("INSERT INTO importacoes (quando, usuario, desde, linhas, gravados)"
                         " VALUES (?,?,?,?,?)", (_agora(), usuario, desde, len(registros), len(regs)))
        produtos = conn.execute("SELECT COUNT(DISTINCT codigo_interno) FROM itens").fetchone()[0]
    finally:
        conn.close()
    return {"ok": True, "gravados": len(regs), "produtos": produtos,
            "msg": f"Histórico de compras: {len(regs)} item(ns) de nota, {produtos} produto(s)."}


def status():
    conn = _conn()
    try:
        r = conn.execute("SELECT * FROM importacoes ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    if not r:
        return {"atualizado_em": None, "atualizado_fmt": "", "desde": None}
    return {"atualizado_em": r["quando"], "atualizado_fmt": _fmt_dt(r["quando"]), "desde": r["desde"]}


def ultimas_compras(codigos_internos):
    """{codigo_interno: [compra, ...]} — as últimas compras de cada produto em
    TODO o histórico do ERP, mais recente primeiro. Cada compra traz
    `fora_da_curva` pela mesma regra de `historico` (mediana dessas linhas e
    das do período espelhado, juntas)."""
    cods = sorted({str(c) for c in (codigos_internos or []) if c})
    linhas, custos = [], {}
    conn = _conn()
    try:
        for i in range(0, len(cods), 900):
            parte = cods[i:i + 900]
            marca = ",".join("?" * len(parte))
            linhas += conn.execute(f"SELECT * FROM ultimas WHERE codigo_interno IN ({marca})"
                                   " ORDER BY data DESC, quantidade DESC", parte).fetchall()
            for cod, cu in conn.execute(
                    f"SELECT codigo_interno, custo_un FROM itens WHERE codigo_interno IN ({marca})"
                    " AND tipo = 'compra' AND custo_un > 0", parte):
                custos.setdefault(cod, []).append(cu)
    finally:
        conn.close()
    for r in linhas:
        if r["custo_un"]:
            custos.setdefault(r["codigo_interno"], []).append(r["custo_un"])
    mediana = {c: statistics.median(v) for c, v in custos.items() if len(v) >= 3}
    saida = {}
    for r in linhas:
        med = mediana.get(r["codigo_interno"])
        fora = bool(r["custo_un"] and med
                    and not (med / FORA_DA_CURVA <= r["custo_un"] <= med * FORA_DA_CURVA))
        saida.setdefault(r["codigo_interno"], []).append({
            "data": r["data"], "fornecedor": r["fornecedor"], "cod_for": r["cod_for"], "nf": r["nf"],
            "tipo": "compra", "quantidade": r["quantidade"], "embalagem": r["embalagem"],
            "custo_un": r["custo_un"], "fora_da_curva": fora})
    return saida


def historico(codigos_internos):
    """{codigo_interno: resumo} das compras de cada produto no período espelhado.

    resumo = {
      "ultima":  {data, custo_un, fornecedor, cod_for, nf} | None   (última COMPRA)
      "menor":   {data, custo_un, fornecedor, cod_for}     | None   (menor custo pago)
      "fora_da_curva": n   (linhas ignoradas: embalagem trocada na nota, ver o topo)
      "por_fornecedor": [{cod_for, fornecedor, ultima_data, ultimo_custo,
                          menor_custo, compras, bonificado_un}]  (mais recente primeiro)
      "linhas": [{data, fornecedor, cod_for, nf, tipo, quantidade, embalagem,
                  custo_un, fora_da_curva}]   (cada item de nota, mais recente primeiro)
    }
    Bonificação não entra em "última" nem em "menor" (não é preço), mas conta
    em `bonificado_un` do fornecedor."""
    cods = sorted({str(c) for c in (codigos_internos or []) if c})
    linhas = []
    conn = _conn()
    try:
        for i in range(0, len(cods), 900):
            parte = cods[i:i + 900]
            linhas += conn.execute(
                f"SELECT * FROM itens WHERE codigo_interno IN ({','.join('?' * len(parte))})"
                " ORDER BY data DESC, quantidade DESC", parte).fetchall()
    finally:
        conn.close()
    custos = {}
    for r in linhas:
        if r["tipo"] == "compra" and r["custo_un"]:
            custos.setdefault(r["codigo_interno"], []).append(r["custo_un"])
    mediana = {c: statistics.median(v) for c, v in custos.items()}
    saida = {}
    for r in linhas:
        h = saida.setdefault(r["codigo_interno"], {"ultima": None, "menor": None, "_forn": {},
                                                   "fora_da_curva": 0, "linhas": []})
        med = mediana.get(r["codigo_interno"])
        fora = bool(r["tipo"] == "compra" and r["custo_un"] and med
                    and not (med / FORA_DA_CURVA <= r["custo_un"] <= med * FORA_DA_CURVA))
        h["linhas"].append({"data": r["data"], "fornecedor": r["fornecedor"], "cod_for": r["cod_for"],
                            "nf": r["nf"], "tipo": r["tipo"], "quantidade": r["quantidade"],
                            "embalagem": r["embalagem"], "custo_un": r["custo_un"],
                            "fora_da_curva": fora})
        chave = r["cod_for"] or r["fornecedor"] or "?"
        f = h["_forn"].setdefault(chave, {
            "cod_for": r["cod_for"], "fornecedor": r["fornecedor"], "ultima_data": None,
            "ultimo_custo": None, "menor_custo": None, "compras": 0, "bonificado_un": 0.0})
        if r["tipo"] == "bonificacao":
            f["bonificado_un"] += r["quantidade"] or 0
            continue
        if not r["custo_un"]:
            continue
        if fora:
            h["fora_da_curva"] += 1
            continue
        info = {"data": r["data"], "custo_un": r["custo_un"], "fornecedor": r["fornecedor"],
                "cod_for": r["cod_for"], "nf": r["nf"]}
        if h["ultima"] is None:
            h["ultima"] = info
        if h["menor"] is None or r["custo_un"] < h["menor"]["custo_un"] - 1e-9:
            h["menor"] = info
        f["compras"] += 1
        if f["ultima_data"] is None:
            f["ultima_data"], f["ultimo_custo"] = r["data"], r["custo_un"]
        if f["menor_custo"] is None or r["custo_un"] < f["menor_custo"]:
            f["menor_custo"] = r["custo_un"]
    for h in saida.values():
        forn = list(h.pop("_forn").values())
        forn.sort(key=lambda f: f["ultima_data"] or "", reverse=True)
        h["por_fornecedor"] = forn
    return saida
