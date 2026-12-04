"""
scripts/protocolo.py
====================
Protocolo semanal: a lista das notas que deram entrada na semana, com as
parcelas (valor e vencimento) e uma observação, que o escritório entrega ao
financeiro. Pedido do usuário (04/12/2026); o modelo é a planilha que se fazia
à mão ("PROTOCOLO GERAL 2111_2026.xlsx").

Regras:
  • Semana = SEGUNDA a SÁBADO; o protocolo leva a data do sábado ("DATA:
    21/11/2026") e o arquivo se chama "PROTOCOLO GERAL DDMM_AAAA".
  • Entram as notas de ENTRADA do ERP fechadas (`FECHADO = 2`) de compra
    (1102/2102/1403/2403), bonificação (1910/2910), uso e consumo
    (1556/2556 — seção à parte, "USO CONSUMO"), das lojas da venda. Qualquer
    OUTRO tipo de entrada (ajuste de entrada 5, 1949...) só entra se tiver
    boleto no contas a pagar. Nota de saída (devolução 5202/6202/5411, perda
    5927, outras saídas 5949, vencidos 3, ajuste de saída 6) nunca entra.
    Conferido contra a planilha de 21/11/2026: as 87 notas dela são
    exatamente estas, menos duas digitadas à mão sem nota no ERP.
  • NENHUMA NOTA FICA DE FORA: o protocolo pega toda nota com entrada até o
    sábado que ainda não está num protocolo — inclusive as de semanas
    anteriores (lançada no sábado depois de gerado o protocolo, ou que só foi
    fechada depois). A nota ainda ABERTA no ERP não entra (o valor pode
    mudar); aparece listada à parte e entra no protocolo em que estiver
    fechada. O limite para trás é o `inicio` (data definida no 1º protocolo).
  • As parcelas vêm do contas a pagar do ERP (`contasapagar_tab` pela
    `COD_ENTRADA`). Batem com a planilha em 66 de 77 notas; as diferenças
    eram erro de digitação na planilha. Dá para corrigir à mão (há nota com
    parcela faltando no ERP) e incluir linha sem nota no ERP ("PEDIDO").
  • Rascunho → confirmado. Confirmado não muda (o admin reabre o último).
    "Adiar" tira a nota deste protocolo e ela vai para o próximo.

Camada de lógica: NÃO importa Flask.
"""
import io
import json
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta

from scripts import db_util

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
BANCO     = os.path.join(DADOS_DIR, "protocolo.db")

TIPOS_COMPRA = (1102, 2102, 1403, 2403)
TIPOS_BONIFICACAO = (1910, 2910)
TIPOS_USO_CONSUMO = (1556, 2556)
# Estes entram sempre (bonificação não tem boleto, e entra assim mesmo).
TIPOS_SEMPRE = TIPOS_COMPRA + TIPOS_BONIFICACAO + TIPOS_USO_CONSUMO
# Qualquer OUTRO tipo de entrada do ERP (`TipoNF.ES = 0`: ajuste de entrada 5,
# outras entradas 1949, ativo imobilizado 2551, entrada 1...) só entra se tiver
# BOLETO no contas a pagar — decisão do usuário (04/12/2026). Caso real: a
# "SERTAO NORTE — PEDIDO" da planilha de 21/11 é a entrada 5109 tipo 5 (3 x
# 308,26); a maioria dos tipo 5 é ajuste de estoque sem boleto (161 de 183 em
# 2026) e fica de fora. Nota de SAÍDA (ES = 1: devolução, perda, vencidos,
# ajuste de saída) nunca entra.
TIPOS_AJUSTE = (5,)
CATEGORIAS = {"compra": "Compra", "bonificacao": "Bonificação", "uso_consumo": "Uso e consumo"}
SECOES = (("geral", "Notas da semana"), ("uso_consumo", "Uso consumo"))
TOLERANCIA_SOMA = 0.05      # parcelas x valor da nota: centavo de arredondamento passa

_lock = threading.Lock()


# ── Banco ─────────────────────────────────────────────────────────────────────
def _conn():
    os.makedirs(DADOS_DIR, exist_ok=True)
    conn = sqlite3.connect(BANCO)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    db_util.preparar(conn, BANCO, _init_schema)
    return conn


def _init_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS protocolos (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            semana_inicio   TEXT NOT NULL,          -- segunda (AAAA-MM-DD)
            semana_fim      TEXT NOT NULL,          -- sábado: a data do protocolo
            situacao        TEXT NOT NULL DEFAULT 'rascunho',   -- rascunho | confirmado
            abertas         TEXT,                   -- JSON: notas ainda abertas no ERP
            lido_erp_em     TEXT,
            criado_em       TEXT NOT NULL,
            criado_por      TEXT,
            confirmado_em   TEXT,
            confirmado_por  TEXT,
            excluido_em     TEXT,
            excluido_por    TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_prot_semana
            ON protocolos(semana_fim) WHERE excluido_em IS NULL;
        CREATE TABLE IF NOT EXISTS itens (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            protocolo_id    INTEGER NOT NULL,
            origem          TEXT NOT NULL,          -- erp | manual
            cod_loja        INTEGER,
            cod_entrada     INTEGER,
            categoria       TEXT NOT NULL,          -- compra | bonificacao | uso_consumo
            tipo_nf         INTEGER,
            empresa         TEXT NOT NULL,
            cnpj            TEXT,
            numero          TEXT NOT NULL,
            entrada         TEXT,                   -- AAAA-MM-DD
            valor           REAL NOT NULL,
            parcelas_erp    TEXT,                   -- JSON [{valor, venc}]
            parcelas_manual TEXT,                   -- JSON; NULL = vale a do ERP
            obs             TEXT,
            adiado          INTEGER NOT NULL DEFAULT 0,
            criado_em       TEXT NOT NULL,
            criado_por      TEXT,
            excluido_em     TEXT,
            excluido_por    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_itens_prot ON itens(protocolo_id);
        CREATE INDEX IF NOT EXISTS idx_itens_nota ON itens(cod_loja, cod_entrada);
        CREATE TABLE IF NOT EXISTS config (
            chave TEXT PRIMARY KEY,
            valor TEXT
        );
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
    # 04/12/2026: verduras no topo (por protocolo) e seção escolhida à mão
    if "verduras" not in {r[1] for r in conn.execute("PRAGMA table_info(protocolos)")}:
        conn.execute("ALTER TABLE protocolos ADD COLUMN verduras TEXT")   # JSON [nº, ...]
    if "secao_manual" not in {r[1] for r in conn.execute("PRAGMA table_info(itens)")}:
        conn.execute("ALTER TABLE itens ADD COLUMN secao_manual TEXT")    # geral | uso_consumo
    conn.commit()


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _auditar(conn, entidade, entidade_id, acao, detalhe="", usuario=None):
    conn.execute("INSERT INTO auditoria (quando, usuario, entidade, entidade_id, acao, detalhe)"
                 " VALUES (?,?,?,?,?,?)",
                 (_agora(), usuario, entidade, str(entidade_id), acao, detalhe))


# ── Datas e nomes (puros) ─────────────────────────────────────────────────────
def semana_de(dia=None):
    """(segunda, sábado) da semana do protocolo. Domingo pertence à semana que
    acabou no sábado anterior (é o dia de fechar o protocolo dela)."""
    dia = dia or date.today()
    if dia.weekday() == 6:
        dia -= timedelta(days=1)
    segunda = dia - timedelta(days=dia.weekday())
    return segunda, segunda + timedelta(days=5)


def _iso(d):
    return d.isoformat() if isinstance(d, (date, datetime)) else d


def fmt_dia(s):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(s or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else (s or "")


def nome_arquivo(semana_fim):
    """'2026-11-21' → 'PROTOCOLO GERAL 2111_2026' (o nome de sempre)."""
    a, m, d = str(semana_fim)[:10].split("-")
    return f"PROTOCOLO GERAL {d}{m}_{a}"


def rotulo_semana(inicio, fim):
    i, f = fmt_dia(inicio), fmt_dia(fim)
    return f"{i[:5]} a {f}"


def _data_txt(s):
    """'DD/MM/AAAA' ou 'AAAA-MM-DD' → ISO; None se inválida."""
    s = (s or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        s = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    try:
        return datetime.strptime(s, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def _valor(v):
    try:
        x = round(float(str(v).replace("R$", "").strip().replace(".", "").replace(",", "."))
                  if isinstance(v, str) and "," in v else float(v), 2)
    except (TypeError, ValueError):
        return None
    return x


def categoria(tipo_nf):
    t = int(tipo_nf or 0)
    if t in TIPOS_BONIFICACAO:
        return "bonificacao"
    if t in TIPOS_USO_CONSUMO:
        return "uso_consumo"
    return "compra"


def semanas_para_gerar(protocolos, hoje=None):
    """Esta semana e, se ainda não houver protocolo dela, a passada (quem
    esqueceu de gerar no sábado e só lembrou na segunda). Nunca uma semana
    mais velha que o último protocolo."""
    seg, sab = semana_de(hoje)
    ultimo = max((p["semana_fim"] for p in protocolos), default="")
    saida = []
    for s, f, rot in ((seg - timedelta(days=7), sab - timedelta(days=7), "Semana passada"),
                      (seg, sab, "Esta semana")):
        if f.isoformat() > ultimo:
            saida.append({"sabado": f.isoformat(), "rotulo": rot,
                          "semana": rotulo_semana(s.isoformat(), f.isoformat()),
                          "segunda": s.isoformat(), "padrao": False})
    if saida:
        # segunda e terça: o mais provável é o protocolo da semana que acabou
        dia = hoje or date.today()
        alvo = saida[0] if (dia.weekday() <= 1 and len(saida) == 2) else saida[-1]
        alvo["padrao"] = True
    return saida


# ── Leitura do ERP ────────────────────────────────────────────────────────────
def _lojas():
    from scripts import erp_sync
    return erp_sync.VENDAS_LOJAS


def _sql_notas(n_lojas):
    return f"""
SELECT e.Cod_Entrada, e.CodLoja, e.NumeroNF, e.CodTipoNF, e.CodFor,
       f.NomeFor, f.CGC, e.Entrada, e.FECHADO, e.ValorTotaldaNota
FROM Entradas e
LEFT JOIN Fornecedores f ON f.CodFor = e.CodFor
JOIN TipoNF t ON t.CodTipoNF = e.CodTipoNF
WHERE e.Entrada >= ? AND e.Entrada <= ?
  AND e.CodLoja IN ({','.join('?' * n_lojas)})
  AND (e.CodTipoNF IN ({','.join(str(t) for t in TIPOS_SEMPRE)}) OR t.ES = 0)
  AND ISNULL(e.NFCancelado, 'N') <> 'S'
"""


def _sql_parcelas(n_lojas):
    return f"""
SELECT c.COD_ENTRADA, c.CodLoja, c.NP, c.Vencimento, c.ValorDoc
FROM contasapagar_tab c
JOIN Entradas e ON e.Cod_Entrada = c.COD_ENTRADA AND e.CodLoja = c.CodLoja
JOIN TipoNF t ON t.CodTipoNF = e.CodTipoNF
WHERE e.Entrada >= ? AND e.Entrada <= ?
  AND e.CodLoja IN ({','.join('?' * n_lojas)})
  AND (e.CodTipoNF IN ({','.join(str(t) for t in TIPOS_SEMPRE)}) OR t.ES = 0)
"""


def registro_nota(linha, parcelas):
    """Linha do ERP (+ as parcelas dela) → nota do protocolo. Pura."""
    num = str(linha.get("NumeroNF") or "").strip().lstrip("0") or str(linha.get("Cod_Entrada"))
    ent = linha.get("Entrada")
    return {
        "cod_loja": int(linha.get("CodLoja") or 0),
        "cod_entrada": int(linha.get("Cod_Entrada")),
        "cod_for": int(linha.get("CodFor") or 0),
        "numero": num,
        "tipo_nf": int(linha.get("CodTipoNF") or 0),
        "categoria": categoria(linha.get("CodTipoNF")),
        "empresa": " ".join(str(linha.get("NomeFor") or "(fornecedor sem nome)").split()),
        "cnpj": (linha.get("CGC") or "").strip(),
        "entrada": ent.date().isoformat() if isinstance(ent, datetime) else _iso(ent),
        "fechada": int(linha.get("FECHADO") or 0) == 2,
        "valor": round(float(linha.get("ValorTotaldaNota") or 0), 2),
        "parcelas": parcelas,
    }


def ler_erp(desde, ate):
    """Notas de entrada (fechadas e abertas) com as parcelas, de `desde` a
    `ate` (datas). Só SELECT, por `erp_sql`."""
    from scripts import erp_sql
    lojas = _lojas()
    params = (datetime.combine(desde, datetime.min.time()),
              datetime.combine(ate, datetime.max.time().replace(microsecond=0)), *lojas)
    conn = erp_sql.conectar()
    try:
        notas = erp_sql.ler(_sql_notas(len(lojas)), params, conn=conn)
        parc = erp_sql.ler(_sql_parcelas(len(lojas)), params, conn=conn)
    finally:
        conn.close()
    por_nota = {}
    for p in sorted(parc, key=lambda p: (p.get("NP") or 0, p.get("Vencimento") or datetime.min)):
        v = p.get("Vencimento")
        por_nota.setdefault((int(p["CodLoja"]), int(p["COD_ENTRADA"])), []).append({
            "valor": round(float(p.get("ValorDoc") or 0), 2),
            "venc": v.date().isoformat() if isinstance(v, datetime) else _iso(v)})
    return [registro_nota(n, por_nota.get((int(n["CodLoja"]), int(n["Cod_Entrada"])), []))
            for n in notas]


# ── Início (o limite para trás) ───────────────────────────────────────────────
def inicio():
    conn = _conn()
    try:
        r = conn.execute("SELECT valor FROM config WHERE chave='inicio'").fetchone()
    finally:
        conn.close()
    return r["valor"] if r else ""


def _definir_inicio(conn, dia_iso, usuario):
    conn.execute("INSERT INTO config (chave, valor) VALUES ('inicio', ?)"
                 " ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (dia_iso,))
    _auditar(conn, "config", "inicio", "definir", dia_iso, usuario)


# ── Protocolos ────────────────────────────────────────────────────────────────
def _protocolo(conn, pid):
    return conn.execute("SELECT * FROM protocolos WHERE id=? AND excluido_em IS NULL",
                        (pid,)).fetchone()


def gerar(usuario=None, hoje=None, desde=None, ler=None):
    """Abre o protocolo da semana de `hoje` (rascunho) e lê o ERP.
    Devolve (ok, msg, id). Há sempre no máximo UM rascunho: se existir, é ele
    que volta. `desde` só vale no 1º protocolo (o limite para trás)."""
    segunda, sabado = semana_de(hoje)
    conn = _conn()
    try:
        rasc = conn.execute("SELECT id FROM protocolos WHERE situacao='rascunho'"
                            " AND excluido_em IS NULL").fetchone()
        if rasc:
            return True, "Já há um protocolo em rascunho.", rasc["id"]
        mesma = conn.execute("SELECT id FROM protocolos WHERE semana_fim=? AND excluido_em IS NULL",
                             (sabado.isoformat(),)).fetchone()
        if mesma:
            return (False, f"O protocolo de {fmt_dia(sabado.isoformat())} já foi confirmado. "
                           "As notas lançadas depois entram no da semana que vem.", mesma["id"])
        ultimo = conn.execute("SELECT MAX(semana_fim) AS f FROM protocolos WHERE excluido_em IS NULL"
                              ).fetchone()["f"]
        if ultimo and ultimo > sabado.isoformat():
            return False, "Já existe protocolo de uma semana mais nova.", None
        if not inicio():
            d = _data_txt(desde) if desde else segunda.isoformat()
            if not d:
                return False, "Data inicial inválida. Use DD/MM/AAAA.", None
            if d > sabado.isoformat():
                return False, "A data inicial não pode ser depois do sábado da semana.", None
            _definir_inicio(conn, d, usuario)
        cur = conn.execute(
            "INSERT INTO protocolos (semana_inicio, semana_fim, criado_em, criado_por)"
            " VALUES (?,?,?,?)", (segunda.isoformat(), sabado.isoformat(), _agora(), usuario))
        pid = cur.lastrowid
        _auditar(conn, "protocolo", pid, "criar", f"semana {segunda} a {sabado}", usuario)
        conn.commit()
    finally:
        conn.close()
    ok, msg = atualizar(pid, usuario, ler=ler)
    return True, ("Protocolo aberto. " + msg) if ok else msg, pid


def atualizar(pid, usuario=None, ler=None):
    """Relê o ERP para o rascunho: entra nota nova, sai a que não se qualifica
    mais (reaberta ou cancelada no ERP), valor e parcelas do ERP se renovam.
    Observação, parcelas corrigidas à mão, adiadas e linhas manuais ficam."""
    ler = ler or ler_erp
    with _lock:
        conn = _conn()
        try:
            p = _protocolo(conn, pid)
            if not p:
                return False, "Protocolo não encontrado."
            if p["situacao"] != "rascunho":
                return False, "Protocolo confirmado não é relido do ERP."
            desde = datetime.strptime(inicio() or p["semana_inicio"], "%Y-%m-%d").date()
            ate = datetime.strptime(p["semana_fim"], "%Y-%m-%d").date()
        finally:
            conn.close()
        notas = ler(desde, ate)        # fora da transação: o ERP pode demorar
        conn = _conn()
        try:
            # notas já em OUTRO protocolo (e não adiadas lá) não entram aqui
            ocupadas = {(r["cod_loja"], r["cod_entrada"]) for r in conn.execute(
                "SELECT i.cod_loja, i.cod_entrada FROM itens i JOIN protocolos p ON p.id = i.protocolo_id"
                " WHERE i.origem='erp' AND i.excluido_em IS NULL AND i.adiado=0"
                " AND p.excluido_em IS NULL AND p.id <> ?", (pid,))}
            aqui = {(r["cod_loja"], r["cod_entrada"]): r for r in conn.execute(
                "SELECT * FROM itens WHERE protocolo_id=? AND origem='erp' AND excluido_em IS NULL",
                (pid,))}
            vistas, abertas, novas, saiu = set(), [], 0, 0
            for n in notas:
                chave = (n["cod_loja"], n["cod_entrada"])
                if chave in ocupadas:
                    continue
                if n["tipo_nf"] not in TIPOS_SEMPRE and not n["parcelas"]:
                    continue                    # outro tipo de entrada sem boleto: não é compra
                if not n["fechada"]:
                    abertas.append({k: n[k] for k in ("empresa", "numero", "entrada", "valor")})
                    continue
                vistas.add(chave)
                parc = json.dumps(n["parcelas"])
                if chave in aqui:
                    conn.execute(
                        "UPDATE itens SET empresa=?, cnpj=?, numero=?, tipo_nf=?, categoria=?,"
                        " entrada=?, valor=?, parcelas_erp=? WHERE id=?",
                        (n["empresa"], n["cnpj"], n["numero"], n["tipo_nf"], n["categoria"],
                         n["entrada"], n["valor"], parc, aqui[chave]["id"]))
                else:
                    conn.execute(
                        "INSERT INTO itens (protocolo_id, origem, cod_loja, cod_entrada, categoria,"
                        " tipo_nf, empresa, cnpj, numero, entrada, valor, parcelas_erp, obs,"
                        " criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, "erp", *chave, n["categoria"], n["tipo_nf"], n["empresa"], n["cnpj"],
                         n["numero"], n["entrada"], n["valor"], parc,
                         "BONIFICAÇÃO" if n["categoria"] == "bonificacao"
                         else "SEM NOTA FISCAL" if n["tipo_nf"] in TIPOS_AJUSTE else None,
                         _agora(), usuario))
                    novas += 1
            for chave, r in aqui.items():
                if chave not in vistas:
                    conn.execute("DELETE FROM itens WHERE id=?", (r["id"],))
                    saiu += 1
            conn.execute("UPDATE protocolos SET abertas=?, lido_erp_em=? WHERE id=?",
                         (json.dumps(abertas, ensure_ascii=False), _agora(), pid))
            conn.commit()
        finally:
            conn.close()
    partes = [f"{novas} nota(s) nova(s)" if novas else "nenhuma nota nova"]
    if saiu:
        partes.append(f"{saiu} saiu(ram) (reaberta ou cancelada no ERP)")
    if abertas:
        partes.append(f"{len(abertas)} ainda aberta(s) no ERP")
    return True, "Lido do ERP: " + "; ".join(partes) + "."


def _item(conn, item_id):
    return conn.execute(
        "SELECT i.*, p.situacao FROM itens i JOIN protocolos p ON p.id = i.protocolo_id"
        " WHERE i.id=? AND i.excluido_em IS NULL AND p.excluido_em IS NULL", (item_id,)).fetchone()


def _editavel(conn, item_id):
    it = _item(conn, item_id)
    if not it:
        return None, "Nota não encontrada. Atualize a página."
    if it["situacao"] != "rascunho":
        return None, "O protocolo já foi confirmado."
    return it, ""


def _numeros(texto):
    """'4840, 5407 008156' → ['4840', '5407', '8156'] (sem zero à esquerda,
    sem repetir, na ordem digitada)."""
    vistos = []
    for t in re.findall(r"\d+", texto or ""):
        n = t.lstrip("0") or "0"
        if n not in vistos:
            vistos.append(n)
    return vistos


def definir_verduras(pid, texto, usuario=None):
    """Os nºs das notas de verdura: por convenção vão no TOPO do protocolo,
    na ordem digitada. Nº que não está no protocolo fica guardado (a nota pode
    ainda não ter sido fechada no ERP) e a tela avisa."""
    nums = _numeros(texto)
    conn = _conn()
    try:
        p = _protocolo(conn, pid)
        if not p:
            return False, "Protocolo não encontrado."
        if p["situacao"] != "rascunho":
            return False, "O protocolo já foi confirmado."
        conn.execute("UPDATE protocolos SET verduras=? WHERE id=?", (json.dumps(nums), pid))
        _auditar(conn, "protocolo", pid, "verduras", " ".join(nums), usuario)
        conn.commit()
    finally:
        conn.close()
    return True, (f"{len(nums)} nota(s) de verdura no topo." if nums
                  else "Lista de verduras limpa.")


def mover(item_id, secao, usuario=None):
    """Põe a nota em "Notas da semana" (`geral`) ou em "Uso consumo", para
    quando o tipo da nota no ERP não diz a verdade. Vale até reabrir o ERP:
    "Atualizar do ERP" não desfaz."""
    if secao not in dict(SECOES):
        return False, "Seção inválida."
    conn = _conn()
    try:
        it, erro = _editavel(conn, item_id)
        if not it:
            return False, erro
        padrao = "uso_consumo" if it["categoria"] == "uso_consumo" else "geral"
        conn.execute("UPDATE itens SET secao_manual=? WHERE id=?",
                     (None if secao == padrao else secao, item_id))
        _auditar(conn, "item", item_id, "mover", f"{it['empresa']} NF {it['numero']} -> {secao}",
                 usuario)
        conn.commit()
    finally:
        conn.close()
    return True, f"Nota movida para {dict(SECOES)[secao].lower()}."


def editar_obs(item_id, obs, usuario=None):
    obs = " ".join((obs or "").split())[:200]
    conn = _conn()
    try:
        it, erro = _editavel(conn, item_id)
        if not it:
            return False, erro
        conn.execute("UPDATE itens SET obs=? WHERE id=?", (obs or None, item_id))
        _auditar(conn, "item", item_id, "obs", obs, usuario)
        conn.commit()
    finally:
        conn.close()
    return True, "Observação salva."


def _validar_parcelas(parcelas):
    saida = []
    for i, p in enumerate(parcelas or [], 1):
        v = _valor(p.get("valor"))
        d = _data_txt(p.get("venc"))
        if v is None or v <= 0:
            return None, f"Parcela {i}: valor inválido."
        if not d:
            return None, f"Parcela {i}: vencimento inválido. Use DD/MM/AAAA."
        saida.append({"valor": v, "venc": d})
    return saida, ""


def editar_parcelas(item_id, parcelas, usuario=None):
    """Troca as parcelas da nota (lista vazia = sem boleto, sai "--").
    `parcelas=None` volta a valer a do ERP."""
    if parcelas is None:
        novas = None
    else:
        novas, erro = _validar_parcelas(parcelas)
        if novas is None:
            return False, erro
    conn = _conn()
    try:
        it, erro = _editavel(conn, item_id)
        if not it:
            return False, erro
        conn.execute("UPDATE itens SET parcelas_manual=? WHERE id=?",
                     (None if novas is None else json.dumps(novas), item_id))
        _auditar(conn, "item", item_id, "parcelas",
                 "volta à do ERP" if novas is None else json.dumps(novas), usuario)
        conn.commit()
    finally:
        conn.close()
    return True, "Parcelas do ERP de volta." if novas is None else "Parcelas salvas."


def adiar(item_id, usuario=None, desfazer=False):
    """Tira a nota deste protocolo: ela vai para o próximo."""
    conn = _conn()
    try:
        it, erro = _editavel(conn, item_id)
        if not it:
            return False, erro
        if it["origem"] == "manual" and not desfazer:
            return False, "Linha sem nota no ERP não é adiada: exclua e inclua no próximo."
        conn.execute("UPDATE itens SET adiado=? WHERE id=?", (0 if desfazer else 1, item_id))
        _auditar(conn, "item", item_id, "voltar" if desfazer else "adiar",
                 f"{it['empresa']} NF {it['numero']}", usuario)
        conn.commit()
    finally:
        conn.close()
    return True, ("A nota voltou para este protocolo." if desfazer
                  else "A nota saiu deste protocolo e vai para o próximo.")


def adicionar_manual(pid, empresa, numero, valor, parcelas=None, obs="",
                     categoria_item="compra", usuario=None):
    """Linha sem nota no ERP (ex.: "PEDIDO", nota ainda não lançada)."""
    empresa = " ".join((empresa or "").split())
    numero = " ".join((numero or "").split())
    v = _valor(valor)
    if not empresa:
        return False, "Informe a empresa."
    if not numero:
        return False, "Informe o nº da nota (ou PEDIDO)."
    if v is None or v <= 0:
        return False, "Valor inválido."
    if categoria_item not in CATEGORIAS:
        return False, "Tipo inválido."
    parc, erro = _validar_parcelas(parcelas or [])
    if parc is None:
        return False, erro
    conn = _conn()
    try:
        p = _protocolo(conn, pid)
        if not p or p["situacao"] != "rascunho":
            return False, "Só dá para incluir em protocolo em rascunho."
        cur = conn.execute(
            "INSERT INTO itens (protocolo_id, origem, categoria, empresa, numero, entrada, valor,"
            " parcelas_manual, obs, criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (pid, "manual", categoria_item, empresa, numero, date.today().isoformat(), v,
             json.dumps(parc), " ".join((obs or "").split())[:200] or None, _agora(), usuario))
        _auditar(conn, "item", cur.lastrowid, "incluir", f"{empresa} {numero} R$ {v:.2f}", usuario)
        conn.commit()
    finally:
        conn.close()
    return True, "Linha incluída."


def excluir_manual(item_id, usuario=None):
    conn = _conn()
    try:
        it, erro = _editavel(conn, item_id)
        if not it:
            return False, erro
        if it["origem"] != "manual":
            return False, "Nota do ERP não se exclui: use \"Adiar\" para mandá-la ao próximo."
        conn.execute("UPDATE itens SET excluido_em=?, excluido_por=? WHERE id=?",
                     (_agora(), usuario, item_id))
        _auditar(conn, "item", item_id, "excluir", f"{it['empresa']} {it['numero']}", usuario)
        conn.commit()
    finally:
        conn.close()
    return True, "Linha excluída."


def confirmar(pid, usuario=None):
    conn = _conn()
    try:
        p = _protocolo(conn, pid)
        if not p:
            return False, "Protocolo não encontrado."
        if p["situacao"] != "rascunho":
            return False, "Este protocolo já está confirmado."
        n = conn.execute("SELECT COUNT(*) FROM itens WHERE protocolo_id=? AND excluido_em IS NULL"
                         " AND adiado=0", (pid,)).fetchone()[0]
        if not n:
            return False, "O protocolo está vazio."
        conn.execute("UPDATE protocolos SET situacao='confirmado', confirmado_em=?, confirmado_por=?"
                     " WHERE id=?", (_agora(), usuario, pid))
        _auditar(conn, "protocolo", pid, "confirmar", f"{n} nota(s)", usuario)
        conn.commit()
    finally:
        conn.close()
    return True, f"Protocolo confirmado com {n} nota(s)."


def reabrir(pid, usuario=None):
    """Só o MAIS RECENTE e só se não houver outro depois (as notas dele já
    teriam sido consideradas pelo seguinte)."""
    conn = _conn()
    try:
        p = _protocolo(conn, pid)
        if not p or p["situacao"] != "confirmado":
            return False, "Só um protocolo confirmado é reaberto."
        depois = conn.execute("SELECT 1 FROM protocolos WHERE excluido_em IS NULL AND semana_fim > ?",
                              (p["semana_fim"],)).fetchone()
        if depois:
            return False, "Há protocolo de semana mais nova: este não pode mais ser reaberto."
        conn.execute("UPDATE protocolos SET situacao='rascunho', confirmado_em=NULL,"
                     " confirmado_por=NULL WHERE id=?", (pid,))
        _auditar(conn, "protocolo", pid, "reabrir", "", usuario)
        conn.commit()
    finally:
        conn.close()
    return True, "Protocolo reaberto como rascunho."


# ── Montagem (fonte única da tela, do PDF e do Excel) ─────────────────────────
def _parcelas_de(r):
    if r["parcelas_manual"] is not None:
        return json.loads(r["parcelas_manual"]), True
    return json.loads(r["parcelas_erp"] or "[]"), False


def montar(pid):
    conn = _conn()
    try:
        p = _protocolo(conn, pid)
        if not p:
            return None
        rows = conn.execute(
            "SELECT * FROM itens WHERE protocolo_id=? AND excluido_em IS NULL"
            " ORDER BY origem='manual', entrada, cod_entrada, id", (pid,)).fetchall()
    finally:
        conn.close()
    try:
        verduras = json.loads(p["verduras"] or "[]")
    except ValueError:
        verduras = []
    ordem_verdura = {n: k for k, n in enumerate(verduras)}
    itens, adiados = [], []
    for r in rows:
        parc, manual = _parcelas_de(r)
        soma = round(sum(x["valor"] for x in parc), 2)
        it = dict(r)
        it.update({
            "parcelas": [{**x, "venc_fmt": fmt_dia(x["venc"])} for x in parc],
            "parcelas_editadas": manual,
            "n_parcelas": len(parc),
            "parcelas_rotulo": f"{len(parc)}X" if parc else "--",
            "soma_parcelas": soma,
            "sem_parcela": not parc and r["categoria"] != "bonificacao",
            "soma_difere": bool(parc) and abs(soma - r["valor"]) > TOLERANCIA_SOMA,
            "semana_anterior": bool(r["entrada"]) and r["entrada"] < p["semana_inicio"],
            "sem_nf": r["tipo_nf"] in TIPOS_AJUSTE,
            "outra_entrada": (r["origem"] == "erp" and r["tipo_nf"] not in TIPOS_SEMPRE
                              and r["tipo_nf"] not in TIPOS_AJUSTE),
            "entrada_fmt": fmt_dia(r["entrada"]),
            "categoria_rotulo": CATEGORIAS[r["categoria"]],
        })
        padrao = "uso_consumo" if r["categoria"] == "uso_consumo" else "geral"
        num = (r["numero"] or "").lstrip("0") or r["numero"]
        it["verdura"] = num in ordem_verdura
        # verdura é sempre nota normal, no topo; senão vale a seção escolhida à mão
        it["secao"] = "geral" if it["verdura"] else (r["secao_manual"] or padrao)
        it["movida"] = it["secao"] != padrao and not it["verdura"]
        it["secao_padrao"] = padrao
        (adiados if r["adiado"] else itens).append(it)
    # verduras primeiro, na ordem digitada; o resto como veio (entrada, nº)
    itens.sort(key=lambda i: (0, ordem_verdura[(i["numero"] or "").lstrip("0") or i["numero"]])
               if i["verdura"] else (1, 0))
    achados = {(i["numero"] or "").lstrip("0") for i in itens + adiados}
    secoes = [{"chave": k, "titulo": t, "itens": [i for i in itens if i["secao"] == k]}
              for k, t in SECOES]
    total = round(sum(i["valor"] for i in itens), 2)
    a_pagar = round(sum(i["soma_parcelas"] for i in itens), 2)
    try:
        abertas = json.loads(p["abertas"] or "[]")
    except ValueError:
        abertas = []
    for a in abertas:
        a["entrada_fmt"] = fmt_dia(a.get("entrada"))
    return {
        "id": p["id"], "situacao": p["situacao"],
        "semana_inicio": p["semana_inicio"], "semana_fim": p["semana_fim"],
        "data_fmt": fmt_dia(p["semana_fim"]),
        "semana_rotulo": rotulo_semana(p["semana_inicio"], p["semana_fim"]),
        "nome_arquivo": nome_arquivo(p["semana_fim"]),
        "secoes": secoes, "itens": itens, "adiados": adiados, "abertas": abertas,
        "verduras": {"lista": verduras, "texto": " ".join(verduras),
                     "no_topo": sum(1 for i in itens if i["verdura"]),
                     "nao_encontradas": [n for n in verduras if n not in achados]},
        "resumo": {
            "notas": len(itens), "total": total, "a_pagar": a_pagar,
            "parcelas": sum(i["n_parcelas"] for i in itens),
            "bonificacoes": sum(1 for i in itens if i["categoria"] == "bonificacao"),
            "anteriores": sum(1 for i in itens if i["semana_anterior"]),
            "avisos": sum(1 for i in itens if i["sem_parcela"] or i["soma_difere"]),
        },
        "lido_erp_em": fmt_dia(p["lido_erp_em"]) + (p["lido_erp_em"] or "")[10:16],
        "criado_por": p["criado_por"], "confirmado_por": p["confirmado_por"],
        "confirmado_em": fmt_dia(p["confirmado_em"]) + (p["confirmado_em"] or "")[10:16],
        "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
    }


def listar():
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM itens i WHERE i.protocolo_id=p.id"
            "   AND i.excluido_em IS NULL AND i.adiado=0) AS notas,"
            " (SELECT COALESCE(SUM(valor),0) FROM itens i WHERE i.protocolo_id=p.id"
            "   AND i.excluido_em IS NULL AND i.adiado=0) AS total"
            " FROM protocolos p WHERE p.excluido_em IS NULL ORDER BY p.semana_fim DESC").fetchall()
    finally:
        conn.close()
    return [{**dict(r), "data_fmt": fmt_dia(r["semana_fim"]),
             "semana_rotulo": rotulo_semana(r["semana_inicio"], r["semana_fim"]),
             "nome_arquivo": nome_arquivo(r["semana_fim"]),
             "confirmado_fmt": fmt_dia(r["confirmado_em"]) + (r["confirmado_em"] or "")[10:16]}
            for r in rows]


def rascunho_atual():
    conn = _conn()
    try:
        r = conn.execute("SELECT id FROM protocolos WHERE situacao='rascunho'"
                         " AND excluido_em IS NULL").fetchone()
    finally:
        conn.close()
    return r["id"] if r else None


# ── Excel (o formato da planilha de sempre) ───────────────────────────────────
def gerar_excel(rel, nome_aba="PROTOCOLO"):
    """Mesmo desenho da planilha feita à mão: DATA no alto, uma linha por nota
    e as parcelas seguintes logo abaixo, "USO CONSUMO" como faixa. BytesIO."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = (re.sub(r"[\\/*?:\[\]]", " ", nome_aba) or "PROTOCOLO")[:31]
    fino = Side(style="thin", color="C5CCC6")
    borda = Border(left=fino, right=fino, top=fino, bottom=fino)
    cab = PatternFill("solid", fgColor="E8ECFB")
    faixa = PatternFill("solid", fgColor="F0F2EF")
    negrito = Font(bold=True)
    moeda = '"R$" #,##0.00'

    ws["A1"] = "PROTOCOLO GERAL"
    ws["A1"].font = Font(bold=True, size=13)
    ws["C1"] = f"DATA: {rel['data_fmt']}"
    ws["C1"].font = negrito
    ws["E1"] = f"Semana {rel['semana_rotulo']}"
    cabec = ["EMPRESAS", "NR. DE NOTA", "VALOR DA NOTA", "PARCELAS", "VALOR BOLETO",
             "DATA", "OBSERVAÇÃO"]
    for c, t in enumerate(cabec, 1):
        cel = ws.cell(2, c, t)
        cel.font, cel.fill, cel.border = negrito, cab, borda
        cel.alignment = Alignment(horizontal="center")
    lin = 3
    for sec in rel["secoes"]:
        if not sec["itens"]:
            continue
        if sec["chave"] != "geral":
            ws.cell(lin, 1, sec["titulo"].upper()).font = negrito
            ws.merge_cells(start_row=lin, start_column=1, end_row=lin, end_column=7)
            for c in range(1, 8):
                ws.cell(lin, c).fill = faixa
                ws.cell(lin, c).border = borda
            lin += 1
        for it in sec["itens"]:
            numero = int(it["numero"]) if it["numero"].isdigit() else it["numero"]
            ws.cell(lin, 1, it["empresa"])
            ws.cell(lin, 2, numero)
            ws.cell(lin, 3, it["valor"]).number_format = moeda
            ws.cell(lin, 4, it["parcelas_rotulo"]).alignment = Alignment(horizontal="center")
            ws.cell(lin, 7, it["obs"] or "")
            parc = it["parcelas"] or [None]
            for k, p in enumerate(parc):
                r = lin + k
                if p:
                    ws.cell(r, 5, p["valor"]).number_format = moeda
                    d = datetime.strptime(p["venc"], "%Y-%m-%d")
                    ws.cell(r, 6, d).number_format = "DD/MM/YYYY"
                else:
                    ws.cell(r, 5, "--").alignment = Alignment(horizontal="center")
                    ws.cell(r, 6, "--").alignment = Alignment(horizontal="center")
                for c in range(1, 8):
                    ws.cell(r, c).border = borda
            lin += len(parc)
    lin += 1
    ws.cell(lin, 1, f"{rel['resumo']['notas']} nota(s)").font = negrito
    ws.cell(lin, 2, "Total").font = negrito
    ws.cell(lin, 3, rel["resumo"]["total"]).number_format = moeda
    ws.cell(lin, 3).font = negrito
    ws.cell(lin, 5, rel["resumo"]["a_pagar"]).number_format = moeda
    ws.cell(lin, 5).font = negrito
    ws.cell(lin, 6, "a pagar")
    for col, larg in zip("ABCDEFG", (46, 14, 16, 10, 16, 12, 30)):
        ws.column_dimensions[col].width = larg
    ws.freeze_panes = "A3"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "2:2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
