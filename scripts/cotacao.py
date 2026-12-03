"""
scripts/cotacao.py
==================
Cotação de compra do jeito que a loja faz (relato do usuário, 03/12/2026):
monta-se uma LISTA de produtos a negociar e os vendedores se reúnem com o
comprador (presencialmente ou por chamada) para disputar quem dá o menor
preço ou o melhor negócio — preço + bonificação (10 + 1) ou benefício
(verba, prazo, troca, ponta de gôndola). É um leilão reverso ao vivo.

Decisões do usuário (03/12/2026):
  • só o COMPRADOR digita as ofertas (a tela pode ficar projetada); vendedor
    não acessa o sistema;
  • UM vencedor por item (a quantidade não se divide);
  • a bonificação/verba acordada vira débito do fornecedor no /debitos por um
    botão no fechamento (tipo `acordo`), para ser cobrada depois.

Como o resto do sistema, NÃO é ERP (CLAUDE.md, seção 1): registra a
negociação; o pedido é feito no RADGe e aqui só se marca "pedido lançado no
ERP nº ___". Nada de sugestão de compra nem estoque.

Modelo
  cotacoes      → a lista + reunião (aberta | fechada | cancelada)
  itens         → produto (do catálogo), quantidade de referência, unidade
                  de negociação (`embalagem` = unidades por unidade negociada)
  participantes → fornecedor (cadastro central) + vendedor + condições + verba
  ofertas       → cada lance. Lance novo do mesmo fornecedor no mesmo item
                  SUBSTITUI o anterior (que fica guardado: a negociação tem
                  história). Retirar = soft-delete.

Custo efetivo (o que decide o "melhor"), por unidade negociada:
    preço × compra / (compra + ganha)          (bonificação na nota, 10 + 1)
    − bonificação à parte (R$) / quantidade    (só com quantidade informada)
Prazo de pagamento e benefícios sem valor em R$ NÃO entram na conta — o
sistema não inventa taxa de juros nem preço para ponta de gôndola; aparecem
escritos ao lado, e quem escolhe outro que não o mais barato diz o motivo.
Empate: vale quem ofereceu primeiro.

Referência (ao lado de cada item): último preço pago e o menor do período,
do histórico de compras do ERP (`compras.py`), o custo do catálogo e a venda
média mensal (`vendas.db`). Tudo convertido para a unidade negociada.

Persistência: `dados/cotacao.db` — ISO, soft-delete, auditoria, busy_timeout
(convenções da seção 6). Camada de lógica: NÃO importa Flask.
"""
import calendar
import io
import os
import re
import sqlite3
import uuid
from datetime import date, datetime

from scripts import db_util

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
BANCO = os.path.join(DADOS_DIR, "cotacao.db")

UNIDADES = {"un": "un", "cx": "cx", "fd": "fardo", "kg": "kg", "pct": "pct", "dp": "display"}
STATUS = {"aberta": "Aberta", "fechada": "Fechada", "cancelada": "Cancelada"}
MESES_VENDA = 3          # venda média do mapa = média dos últimos N meses gravados
# Janela do histórico item a item (configurável por cotação, decisão do usuário
# de 03/12/2026): vendas dos últimos N meses e compras dos últimos M meses. O
# espelho de compras só tem ~13 meses (`erp_sync.COMPRAS_MESES`).
MESES_VENDA_PADRAO, MESES_COMPRA_PADRAO = 6, 6
OPCOES_MESES_VENDA = (3, 6, 12, 18, 24)
OPCOES_MESES_COMPRA = (1, 2, 3, 6, 9, 12)
MAX_COMPRAS_ITEM = 10    # linhas de compra mostradas por item
_EPS = 1e-6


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
        CREATE TABLE IF NOT EXISTS cotacoes (
            id            TEXT PRIMARY KEY,
            numero        INTEGER NOT NULL UNIQUE,  -- nº amigável (Cotação nº 7)
            titulo        TEXT NOT NULL,
            data_reuniao  TEXT,                     -- AAAA-MM-DD
            obs           TEXT,
            status        TEXT NOT NULL DEFAULT 'aberta',   -- aberta | fechada | cancelada
            fechada_em    TEXT,
            fechada_por   TEXT,
            criado_em     TEXT NOT NULL,
            criado_por    TEXT,
            atualizado_em TEXT,
            excluido_em   TEXT,
            excluido_por  TEXT
        );
        CREATE TABLE IF NOT EXISTS itens (
            id             TEXT PRIMARY KEY,
            cotacao_id     TEXT NOT NULL,
            ordem          INTEGER NOT NULL,
            codigo_barras  TEXT,
            codigo_interno TEXT,                -- CodProd no ERP (do catálogo)
            produto        TEXT NOT NULL,
            quantidade     REAL,                -- de referência, na unidade negociada
            unidade        TEXT NOT NULL DEFAULT 'un',
            embalagem      REAL NOT NULL DEFAULT 1,   -- unidades por unidade negociada
            custo          REAL,                -- catálogo, por UNIDADE, no dia em que entrou
            venda          REAL,                -- catálogo, por UNIDADE
            vencedor_oferta_id TEXT,
            sem_compra     INTEGER NOT NULL DEFAULT 0,   -- decidido: não comprar
            motivo         TEXT,                -- por que não o mais barato / por que não comprar
            decidido_em    TEXT,
            decidido_por   TEXT,
            criado_em      TEXT NOT NULL,
            criado_por     TEXT,
            excluido_em    TEXT,
            excluido_por   TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_cot_item ON itens(cotacao_id);
        CREATE TABLE IF NOT EXISTS participantes (
            id              TEXT PRIMARY KEY,
            cotacao_id      TEXT NOT NULL,
            fornecedor_id   TEXT,               -- cadastro central (fornecedores.db)
            nome            TEXT NOT NULL,
            cod_for         TEXT,               -- nº no RADGe (casa o histórico de compras)
            vendedor        TEXT,
            prazo_pagamento TEXT,               -- texto: "28 dias", "30/60/90"
            verba           REAL,               -- R$ acordado no negócio todo (fora dos itens)
            verba_desc      TEXT,
            obs             TEXT,
            pedido_ref      TEXT,               -- nº do pedido lançado no ERP
            pedido_em       TEXT,
            pedido_por      TEXT,
            debito_id       TEXT,               -- débito "acordo" criado no /debitos
            criado_em       TEXT NOT NULL,
            criado_por      TEXT,
            excluido_em     TEXT,
            excluido_por    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_cot_part ON participantes(cotacao_id);
        CREATE TABLE IF NOT EXISTS ofertas (
            id              TEXT PRIMARY KEY,
            cotacao_id      TEXT NOT NULL,
            item_id         TEXT NOT NULL,
            participante_id TEXT NOT NULL,
            preco           REAL NOT NULL,      -- por unidade negociada
            bonif_compra    INTEGER,            -- "compre N ..."
            bonif_ganha     INTEGER,            -- "... ganhe M" (na nota)
            bonif_valor     REAL,               -- R$ à parte, a receber depois
            beneficio       TEXT,               -- o que não tem valor em R$
            obs             TEXT,
            criado_em       TEXT NOT NULL,
            criado_por      TEXT,
            substituida_em  TEXT,               -- veio lance novo do mesmo fornecedor
            substituida_por TEXT,               -- id do lance novo
            retirada_em     TEXT,
            retirada_por    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_cot_of ON ofertas(cotacao_id, item_id);
        CREATE TABLE IF NOT EXISTS auditoria (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            quando      TEXT NOT NULL,
            usuario     TEXT,
            entidade    TEXT NOT NULL,
            entidade_id TEXT,
            acao        TEXT NOT NULL,
            detalhe     TEXT
        );
    """)
    tem = {r[1] for r in conn.execute("PRAGMA table_info(cotacoes)")}
    for coluna, padrao in (("meses_venda", MESES_VENDA_PADRAO), ("meses_compra", MESES_COMPRA_PADRAO)):
        if coluna not in tem:
            conn.execute(f"ALTER TABLE cotacoes ADD COLUMN {coluna} INTEGER NOT NULL DEFAULT {padrao}")
    conn.commit()


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _hoje():
    return date.today().isoformat()


def _uid():
    return uuid.uuid4().hex


def _auditar(conn, entidade, entidade_id, acao, detalhe="", usuario=None):
    conn.execute("INSERT INTO auditoria (quando, usuario, entidade, entidade_id, acao, detalhe)"
                 " VALUES (?,?,?,?,?,?)", (_agora(), usuario, entidade, entidade_id, acao, detalhe))


_DATA_BR = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


def _norm_dia(s):
    s = (s or "").strip()
    m = _DATA_BR.match(s)
    if m:
        s = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def _num(v, positivo=False):
    """Número em pt-BR ("1.234,5") ou com ponto ("1.5"). Negativo, ou zero
    quando `positivo`, é inválido (None). Vazio = None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        x = round(float(v), 4)
    else:
        s = str(v).strip().replace("R$", "").strip()
        if not s:
            return None
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        try:
            x = round(float(s), 4)
        except ValueError:
            return None
    if x < 0 or (positivo and x == 0):
        return None
    return x


def _inteiro(v):
    x = _num(v, positivo=True)
    return int(x) if x is not None and float(x).is_integer() else None


def _fmt_dia(s):
    try:
        return date.fromisoformat((s or "")[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return s or ""


def _fmt_dt(s):
    try:
        return datetime.strptime((s or "")[:16], "%Y-%m-%d %H:%M").strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return s or ""


def _brl(v):
    if v is None:
        return "—"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _qtd_txt(v):
    if v is None:
        return ""
    return (f"{v:.0f}" if float(v).is_integer() else f"{v:.3f}".rstrip("0")).replace(".", ",")


# ── Conta do custo efetivo (pura: os testes chamam direto) ────────────────────
def custo_efetivo(preco, bonif_compra=None, bonif_ganha=None, bonif_valor=None, quantidade=None):
    """Custo por unidade negociada depois da bonificação. Ver o cabeçalho."""
    if preco is None:
        return None
    p = float(preco)
    if bonif_compra and bonif_ganha:
        p = p * bonif_compra / (bonif_compra + bonif_ganha)
    if bonif_valor and quantidade:
        p -= float(bonif_valor) / float(quantidade)
    return round(p, 4)


def texto_bonificacao(o):
    partes = []
    if o.get("bonif_compra") and o.get("bonif_ganha"):
        partes.append(f"{o['bonif_compra']} + {o['bonif_ganha']}")
    if o.get("bonif_valor"):
        partes.append(f"{_brl(o['bonif_valor'])} à parte")
    return " · ".join(partes)


# ── Leitura de apoio (catálogo, compras, vendas) — tolerante a falha ──────────
def produto_do_catalogo(codigo):
    """Pelo código de barras (regra dos zeros do catálogo)."""
    try:
        from scripts import catalogo
        return catalogo.consultar(codigo)
    except Exception:  # noqa: BLE001
        return {"encontrado": False}


def buscar_produtos(texto, limite=20):
    try:
        from scripts import catalogo
        return catalogo.buscar_por_nome(texto, limite)
    except Exception:  # noqa: BLE001
        return []


def _historico(codigos_internos):
    try:
        from scripts import compras
        hist = compras.historico(codigos_internos)
        for cod, lista in compras.ultimas_compras(codigos_internos).items():
            hist.setdefault(cod, {"linhas": [], "por_fornecedor": []})["ultimas"] = lista
        return hist, compras.status()
    except Exception:  # noqa: BLE001
        return {}, {"atualizado_em": None, "atualizado_fmt": ""}


def venda_media(codigos_internos, meses=MESES_VENDA):
    """{codigo_interno: quantidade média por mês} nos últimos `meses` meses
    gravados no vendas.db (o mês corrente, incompleto, fica de fora quando há
    outros). Sem banco: {}."""
    cods = [c for c in {str(c) for c in codigos_internos or []} if c]
    if not cods:
        return {}, []
    try:
        from scripts import relatorios_vendas as rv
        if not os.path.exists(rv.BANCO):
            return {}, []
        conn = sqlite3.connect(f"file:{rv.BANCO}?mode=ro", uri=True)
        try:
            todos = [r[0] for r in conn.execute("SELECT mes FROM relatorios ORDER BY mes DESC")]
            corrente = _hoje()[:7]
            usados = [m for m in todos if m != corrente][:meses] or todos[:1]
            if not usados:
                return {}, []
            soma = {}
            for i in range(0, len(cods), 800):
                parte = cods[i:i + 800]
                for cod, qtd in conn.execute(
                        f"SELECT codigo, SUM(qtd) FROM vendas WHERE mes IN ({','.join('?' * len(usados))})"
                        f" AND codigo IN ({','.join('?' * len(parte))}) GROUP BY codigo",
                        usados + parte):
                    soma[cod] = (qtd or 0) / len(usados)
        finally:
            conn.close()
        return soma, usados
    except Exception:  # noqa: BLE001
        return {}, []


def _meses_ate_hoje(n, hoje=None):
    """Os n meses-calendário terminando no mês corrente, do mais antigo ao atual."""
    d = date.fromisoformat(hoje or _hoje())
    base = d.year * 12 + d.month - 1
    return [f"{(base - i) // 12:04d}-{(base - i) % 12 + 1:02d}" for i in range(n - 1, -1, -1)]


def _dia_n_meses_atras(n, hoje=None):
    d = date.fromisoformat(hoje or _hoje())
    base = d.year * 12 + d.month - 1 - n
    y, m = base // 12, base % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat()


def rotulo_mes(mes):
    nomes = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    try:
        return f"{nomes[int(mes[5:7]) - 1]}/{mes[2:4]}"
    except (ValueError, IndexError, TypeError):
        return mes or ""


def vendas_mensais(codigos_internos, meses, hoje=None):
    """Venda de cada produto mês a mês nos últimos `meses` meses-calendário
    (o corrente incluído, marcado parcial) e as últimas vendas registradas
    em qualquer mês do banco (para quem não vendeu na janela).

    {cod: {"meses": [{mes, rotulo, qtd, valor, gravado, parcial}],
           "ultimas": [{mes, rotulo, qtd, valor}]}}
    Mês que não está no vendas.db sai com `gravado=False`: sem dado não é zero."""
    cods = [c for c in {str(c) for c in codigos_internos or []} if c]
    janela = _meses_ate_hoje(meses, hoje)
    corrente = janela[-1]
    if not cods:
        return {}
    try:
        from scripts import relatorios_vendas as rv
        if not os.path.exists(rv.BANCO):
            return {}
        conn = sqlite3.connect(f"file:{rv.BANCO}?mode=ro", uri=True)
        try:
            gravados = {r[0] for r in conn.execute("SELECT mes FROM relatorios")}
            linhas = []
            for i in range(0, len(cods), 800):
                parte = cods[i:i + 800]
                linhas += conn.execute(
                    f"SELECT codigo, mes, SUM(qtd), SUM(valor_total) FROM vendas WHERE codigo IN"
                    f" ({','.join('?' * len(parte))}) GROUP BY codigo, mes", parte).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return {}
    por = {}
    for cod, mes, qtd, valor in linhas:
        por.setdefault(cod, {})[mes] = (qtd or 0, valor or 0)
    saida = {}
    for cod in cods:
        v = por.get(cod, {})
        lista = []
        for m in janela:
            q, val = v.get(m, (0, 0))
            lista.append({"mes": m, "rotulo": rotulo_mes(m), "qtd": round(q, 3), "valor": round(val, 2),
                          "gravado": m in gravados, "parcial": m == corrente})
        ultimas = [{"mes": m, "rotulo": rotulo_mes(m), "qtd": round(q, 3), "valor": round(val, 2)}
                   for m, (q, val) in sorted(v.items(), reverse=True) if q > 0][:3]
        saida[cod] = {"meses": lista, "ultimas": ultimas}
    return saida


def fornecedores_do_item(h):
    """De quem a loja comprou o produto e por quanto, um por fornecedor, o
    mais recente primeiro: {chave, cod_for, fornecedor, ultima_data,
    ultimo_custo, menor_custo, compras, bonificado_un, so_antigo}.

    Junta o espelho de ~13 meses (`por_fornecedor`: menor e nº de compras no
    período) com as últimas compras de todo o histórico (`ultimas`), que traz
    o fornecedor de quem não se compra há mais de um ano (`so_antigo`).
    Custos por UNIDADE; linha fora da curva não conta."""
    h = h or {}
    forn = {}
    for f in h.get("por_fornecedor", []):
        if not f.get("compras") and not f.get("bonificado_un"):
            continue
        chave = f.get("cod_for") or f.get("fornecedor") or "?"
        forn[chave] = dict(f, chave=chave, so_antigo=False)
    for x in h.get("ultimas", []):
        if x.get("fora_da_curva") or not x.get("custo_un"):
            continue
        chave = x.get("cod_for") or x.get("fornecedor") or "?"
        f = forn.get(chave)
        if f is None:
            forn[chave] = {"chave": chave, "cod_for": x.get("cod_for"), "fornecedor": x.get("fornecedor"),
                           "ultima_data": x["data"], "ultimo_custo": x["custo_un"],
                           "menor_custo": x["custo_un"], "compras": 1, "bonificado_un": 0.0,
                           "so_antigo": True}
        elif f["so_antigo"]:
            f["compras"] += 1
            f["menor_custo"] = min(f["menor_custo"], x["custo_un"])
        elif not f.get("ultima_data") or x["data"] > f["ultima_data"]:
            f["ultima_data"], f["ultimo_custo"] = x["data"], x["custo_un"]
    return sorted(forn.values(), key=lambda f: f.get("ultima_data") or "", reverse=True)


def historico_item(it, h, vend, meses_compra, catalogo_prod=None, hoje=None, cod_for_part=None):
    """O histórico de UM item para a tela item a item: compras da janela
    (convertidas para a unidade negociada), aviso de "sem compra", última
    entrada no ERP e vendas. Pura: recebe o que `estado` já leu."""
    emb = it["embalagem"] or 1
    desde = _dia_n_meses_atras(meses_compra, hoje)
    linhas = (h or {}).get("linhas", [])
    na_janela = [x for x in linhas if x["data"] >= desde]
    compras_jan = [x for x in na_janela if x["tipo"] == "compra"]
    validas = [x for x in compras_jan if x["custo_un"] and not x["fora_da_curva"]]
    # as últimas compras ANTES da janela: do histórico completo do ERP
    # (`ultimas`) e, se ele ainda não veio, do espelho de ~13 meses
    ultimas = (h or {}).get("ultimas") or [x for x in linhas if x["tipo"] == "compra"]
    anteriores = [x for x in ultimas if x["data"] < desde][:5]
    ult_ent = (catalogo_prod or {}).get("ultima_entrada")
    na_disputa = {c for c in (cod_for_part or []) if c}
    por_forn = [{
        "fornecedor": f.get("fornecedor") or "—", "cod_for": f.get("cod_for"),
        "ultima_data": _fmt_dia(f["ultima_data"]) if f.get("ultima_data") else "",
        "ultimo_neg": round(f["ultimo_custo"] * emb, 4) if f.get("ultimo_custo") else None,
        "menor_neg": round(f["menor_custo"] * emb, 4) if f.get("menor_custo") else None,
        "compras": f.get("compras") or 0,
        "bonificado_neg": round((f.get("bonificado_un") or 0) / emb, 3),
        "so_antigo": f["so_antigo"],
        "na_janela": bool(f.get("ultima_data") and f["ultima_data"] >= desde),
        "na_disputa": bool(f.get("cod_for") and f["cod_for"] in na_disputa),
    } for f in fornecedores_do_item(h)]
    # as últimas compras de TODO o histórico (independe da janela)
    ultimas_todas = [{
        "data": _fmt_dia(x["data"]), "fornecedor": x["fornecedor"], "nf": x["nf"], "tipo": "compra",
        "quantidade": x["quantidade"],
        "qtd_neg": round(x["quantidade"] / emb, 3) if x["quantidade"] else None,
        "custo_un": x["custo_un"],
        "custo_neg": round(x["custo_un"] * emb, 4) if x["custo_un"] else None,
        "fora_da_curva": x["fora_da_curva"],
    } for x in ultimas[:5]]
    v = vend or {}
    meses = v.get("meses", [])
    completos = [m for m in meses if m["gravado"] and not m["parcial"]]
    media = round(sum(m["qtd"] for m in completos) / len(completos), 2) if completos else None
    return {
        "desde_fmt": _fmt_dia(desde),
        "compras": [{
            "data": _fmt_dia(x["data"]), "fornecedor": x["fornecedor"], "nf": x["nf"],
            "tipo": x["tipo"], "quantidade": x["quantidade"],
            "qtd_neg": round(x["quantidade"] / emb, 3) if x["quantidade"] else None,
            "custo_un": x["custo_un"],
            "custo_neg": round(x["custo_un"] * emb, 4) if x["custo_un"] else None,
            "fora_da_curva": x["fora_da_curva"],
        } for x in na_janela[:MAX_COMPRAS_ITEM]],
        "mais_compras": max(0, len(na_janela) - MAX_COMPRAS_ITEM),
        "sem_compra": not compras_jan,
        "fornecedores": sorted({x["fornecedor"] for x in compras_jan if x["fornecedor"]}),
        "menor_neg": round(min(x["custo_un"] for x in validas) * emb, 4) if validas else None,
        "maior_neg": round(max(x["custo_un"] for x in validas) * emb, 4) if validas else None,
        # última compra ANTES da janela (do espelho de ~13 meses) e a última
        # entrada que o cadastro do ERP registra (vai além do espelho)
        "compras_anteriores": [{
            "data": _fmt_dia(x["data"]), "fornecedor": x["fornecedor"], "nf": x["nf"], "tipo": "compra",
            "quantidade": x["quantidade"],
            "qtd_neg": round(x["quantidade"] / emb, 3) if x["quantidade"] else None,
            "custo_un": x["custo_un"],
            "custo_neg": round(x["custo_un"] * emb, 4) if x["custo_un"] else None,
            "fora_da_curva": x["fora_da_curva"],
        } for x in anteriores] if not compras_jan else [],
        "ultima_entrada": _fmt_dia(ult_ent) if ult_ent else None,
        "por_fornecedor": por_forn,
        "ultimas_compras": ultimas_todas,
        "vendas": meses,
        "venda_media_un": media,
        "venda_media_neg": round(media / emb, 2) if media is not None else None,
        "sem_venda_janela": not any(m["qtd"] > 0 for m in meses),
        "ultimas_vendas": v.get("ultimas", []),
    }


def configurar(cid, meses_venda=None, meses_compra=None, usuario=None):
    """Janela do histórico item a item. Vale em qualquer situação da cotação
    (muda só o que a tela mostra)."""
    try:
        mv = int(meses_venda) if meses_venda not in (None, "") else None
        mc = int(meses_compra) if meses_compra not in (None, "") else None
    except (TypeError, ValueError):
        return False, "Número de meses inválido."
    if mv is not None and not 1 <= mv <= 36:
        return False, "Vendas: de 1 a 36 meses."
    if mc is not None and not 1 <= mc <= 36:
        return False, "Compras: de 1 a 36 meses."
    conn = _conn()
    try:
        c = _cotacao(conn, cid)
        if not c:
            return False, "Cotação não encontrada."
        mv = mv or c["meses_venda"]
        mc = mc or c["meses_compra"]
        with conn:
            conn.execute("UPDATE cotacoes SET meses_venda = ?, meses_compra = ? WHERE id = ?",
                         (mv, mc, cid))
            _auditar(conn, "cotacao", cid, "configurar", f"vendas {mv} m, compras {mc} m", usuario)
        return True, "Janela do histórico atualizada."
    finally:
        conn.close()


# ── Cotação ───────────────────────────────────────────────────────────────────
def _cotacao(conn, cid):
    return conn.execute("SELECT * FROM cotacoes WHERE id = ? AND excluido_em IS NULL",
                        (cid,)).fetchone()


def _exige_aberta(conn, cid):
    c = _cotacao(conn, cid)
    if not c:
        return None, "Cotação não encontrada."
    if c["status"] != "aberta":
        return None, (f"A cotação está {STATUS[c['status']].lower()}."
                      + (" Reabra para mexer." if c["status"] == "fechada" else ""))
    return c, ""


def _tocar(conn, cid):
    conn.execute("UPDATE cotacoes SET atualizado_em = ? WHERE id = ?", (_agora(), cid))


def criar(titulo, data_reuniao=None, obs=None, usuario=None):
    titulo = (titulo or "").strip()
    if not titulo:
        return False, "Dê um nome à cotação (ex.: Mercearia — dezembro).", None
    dia = None
    if data_reuniao:
        dia = _norm_dia(data_reuniao)
        if not dia:
            return False, "Data da reunião inválida.", None
    conn = _conn()
    try:
        with conn:
            n = (conn.execute("SELECT MAX(numero) FROM cotacoes").fetchone()[0] or 0) + 1
            cid = _uid()
            conn.execute("INSERT INTO cotacoes (id, numero, titulo, data_reuniao, obs, criado_em,"
                         " criado_por) VALUES (?,?,?,?,?,?,?)",
                         (cid, n, titulo, dia, (obs or "").strip() or None, _agora(), usuario))
            _auditar(conn, "cotacao", cid, "criar", f"nº {n} · {titulo}", usuario)
        return True, f"Cotação nº {n} criada.", cid
    finally:
        conn.close()


def editar(cid, titulo=None, data_reuniao=None, obs=None, usuario=None):
    conn = _conn()
    try:
        c, msg = _exige_aberta(conn, cid)
        if not c:
            return False, msg
        titulo = (titulo or "").strip() or c["titulo"]
        dia = c["data_reuniao"]
        if data_reuniao is not None:
            dia = _norm_dia(data_reuniao) if data_reuniao else None
            if data_reuniao and not dia:
                return False, "Data da reunião inválida."
        with conn:
            conn.execute("UPDATE cotacoes SET titulo = ?, data_reuniao = ?, obs = ?, atualizado_em = ?"
                         " WHERE id = ?", (titulo, dia, (obs or "").strip() or None, _agora(), cid))
            _auditar(conn, "cotacao", cid, "editar", titulo, usuario)
        return True, "Cotação atualizada."
    finally:
        conn.close()


def listar(status=None):
    conn = _conn()
    try:
        sql = "SELECT * FROM cotacoes WHERE excluido_em IS NULL"
        params = []
        if status in STATUS:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY CASE status WHEN 'aberta' THEN 0 ELSE 1 END, numero DESC"
        saida = []
        for r in conn.execute(sql, params).fetchall():
            d = dict(r)
            d["n_itens"] = conn.execute("SELECT COUNT(*) FROM itens WHERE cotacao_id = ? AND"
                                        " excluido_em IS NULL", (r["id"],)).fetchone()[0]
            d["n_part"] = conn.execute("SELECT COUNT(*) FROM participantes WHERE cotacao_id = ?"
                                       " AND excluido_em IS NULL", (r["id"],)).fetchone()[0]
            d["n_ofertas"] = conn.execute(
                "SELECT COUNT(*) FROM ofertas WHERE cotacao_id = ? AND substituida_em IS NULL"
                " AND retirada_em IS NULL", (r["id"],)).fetchone()[0]
            d["status_label"] = STATUS.get(d["status"], d["status"])
            d["data_fmt"] = _fmt_dia(d["data_reuniao"]) if d["data_reuniao"] else ""
            d["criado_fmt"] = _fmt_dt(d["criado_em"])
            saida.append(d)
        return saida
    finally:
        conn.close()


def _mudar_status(cid, novo, usuario, validar):
    conn = _conn()
    try:
        c = _cotacao(conn, cid)
        if not c:
            return False, "Cotação não encontrada."
        erro = validar(conn, c)
        if erro:
            return False, erro
        with conn:
            fech = (_agora(), usuario) if novo == "fechada" else (None, None)
            conn.execute("UPDATE cotacoes SET status = ?, fechada_em = ?, fechada_por = ?,"
                         " atualizado_em = ? WHERE id = ?", (novo, *fech, _agora(), cid))
            _auditar(conn, "cotacao", cid, novo if novo != "aberta" else "reabrir", "", usuario)
        return True, {"fechada": "Cotação fechada.", "aberta": "Cotação reaberta.",
                      "cancelada": "Cotação cancelada."}[novo]
    finally:
        conn.close()


def fechar(cid, usuario=None):
    def validar(conn, c):
        if c["status"] != "aberta":
            return f"A cotação já está {STATUS[c['status']].lower()}."
        itens = conn.execute("SELECT produto, vencedor_oferta_id, sem_compra FROM itens WHERE"
                             " cotacao_id = ? AND excluido_em IS NULL", (cid,)).fetchall()
        if not itens:
            return "A cotação não tem itens."
        falta = [i["produto"] for i in itens if not i["vencedor_oferta_id"] and not i["sem_compra"]]
        if falta:
            nomes = ", ".join(falta[:5]) + (f" e mais {len(falta) - 5}" if len(falta) > 5 else "")
            return (f"{len(falta)} item(ns) sem decisão: {nomes}. Escolha o vencedor ou marque"
                    " \"não comprar\".")
        return ""
    return _mudar_status(cid, "fechada", usuario, validar)


def reabrir(cid, usuario=None):
    def validar(conn, c):
        if c["status"] == "aberta":
            return "A cotação já está aberta."
        presos = conn.execute(
            "SELECT nome FROM participantes WHERE cotacao_id = ? AND excluido_em IS NULL"
            " AND (pedido_ref IS NOT NULL OR debito_id IS NOT NULL)", (cid,)).fetchall()
        if presos:
            return ("Já há pedido lançado ou débito gerado para "
                    + ", ".join(p["nome"] for p in presos)
                    + ". Desmarque o pedido (e exclua o débito em Débitos) antes de reabrir.")
        return ""
    return _mudar_status(cid, "aberta", usuario, validar)


def cancelar(cid, usuario=None):
    def validar(conn, c):
        if c["status"] == "cancelada":
            return "A cotação já está cancelada."
        if c["status"] == "fechada":
            return "Reabra a cotação antes de cancelar."
        return ""
    return _mudar_status(cid, "cancelada", usuario, validar)


# ── Itens ─────────────────────────────────────────────────────────────────────
def adicionar_item(cid, codigo_barras=None, produto=None, quantidade=None, unidade="un",
                   embalagem=None, usuario=None):
    """Produto do catálogo pelo código de barras (o que a pessoa digitou no
    nome vence) ou, sem código, só pelo nome (fora do catálogo, sem
    referência de preço). Produto repetido na mesma cotação é recusado."""
    cb = re.sub(r"\D", "", str(codigo_barras or ""))
    nome = (produto or "").strip()
    unidade = unidade if unidade in UNIDADES else "un"
    emb = _num(embalagem, positivo=True) if embalagem not in (None, "") else 1.0
    if emb is None:
        return False, "Embalagem inválida (unidades por caixa/fardo).", None
    qtd = None
    if quantidade not in (None, ""):
        qtd = _num(quantidade, positivo=True)
        if qtd is None:
            return False, "Quantidade inválida.", None
    cat = {"encontrado": False}
    if cb:
        cat = produto_do_catalogo(cb)
        if cat.get("ambiguo"):
            return False, "Esse código casa com mais de um cadastro no catálogo; digite o código completo.", None
        if not cat.get("encontrado") and not nome:
            return False, f"Código {cb} não está no catálogo. Digite o nome para incluir assim mesmo.", None
    if cat.get("encontrado"):
        cb = cat["codigo_barras"]
        nome = nome or cat["descricao"]
    if not nome:
        return False, "Informe o código de barras ou o nome do produto.", None
    conn = _conn()
    try:
        c, msg = _exige_aberta(conn, cid)
        if not c:
            return False, msg, None
        if cb and conn.execute("SELECT 1 FROM itens WHERE cotacao_id = ? AND codigo_barras = ?"
                               " AND excluido_em IS NULL", (cid, cb)).fetchone():
            return False, f"{nome} já está na lista.", None
        ordem = (conn.execute("SELECT MAX(ordem) FROM itens WHERE cotacao_id = ?",
                              (cid,)).fetchone()[0] or 0) + 1
        iid = _uid()
        with conn:
            conn.execute(
                "INSERT INTO itens (id, cotacao_id, ordem, codigo_barras, codigo_interno, produto,"
                " quantidade, unidade, embalagem, custo, venda, criado_em, criado_por)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (iid, cid, ordem, cb or None, cat.get("codigo_interno") or None, nome, qtd, unidade,
                 emb, cat.get("custo") if cat.get("encontrado") else None,
                 cat.get("venda") if cat.get("encontrado") else None, _agora(), usuario))
            _auditar(conn, "item", iid, "criar", f"{nome} · {cb or 'sem código'}", usuario)
            _tocar(conn, cid)
        return True, f"{nome} incluído.", iid
    finally:
        conn.close()


def adicionar_lista(cid, texto, usuario=None):
    """Vários códigos de barras de uma vez (colados, um por linha ou separados
    por espaço/vírgula/;). Devolve o que entrou e o que não entrou, e por quê."""
    codigos = [c for c in re.split(r"[\s,;]+", texto or "") if re.sub(r"\D", "", c)]
    if not codigos:
        return False, "Cole um ou mais códigos de barras.", {"incluidos": 0, "recusados": []}
    incl, recus = 0, []
    for c in codigos[:500]:
        ok, msg, _ = adicionar_item(cid, codigo_barras=c, usuario=usuario)
        if ok:
            incl += 1
        else:
            recus.append({"codigo": c, "msg": msg})
    msg = f"{incl} produto(s) incluído(s)." + (f" {len(recus)} não entraram." if recus else "")
    return incl > 0, msg, {"incluidos": incl, "recusados": recus}


def editar_item(iid, quantidade=None, unidade=None, embalagem=None, produto=None, usuario=None):
    conn = _conn()
    try:
        it = conn.execute("SELECT * FROM itens WHERE id = ? AND excluido_em IS NULL", (iid,)).fetchone()
        if not it:
            return False, "Item não encontrado."
        c, msg = _exige_aberta(conn, it["cotacao_id"])
        if not c:
            return False, msg
        qtd = it["quantidade"]
        if quantidade is not None:
            qtd = _num(quantidade, positivo=True) if quantidade != "" else None
            if quantidade != "" and qtd is None:
                return False, "Quantidade inválida."
        emb = it["embalagem"]
        if embalagem is not None:
            emb = _num(embalagem, positivo=True) if embalagem != "" else 1.0
            if emb is None:
                return False, "Embalagem inválida."
        un = unidade if unidade in UNIDADES else it["unidade"]
        nome = (produto or "").strip() or it["produto"]
        with conn:
            conn.execute("UPDATE itens SET quantidade = ?, unidade = ?, embalagem = ?, produto = ?"
                         " WHERE id = ?", (qtd, un, emb, nome, iid))
            _auditar(conn, "item", iid, "editar",
                     f"{nome} · qtd {qtd} {un} · emb {emb}", usuario)
            _tocar(conn, it["cotacao_id"])
        return True, "Item atualizado."
    finally:
        conn.close()


def excluir_item(iid, usuario=None):
    conn = _conn()
    try:
        it = conn.execute("SELECT * FROM itens WHERE id = ? AND excluido_em IS NULL", (iid,)).fetchone()
        if not it:
            return False, "Item não encontrado."
        c, msg = _exige_aberta(conn, it["cotacao_id"])
        if not c:
            return False, msg
        with conn:
            conn.execute("UPDATE itens SET excluido_em = ?, excluido_por = ? WHERE id = ?",
                         (_agora(), usuario, iid))
            _auditar(conn, "item", iid, "excluir", it["produto"], usuario)
            _tocar(conn, it["cotacao_id"])
        return True, f"{it['produto']} saiu da lista."
    finally:
        conn.close()


# ── Participantes ─────────────────────────────────────────────────────────────
def _fornecedor(fid):
    try:
        from scripts import fornecedores
        return fornecedores.buscar(fid)
    except Exception:  # noqa: BLE001
        return None


def adicionar_participante(cid, fornecedor_id, vendedor=None, usuario=None):
    """Fornecedor do cadastro central (seletor buscar-ou-cadastrar)."""
    f = _fornecedor(fornecedor_id) if fornecedor_id else None
    if not f:
        return False, "Escolha o fornecedor na lista (ou cadastre-o pelo seletor).", None
    conn = _conn()
    try:
        c, msg = _exige_aberta(conn, cid)
        if not c:
            return False, msg, None
        vend = (vendedor or "").strip() or None
        if conn.execute("SELECT 1 FROM participantes WHERE cotacao_id = ? AND fornecedor_id = ?"
                        " AND COALESCE(UPPER(vendedor), '') = COALESCE(UPPER(?), '')"
                        " AND excluido_em IS NULL", (cid, f["id"], vend)).fetchone():
            return False, f"{f['nome']} já participa desta cotação.", None
        pid = _uid()
        with conn:
            conn.execute("INSERT INTO participantes (id, cotacao_id, fornecedor_id, nome, cod_for,"
                         " vendedor, criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?)",
                         (pid, cid, f["id"], f["nome"], f.get("numero"), vend, _agora(), usuario))
            _auditar(conn, "participante", pid, "criar",
                     f["nome"] + (f" ({vend})" if vend else ""), usuario)
            _tocar(conn, cid)
        return True, f"{f['nome']} entrou na cotação.", pid
    finally:
        conn.close()


def editar_participante(pid, vendedor=None, prazo_pagamento=None, verba=None, verba_desc=None,
                        obs=None, usuario=None):
    conn = _conn()
    try:
        p = conn.execute("SELECT * FROM participantes WHERE id = ? AND excluido_em IS NULL",
                         (pid,)).fetchone()
        if not p:
            return False, "Fornecedor não encontrado na cotação."
        c, msg = _exige_aberta(conn, p["cotacao_id"])
        if not c:
            return False, msg
        v = p["verba"]
        if verba is not None:
            v = _num(verba) if verba != "" else None
            if verba != "" and v is None:
                return False, "Valor da verba inválido."
        campos = {
            "vendedor": ((vendedor or "").strip() or None) if vendedor is not None else p["vendedor"],
            "prazo_pagamento": ((prazo_pagamento or "").strip() or None)
            if prazo_pagamento is not None else p["prazo_pagamento"],
            "verba": v or None,
            "verba_desc": ((verba_desc or "").strip() or None)
            if verba_desc is not None else p["verba_desc"],
            "obs": ((obs or "").strip() or None) if obs is not None else p["obs"],
        }
        with conn:
            conn.execute(f"UPDATE participantes SET {', '.join(k + ' = ?' for k in campos)}"
                         " WHERE id = ?", (*campos.values(), pid))
            _auditar(conn, "participante", pid, "editar",
                     f"prazo {campos['prazo_pagamento'] or '-'} · verba {campos['verba'] or 0}",
                     usuario)
            _tocar(conn, p["cotacao_id"])
        return True, "Condições atualizadas."
    finally:
        conn.close()


def excluir_participante(pid, usuario=None):
    conn = _conn()
    try:
        p = conn.execute("SELECT * FROM participantes WHERE id = ? AND excluido_em IS NULL",
                         (pid,)).fetchone()
        if not p:
            return False, "Fornecedor não encontrado na cotação."
        c, msg = _exige_aberta(conn, p["cotacao_id"])
        if not c:
            return False, msg
        venceu = conn.execute(
            "SELECT COUNT(*) FROM itens i JOIN ofertas o ON o.id = i.vencedor_oferta_id"
            " WHERE i.excluido_em IS NULL AND o.participante_id = ?", (pid,)).fetchone()[0]
        if venceu:
            return False, f"{p['nome']} é o vencedor de {venceu} item(ns). Troque o vencedor antes."
        agora = _agora()
        with conn:
            conn.execute("UPDATE participantes SET excluido_em = ?, excluido_por = ? WHERE id = ?",
                         (agora, usuario, pid))
            conn.execute("UPDATE ofertas SET retirada_em = ?, retirada_por = ? WHERE"
                         " participante_id = ? AND retirada_em IS NULL", (agora, usuario, pid))
            _auditar(conn, "participante", pid, "excluir", p["nome"], usuario)
            _tocar(conn, p["cotacao_id"])
        return True, f"{p['nome']} saiu da cotação."
    finally:
        conn.close()


# ── Ofertas (os lances) ───────────────────────────────────────────────────────
def registrar_oferta(item_id, participante_id, preco, bonif_compra=None, bonif_ganha=None,
                     bonif_valor=None, beneficio=None, obs=None, usuario=None):
    """Lance novo. Se o fornecedor já tinha lance no item, o anterior fica
    `substituida` (guardado, fora da conta). Devolve (ok, msg, id)."""
    p = _num(preco, positivo=True)
    if p is None:
        return False, "Preço inválido.", None
    bc = _inteiro(bonif_compra) if bonif_compra not in (None, "") else None
    bg = _inteiro(bonif_ganha) if bonif_ganha not in (None, "") else None
    if (bonif_compra not in (None, "") and bc is None) or (bonif_ganha not in (None, "") and bg is None):
        return False, "Bonificação na nota: use números inteiros (ex.: 10 + 1).", None
    if bool(bc) != bool(bg):
        return False, "Bonificação na nota pede os dois números: compra quantos, ganha quantos.", None
    bv = None
    if bonif_valor not in (None, ""):
        bv = _num(bonif_valor, positivo=True)
        if bv is None:
            return False, "Valor da bonificação à parte inválido.", None
    conn = _conn()
    try:
        it = conn.execute("SELECT * FROM itens WHERE id = ? AND excluido_em IS NULL",
                          (item_id,)).fetchone()
        part = conn.execute("SELECT * FROM participantes WHERE id = ? AND excluido_em IS NULL",
                            (participante_id,)).fetchone()
        if not it or not part or it["cotacao_id"] != part["cotacao_id"]:
            return False, "Item ou fornecedor não encontrado nesta cotação.", None
        c, msg = _exige_aberta(conn, it["cotacao_id"])
        if not c:
            return False, msg, None
        oid = _uid()
        agora = _agora()
        with conn:
            anterior = conn.execute(
                "SELECT id, preco FROM ofertas WHERE item_id = ? AND participante_id = ? AND"
                " substituida_em IS NULL AND retirada_em IS NULL", (item_id, participante_id)).fetchone()
            conn.execute(
                "INSERT INTO ofertas (id, cotacao_id, item_id, participante_id, preco, bonif_compra,"
                " bonif_ganha, bonif_valor, beneficio, obs, criado_em, criado_por)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (oid, it["cotacao_id"], item_id, participante_id, p, bc, bg, bv,
                 (beneficio or "").strip() or None, (obs or "").strip() or None, agora, usuario))
            if anterior:
                conn.execute("UPDATE ofertas SET substituida_em = ?, substituida_por = ? WHERE id = ?",
                             (agora, oid, anterior["id"]))
                if it["vencedor_oferta_id"] == anterior["id"]:
                    # o vencedor melhorou (ou piorou) o próprio lance: segue vencedor
                    conn.execute("UPDATE itens SET vencedor_oferta_id = ? WHERE id = ?",
                                 (oid, item_id))
            _auditar(conn, "oferta", oid, "criar",
                     f"{part['nome']} · {it['produto']} · {p}"
                     + (f" (antes {anterior['preco']})" if anterior else ""), usuario)
            _tocar(conn, it["cotacao_id"])
        return True, "Lance registrado." if not anterior else "Lance atualizado.", oid
    finally:
        conn.close()


def retirar_oferta(oid, usuario=None):
    conn = _conn()
    try:
        o = conn.execute("SELECT * FROM ofertas WHERE id = ? AND retirada_em IS NULL AND"
                         " substituida_em IS NULL", (oid,)).fetchone()
        if not o:
            return False, "Lance não encontrado."
        c, msg = _exige_aberta(conn, o["cotacao_id"])
        if not c:
            return False, msg
        with conn:
            conn.execute("UPDATE ofertas SET retirada_em = ?, retirada_por = ? WHERE id = ?",
                         (_agora(), usuario, oid))
            conn.execute("UPDATE itens SET vencedor_oferta_id = NULL, motivo = NULL,"
                         " decidido_em = NULL, decidido_por = NULL WHERE vencedor_oferta_id = ?",
                         (oid,))
            _auditar(conn, "oferta", oid, "retirar", "", usuario)
            _tocar(conn, o["cotacao_id"])
        return True, "Lance retirado."
    finally:
        conn.close()


# ── Decisão por item ──────────────────────────────────────────────────────────
def _ofertas_atuais(conn, item_id):
    return conn.execute("SELECT * FROM ofertas WHERE item_id = ? AND substituida_em IS NULL AND"
                        " retirada_em IS NULL ORDER BY criado_em", (item_id,)).fetchall()


def _melhor(ofertas, quantidade):
    """A oferta de menor custo efetivo; empate → quem ofereceu primeiro."""
    melhor, mv = None, None
    for o in ofertas:          # já em ordem de criação
        v = custo_efetivo(o["preco"], o["bonif_compra"], o["bonif_ganha"], o["bonif_valor"],
                          quantidade)
        if mv is None or v < mv - _EPS:
            melhor, mv = o, v
    return melhor, mv


def definir_vencedor(item_id, oferta_id=None, sem_compra=False, motivo=None, usuario=None):
    """Escolhe o lance vencedor do item — ou decide não comprar. Escolher
    outro que não o de menor custo efetivo EXIGE o motivo (fica no resumo).
    `oferta_id=None` e `sem_compra=False` desfaz a decisão."""
    motivo = (motivo or "").strip() or None
    conn = _conn()
    try:
        it = conn.execute("SELECT * FROM itens WHERE id = ? AND excluido_em IS NULL",
                          (item_id,)).fetchone()
        if not it:
            return False, "Item não encontrado."
        c, msg = _exige_aberta(conn, it["cotacao_id"])
        if not c:
            return False, msg
        atuais = _ofertas_atuais(conn, item_id)
        if oferta_id:
            o = next((x for x in atuais if x["id"] == oferta_id), None)
            if not o:
                return False, "Esse lance não vale mais (foi substituído ou retirado)."
            melhor, mv = _melhor(atuais, it["quantidade"])
            v = custo_efetivo(o["preco"], o["bonif_compra"], o["bonif_ganha"], o["bonif_valor"],
                              it["quantidade"])
            if v > mv + _EPS and not motivo:
                return False, ("Esse não é o menor custo. Diga o motivo da escolha"
                               " (ex.: prazo de 60 dias, entrega mais rápida).")
            campos = (oferta_id, 0, motivo)
            texto = f"vencedor {o['id']}" + (f" · motivo: {motivo}" if motivo else "")
        elif sem_compra:
            campos = (None, 1, motivo)
            texto = "não comprar" + (f" · {motivo}" if motivo else "")
        else:
            campos = (None, 0, None)
            texto = "desfez a decisão"
        decidido = (_agora(), usuario) if (oferta_id or sem_compra) else (None, None)
        with conn:
            conn.execute("UPDATE itens SET vencedor_oferta_id = ?, sem_compra = ?, motivo = ?,"
                         " decidido_em = ?, decidido_por = ? WHERE id = ?",
                         (*campos, *decidido, item_id))
            _auditar(conn, "item", item_id, "decidir", f"{it['produto']} · {texto}", usuario)
            _tocar(conn, it["cotacao_id"])
        return True, "Decisão registrada."
    finally:
        conn.close()


def escolher_melhores(cid, usuario=None):
    """Para cada item ainda sem decisão e com lance, o de menor custo efetivo."""
    conn = _conn()
    try:
        c, msg = _exige_aberta(conn, cid)
        if not c:
            return False, msg, 0
        n = 0
        agora = _agora()
        with conn:
            for it in conn.execute("SELECT * FROM itens WHERE cotacao_id = ? AND excluido_em IS NULL"
                                   " AND vencedor_oferta_id IS NULL AND sem_compra = 0",
                                   (cid,)).fetchall():
                melhor, _ = _melhor(_ofertas_atuais(conn, it["id"]), it["quantidade"])
                if melhor:
                    conn.execute("UPDATE itens SET vencedor_oferta_id = ?, motivo = NULL,"
                                 " decidido_em = ?, decidido_por = ? WHERE id = ?",
                                 (melhor["id"], agora, usuario, it["id"]))
                    n += 1
            if n:
                _auditar(conn, "cotacao", cid, "escolher_melhores", f"{n} item(ns)", usuario)
                _tocar(conn, cid)
        return True, (f"Menor custo escolhido em {n} item(ns)." if n
                      else "Nenhum item sem decisão com lance."), n
    finally:
        conn.close()


# ── Estado completo (a tela monta tudo com isto) ──────────────────────────────
def _oferta_dict(o, it):
    d = dict(o)
    d["efetivo"] = custo_efetivo(o["preco"], o["bonif_compra"], o["bonif_ganha"],
                                 o["bonif_valor"], it["quantidade"])
    d["bonif_txt"] = texto_bonificacao(d)
    d["criado_fmt"] = _fmt_dt(o["criado_em"])
    return d


def estado(cid):
    """Tudo o que a tela da cotação mostra, de uma vez. None se não existe."""
    conn = _conn()
    try:
        c = _cotacao(conn, cid)
        if not c:
            return None
        itens = conn.execute("SELECT * FROM itens WHERE cotacao_id = ? AND excluido_em IS NULL"
                             " ORDER BY ordem", (cid,)).fetchall()
        parts = conn.execute("SELECT * FROM participantes WHERE cotacao_id = ? AND excluido_em"
                             " IS NULL ORDER BY criado_em", (cid,)).fetchall()
        ofertas = conn.execute("SELECT * FROM ofertas WHERE cotacao_id = ? AND retirada_em IS NULL"
                               " ORDER BY criado_em", (cid,)).fetchall()
    finally:
        conn.close()

    cods = [i["codigo_interno"] for i in itens if i["codigo_interno"]]
    hist, hist_status = _historico(cods)
    vmed, meses_venda = venda_media(cods)
    vend = vendas_mensais(cods, c["meses_venda"])
    try:
        from scripts import catalogo
        cat = catalogo.produtos_por_codigos([i["codigo_barras"] for i in itens if i["codigo_barras"]])
    except Exception:  # noqa: BLE001
        cat = {}
    cod_for_de = {p["id"]: p["cod_for"] for p in parts}

    por_item = {}
    for o in ofertas:
        por_item.setdefault(o["item_id"], []).append(o)

    lista_itens = []
    for it in itens:
        emb = it["embalagem"] or 1
        h = hist.get(it["codigo_interno"] or "", {})
        ult, men = h.get("ultima"), h.get("menor")
        ref = {
            "ultimo": round(ult["custo_un"] * emb, 4) if ult else None,
            "ultimo_forn": ult["fornecedor"] if ult else None,
            "ultimo_data": _fmt_dia(ult["data"]) if ult else None,
            "menor": round(men["custo_un"] * emb, 4) if men else None,
            "menor_forn": men["fornecedor"] if men else None,
            "menor_data": _fmt_dia(men["data"]) if men else None,
            "custo_cat": round(it["custo"] * emb, 4) if it["custo"] else None,
            "venda_un": it["venda"],
            "venda_mes": round(vmed[it["codigo_interno"]] / emb, 2)
            if it["codigo_interno"] in vmed else None,
        }
        # o último preço que CADA participante vendeu este produto à loja
        ult_por_cod = {f["cod_for"]: f for f in h.get("por_fornecedor", []) if f.get("cod_for")}
        todas = por_item.get(it["id"], [])
        atuais = [o for o in todas if not o["substituida_em"]]
        melhor, mv = _melhor(atuais, it["quantidade"])
        ofs = {}
        for o in atuais:
            d = _oferta_dict(o, it)
            d["lances"] = sum(1 for x in todas if x["participante_id"] == o["participante_id"])
            d["historico"] = [{"preco": x["preco"], "quando": _fmt_dt(x["criado_em"])[-5:]}
                              for x in todas if x["participante_id"] == o["participante_id"]]
            ofs[o["participante_id"]] = d
        ultimos_part = {}
        todos_forn = {f["cod_for"]: f for f in fornecedores_do_item(h) if f.get("cod_for")}
        for pid, cf in cod_for_de.items():
            f = (ult_por_cod.get(cf) if cf else None) or (todos_forn.get(cf) if cf else None)
            if f and f.get("ultimo_custo"):
                ultimos_part[pid] = {"custo": round(f["ultimo_custo"] * emb, 4),
                                     "data": _fmt_dia(f["ultima_data"])}
        venc = ofs.get(next((o["participante_id"] for o in atuais
                             if o["id"] == it["vencedor_oferta_id"]), None))
        d = dict(it)
        d.update({
            "hist": historico_item(it, h, vend.get(it["codigo_interno"] or ""), c["meses_compra"],
                                   cat.get(it["codigo_barras"] or ""),
                                   cod_for_part=cod_for_de.values()) if it["codigo_interno"] else None,
            "unidade_label": UNIDADES.get(it["unidade"], it["unidade"]),
            "ref": ref, "ofertas": ofs, "ultimos_part": ultimos_part,
            "melhor_pid": melhor["participante_id"] if melhor else None,
            "melhor_efetivo": mv,
            "vencedor_pid": venc["participante_id"] if venc else None,
            "decidido": bool(it["vencedor_oferta_id"] or it["sem_compra"]),
            "economia_ultimo": (round((ref["ultimo"] - mv) / ref["ultimo"] * 100, 1)
                                if mv is not None and ref["ultimo"] else None),
        })
        lista_itens.append(d)

    participantes = [dict(p) for p in parts]
    resumo = resumo_por_participante(dict(c), lista_itens, participantes)
    decididos = sum(1 for i in lista_itens if i["decidido"])
    cot = dict(c)
    cot.update({"status_label": STATUS.get(c["status"], c["status"]),
                "data_fmt": _fmt_dia(c["data_reuniao"]) if c["data_reuniao"] else "",
                "fechada_fmt": _fmt_dt(c["fechada_em"]) if c["fechada_em"] else ""})
    return {
        "cotacao": cot, "itens": lista_itens, "participantes": participantes, "resumo": resumo,
        "unidades": UNIDADES,
        "totais": {
            "itens": len(lista_itens), "decididos": decididos,
            "com_lance": sum(1 for i in lista_itens if i["ofertas"]),
            "pedido": round(sum(r["total"] for r in resumo), 2),
            "a_receber": round(sum(r["a_receber"] for r in resumo), 2),
        },
        "compras_atualizado": hist_status.get("atualizado_fmt") or "",
        "meses_venda": meses_venda,
        "janela": {"meses_venda": c["meses_venda"], "meses_compra": c["meses_compra"],
                   "opcoes_venda": OPCOES_MESES_VENDA, "opcoes_compra": OPCOES_MESES_COMPRA,
                   "compras_desde": _fmt_dia(hist_status.get("desde")) if hist_status.get("desde") else ""},
    }


def resumo_por_participante(cot, itens, participantes):
    """O que cada fornecedor ganhou: itens, total do pedido, o que fica a
    receber (bonificação à parte + verba) e o texto pronto para o WhatsApp.
    Só entra quem ganhou ao menos um item: a verba é parte da proposta, e
    quem não levou nada não deve a verba."""
    saida = []
    for p in participantes:
        ganhos = []
        for it in itens:
            if it["vencedor_pid"] != p["id"]:
                continue
            o = it["ofertas"][p["id"]]
            qtd = it["quantidade"]
            ganhos.append({
                "item_id": it["id"], "produto": it["produto"], "codigo_barras": it["codigo_barras"],
                "codigo_interno": it["codigo_interno"], "quantidade": qtd,
                "unidade": it["unidade_label"], "embalagem": it["embalagem"],
                "preco": o["preco"], "efetivo": o["efetivo"], "bonif_txt": o["bonif_txt"],
                "bonif_valor": o["bonif_valor"] or 0, "beneficio": o["beneficio"],
                "motivo": it["motivo"],
                "total": round(o["preco"] * qtd, 2) if qtd else None,
            })
        bonif = round(sum(g["bonif_valor"] for g in ganhos), 2)
        verba = round(p.get("verba") or 0, 2)
        total = round(sum(g["total"] or 0 for g in ganhos), 2)
        r = {
            "participante_id": p["id"], "nome": p["nome"], "vendedor": p.get("vendedor"),
            "fornecedor_id": p.get("fornecedor_id"), "prazo_pagamento": p.get("prazo_pagamento"),
            "verba": verba, "verba_desc": p.get("verba_desc"), "itens": ganhos,
            "total": total, "bonif_a_parte": bonif, "a_receber": round(bonif + verba, 2),
            "sem_qtd": sum(1 for g in ganhos if not g["quantidade"]),
            "pedido_ref": p.get("pedido_ref"), "pedido_fmt": _fmt_dt(p.get("pedido_em")),
            "debito_id": p.get("debito_id"),
        }
        if ganhos:
            r["texto"] = _texto_whatsapp(cot, r)
            saida.append(r)
    return saida


def _texto_whatsapp(cot, r):
    linhas = [f"*Cotação nº {cot['numero']} — {cot['titulo']}*",
              f"{r['nome']}" + (f" ({r['vendedor']})" if r.get("vendedor") else ""),
              "Itens fechados com vocês:"]
    for g in r["itens"]:
        q = f"{_qtd_txt(g['quantidade'])} {g['unidade']} " if g["quantidade"] else ""
        extra = f" + {g['bonif_txt']}" if g["bonif_txt"] else ""
        ben = f" ({g['beneficio']})" if g.get("beneficio") else ""
        linhas.append(f"• {q}{g['produto']} — {_brl(g['preco'])}/{g['unidade']}{extra}{ben}")
    if r["total"]:
        linhas.append(f"Total do pedido: {_brl(r['total'])}")
    if r.get("prazo_pagamento"):
        linhas.append(f"Prazo de pagamento: {r['prazo_pagamento']}")
    if r["verba"]:
        linhas.append(f"Verba acordada: {_brl(r['verba'])}"
                      + (f" ({r['verba_desc']})" if r.get("verba_desc") else ""))
    if r["bonif_a_parte"]:
        linhas.append(f"Bonificação à parte: {_brl(r['bonif_a_parte'])}")
    linhas.append("Por favor, confirme.")
    return "\n".join(linhas)


# ── Fechamento: pedido no ERP e débito do acordo ──────────────────────────────
def _participante_fechada(conn, pid):
    p = conn.execute("SELECT * FROM participantes WHERE id = ? AND excluido_em IS NULL",
                     (pid,)).fetchone()
    if not p:
        return None, None, "Fornecedor não encontrado na cotação."
    c = _cotacao(conn, p["cotacao_id"])
    if not c or c["status"] != "fechada":
        return None, None, "Feche a cotação antes."
    return p, c, ""


def marcar_pedido(pid, referencia, desfazer=False, usuario=None):
    """Pedido do fornecedor vencedor lançado no ERP (nº do pedido)."""
    ref = (referencia or "").strip()
    conn = _conn()
    try:
        p, c, msg = _participante_fechada(conn, pid)
        if not p:
            return False, msg
        if desfazer:
            campos, texto = (None, None, None), "desmarcou o pedido"
        else:
            if not ref:
                return False, "Informe o nº do pedido no ERP."
            campos, texto = (ref, _agora(), usuario), f"pedido {ref}"
        with conn:
            conn.execute("UPDATE participantes SET pedido_ref = ?, pedido_em = ?, pedido_por = ?"
                         " WHERE id = ?", (*campos, pid))
            _auditar(conn, "participante", pid, "pedido", texto, usuario)
            _tocar(conn, c["id"])
        return True, "Pedido desmarcado." if desfazer else f"Pedido {ref} marcado como lançado no ERP."
    finally:
        conn.close()


def _debito_existe(cnpj, debito_id):
    try:
        from scripts import debitos
        return any(d["id"] == debito_id for d in debitos.listar_debitos(cnpj=cnpj))
    except Exception:  # noqa: BLE001
        return True      # na dúvida, não deixa gerar outro


def gerar_debito(pid, usuario=None):
    """O que ficou a receber do fornecedor (bonificação à parte + verba) vira
    um débito `acordo` no /debitos, referente ao mês da reunião. Exige o
    fornecedor com CNPJ (débitos é por CNPJ). Um por participante: se o
    débito foi excluído em Débitos, pode gerar de novo."""
    est_cid = None
    conn = _conn()
    try:
        p, c, msg = _participante_fechada(conn, pid)
        if not p:
            return False, msg, None
        est_cid = c["id"]
    finally:
        conn.close()
    f = _fornecedor(p["fornecedor_id"]) if p["fornecedor_id"] else None
    if not f or not f.get("cnpj"):
        return False, (f"{p['nome']} não tem CNPJ no cadastro de fornecedores. Cadastre o CNPJ"
                       " em Fornecedores para o acordo entrar em Débitos."), None
    if p["debito_id"] and _debito_existe(f["cnpj"], p["debito_id"]):
        return False, "O débito deste acordo já foi gerado.", None
    est = estado(est_cid)
    r = next((x for x in est["resumo"] if x["participante_id"] == pid), None)
    if not r or r["a_receber"] <= 0:
        return False, "Nada a receber deste fornecedor (sem bonificação à parte nem verba).", None
    cot = est["cotacao"]
    obs = []
    for g in r["itens"]:
        if g["bonif_valor"]:
            obs.append(f"{g['produto']}: {_brl(g['bonif_valor'])}")
    if r["verba"]:
        obs.append(f"verba {_brl(r['verba'])}" + (f" ({r['verba_desc']})" if r["verba_desc"] else ""))
    dia = cot["data_reuniao"] or (cot["fechada_em"] or _agora())[:10]
    try:
        from scripts import debitos
        # invariante da seção 14: fornecedor com CNPJ ⇔ empresa em débitos
        # (quem mantém é a camada de rotas dos fornecedores; aqui só garante)
        if not debitos.buscar_empresa(f["cnpj"]):
            debitos.adicionar_empresa(f["cnpj"], f["nome"], usuario=usuario)
        ok, msg, did = debitos.adicionar_debito_acordo(
            f["cnpj"], f"Cotação nº {cot['numero']} — {cot['titulo']}", r["a_receber"],
            obs="; ".join(obs), usuario=usuario, periodo_tipo="mes",
            periodo_inicio=dia[:7], periodo_fim=None, vendedor=p["vendedor"] or "")
    except Exception as e:  # noqa: BLE001
        return False, f"Não consegui gravar em Débitos: {e}", None
    if not ok:
        return False, msg, None
    conn = _conn()
    try:
        with conn:
            conn.execute("UPDATE participantes SET debito_id = ? WHERE id = ?", (did, pid))
            _auditar(conn, "participante", pid, "debito", f"{did} · {r['a_receber']}", usuario)
            _tocar(conn, est_cid)
    finally:
        conn.close()
    return True, msg, f["cnpj"]


# ── Excel do mapa ─────────────────────────────────────────────────────────────
def gerar_excel(est):
    """Mapa da cotação (item × fornecedor, custo efetivo, vencedor) e o
    resumo por fornecedor."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    cot, itens, parts = est["cotacao"], est["itens"], est["participantes"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Mapa"
    ws["A1"] = (f"Cotação nº {cot['numero']} — {cot['titulo']}"
                + (f" · reunião {cot['data_fmt']}" if cot["data_fmt"] else "")
                + f" · {cot['status_label'].lower()} · gerado em {_fmt_dt(_agora())}")
    ws["A1"].font = Font(bold=True)
    fixos = ["Código de barras", "Produto", "Qtd", "Unid.", "Emb.", "Último pago", "Menor 12m"]
    cab = fixos + [p["nome"] + (f" ({p['vendedor']})" if p.get("vendedor") else "") for p in parts] \
        + ["Vencedor", "Custo efetivo", "Motivo"]
    ws.append(cab)
    for cel in ws[2]:
        cel.font = Font(bold=True)
        cel.alignment = Alignment(wrap_text=True, vertical="top")
    verde = PatternFill("solid", fgColor="D9EAD3")
    nome_de = {p["id"]: p["nome"] for p in parts}
    for it in itens:
        linha = [it["codigo_barras"] or "", it["produto"], it["quantidade"], it["unidade_label"],
                 it["embalagem"], it["ref"]["ultimo"], it["ref"]["menor"]]
        for p in parts:
            o = it["ofertas"].get(p["id"])
            linha.append(o["efetivo"] if o else None)
        venc = it["ofertas"].get(it["vencedor_pid"]) if it["vencedor_pid"] else None
        linha += ["não comprar" if it["sem_compra"] else (nome_de.get(it["vencedor_pid"], "") if venc else ""),
                  venc["efetivo"] if venc else None, it["motivo"] or ""]
        ws.append(linha)
        r = ws.max_row
        for j, p in enumerate(parts):
            cel = ws.cell(row=r, column=len(fixos) + 1 + j)
            if p["id"] == it["melhor_pid"]:
                cel.fill = verde
            o = it["ofertas"].get(p["id"])
            if o and (o["bonif_txt"] or o["beneficio"]):
                cel.comment = Comment(f"Preço {_brl(o['preco'])}"
                                      + (f" · {o['bonif_txt']}" if o["bonif_txt"] else "")
                                      + (f" · {o['beneficio']}" if o["beneficio"] else ""), "cotação")
    fim = ws.max_row
    moeda = '"R$" #,##0.00'
    for row in ws.iter_rows(min_row=3, max_row=fim):
        row[0].alignment = Alignment(horizontal="left")
        for cel in row[5:7] + row[len(fixos):len(fixos) + len(parts)] + (row[len(fixos) + len(parts) + 1],):
            cel.number_format = moeda
    larg = [16, 40, 8, 7, 6, 12, 12] + [16] * len(parts) + [22, 13, 30]
    for i, w in enumerate(larg, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.auto_filter.ref = f"A2:{get_column_letter(len(cab))}{fim}"
    ws.freeze_panes = "C3"
    ws2 = wb.create_sheet("Por fornecedor")
    ws2.append(["Fornecedor", "Vendedor", "Produto", "Qtd", "Unid.", "Preço", "Bonificação",
                "Benefício", "Total", "Prazo", "Pedido no ERP"])
    for cel in ws2[1]:
        cel.font = Font(bold=True)
    for r in est["resumo"]:
        for g in r["itens"]:
            ws2.append([r["nome"], r["vendedor"] or "", g["produto"], g["quantidade"], g["unidade"],
                        g["preco"], g["bonif_txt"], g["beneficio"] or "", g["total"],
                        r["prazo_pagamento"] or "", r["pedido_ref"] or ""])
        if r["verba"]:
            ws2.append([r["nome"], r["vendedor"] or "", "Verba acordada", None, "", None,
                        "", r["verba_desc"] or "", r["verba"], "", r["pedido_ref"] or ""])
    for row in ws2.iter_rows(min_row=2):
        row[5].number_format = moeda
        row[8].number_format = moeda
    for i, w in enumerate([30, 16, 40, 8, 7, 12, 22, 24, 13, 14, 14], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
