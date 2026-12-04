"""
scripts/debitos_erp.py
======================
Notas do ERP que viram débito ou bonificação — a FILA DE CONFERÊNCIA.

Pedido do usuário (04/12/2026): achar sozinho, no banco do ERP, as notas de
vencido das empresas e as notas de bonificação, para contabilizar em Débitos.
Decisões dele:
  • nada entra sozinho: a nota aparece em "Notas do ERP para conferir" e a
    pessoa registra ou ignora (há bonificação que é da compra, "10 + 1", e não
    pagamento de débito; e nota digitada à mão com número errado duplicaria);
  • só procura notas a partir de uma DATA DE CORTE (`data_corte`), para não
    trazer débito e bonificação antigos;
  • bonificação registrada abate o débito em aberto mais antigo do mesmo
    vendedor (`debitos.alocar_automatico`); a sobra vira crédito;
  • o mês do débito = o mês escrito na observação da nota ("FRANCAL
    SETEMBRO/2026"), senão o mês da entrada; a pessoa corrige na conferência.

O que conta (conferido no ERP em 04/12/2026, notas desde junho):
  • VENCIDO = nota de entrada tipo 3 (`CodTipoNF = 3`), FECHADA
    (`FECHADO = 2`; 1 = aberta, sem `DataHoraFechado`), com valor. O nº que se
    digita no débito é o nº da nota (= `Cod_Entrada` em 185 de 186 notas).
    Há notas tipo 3 fechadas ZERADAS (05/11) — ficam de fora.
  • BONIFICAÇÃO = nota 1910/2910 fechada, com valor. O nº é o da NF do
    fornecedor (é o que vai na referência do pagamento).
  • Só de empresas cadastradas em Débitos (casadas pelo CNPJ). A nota de perda
    (fornecedor 3100, a própria loja) nunca entra.
A leitura do ERP é do `erp_sync.sincronizar_notas_debitos`; aqui só o lado de cá.

Camada de lógica: NÃO importa Flask.
"""
import json
import re
import unicodedata
from datetime import date, datetime

from scripts import debitos as db

TIPOS_NF = {3: "vencido", 1910: "bonificacao", 2910: "bonificacao"}
ROTULO_TIPO = {"vencido": "Vencido", "bonificacao": "Bonificação"}
FORNECEDOR_LOJA = 3100          # a loja no RADGe: nota de perda, nunca débito
_CHAVE_CORTE = "erp_corte"
_CHAVE_FORA = "erp_vencidos_fora"    # vencidos de empresas fora de Débitos (última procura)

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


# ── Utilitários puros ─────────────────────────────────────────────────────────
def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _digitos(s):
    return "".join(c for c in str(s or "") if c.isdigit())


def _num(s):
    """Número de nota para comparar: só dígitos, sem zero à esquerda."""
    return _digitos(s).lstrip("0")


def _sem_acento(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).upper()


def _data_iso(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.isoformat()
    s = str(v or "")[:10]
    return s if re.match(r"^\d{4}-\d{2}-\d{2}$", s) else None


def mes_sugerido(obs, entrada):
    """'AAAA-MM' do débito: o mês escrito na observação da nota, senão o da
    entrada. Aceita o nome do mês ('SETEMBRO/2026', 'REF. JUNHO DE 2026',
    'VANUSA JULHO') ou 'MM/AAAA' ('perda vencidos 11/2026'). Sem ano escrito,
    vale o ano da entrada — e o anterior se o mês cair depois dela (nota de
    janeiro com 'DEZEMBRO' é de dezembro passado). 'DEGUSTAÇÃO 14/11' não é
    mês: dia/mês sem ano fica de fora."""
    ent = _data_iso(entrada)
    if not ent:
        return None
    ano_e, mes_e = int(ent[:4]), int(ent[5:7])
    t = _sem_acento(obs)
    m = re.search(r"\b(0?[1-9]|1[0-2])\s*/\s*(20\d{2})\b", t)
    if m:
        return f"{int(m.group(2)):04d}-{int(m.group(1)):02d}"
    for i, nome in enumerate(MESES, start=1):
        mm = re.search(rf"\b{nome.upper()}\b\D{{0,6}}(20\d{{2}})?", t)
        if mm:
            if mm.group(1):
                ano = int(mm.group(1))
            else:
                ano = ano_e if i <= mes_e else ano_e - 1
            return f"{ano:04d}-{i:02d}"
    return f"{ano_e:04d}-{mes_e:02d}"


def vendedor_sugerido(obs, vendedores):
    """O vendedor da empresa cujo nome aparece na observação da nota
    ('FABIOLA SETEMBRO/2026'). Só sugere quando UM nome casa."""
    t = _sem_acento(obs)
    achados = [v for v in vendedores
               if v and re.search(rf"\b{re.escape(_sem_acento(v).strip())}\b", t)]
    return achados[0] if len(achados) == 1 else ""


def registro_nota(linha):
    """Linha do ERP → nota da fila, ou None se não serve (tipo fora, zerada,
    sem CNPJ, a nota de perda da loja). Pura: os testes chamam direto."""
    try:
        tipo_nf = int(linha.get("CodTipoNF"))
    except (TypeError, ValueError):
        return None
    tipo = TIPOS_NF.get(tipo_nf)
    try:
        valor = round(float(linha.get("ValorTotaldaNota") or 0), 2)
    except (TypeError, ValueError):
        valor = 0.0
    cnpj = _digitos(linha.get("CGC"))
    numero = _num(linha.get("NumeroNF")) or _num(linha.get("Cod_Entrada"))
    if not tipo or valor <= 0 or not cnpj or not numero:
        return None
    if str(linha.get("CodFor")) == str(FORNECEDOR_LOJA):
        return None
    return {
        "cod_loja": int(linha.get("CodLoja") or 0),
        "cod_entrada": int(linha.get("Cod_Entrada")),
        "tipo": tipo, "cod_tipo_nf": tipo_nf,
        "cnpj_digitos": cnpj,
        "fornecedor": " ".join(str(linha.get("NomeFor") or "").split()),
        "cod_for": linha.get("CodFor"),
        "numero": numero,
        "entrada": _data_iso(linha.get("Entrada")),
        "fechada_em": (linha.get("DataHoraFechado").strftime("%Y-%m-%d %H:%M:%S")
                       if isinstance(linha.get("DataHoraFechado"), datetime) else None),
        "valor": valor,
        "obs_erp": " ".join(str(linha.get("DCPOA") or "").split()),
    }


# ── Data de corte ─────────────────────────────────────────────────────────────
def data_corte():
    """'AAAA-MM-DD' a partir de quando procurar, ou '' (ainda não definida:
    nada é procurado)."""
    conn = db._conn()
    try:
        r = conn.execute("SELECT valor FROM config WHERE chave=?", (_CHAVE_CORTE,)).fetchone()
    finally:
        conn.close()
    return (r["valor"] if r else "") or ""


def definir_corte(data_txt, usuario=None, hoje=None):
    """Aceita 'AAAA-MM-DD' ou 'DD/MM/AAAA'. Não pode ser no futuro. Mudar o
    corte não apaga o que já foi registrado ou ignorado; as pendentes de antes
    do novo corte somem na próxima procura."""
    iso = db._norm_dia(data_txt or "")
    try:
        dia = datetime.strptime(iso or "", "%Y-%m-%d").date()
    except ValueError:
        return False, "Data inválida. Use DD/MM/AAAA."
    if dia > (hoje or date.today()):
        return False, "A data de corte não pode ser no futuro."
    conn = db._conn()
    try:
        antes = conn.execute("SELECT valor FROM config WHERE chave=?",
                             (_CHAVE_CORTE,)).fetchone()
        conn.execute("INSERT INTO config (chave, valor) VALUES (?, ?)"
                     " ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                     (_CHAVE_CORTE, dia.isoformat()))
        db._auditar(conn, "config", _CHAVE_CORTE, "alterar",
                    f"{(antes['valor'] if antes else '') or '(sem corte)'} -> {dia.isoformat()}",
                    usuario)
        conn.commit()
    finally:
        conn.close()
    return True, f"Procurando notas a partir de {dia:%d/%m/%Y}."


# ── Importação (o que o ERP mandou) ───────────────────────────────────────────
def _empresas_por_cnpj(conn):
    return {_digitos(r["cnpj"]): (r["cnpj"], r["razao_social"]) for r in conn.execute(
        "SELECT cnpj, razao_social FROM empresas WHERE excluido_em IS NULL")}


def _ja_registrado(conn, tipo, cnpj, numero):
    """O débito/pagamento que já tem este nº nesta empresa, ou None."""
    if tipo == "vencido":
        rows = conn.execute("SELECT id, nf_numero AS n FROM debitos WHERE cnpj=?"
                            " AND excluido_em IS NULL AND nf_numero IS NOT NULL", (cnpj,))
        alvo = "debito"
    else:
        rows = conn.execute("SELECT id, referencia AS n FROM pagamentos WHERE cnpj=?"
                            " AND tipo='bonificacao' AND excluido_em IS NULL", (cnpj,))
        alvo = "pagamento"
    for r in rows:
        if _num(r["n"]) == numero:
            return alvo, r["id"]
    return None


def importar(notas, agora=None):
    """Grava na fila as notas lidas do ERP (já filtradas pelo corte).
    `notas` = saída de `registro_nota`. É a foto inteira desde o corte, então:
      • nota nova já digitada à mão (mesmo nº na mesma empresa) entra como
        'registrada' e não aparece para conferir;
      • pendente que alguém digitou à mão depois também sai da fila;
      • pendente que não veio mais (reaberta, zerada, excluída no ERP, antes
        do corte novo) é apagada — a fila é só um reflexo do ERP;
      • registrada e ignorada nunca mudam (são decisões).
    """
    agora = agora or _agora()
    esquecer_registro_excluido()
    conn = db._conn()
    try:
        empresas = _empresas_por_cnpj(conn)
        vistas, fora, fora_venc = set(), {}, {}
        novas = ja = 0
        for n in notas:
            emp = empresas.get(n["cnpj_digitos"])
            if not emp:
                fora[n["cnpj_digitos"]] = n["fornecedor"]
                if n["tipo"] == "vencido":
                    f = fora_venc.setdefault(n["cnpj_digitos"], {
                        "fornecedor": n["fornecedor"], "cnpj": n["cnpj_digitos"],
                        "notas": 0, "total": 0.0})
                    f["notas"] += 1
                    f["total"] = round(f["total"] + n["valor"], 2)
                continue
            cnpj = emp[0]
            chave = (n["cod_loja"], n["cod_entrada"])
            vistas.add(chave)
            atual = conn.execute("SELECT situacao FROM erp_notas WHERE cod_loja=? AND cod_entrada=?",
                                 chave).fetchone()
            if atual is None:
                reg = _ja_registrado(conn, n["tipo"], cnpj, n["numero"])
                conn.execute(
                    "INSERT INTO erp_notas (cod_loja, cod_entrada, tipo, cod_tipo_nf, cnpj,"
                    " fornecedor, cod_for, numero, entrada, fechada_em, valor, obs_erp,"
                    " situacao, registro_tipo, registro_id, decidido_em, decidido_por,"
                    " criado_em, visto_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (*chave, n["tipo"], n["cod_tipo_nf"], cnpj, n["fornecedor"], n["cod_for"],
                     n["numero"], n["entrada"], n["fechada_em"], n["valor"], n["obs_erp"],
                     "registrada" if reg else "pendente",
                     reg[0] if reg else None, reg[1] if reg else None,
                     agora if reg else None, "já digitada à mão" if reg else None,
                     agora, agora))
                if reg:
                    ja += 1
                else:
                    novas += 1
            elif atual["situacao"] == "pendente":
                reg = _ja_registrado(conn, n["tipo"], cnpj, n["numero"])
                if reg:
                    conn.execute(
                        "UPDATE erp_notas SET situacao='registrada', registro_tipo=?,"
                        " registro_id=?, decidido_em=?, decidido_por='já digitada à mão',"
                        " visto_em=? WHERE cod_loja=? AND cod_entrada=?",
                        (reg[0], reg[1], agora, agora, *chave))
                else:
                    conn.execute(
                        "UPDATE erp_notas SET valor=?, obs_erp=?, fechada_em=?, fornecedor=?,"
                        " numero=?, entrada=?, visto_em=? WHERE cod_loja=? AND cod_entrada=?",
                        (n["valor"], n["obs_erp"], n["fechada_em"], n["fornecedor"],
                         n["numero"], n["entrada"], agora, *chave))
            else:
                conn.execute("UPDATE erp_notas SET visto_em=? WHERE cod_loja=? AND cod_entrada=?",
                             (agora, *chave))
        sumiram = 0
        for r in conn.execute("SELECT cod_loja, cod_entrada FROM erp_notas"
                              " WHERE situacao='pendente'").fetchall():
            if (r["cod_loja"], r["cod_entrada"]) not in vistas:
                conn.execute("DELETE FROM erp_notas WHERE cod_loja=? AND cod_entrada=?",
                             (r["cod_loja"], r["cod_entrada"]))
                sumiram += 1
        conn.execute("INSERT INTO config (chave, valor) VALUES (?, ?)"
                     " ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                     (_CHAVE_FORA, json.dumps(sorted(fora_venc.values(),
                                                     key=lambda f: -f["total"]),
                                              ensure_ascii=False)))
        conn.commit()
        pend = conn.execute("SELECT COUNT(*) FROM erp_notas WHERE situacao='pendente'"
                            ).fetchone()[0]
    finally:
        conn.close()
    partes = [f"{pend} nota(s) do ERP para conferir em Débitos"]
    if novas:
        partes.append(f"{novas} nova(s)")
    if ja:
        partes.append(f"{ja} já estavam digitadas")
    return {"ok": True, "novas": novas, "ja_registradas": ja, "pendentes": pend,
            "sumiram": sumiram, "fora": sorted(set(fora.values())),
            "msg": "; ".join(partes) + "."}


# ── Leitura da fila ───────────────────────────────────────────────────────────
def _parecido(conn, n):
    """Débito/bonificação da mesma empresa com o MESMO valor e outro nº, que
    nenhuma nota do ERP explica — provável nota digitada com o nº errado
    (caso real: bonificação LP 742526 digitada para a NF 742426, R$ 920,92)."""
    if n["tipo"] == "vencido":
        rows = conn.execute(
            "SELECT id, nf_numero AS n, valor_total, data FROM debitos WHERE cnpj=?"
            " AND tipo='vencimento' AND excluido_em IS NULL"
            " AND ABS(valor_total - ?) < 0.005", (n["cnpj"], n["valor"]))
    else:
        rows = conn.execute(
            "SELECT id, referencia AS n, valor_total, data FROM pagamentos WHERE cnpj=?"
            " AND tipo='bonificacao' AND excluido_em IS NULL"
            " AND ABS(valor_total - ?) < 0.005", (n["cnpj"], n["valor"]))
    for r in rows.fetchall():
        explicado = conn.execute(
            "SELECT 1 FROM erp_notas WHERE registro_id=? AND situacao='registrada'",
            (r["id"],)).fetchone()
        if not explicado and _num(r["n"]) != n["numero"]:
            return {"numero": r["n"], "valor": r["valor_total"],
                    "data": db._fmt_data(r["data"])}
    return None


def _rotulo_mes(mes):
    try:
        return db.rotulo_mes(mes)
    except Exception:  # noqa: BLE001
        return mes or ""


def pendentes(cnpj=None):
    """Notas para conferir, agrupadas por empresa (as de mais valor primeiro
    dentro de cada uma não — a ordem é a da entrada, como no ERP)."""
    conn = db._conn()
    try:
        sql = ("SELECT n.*, e.razao_social FROM erp_notas n JOIN empresas e ON e.cnpj = n.cnpj"
               " WHERE n.situacao='pendente' AND e.excluido_em IS NULL")
        args = []
        if cnpj:
            sql += " AND n.cnpj=?"
            args.append(cnpj)
        rows = [dict(r) for r in conn.execute(sql + " ORDER BY e.razao_social, n.entrada, n.cod_entrada", args)]
        for r in rows:
            r["parecido"] = _parecido(conn, r)
    finally:
        conn.close()
    vend_cache = {}
    for r in rows:
        if r["cnpj"] not in vend_cache:
            vend_cache[r["cnpj"]] = db.vendedores_empresa(r["cnpj"])
        r["vendedores"] = vend_cache[r["cnpj"]]
        r["vendedor_sugerido"] = vendedor_sugerido(r["obs_erp"], r["vendedores"])
        r["mes_sugerido"] = mes_sugerido(r["obs_erp"], r["entrada"])
        r["mes_sugerido_label"] = _rotulo_mes(r["mes_sugerido"])
        r["entrada_fmt"] = db._fmt_dia(r["entrada"])
        r["tipo_label"] = ROTULO_TIPO[r["tipo"]]
        r["id"] = f"{r['cod_loja']}-{r['cod_entrada']}"
    return rows


def contar_pendentes(cnpj=None):
    conn = db._conn()
    try:
        sql = ("SELECT COUNT(*), COALESCE(SUM(n.valor), 0) FROM erp_notas n"
               " JOIN empresas e ON e.cnpj = n.cnpj"
               " WHERE n.situacao='pendente' AND e.excluido_em IS NULL")
        args = []
        if cnpj:
            sql += " AND n.cnpj=?"
            args.append(cnpj)
        n, total = conn.execute(sql, args).fetchone()
    finally:
        conn.close()
    return {"n": n, "total": round(total, 2)}


def vencidos_fora():
    """Empresas com nota de vencido fechada no ERP que NÃO estão em Débitos
    (da última procura): provável débito esquecido. Cadastrar a empresa em
    Débitos faz as notas dela aparecerem na conferência."""
    conn = db._conn()
    try:
        r = conn.execute("SELECT valor FROM config WHERE chave=?", (_CHAVE_FORA,)).fetchone()
    finally:
        conn.close()
    try:
        lista = json.loads(r["valor"]) if r and r["valor"] else []
    except ValueError:
        return []
    for f in lista:
        d = f["cnpj"]
        f["cnpj_fmt"] = (f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else d)
    return lista


def ignoradas(limite=50):
    conn = db._conn()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT n.*, e.razao_social FROM erp_notas n JOIN empresas e ON e.cnpj = n.cnpj"
            " WHERE n.situacao='ignorada' ORDER BY n.decidido_em DESC LIMIT ?", (limite,))]
    finally:
        conn.close()
    for r in rows:
        r["id"] = f"{r['cod_loja']}-{r['cod_entrada']}"
        r["entrada_fmt"] = db._fmt_dia(r["entrada"])
        r["tipo_label"] = ROTULO_TIPO[r["tipo"]]
        r["decidido_fmt"] = db._fmt_data(r["decidido_em"])
    return rows


# ── Decisões ──────────────────────────────────────────────────────────────────
def _chave(nota_id):
    try:
        loja, entrada = str(nota_id).split("-", 1)
        return int(loja), int(entrada)
    except (TypeError, ValueError):
        return None


def _nota(conn, chave):
    return conn.execute("SELECT * FROM erp_notas WHERE cod_loja=? AND cod_entrada=?",
                        chave).fetchone()


def _marcar(chave, situacao, usuario, registro=None, motivo=None):
    conn = db._conn()
    try:
        conn.execute(
            "UPDATE erp_notas SET situacao=?, registro_tipo=?, registro_id=?,"
            " decidido_em=?, decidido_por=?, motivo=? WHERE cod_loja=? AND cod_entrada=?",
            (situacao, registro[0] if registro else None, registro[1] if registro else None,
             _agora() if situacao != "pendente" else None,
             usuario if situacao != "pendente" else None, motivo, *chave))
        conn.commit()
    finally:
        conn.close()


def registrar(nota_id, usuario=None, mes=None, vendedor=None):
    """Lança a nota em Débitos. Vencido → débito de vencimento no mês `mes`
    ('AAAA-MM'; sem ele, o sugerido). Bonificação → pagamento que abate o
    débito em aberto mais antigo do vendedor; a sobra vira crédito."""
    chave = _chave(nota_id)
    if not chave:
        return False, "Nota inválida."
    conn = db._conn()
    try:
        n = _nota(conn, chave)
    finally:
        conn.close()
    if not n:
        return False, "Nota não encontrada (o ERP pode tê-la reaberto). Atualize a página."
    if n["situacao"] != "pendente":
        return False, "Esta nota já foi conferida por outra pessoa. Atualize a página."
    vendedor = db.limpar_vendedor(vendedor)
    origem = (f"Do ERP: nota {n['numero']} de {db._fmt_dia(n['entrada'])}"
              + (f" · {n['obs_erp']}" if n["obs_erp"] else ""))

    if n["tipo"] == "vencido":
        mes = (mes or mes_sugerido(n["obs_erp"], n["entrada"]) or "").strip()
        ok, msg = db.adicionar_debito_vencimento(
            n["cnpj"], n["numero"], n["valor"], obs=origem, usuario=usuario,
            periodo_tipo="mes", periodo_inicio=mes, vendedor=vendedor)
    else:
        ok, msg = db.adicionar_pagamento(
            n["cnpj"], n["valor"], tipo="bonificacao", referencia=n["numero"],
            obs=origem, usuario=usuario, vendedor=vendedor)

    conn = db._conn()
    try:
        reg = _ja_registrado(conn, n["tipo"], n["cnpj"], n["numero"])
    finally:
        conn.close()
    if not ok:
        if reg:   # alguém digitou à mão no meio do caminho: a nota está lá
            _marcar(chave, "registrada", "já digitada à mão", registro=reg)
        return False, msg
    _marcar(chave, "registrada", usuario, registro=reg)

    if n["tipo"] == "bonificacao" and reg:
        ok_a, msg_a = db.alocar_automatico(reg[1], usuario=usuario)
        if ok_a:
            return True, f"Bonificação NF {n['numero']} registrada. {msg_a}"
        return True, (f"Bonificação NF {n['numero']} registrada como crédito "
                      f"(R$ {n['valor']:.2f}): {msg_a[0].lower() + msg_a[1:]}")
    return True, msg


def ignorar(nota_id, usuario=None, motivo=""):
    chave = _chave(nota_id)
    if not chave:
        return False, "Nota inválida."
    conn = db._conn()
    try:
        n = _nota(conn, chave)
        if not n:
            return False, "Nota não encontrada. Atualize a página."
        if n["situacao"] != "pendente":
            return False, "Esta nota já foi conferida por outra pessoa. Atualize a página."
        db._auditar(conn, "erp_nota", nota_id, "ignorar",
                    f"{ROTULO_TIPO[n['tipo']]} {n['numero']} · R$ {n['valor']:.2f}"
                    + (f" · {motivo.strip()}" if (motivo or "").strip() else ""), usuario)
        conn.commit()
    finally:
        conn.close()
    _marcar(chave, "ignorada", usuario, motivo=(motivo or "").strip() or None)
    return True, f"Nota {n['numero']} ignorada. Ela fica em \"Ignoradas\" se precisar voltar."


def voltar_para_conferir(nota_id, usuario=None):
    """Desfaz o 'ignorar'. Registrada não volta por aqui: exclua o débito ou
    a bonificação em Débitos (aí ela reaparece na próxima procura)."""
    chave = _chave(nota_id)
    if not chave:
        return False, "Nota inválida."
    conn = db._conn()
    try:
        n = _nota(conn, chave)
        if not n or n["situacao"] != "ignorada":
            return False, "Só uma nota ignorada volta para a conferência."
        db._auditar(conn, "erp_nota", nota_id, "voltar", "de ignorada para pendente", usuario)
        conn.commit()
    finally:
        conn.close()
    _marcar(chave, "pendente", None)
    return True, "A nota voltou para a conferência."


def esquecer_registro_excluido():
    """Registrada cujo débito/pagamento foi excluído em Débitos sai da fila
    (a próxima procura a traz de volta como pendente)."""
    conn = db._conn()
    try:
        for r in conn.execute("SELECT cod_loja, cod_entrada, registro_tipo, registro_id"
                              " FROM erp_notas WHERE situacao='registrada'").fetchall():
            tab = "debitos" if r["registro_tipo"] == "debito" else "pagamentos"
            vivo = conn.execute(f"SELECT 1 FROM {tab} WHERE id=? AND excluido_em IS NULL",
                                (r["registro_id"],)).fetchone()
            if not vivo:
                conn.execute("DELETE FROM erp_notas WHERE cod_loja=? AND cod_entrada=?",
                             (r["cod_loja"], r["cod_entrada"]))
        conn.commit()
    finally:
        conn.close()
