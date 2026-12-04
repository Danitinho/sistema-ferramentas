"""
scripts/painel_vendas.py
========================
Painel de vendas (seção 28): o dia ao vivo e a comparação com os períodos
anteriores, a partir dos CUPONS do caixa do ERP. Só admin (mostra o
faturamento da loja).

De onde vem (conferido no ERP em 04/12/2026, só leitura):
  • `Orcamento` = um cupom por linha; `ItensOrcamento` = os produtos dele
    (pelo `NumOrc` + `CodLoja`). A tabela de BI que as vendas mensais usam NÃO
    serve aqui: não tem o número do cupom, e só é recalculada de madrugada.
  • VENDA = `Fechado = 2` e `CodTipoVenda = 1`. Cupom cancelado fica com
    `Fechado = 0` (e `DataCupomCancelado`); `CodTipoVenda = 2` é devolução.
    Novembro/2026: R$ 1.471.339 aqui contra R$ 1.470.780 no BI.
  • Valor do cupom = `TotalOrc − Desconto` (o desconto dado no fechamento).
    02/12/2026: 57.264,38 − 51,03 = 57.213,35, o BI ao centavo. No item, o
    desconto do cupom é rateado pelo valor (`ValorTotal × (1 − Desconto/TotalOrc)`).
  • Custo = `Quantidade × ValorCustoCC` — o mesmo custo que o BI do ERP usa
    (`PrecoCusto`). Margem bruta = (venda − custo) / venda, antes dos impostos
    da venda; item sem custo no ERP fica fora da conta da margem (dos dois lados).
  • Operador = `Funcionarios.NomeFuncionario` pelo `CodFunc` do cupom. O
    `ECF`/`IDCaixa` do ERP não diz qual é o caixa físico, então o painel
    agrupa por operador.
  • Só as lojas de `erp_sync.VENDAS_LOJAS` (a mesma decisão das vendas).

Guardado aqui (`dados/painel_vendas.db`, espelho do ERP, refeito por dia):
  • `cupons`: um por venda (hora, operador, itens, total);
  • `produtos_hora`: por dia, HORA e produto (quantidade, valor, custo). A
    hora é o que deixa comparar o produto "até o mesmo horário": escalar o
    dia inteiro pela fração do dia vendida até agora punha carne e pão (que
    vendem de manhã) "em alta" toda manhã;
  • `dias`: quais dias já foram lidos e se o dia já tinha terminado.
O histórico desde `DESDE` é carregado pelo agendador do `erp_sync` (dias que
faltam: todos de uma vez fora do horário da loja, `DIAS_POR_RODADA` por volta
durante o dia). HOJE é relido do ERP a cada `INTERVALO_S` segundos, mas só
enquanto alguém está com o painel aberto (`atualizar_hoje`). Ler um dia são
duas consultas pela `Data` (que tem índice): ~800 cupons e ~4.000 itens.

Camada de lógica: NÃO importa Flask. Prints só em ASCII.
"""
import calendar
import json
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

from scripts import db_util, erp_sql

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
BANCO = os.path.join(DADOS_DIR, "painel_vendas.db")

DESDE = os.environ.get("PAINEL_VENDAS_DESDE", "2026-01-01")
INTERVALO_S = int(os.environ.get("PAINEL_VENDAS_SEGUNDOS", "60"))
ESPERA_S = 8                 # quanto a tela espera a leitura de hoje
DIAS_POR_RODADA = 15         # histórico que falta, por volta, com a loja aberta
HORARIO_LOJA = (6, 21)       # das 6h às 21h o histórico vem aos poucos
PAUSA_ENTRE_DIAS_S = 0.2
MAX_DIAS_PERIODO = 366
OPERADOR_PARADO_MIN = 20     # sem cupom há mais que isso = "Parado"
FAIXAS = ((0, 20), (20, 50), (50, 100), (100, 200), (200, None))

DIAS_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
DIAS_SEMANA_PLURAL = ("segundas", "terças", "quartas", "quintas", "sextas", "sábados", "domingos")
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro")


def _lojas():
    from scripts import erp_sync
    return erp_sync.VENDAS_LOJAS


# ── Consultas ao ERP (só SELECT; `erp_sql.ler` recusa o resto) ────────────────
def _em_lojas():
    return f"o.CodLoja IN ({','.join('?' * len(_lojas()))})"


def sql_cupons():
    return f"""
SELECT o.CodLoja, o.NumOrc, o.Hora, o.CodFunc, f.NomeFuncionario, o.TotalOrc, o.Desconto,
       (SELECT COUNT(*) FROM ItensOrcamento i
         WHERE i.NumOrc = o.NumOrc AND i.CodLoja = o.CodLoja) AS Itens
FROM Orcamento o
OUTER APPLY (SELECT TOP 1 ff.NomeFuncionario FROM Funcionarios ff
             WHERE ff.CodFunc = o.CodFunc) f
WHERE o.Data >= ? AND o.Data < ? AND {_em_lojas()} AND o.Fechado = 2 AND o.CodTipoVenda = 1
"""


def sql_produtos():
    return f"""
SELECT i.CodProd, LEFT(o.Hora, 2) AS H, MAX(i.Descricao) AS Descricao, SUM(i.Quantidade) AS Qtd,
       SUM(i.ValorTotal * x.Fator) AS Valor,
       SUM(CASE WHEN i.ValorCustoCC > 0 THEN i.Quantidade * i.ValorCustoCC END) AS Custo,
       SUM(CASE WHEN i.ValorCustoCC > 0 THEN i.ValorTotal * x.Fator END) AS ValorComCusto,
       COUNT(DISTINCT i.NumOrc) AS Cupons
FROM Orcamento o
JOIN ItensOrcamento i ON i.NumOrc = o.NumOrc AND i.CodLoja = o.CodLoja
CROSS APPLY (SELECT CASE WHEN o.TotalOrc > 0
                         THEN 1 - ISNULL(o.Desconto, 0) / o.TotalOrc ELSE 1 END AS Fator) x
WHERE o.Data >= ? AND o.Data < ? AND {_em_lojas()} AND o.Fechado = 2 AND o.CodTipoVenda = 1
GROUP BY i.CodProd, LEFT(o.Hora, 2)
"""


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _hora(v):
    s = str(v or "").strip()
    if len(s) >= 4 and s[1] == ":":
        s = "0" + s
    return s[:5] if len(s) >= 5 and s[2] == ":" else "00:00"


def registro_cupom(linha, dia):
    cod = linha.get("CodFunc")
    cod = "" if cod is None else str(cod).strip()
    nome = str(linha.get("NomeFuncionario") or "").strip()
    return {"loja": int(linha["CodLoja"]), "num_orc": int(linha["NumOrc"]),
            "data": dia.isoformat(), "hora": _hora(linha.get("Hora")),
            "cod_func": cod, "operador": nome or (f"Operador {cod}" if cod else "Sem operador"),
            "itens": int(linha.get("Itens") or 0),
            "total": round((_f(linha.get("TotalOrc")) or 0) - (_f(linha.get("Desconto")) or 0), 2)}


def registro_produto(linha, dia):
    cod = str(linha.get("CodProd") or "").strip()
    if not cod:
        return None
    try:
        hora = max(0, min(23, int(str(linha.get("H") or "0").strip() or 0)))
    except ValueError:
        hora = 0
    return {"data": dia.isoformat(), "hora": hora, "cod": cod,
            "descricao": str(linha.get("Descricao") or "").strip(),
            "quantidade": _f(linha.get("Qtd")) or 0.0,
            "valor": round(_f(linha.get("Valor")) or 0.0, 4),
            "custo": _f(linha.get("Custo")),
            "valor_custo": _f(linha.get("ValorComCusto")),
            "cupons": int(linha.get("Cupons") or 0)}


def ler_dia_erp(dia, conn=None):
    """(cupons, produtos) de um dia, lidos do ERP."""
    params = (dia, dia + timedelta(days=1), *_lojas())
    cup = erp_sql.ler(sql_cupons(), params, conn=conn)
    prod = erp_sql.ler(sql_produtos(), params, conn=conn)
    return ([registro_cupom(l, dia) for l in cup],
            [p for p in (registro_produto(l, dia) for l in prod) if p])


# ── Banco local ───────────────────────────────────────────────────────────────
def _conn():
    os.makedirs(os.path.dirname(BANCO), exist_ok=True)
    conn = sqlite3.connect(BANCO)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    db_util.preparar(conn, BANCO, _init_schema)
    return conn


def _init_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS cupons (
            loja      INTEGER NOT NULL,
            num_orc   INTEGER NOT NULL,     -- NumOrc no ERP
            data      TEXT NOT NULL,        -- AAAA-MM-DD
            hora      TEXT NOT NULL,        -- HH:MM
            cod_func  TEXT,
            operador  TEXT,
            itens     INTEGER,              -- linhas do cupom
            total     REAL NOT NULL,        -- TotalOrc - Desconto
            PRIMARY KEY (loja, num_orc)
        );
        CREATE INDEX IF NOT EXISTS idx_cup_data ON cupons(data, hora);
        -- ~2.500 linhas por dia: sem o nome (vai em `nomes`) e WITHOUT ROWID
        -- para não guardar a chave duas vezes
        CREATE TABLE IF NOT EXISTS produtos_hora (
            data        TEXT NOT NULL,
            hora        INTEGER NOT NULL,   -- 0 a 23 (hora do cupom)
            cod         TEXT NOT NULL,      -- CodProd (= catalogo.codigo_interno)
            quantidade  REAL,
            valor       REAL,               -- com o desconto do cupom rateado
            custo       REAL,               -- só dos itens com custo no ERP
            valor_custo REAL,               -- venda desses mesmos itens
            PRIMARY KEY (data, hora, cod)
        ) WITHOUT ROWID;
        -- o nome como veio no cupom, para o produto que saiu do catálogo
        CREATE TABLE IF NOT EXISTS nomes (
            cod       TEXT PRIMARY KEY,
            descricao TEXT
        );
        CREATE TABLE IF NOT EXISTS dias (
            data     TEXT PRIMARY KEY,
            lido_em  TEXT NOT NULL,
            completo INTEGER NOT NULL,      -- 1 = lido depois de o dia acabar
            cupons   INTEGER,
            total    REAL
        );
    """)
    conn.commit()


def _agora_txt():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def gravar_dia(dia, cupons, produtos, completo):
    """Troca o dia inteiro numa transação."""
    d = dia.isoformat()
    conn = _conn()
    try:
        with conn:
            conn.execute("DELETE FROM cupons WHERE data = ?", (d,))
            conn.execute("DELETE FROM produtos_hora WHERE data = ?", (d,))
            conn.executemany(
                "INSERT OR REPLACE INTO cupons (loja, num_orc, data, hora, cod_func, operador,"
                " itens, total) VALUES (?,?,?,?,?,?,?,?)",
                [(c["loja"], c["num_orc"], d, c["hora"], c["cod_func"], c["operador"],
                  c["itens"], c["total"]) for c in cupons])
            conn.executemany(
                "INSERT OR REPLACE INTO produtos_hora (data, hora, cod, quantidade, valor,"
                " custo, valor_custo) VALUES (?,?,?,?,?,?,?)",
                [(d, p["hora"], p["cod"], p["quantidade"], p["valor"], p["custo"],
                  p["valor_custo"]) for p in produtos])
            conn.executemany("INSERT OR REPLACE INTO nomes (cod, descricao) VALUES (?, ?)",
                             {(p["cod"], p["descricao"]) for p in produtos if p["descricao"]})
            conn.execute(
                "INSERT OR REPLACE INTO dias (data, lido_em, completo, cupons, total)"
                " VALUES (?,?,?,?,?)",
                (d, _agora_txt(), 1 if completo else 0, len(cupons),
                 round(sum(c["total"] for c in cupons), 2)))
    finally:
        conn.close()


def _desde():
    try:
        return date.fromisoformat(DESDE)
    except ValueError:
        return date(2026, 1, 1)


def dias_faltando(hoje=None):
    """Dias de `DESDE` até ontem ainda não lidos depois de terminarem."""
    hoje = hoje or date.today()
    conn = _conn()
    try:
        prontos = {r[0] for r in conn.execute("SELECT data FROM dias WHERE completo = 1")}
    finally:
        conn.close()
    saida, d = [], _desde()
    while d < hoje:
        if d.isoformat() not in prontos:
            saida.append(d)
        d += timedelta(days=1)
    return saida


def sincronizar_historico(hoje=None, limite=None):
    """Lê do ERP os dias que faltam (os mais recentes primeiro — ontem, que
    ficou pela metade na leitura ao vivo, entra logo)."""
    hoje = hoje or date.today()
    faltam = sorted(dias_faltando(hoje), reverse=True)
    lista = faltam[:limite] if limite else faltam
    if not lista:
        return {"ok": True, "dias": 0, "faltam": 0,
                "msg": f"Histórico de cupons completo desde {_desde():%d/%m/%Y}."}
    conn = erp_sql.conectar()
    cupons = 0
    try:
        for i, dia in enumerate(lista):
            cup, prod = ler_dia_erp(dia, conn=conn)
            gravar_dia(dia, cup, prod, completo=True)
            cupons += len(cup)
            if i + 1 < len(lista):
                time.sleep(PAUSA_ENTRE_DIAS_S)
    finally:
        conn.close()
    resto = len(faltam) - len(lista)
    msg = f"{len(lista)} dia(s) de cupons lidos do ERP ({cupons} cupons)."
    if resto:
        msg += f" Faltam {resto}; vêm nas próximas rodadas."
    return {"ok": True, "dias": len(lista), "faltam": resto, "msg": msg}


def dias_por_rodada(agora=None):
    agora = agora or datetime.now()
    ini, fim = HORARIO_LOJA
    return DIAS_POR_RODADA if ini <= agora.hour < fim else None


# ── Hoje ao vivo ──────────────────────────────────────────────────────────────
_lock_hoje = threading.Lock()
_estado_hoje = {"lido": 0.0, "erro": None, "lido_em": None}


def atualizar_hoje(forcar=False, espera=ESPERA_S):
    """Relê HOJE do ERP se a última leitura passou de `INTERVALO_S`. Uma
    leitura por vez para o processo inteiro (várias telas abertas fazem UMA
    consulta por minuto). A tela espera até `espera` s; se o ERP demorar, ela
    segue com a leitura anterior e a próxima chamada pega a nova."""
    if not erp_sql.configurado():
        return
    if not forcar and time.time() - _estado_hoje["lido"] < INTERVALO_S:
        return

    def rodar():
        if not _lock_hoje.acquire(blocking=False):
            return
        try:
            if not forcar and time.time() - _estado_hoje["lido"] < INTERVALO_S:
                return
            hoje = date.today()
            try:
                cup, prod = ler_dia_erp(hoje)
                gravar_dia(hoje, cup, prod, completo=False)
                _estado_hoje.update(erro=None, lido_em=_agora_txt())
            except Exception as e:  # noqa: BLE001 — vira aviso na tela
                _estado_hoje["erro"] = str(e) or e.__class__.__name__
                print("[painel_vendas] leitura de hoje falhou: "
                      + _estado_hoje["erro"].encode("ascii", "replace").decode())
            _estado_hoje["lido"] = time.time()
        finally:
            _lock_hoje.release()

    t = threading.Thread(target=rodar, name="painel-vendas-hoje", daemon=True)
    t.start()
    t.join(espera)


# ── Períodos ──────────────────────────────────────────────────────────────────
def _mes_antes(d, n=1):
    m = d.year * 12 + d.month - 1 - n
    a, mm = m // 12, m % 12 + 1
    return date(a, mm, min(d.day, calendar.monthrange(a, mm)[1]))


def _fmt(d):
    return d.strftime("%d/%m")


def _fmt_ano(d):
    return d.strftime("%d/%m/%Y")


def resolver_periodo(periodo, de=None, ate=None, hoje=None):
    """(ini, fim, rótulo, chave) — `fim` nunca passa de hoje."""
    hoje = hoje or date.today()
    if periodo == "ontem":
        d = hoje - timedelta(days=1)
        return d, d, f"{DIAS_SEMANA[d.weekday()]}, {_fmt(d)}", "ontem"
    if periodo == "7d":
        return hoje - timedelta(days=6), hoje, "últimos 7 dias", "7d"
    if periodo == "mes":
        return hoje.replace(day=1), hoje, f"{MESES[hoje.month - 1]} até hoje", "mes"
    if periodo == "datas":
        try:
            ini = date.fromisoformat(str(de))
            fim = date.fromisoformat(str(ate or de))
        except ValueError:
            ini = fim = None
        if ini and fim:
            ini, fim = min(ini, fim), min(max(ini, fim), hoje)
            ini = max(ini, _desde())
            if (fim - ini).days >= MAX_DIAS_PERIODO:
                ini = fim - timedelta(days=MAX_DIAS_PERIODO - 1)
            if ini <= fim:
                rot = (f"{DIAS_SEMANA[ini.weekday()]}, {_fmt_ano(ini)}" if ini == fim
                       else f"{_fmt_ano(ini)} a {_fmt_ano(fim)}")
                return ini, fim, rot, "datas"
    return hoje, hoje, f"hoje, {DIAS_SEMANA[hoje.weekday()]} {_fmt(hoje)}", "hoje"


def opcoes_comparacao(ini, fim):
    """[(chave, rótulo)] que fazem sentido para o período; a 1ª é o padrão."""
    if ini == fim:
        w = ini.weekday()
        art = "passado" if w >= 5 else "passada"
        return [("media4", f"Média de 4 {DIAS_SEMANA_PLURAL[w]}"),
                ("semana", f"{DIAS_SEMANA[w].capitalize()} {art}"),
                ("mes", "Mesmo dia do mês passado")]
    return [("anterior", "Período anterior"), ("mes", "Mesmo período do mês passado")]


def periodos_referencia(ini, fim, cmp):
    """(chave, rótulo, [(ini, fim)]) — os períodos de comparação."""
    opcoes = dict(opcoes_comparacao(ini, fim))
    if cmp not in opcoes:
        cmp = next(iter(opcoes))
    n = (fim - ini).days + 1
    if cmp == "media4":
        refs = [(ini - timedelta(days=7 * k), fim - timedelta(days=7 * k)) for k in (1, 2, 3, 4)]
        rot = opcoes[cmp].lower()
    elif cmp == "semana":
        refs = [(ini - timedelta(days=7), fim - timedelta(days=7))]
        rot = f"{DIAS_SEMANA[refs[0][0].weekday()]}, {_fmt(refs[0][0])}"
    elif cmp == "mes":
        refs = [(_mes_antes(ini), _mes_antes(fim))]
        rot = (_fmt(refs[0][0]) if n == 1
               else f"{_fmt(refs[0][0])} a {_fmt(refs[0][1])}")
    else:
        refs = [(ini - timedelta(days=n), fim - timedelta(days=n))]
        rot = f"{_fmt(refs[0][0])} a {_fmt(refs[0][1])}"
    return cmp, rot, refs


# ── Leitura local ─────────────────────────────────────────────────────────────
def _filtro(ini, fim, corte):
    sql = "data BETWEEN ? AND ?"
    p = [ini.isoformat(), fim.isoformat()]
    if corte:
        sql += " AND NOT (data = ? AND hora > ?)"
        p += [fim.isoformat(), corte]
    return sql, p


def _totais(conn, ini, fim, corte=None):
    w, p = _filtro(ini, fim, corte)
    r = conn.execute(f"SELECT COUNT(*), COALESCE(SUM(total), 0), COALESCE(SUM(itens), 0)"
                     f" FROM cupons WHERE {w}", p).fetchone()
    return {"cupons": r[0], "vendido": r[1], "itens": r[2]}


def _produtos(conn, ini, fim, corte=None):
    """{cod: somas} do período. Com `corte` (HH:MM), o último dia vai só até
    ali: as horas cheias antes e a hora em andamento pela fração dos minutos."""
    p = [ini.isoformat(), fim.isoformat()]
    peso, filtro = "1", ""
    if corte:
        h, mnt = int(corte[:2]), int(corte[3:5])
        peso = "(CASE WHEN data = ? AND hora = ? THEN ? ELSE 1 END)"
        filtro = " AND NOT (data = ? AND hora > ?)"
        p = [fim.isoformat(), h, mnt / 60] * 4 + p + [fim.isoformat(), h]
    return {r["cod"]: dict(r) for r in conn.execute(
        f"SELECT cod, SUM(quantidade * {peso}) AS quantidade,"
        f" SUM(valor * {peso}) AS valor, SUM(custo * {peso}) AS custo,"
        f" SUM(valor_custo * {peso}) AS valor_custo"
        f" FROM produtos_hora WHERE data BETWEEN ? AND ?{filtro} GROUP BY cod", p)}


def _carregados(conn, ini, fim):
    return {r[0] for r in conn.execute("SELECT data FROM dias WHERE data BETWEEN ? AND ?",
                                       (ini.isoformat(), fim.isoformat()))}


def _todos_lidos(lidos, ini, fim):
    d = ini
    while d <= fim:
        if d.isoformat() not in lidos:
            return False
        d += timedelta(days=1)
    return True


def _margem(prods):
    vc = sum(p["valor_custo"] or 0 for p in prods)
    c = sum(p["custo"] or 0 for p in prods)
    return (vc - c) / vc if vc > 0 else None


def _media(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _min(h):
    return int(h[:2]) * 60 + int(h[3:5])


def _catalogo(codigos):
    """{codigo_interno: {nome, un, dep}} — dado de produto vem do catálogo."""
    try:
        from scripts import catalogo
        if not os.path.exists(catalogo.BANCO):
            return {}
        conn = sqlite3.connect(f"file:{catalogo.BANCO}?mode=ro", uri=True)
    except Exception:  # noqa: BLE001
        return {}
    saida = {}
    try:
        lista = [c for c in codigos if c]
        for i in range(0, len(lista), 900):
            parte = lista[i:i + 900]
            for cod, desc, extras in conn.execute(
                    "SELECT codigo_interno, descricao, extras FROM produtos WHERE codigo_interno IN"
                    f" ({','.join('?' * len(parte))})", parte):
                try:
                    ex = json.loads(extras) if extras else {}
                except ValueError:
                    ex = {}
                saida[cod] = {"nome": desc, "un": (ex.get("UN") or "").upper(),
                              "dep": ex.get("Departamento") or ""}
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return saida


def _nome_dep(s):
    s = (s or "").strip()
    return s[:1].upper() + s[1:].lower() if s else "Sem departamento"


# ── O painel ──────────────────────────────────────────────────────────────────
def painel(periodo="hoje", cmp=None, de=None, ate=None, agora=None):
    """Tudo o que a tela desenha, já calculado."""
    agora = agora or datetime.now()
    hoje = agora.date()
    ini, fim, rotulo, chave = resolver_periodo(periodo, de, ate, hoje)
    cmp, rot_cmp, refs = periodos_referencia(ini, fim, cmp)
    corte = agora.strftime("%H:%M") if fim == hoje else None
    um_dia = ini == fim
    conn = _conn()
    try:
        atual = _totais(conn, ini, fim, None)
        prods = _produtos(conn, ini, fim)

        # comparação: só os períodos que já estão no histórico
        lidos = _carregados(conn, min(r[0] for r in refs), max(r[1] for r in refs))
        refs_ok = []
        for ri, rf in refs:
            if not _todos_lidos(lidos, ri, rf):
                continue
            cheio = _totais(conn, ri, rf)
            cortado = _totais(conn, ri, rf, corte) if corte else cheio
            refs_ok.append({"ini": ri, "fim": rf, "cheio": cheio, "cortado": cortado,
                            "prods": _produtos(conn, ri, rf, corte)})

        resumo = _resumo(atual, prods, refs_ok, corte)
        saida = {
            "ok": True,
            "periodo": {"chave": chave, "ini": ini.isoformat(), "fim": fim.isoformat(),
                        "rotulo": rotulo, "um_dia": um_dia, "inclui_hoje": fim == hoje,
                        "corte": corte, "dia_semana": DIAS_SEMANA[ini.weekday()]},
            "comparacao": {"chave": cmp, "rotulo": rot_cmp, "opcoes": opcoes_comparacao(ini, fim),
                           "usados": len(refs_ok), "pedidos": len(refs),
                           "periodos": [[r["ini"].isoformat(), r["fim"].isoformat()]
                                        for r in refs_ok]},
            "resumo": resumo,
            "acumulado": (_acumulado_dia(conn, fim, refs_ok, corte) if um_dia
                          else _acumulado_periodo(conn, ini, fim, refs_ok)),
            "por_hora": _por_hora(conn, ini, fim, refs_ok),
            "ultimos_30": _ultimos_dias(conn, fim, 30, hoje),
            "semanas": _semanas(conn, hoje),
            "meses": _meses(conn, hoje),
            "mes_atual": _mes_atual(conn, hoje, corte if fim == hoje else agora.strftime("%H:%M")),
            "faixas": _faixas(conn, ini, fim),
            "operadores": _operadores(conn, ini, fim, agora if fim == hoje else None),
            "ultimos_cupons": _ultimos_cupons(conn, ini, fim),
            "situacao": _situacao(conn, hoje),
        }
        prod = _produtos_saida(conn, prods, refs_ok, atual["vendido"], ini, fim)
        saida.update(prod)
        return saida
    finally:
        conn.close()


def _resumo(atual, prods, refs, corte):
    def ref(campo):
        return _media([r["cortado"][campo] for r in refs]) if refs else None
    cup, vend, itens = atual["cupons"], atual["vendido"], atual["itens"]
    r_cup, r_vend, r_itens = ref("cupons"), ref("vendido"), ref("itens")
    margem = _margem(prods.values())
    r_margem = _media([_margem(r["prods"].values()) for r in refs]) if refs else None
    proj = r_full = None
    if corte and refs:
        r_full = _media([r["cheio"]["vendido"] for r in refs])
        if r_vend:
            proj = vend * r_full / r_vend
    return {
        "vendido": vend, "cupons": cup,
        "ticket": vend / cup if cup else None,
        "itens_cupom": itens / cup if cup else None,
        "margem": margem, "lucro_bruto": vend * margem if margem is not None else None,
        "projecao": proj, "ref_dia_inteiro": r_full,
        "ref": {"vendido": r_vend, "cupons": r_cup,
                "ticket": r_vend / r_cup if r_cup else None,
                "itens_cupom": r_itens / r_cup if r_cup else None,
                "margem": r_margem},
    }


PASSO_MIN = 15


def _curva_dia(conn, dia, corte=None):
    """{minuto: vendido no balde de 15 min}"""
    w, p = _filtro(dia, dia, corte)
    out = {}
    for hora, total in conn.execute(f"SELECT hora, total FROM cupons WHERE {w}", p):
        b = _min(hora) // PASSO_MIN * PASSO_MIN
        out[b] = out.get(b, 0) + total
    return out


def _acumulado_dia(conn, dia, refs, corte):
    atual = _curva_dia(conn, dia)
    curvas = [_curva_dia(conn, r["fim"]) for r in refs]
    chaves = set(atual) | {k for c in curvas for k in c}
    if not chaves:
        return {"modo": "hora", "x": [], "atual": [], "ref": [], "proj": [], "agora": None}
    ini = min(min(chaves) // 60 * 60, 6 * 60)
    fim = max(max(chaves) // 60 * 60 + 60, 21 * 60)
    agora = _min(corte) if corte else None
    xs, at, rf = [], [], []
    s_at, s_rf = 0.0, [0.0] * len(curvas)
    for m in range(ini, fim + PASSO_MIN, PASSO_MIN):
        xs.append(m)                                   # valor ATÉ o minuto m
        anterior = m - PASSO_MIN
        if m > ini:
            s_at += atual.get(anterior, 0)
            for i, c in enumerate(curvas):
                s_rf[i] += c.get(anterior, 0)
        at.append(round(s_at, 2) if agora is None or m <= agora + PASSO_MIN else None)
        rf.append(round(sum(s_rf) / len(curvas), 2) if curvas else None)
    proj = [None] * len(xs)
    if agora is not None and curvas:
        # ponto de partida: o acumulado de hoje no balde em andamento
        k = next((i for i, m in enumerate(xs) if m > agora), None)
        if k is not None:
            base_at = at[k] if at[k] is not None else at[k - 1]
            base_rf = rf[k]
            ritmo = base_at / base_rf if base_rf else 1.0
            for i in range(k, len(xs)):
                proj[i] = round(base_at + (rf[i] - base_rf) * ritmo, 2)
    return {"modo": "hora", "x": xs, "atual": at, "ref": rf, "proj": proj, "agora": agora}


def _por_dia(conn, ini, fim):
    return {r[0]: r[1] for r in conn.execute(
        "SELECT data, SUM(total) FROM cupons WHERE data BETWEEN ? AND ? GROUP BY data",
        (ini.isoformat(), fim.isoformat()))}


def _acumulado_periodo(conn, ini, fim, refs):
    n = (fim - ini).days + 1
    atual = _por_dia(conn, ini, fim)
    rdias = [_por_dia(conn, r["ini"], r["fim"]) for r in refs]
    xs, at, rf = [], [], []
    s_at, s_rf = 0.0, [0.0] * len(refs)
    for k in range(n):
        d = ini + timedelta(days=k)
        xs.append(d.isoformat())
        s_at += atual.get(d.isoformat(), 0)
        at.append(round(s_at, 2))
        for i, r in enumerate(refs):
            s_rf[i] += rdias[i].get((r["ini"] + timedelta(days=k)).isoformat(), 0)
        rf.append(round(sum(s_rf) / len(refs), 2) if refs else None)
    return {"modo": "dia", "x": xs, "atual": at, "ref": rf, "proj": [], "agora": None}


def _horas(conn, ini, fim):
    out = {}
    for hora, total, n in conn.execute(
            "SELECT substr(hora, 1, 2), SUM(total), COUNT(*) FROM cupons"
            " WHERE data BETWEEN ? AND ? GROUP BY substr(hora, 1, 2)",
            (ini.isoformat(), fim.isoformat())):
        out[int(hora)] = (total, n)
    return out


def _por_hora(conn, ini, fim, refs):
    atual = _horas(conn, ini, fim)
    rh = [_horas(conn, r["ini"], r["fim"]) for r in refs]
    todas = set(atual) | {h for x in rh for h in x}
    if not todas:
        return []
    saida = []
    for h in range(min(min(todas), 6), max(max(todas), 20) + 1):
        a = atual.get(h, (0, 0))
        ref = _media([x.get(h, (0, 0))[0] for x in rh]) if rh else None
        saida.append({"hora": h, "vendido": round(a[0], 2), "cupons": a[1],
                      "ref": round(ref, 2) if ref is not None else None})
    return saida


def _ultimos_dias(conn, fim, n, hoje):
    ini = fim - timedelta(days=n - 1)
    vend = _por_dia(conn, ini, fim)
    lidos = _carregados(conn, ini, fim)
    saida = []
    for k in range(n):
        d = ini + timedelta(days=k)
        s = d.isoformat()
        saida.append({"data": s, "dia_semana": d.weekday(),
                      "vendido": round(vend.get(s, 0), 2) if s in lidos else None,
                      "parcial": d == hoje})
    completos = [x["vendido"] for x in saida if x["vendido"] is not None and not x["parcial"]]
    return {"dias": saida, "media": _media(completos)}


def _semanas(conn, hoje):
    """Média por dia da semana e por dia × hora nas 8 semanas até ontem."""
    fim = hoje - timedelta(days=1)
    ini = fim - timedelta(days=55)
    lidos = sorted(_carregados(conn, ini, fim))
    n_dia = [0] * 7
    for s in lidos:
        n_dia[date.fromisoformat(s).weekday()] += 1
    soma_dia = [0.0] * 7
    mapa = {}
    for data, hora, total in conn.execute(
            "SELECT data, substr(hora, 1, 2), SUM(total) FROM cupons WHERE data BETWEEN ? AND ?"
            " GROUP BY data, substr(hora, 1, 2)", (ini.isoformat(), fim.isoformat())):
        w = date.fromisoformat(data).weekday()
        soma_dia[w] += total
        mapa[(w, int(hora))] = mapa.get((w, int(hora)), 0) + total
    horas = sorted({h for _, h in mapa}) or list(range(6, 21))
    horas = list(range(min(horas[0], 6), max(horas[-1], 20) + 1))
    return {
        "dias": len(lidos), "de": ini.isoformat(), "ate": fim.isoformat(),
        "media_dia": [round(soma_dia[w] / n_dia[w], 2) if n_dia[w] else None for w in range(7)],
        "horas": horas,
        "mapa": [[round(mapa.get((w, h), 0) / n_dia[w], 2) if n_dia[w] else None
                  for h in horas] for w in range(7)],
    }


def _meses(conn, hoje):
    saida = []
    for mes, n, total, itens in conn.execute(
            "SELECT substr(data, 1, 7), COUNT(*), SUM(total), SUM(itens) FROM cupons"
            " GROUP BY substr(data, 1, 7) ORDER BY 1"):
        a, m = int(mes[:4]), int(mes[5:7])
        saida.append({"mes": mes, "rotulo": f"{MESES[m - 1][:3]}/{str(a)[2:]}",
                      "vendido": round(total, 2), "cupons": n,
                      "ticket": total / n if n else None,
                      "itens_cupom": itens / n if n else None,
                      "parcial": (a, m) == (hoje.year, hoje.month)})
    return saida


def _mes_atual(conn, hoje, corte):
    ini = hoje.replace(day=1)
    atual = _totais(conn, ini, hoje, corte)
    ant_ini = _mes_antes(ini)
    ant_fim_mes = ini - timedelta(days=1)
    ant_mesmo = _mes_antes(hoje)
    lidos = _carregados(conn, ant_ini, ant_fim_mes)
    ant_ok = _todos_lidos(lidos, ant_ini, ant_fim_mes)
    ant_total = _totais(conn, ant_ini, ant_fim_mes) if ant_ok else None
    ant_per = _totais(conn, ant_ini, ant_mesmo, corte) if ant_ok else None
    proj = None
    if ant_ok and ant_per["vendido"]:
        proj = atual["vendido"] * ant_total["vendido"] / ant_per["vendido"]
    ano_ini = date(hoje.year - 1, hoje.month, 1)
    ano_fim = date(hoje.year - 1, hoje.month, calendar.monthrange(hoje.year - 1, hoje.month)[1])
    ano_lidos = _carregados(conn, ano_ini, ano_fim)
    ano = _totais(conn, ano_ini, ano_fim) if _todos_lidos(ano_lidos, ano_ini, ano_fim) else None
    return {
        "mes": MESES[hoje.month - 1], "dias": hoje.day,
        "vendido": atual["vendido"], "cupons": atual["cupons"],
        "ticket": atual["vendido"] / atual["cupons"] if atual["cupons"] else None,
        "mes_anterior": MESES[ant_ini.month - 1],
        "anterior_mesmo_periodo": ant_per["vendido"] if ant_per else None,
        "anterior_total": ant_total["vendido"] if ant_total else None,
        "anterior_ate": _fmt(ant_mesmo),
        "projecao": proj,
        "ano_passado": ano["vendido"] if ano else None,
        "ano_passado_rotulo": f"{MESES[hoje.month - 1]} de {hoje.year - 1}",
    }


def _faixas(conn, ini, fim):
    linhas = conn.execute("SELECT total FROM cupons WHERE data BETWEEN ? AND ?",
                          (ini.isoformat(), fim.isoformat())).fetchall()
    n = len(linhas)
    soma = sum(t for (t,) in linhas)
    saida = []
    for lo, hi in FAIXAS:
        sel = [t for (t,) in linhas if t >= lo and (hi is None or t < hi)]
        rot = (f"Até R$ {hi}" if lo == 0 else f"Acima de R$ {lo}" if hi is None
               else f"R$ {lo} a {hi}")
        saida.append({"rotulo": rot, "cupons": len(sel), "vendido": round(sum(sel), 2),
                      "p_cupons": len(sel) / n if n else 0,
                      "p_vendido": sum(sel) / soma if soma else 0})
    return saida


def _operadores(conn, ini, fim, agora):
    saida = []
    for r in conn.execute(
            "SELECT cod_func, MAX(operador) AS operador, COUNT(*) AS cupons, SUM(total) AS vendido,"
            " SUM(itens) AS itens, MAX(data || ' ' || hora) AS ultimo FROM cupons"
            " WHERE data BETWEEN ? AND ? GROUP BY cod_func ORDER BY vendido DESC",
            (ini.isoformat(), fim.isoformat())):
        d = dict(r)
        d["ticket"] = d["vendido"] / d["cupons"] if d["cupons"] else None
        d["itens_cupom"] = d["itens"] / d["cupons"] if d["cupons"] else None
        d["ultimo_hora"] = d["ultimo"][11:16]
        d["ultimo_data"] = d["ultimo"][:10]
        d["vendendo"] = None
        if agora:
            try:
                ult = datetime.strptime(d["ultimo"], "%Y-%m-%d %H:%M")
                d["vendendo"] = (agora - ult).total_seconds() / 60 <= OPERADOR_PARADO_MIN
            except ValueError:
                pass
        saida.append(d)
    return saida


def _ultimos_cupons(conn, ini, fim, n=10):
    return [dict(r) for r in conn.execute(
        "SELECT data, hora, operador, itens, total FROM cupons WHERE data BETWEEN ? AND ?"
        " ORDER BY data DESC, hora DESC, num_orc DESC LIMIT ?",
        (ini.isoformat(), fim.isoformat(), n))]


TOP = 25
# "Em alta"/"quedas": só produto que costuma vender (a referência, já cortada
# no mesmo horário, passa de ALTA_MIN_REF_DIA por dia). Sem isso, a peça de
# moto vendida uma vez no mês aparecia com +6.000%.
ALTA_MIN_REF_DIA = 30.0


def _produtos_saida(conn, prods, refs, vendido, ini, fim):
    ndias = (fim - ini).days + 1

    def ref_de(cod, campo):
        if not refs:
            return None
        return _media([r["prods"].get(cod, {}).get(campo) or 0 for r in refs])

    por_valor = sorted(prods.values(), key=lambda p: -(p["valor"] or 0))
    por_qtd = sorted(prods.values(), key=lambda p: -(p["quantidade"] or 0))
    escolhidos = list(dict.fromkeys([p["cod"] for p in por_valor[:TOP]]
                                    + [p["cod"] for p in por_qtd[:TOP]]))

    # em alta / em queda: venda relevante e maior variação contra a referência
    alta, queda = [], []
    if refs:
        minimo = ALTA_MIN_REF_DIA * ndias
        cods = set(prods) | {c for r in refs for c in r["prods"]}
        for cod in cods:
            v = (prods.get(cod) or {}).get("valor") or 0
            rv = ref_de(cod, "valor") or 0
            if rv < minimo:
                continue
            var = v / rv - 1
            item = {"cod": cod, "valor": v, "ref": rv, "var": var,
                    "quantidade": (prods.get(cod) or {}).get("quantidade") or 0}
            (alta if var > 0 else queda).append(item)
        alta.sort(key=lambda x: -x["var"])
        queda.sort(key=lambda x: x["var"])
        alta, queda = alta[:6], queda[:3]

    todos = set(prods) | {x["cod"] for x in alta + queda}
    cat = _catalogo(todos)
    sem_cat = [c for c in todos if not (cat.get(c) or {}).get("nome")]
    do_cupom = {}
    for i in range(0, len(sem_cat), 900):
        parte = sem_cat[i:i + 900]
        do_cupom.update(conn.execute(
            f"SELECT cod, descricao FROM nomes WHERE cod IN ({','.join('?' * len(parte))})", parte))

    def nome(cod):
        return (cat.get(cod) or {}).get("nome") or do_cupom.get(cod) or cod

    # evolução dos últimos 14 dias dos escolhidos
    sp_ini = fim - timedelta(days=13)
    spark = {c: [0.0] * 14 for c in escolhidos}
    if escolhidos:
        for i in range(0, len(escolhidos), 900):
            parte = escolhidos[i:i + 900]
            for cod, data, valor in conn.execute(
                    "SELECT cod, data, SUM(valor) FROM produtos_hora WHERE data BETWEEN ? AND ?"
                    f" AND cod IN ({','.join('?' * len(parte))}) GROUP BY cod, data",
                    (sp_ini.isoformat(), fim.isoformat(), *parte)):
                spark[cod][(date.fromisoformat(data) - sp_ini).days] = round(valor or 0, 2)

    lista = []
    for cod in escolhidos:
        p = prods[cod]
        c = cat.get(cod) or {}
        lista.append({"cod": cod, "nome": nome(cod), "un": c.get("un") or "",
                      "dep": _nome_dep(c.get("dep")), "quantidade": p["quantidade"],
                      "valor": p["valor"], "part": p["valor"] / vendido if vendido else 0,
                      "ref_valor": ref_de(cod, "valor"), "ref_qtd": ref_de(cod, "quantidade"),
                      "margem": _margem([p]), "spark": spark.get(cod, [])})

    for x in alta + queda:
        c = cat.get(x["cod"]) or {}
        x.update(nome=nome(x["cod"]), dep=_nome_dep(c.get("dep")), un=c.get("un") or "")

    # departamentos (o de HOJE no catálogo, como nas perdas)
    deps = {}

    def somar(dep, campo, v):
        d = deps.setdefault(dep, {"dep": dep, "valor": 0.0, "custo": 0.0, "valor_custo": 0.0,
                                  "ref": 0.0})
        d[campo] += v or 0
    cat_ref = _catalogo({c for r in refs for c in r["prods"]} - set(cat)) if refs else {}
    cat_ref.update(cat)
    for cod, p in prods.items():
        dep = _nome_dep((cat_ref.get(cod) or {}).get("dep"))
        somar(dep, "valor", p["valor"])
        somar(dep, "custo", p["custo"])
        somar(dep, "valor_custo", p["valor_custo"])
    for r in refs:
        for cod, p in r["prods"].items():
            dep = _nome_dep((cat_ref.get(cod) or {}).get("dep"))
            somar(dep, "ref", (p["valor"] or 0) / len(refs))
    departamentos = []
    for d in sorted(deps.values(), key=lambda d: -d["valor"]):
        if d["valor"] <= 0 and d["ref"] < ALTA_MIN_REF_DIA * ndias:
            continue                  # sem venda agora e quase nada na comparação
        departamentos.append({
            "dep": d["dep"], "valor": d["valor"],
            "part": d["valor"] / vendido if vendido else 0,
            "margem": (d["valor_custo"] - d["custo"]) / d["valor_custo"] if d["valor_custo"] else None,
            "ref": d["ref"] if refs else None})
    return {"produtos": lista, "em_alta": alta, "em_queda": queda,
            "departamentos": departamentos}


def _situacao(conn, hoje):
    r = conn.execute("SELECT MIN(data), COUNT(*) FROM dias WHERE completo = 1").fetchone()
    h = conn.execute("SELECT lido_em FROM dias WHERE data = ?", (hoje.isoformat(),)).fetchone()
    try:
        faltam = len(dias_faltando(hoje))
    except sqlite3.Error:
        faltam = None
    return {"desde": DESDE, "primeiro_dia": r[0], "dias_lidos": r[1], "dias_faltando": faltam,
            "hoje_lido_em": h[0] if h else None, "erro_hoje": _estado_hoje["erro"],
            "erp_configurado": erp_sql.configurado(), "intervalo_s": INTERVALO_S}
