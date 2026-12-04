"""
scripts/erp_sync.py
===================
Sincronização dos bancos locais com o banco do ERP (RADGe) — leitura do lado
de lá, gravação só do lado de cá.

Até 03/12/2026 o sistema era alimentado por relatórios exportados à mão: o
TXT do cadastro (catálogo) e os PDFs da Curva ABC (vendas). Agora lê direto
do SQL Server do ERP (`erp_sql`, somente leitura). O desenho foi escolhido
para NÃO mexer em quem consome esses dados:

  • os bancos locais continuam os mesmos (`catalogo.db`, `relatorios/vendas.db`)
    e com o mesmo formato — vencidos, perdas, rebaixa, reclassificação, placas
    e relatórios leem exatamente o que liam antes;
  • o ERP fora do ar não derruba nada: a tela segue com a última foto, que
    sempre diz de quando é;
  • TXT e PDF continuam funcionando como alternativa manual.

O que vem de onde (conferido contra o TXT de 30/10 e os PDFs, 03/12/2026):
  • catálogo ← `Produtos` (+ `ProdutosTabPreco`, `ProdutosTabPrecoPromQtde`,
    `TabelaNCM`, `SubGrupo1/2/3`, `ProdutosCodFor`). VENDA = `PrecoVenda` da
    TABELA DE PREÇO 1 (`ProdutosTabPreco`, `CodTabela = 1`) — o preço de
    prateleira (decisões do usuário, 03/12/2026: "a tabela 1 é o preço
    correto"; Coca Zero lata 7894900700015 = 4,49). NÃO use o `ValorVendaCaixa`
    da mesma tabela: ele traz o preço com desconto de ATACADO (Coca Zero 4,00;
    dos 4.389 produtos em que ele é menor, 4.311 têm faixa em
    `ProdutosTabPrecoPromQtde`). Nem o `Produtos.ValorVendaCaixa`, que o TXT
    trazia: fica desatualizado (produto novo aparece com 0 lá). O preço de
    atacado e a quantidade mínima vão em `extras` (PrecoAtacado,
    AtacadoAPartirDe). Custo = `Produtos.PrecoCustoAquisicao` (98% igual ao
    TXT), NCM 100%.
  • vendas ← `TBL_MYBI_VENDAS_ACRESCIMO_DESCONTO`, a tabela de BI do ERP
    (recalculada toda madrugada, ~02:00 — não é a tabela do caixa). Filtro
    LOJAS 1 e 3 (`CodLoja IN (1, 3)`) e `TipoVenda = 'VENDA'`: é o que a Curva
    ABC soma (out/2026:
    98% dos produtos com o mesmo valor ao centavo; o resto é venda lançada
    depois de o PDF ser tirado). Hoje só a LJ03 vende; a LJ01 fica no filtro
    para os meses antigos (até jul/2026 a venda estava nela). A LJ02 fica de
    FORA por decisão do usuário (03/12/2026) — os PDFs também não a somavam.
    A quantidade vem fracionada (kg), mais exata que a do PDF.
  • fornecedores ← `Fornecedores.CodFor` preenche o `numero` (código no RADGe)
    de quem tem CNPJ e ainda não tem número. Nunca sobrescreve.
  • cupons ← `Orcamento` + `ItensOrcamento` (cada venda fechada) →
    `painel_vendas.db`, o histórico do painel de vendas (seção 28). Por dia,
    os que faltam; o dia de HOJE é o próprio painel que relê, ao vivo.
  • compras ← `Entradas` + `ItensEntrada` (notas de compra e de bonificação
    dos últimos `COMPRAS_MESES` meses) → `compras.db`, o histórico de preço
    pago por fornecedor que a cotação mostra ao lado das ofertas. ~45 mil
    linhas, menos de 1 s (03/12/2026). Regras em `scripts/compras.py`.
  • notas de débito ← `Entradas` tipo 3 (vencido) e 1910/2910 (bonificação),
    FECHADAS, desde a data de corte de Débitos → a fila "Notas do ERP para
    conferir" (`debitos_erp.py`). Nada vira débito sem uma pessoa registrar.

Agendador (thread daemon, como o do backup): catálogo a cada
`INTERVALO_MIN` minutos; vendas, fornecedores e compras uma vez por dia, depois de
`HORA_VENDAS` (o BI do ERP já recalculou). Mês corrente e anterior são sempre
refeitos (o anterior recebe lançamentos atrasados); os mais antigos só se
faltarem.

Camada de lógica: NÃO importa Flask. Prints só em ASCII.
"""
import calendar
import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from decimal import Decimal

from scripts import erp_sql

BASE_DIR  = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS_DIR = os.path.join(BASE_DIR, "dados")
ESTADO    = os.path.join(DADOS_DIR, "erp_sync.json")

INTERVALO_MIN = int(os.environ.get("ERP_SYNC_MINUTOS", "30"))
HORA_VENDAS   = 4            # depois da recarga do BI do ERP (~02:00)
VENDAS_DESDE  = os.environ.get("ERP_VENDAS_DESDE", "2026-01")
# Lojas cuja venda entra (CodLoja no ERP). Decisão do usuário (03/12/2026):
# 1 e 3, nunca a 2. Hoje só a 3 funciona; a 1 fica pelos meses antigos.
VENDAS_LOJAS  = tuple(int(x) for x in
                      os.environ.get("ERP_VENDAS_LOJAS", "1,3").split(",") if x.strip())
_EM_LOJAS = f"v.CodLoja IN ({','.join('?' * len(VENDAS_LOJAS))})"
ORIGEM_VENDAS = "ERP (SQL Server)"
FATIA_A, FATIA_B = 0.20, 0.30   # Curva ABC por quantidade de itens (regra do RADGe)

# Atraso = a última leitura boa do catálogo passou disto (3 rodadas perdidas),
# ou a de vendas passou de um dia e meio.
ATRASO_CATALOGO_MIN = 3 * INTERVALO_MIN + 10
ATRASO_VENDAS_H = 36
COMPRAS_MESES = int(os.environ.get("ERP_COMPRAS_MESES", "13"))


# ── Consultas (só SELECT; `erp_sql.ler` recusa o resto) ───────────────────────
SQL_CATALOGO = """
SELECT p.CodProd, p.Barra1, p.Barra2, p.Barra3, p.BARRA4, p.Descricao, p.UN,
       t1.PrecoVenda AS VendaTab1,
       atq.PrecoFinalPromocaoTemporaria AS AtacadoPreco, atq.QuantInicial AS AtacadoQtd,
       p.PrecoCustoAquisicao, p.PrecoKit,
       p.CodGrp1, p.CodGrp2, p.CodGrp3, n.NCM,
       p.DataUltimaEntrada, p.DataUltimaEntrada_ant, p.DataCadastro, p.Atualizado,
       p.Descontinuado, g1.NomeGrupo1, g2.NomeGrupo2, g3.NomeGrupo3, f.CodFor
FROM Produtos p
LEFT JOIN ProdutosTabPreco t1 ON t1.CodProd = p.CodProd AND t1.CodTabela = 1
LEFT JOIN TabelaNCM n  ON n.CodNCM  = p.CodNCM
LEFT JOIN SubGrupo1 g1 ON g1.CodGrp1 = p.CodGrp1
LEFT JOIN SubGrupo2 g2 ON g2.CodGrp2 = p.CodGrp2
LEFT JOIN SubGrupo3 g3 ON g3.CodGrp3 = p.CodGrp3
OUTER APPLY (SELECT TOP 1 q.QuantInicial, q.PrecoFinalPromocaoTemporaria
             FROM ProdutosTabPrecoPromQtde q
             WHERE q.CodProd = p.CodProd AND q.CodTabela = 1
             ORDER BY q.QuantInicial) atq
OUTER APPLY (SELECT TOP 1 c.CodFor FROM ProdutosCodFor c
             WHERE c.CodProd = p.CodProd
             ORDER BY CASE WHEN c.fornecedorPadrao = 1 THEN 0 ELSE 1 END,
                      c.Atualizacao DESC) f
"""

SQL_VENDAS_MES = f"""
SELECT a.CodProd, a.qtd, a.valor, a.descricao, p.Barra1
FROM (SELECT v.CodProd, SUM(v.Qtde) AS qtd, SUM(v.TotalLiquido) AS valor,
             MAX(v.Descricao) AS descricao
      FROM TBL_MYBI_VENDAS_ACRESCIMO_DESCONTO v
      WHERE v.Data >= ? AND v.Data < ? AND {_EM_LOJAS} AND v.TipoVenda = 'VENDA'
      GROUP BY v.CodProd) a
LEFT JOIN Produtos p ON p.CodProd = a.CodProd
"""

SQL_VENDAS_ULTIMO_DIA = f"""
SELECT TOP 1 v.Data, v.Empresa FROM TBL_MYBI_VENDAS_ACRESCIMO_DESCONTO v
WHERE v.Data >= ? AND v.Data < ? AND {_EM_LOJAS} AND v.TipoVenda = 'VENDA'
ORDER BY v.Data DESC
"""

# Notas de compra e de bonificação (tipos em `compras.py`), das mesmas lojas
# das vendas. `e.Entrada <= ?` corta as datas digitadas erradas (há nota "de
# 2048"). Filtro por data: `Entradas` tem ~51 mil notas desde 2007.
SQL_COMPRAS = f"""
SELECT e.Entrada, e.NumeroNF, e.CodFor, e.CodTipoNF, e.CodLoja,
       f.NomeFor, f.NomeFantasia,
       i.CodProd, i.QtdCx, i.QtdEmbalag, i.ValorTotal, i.ValorIPI, i.ValorICMSST
FROM Entradas e
JOIN ItensEntrada i ON i.Cod_Entrada = e.Cod_Entrada AND i.CodLoja = e.CodLoja
LEFT JOIN Fornecedores f ON f.CodFor = e.CodFor
WHERE e.Entrada >= ? AND e.Entrada <= ?
  AND e.CodLoja IN ({','.join('?' * len(VENDAS_LOJAS))})
  AND e.CodTipoNF IN (1102, 2102, 1403, 2403, 1910, 2910)
  AND ISNULL(e.NFCancelado, 'N') <> 'S'
"""

# As ULTIMAS_POR_PRODUTO compras mais recentes de cada produto em TODO o
# histórico (desde 2007): o espelho de 13 meses não cobre o produto comprado
# há mais tempo, e a cotação precisa mostrar de quem e por quanto foi a última
# compra mesmo assim. ~216 mil linhas, ~0,2 s no ERP (03/12/2026). Só compra
# (bonificação não é preço).
ULTIMAS_POR_PRODUTO = 5
SQL_ULTIMAS_COMPRAS = f"""
SELECT x.* FROM (
  SELECT e.Entrada, e.NumeroNF, e.CodFor, e.CodTipoNF, e.CodLoja,
         f.NomeFor, f.NomeFantasia,
         i.CodProd, i.QtdCx, i.QtdEmbalag, i.ValorTotal, i.ValorIPI, i.ValorICMSST,
         ROW_NUMBER() OVER (PARTITION BY i.CodProd
                            ORDER BY e.Entrada DESC, e.Cod_Entrada DESC, i.ValorTotal DESC) AS n
  FROM Entradas e
  JOIN ItensEntrada i ON i.Cod_Entrada = e.Cod_Entrada AND i.CodLoja = e.CodLoja
  LEFT JOIN Fornecedores f ON f.CodFor = e.CodFor
  WHERE e.Entrada <= ?
    AND e.CodLoja IN ({','.join('?' * len(VENDAS_LOJAS))})
    AND e.CodTipoNF IN (1102, 2102, 1403, 2403)
    AND ISNULL(e.NFCancelado, 'N') <> 'S'
) x WHERE x.n <= {ULTIMAS_POR_PRODUTO}
"""

# Notas que viram débito (tipo 3 = nota de vencido da empresa) ou pagamento
# (1910/2910 = bonificação), para a conferência de Débitos (`debitos_erp.py`).
# FECHADO = 2 é a nota fechada (1 = aberta, sem DataHoraFechado). Todas as
# lojas: a dívida é da empresa. Zerada fica de fora (há tipo 3 fechada sem
# item). `Entrada <= ?` corta data digitada errada. Poucas centenas por ano.
SQL_NOTAS_DEBITOS = """
SELECT e.Cod_Entrada, e.CodLoja, e.NumeroNF, e.CodTipoNF, e.CodFor,
       f.NomeFor, f.CGC, e.Entrada, e.DataHoraFechado, e.ValorTotaldaNota, e.DCPOA
FROM Entradas e
JOIN Fornecedores f ON f.CodFor = e.CodFor
WHERE e.Entrada >= ? AND e.Entrada <= ?
  AND e.CodTipoNF IN (3, 1910, 2910)
  AND e.FECHADO = 2
  AND e.ValorTotaldaNota > 0
  AND ISNULL(e.NFCancelado, 'N') <> 'S'
"""

SQL_FORNECEDORES = """
SELECT CodFor, NomeFor, CGC FROM Fornecedores
WHERE CGC IS NOT NULL AND CGC <> ''
"""


# ── Conversões (puras: os testes chamam direto) ───────────────────────────────
def _dinheiro(v):
    """Decimal/float → float com 2 casas; zero, negativo ou nulo → None (sem
    preço no ERP; a mesma regra do TXT, para não subestimar perda)."""
    if v is None:
        return None
    v = round(float(v), 2)
    return v if v > 0 else None


def _data(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.isoformat()
    return None


def _texto(v):
    if v is None:
        return None
    if isinstance(v, (float, Decimal)) and float(v).is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def registro_catalogo(linha):
    """Uma linha de SQL_CATALOGO → registro de `catalogo.substituir`."""
    from scripts.catalogo import _ncm
    extras = {k: _texto(linha.get(c)) for k, c in (
        ("Barra2", "Barra2"), ("Barra3", "Barra3"), ("Barra4", "BARRA4"),
        ("UN", "UN"), ("Departamento", "NomeGrupo1"), ("Seção", "NomeGrupo2"),
        ("Subseção", "NomeGrupo3"), ("CodFor", "CodFor"))}
    if linha.get("Descontinuado"):
        extras["Descontinuado"] = "SIM"
    venda = _dinheiro(linha.get("VendaTab1"))
    atacado = _dinheiro(linha.get("AtacadoPreco"))
    if atacado and venda and venda - atacado >= 0.01:
        # Desconto por quantidade (atacado): fica à mão, mas NUNCA no lugar do
        # preço de prateleira — foi esse o erro da Coca Zero a 4,00.
        extras["PrecoAtacado"] = f"{atacado:.2f}"
        qtd = linha.get("AtacadoQtd")
        if qtd:
            extras["AtacadoAPartirDe"] = _texto(round(float(qtd), 3))
    return {
        "codigo_barras": _texto(linha.get("Barra1")),
        "codigo_interno": _texto(linha.get("CodProd")),
        "descricao": _texto(linha.get("Descricao")),
        "venda": venda,
        "custo": _dinheiro(linha.get("PrecoCustoAquisicao")),
        "ncm": _ncm(_texto(linha.get("NCM")) or ""),
        "preco_kit": _dinheiro(linha.get("PrecoKit")),
        "dep": _texto(linha.get("CodGrp1")),
        "sec": _texto(linha.get("CodGrp2")),
        "sub": _texto(linha.get("CodGrp3")),
        "ultima_entrada": _data(linha.get("DataUltimaEntrada")),
        "ultima_entrada_ant": _data(linha.get("DataUltimaEntrada_ant")),
        "data_cadastro": _data(linha.get("DataCadastro")),
        "atualizado": _data(linha.get("Atualizado")),
        "extras": {k: v for k, v in extras.items() if v},
    }


def registro_compra(linha):
    """Uma linha de SQL_COMPRAS → registro de `compras.substituir` (ou None).
    Custo por UNIDADE, com IPI e ST: é o que sai do bolso por unidade."""
    from scripts import compras
    cod = _texto(linha.get("CodProd"))
    dia = _data(linha.get("Entrada"))
    try:
        cx = float(linha.get("QtdCx") or 0)
        emb = float(linha.get("QtdEmbalag") or 0) or 1.0
    except (TypeError, ValueError):
        return None
    un = cx * emb
    if not cod or not dia or un <= 0:
        return None
    total = sum(float(linha.get(c) or 0) for c in ("ValorTotal", "ValorIPI", "ValorICMSST"))
    tipo_nf = int(linha.get("CodTipoNF") or 0)
    tipo = "bonificacao" if tipo_nf in compras.TIPOS_BONIFICACAO else "compra"
    nome = _texto(linha.get("NomeFantasia")) or _texto(linha.get("NomeFor"))
    return {
        "codigo_interno": cod, "data": dia, "nf": _texto(linha.get("NumeroNF")),
        "cod_for": _texto(linha.get("CodFor")), "fornecedor": nome, "tipo": tipo,
        "quantidade": round(un, 4), "embalagem": round(emb, 4),
        "custo_un": round(total / un, 4) if total > 0 else None,
        "loja": _texto(linha.get("CodLoja")),
    }


def _limites_mes(mes):
    ano, m = int(mes[:4]), int(mes[5:7])
    ini = date(ano, m, 1)
    fim = date(ano + (m == 12), m % 12 + 1, 1)      # exclusivo
    return ini, fim


def montar_mes(mes, linhas, ultimo_dia=None, loja="", hoje=None):
    """Linhas de SQL_VENDAS_MES → `dados` no formato do `curva_abc`
    (o que `relatorios_vendas.gravar_mes` grava). A Curva ABC é refeita aqui:
    ranking por valor, % do total e a classe pela regra do RADGe — por
    QUANTIDADE de itens, não por % do valor: os 20% primeiros do ranking são
    A, os 30% seguintes B, o resto C (medido nos PDFs de ago–out/2026: A =
    1.586 de 7.936 itens em outubro). Os "?" do PDF eram linhas que o leitor
    não conseguiu ler, não uma classe.

    Período: o mês inteiro se já acabou; o mês corrente vai até o último dia
    com venda no BI — o ritmo de venda dos vencidos conta POR DIA COBERTO."""
    hoje = hoje or date.today()
    ini, fim_exc = _limites_mes(mes)
    ult_mes = fim_exc - timedelta(days=1)
    fim = ult_mes
    if ult_mes >= hoje and ultimo_dia:
        fim = min(ult_mes, ultimo_dia if isinstance(ultimo_dia, date) else ult_mes)
    if isinstance(fim, datetime):
        fim = fim.date()

    itens = []
    for l in linhas:
        valor = round(float(l.get("valor") or 0), 2)
        qtd = round(float(l.get("qtd") or 0), 3)
        if not valor and not qtd:
            continue
        itens.append({"codigo": _texto(l.get("CodProd")) or "",
                      "cb": _texto(l.get("Barra1")) or "",
                      "desc": _texto(l.get("descricao")) or "",
                      "qtd": qtd, "valor": valor})
    itens.sort(key=lambda i: (-i["valor"], i["codigo"]))
    total = round(sum(i["valor"] for i in itens), 2)
    corte_a = round(len(itens) * FATIA_A)
    corte_b = round(len(itens) * (FATIA_A + FATIA_B))
    produtos = []
    for pos, i in enumerate(itens, 1):
        perc = round(i["valor"] / total * 100, 2) if total > 0 else 0.0
        classe = "A" if pos <= corte_a else ("B" if pos <= corte_b else "C")
        if i["valor"] <= 0:
            classe = "C"
        produtos.append({"Intervalo": pos, "Código": i["codigo"],
                         "Código de Barras": i["cb"], "Descrição": i["desc"],
                         "Qtd": i["qtd"], "Valor Total": i["valor"],
                         "Perc %": perc, "Classe": classe})
    return {"periodo": f"{ini:%d/%m/%Y} a {fim:%d/%m/%Y}", "loja": loja or "",
            "total_geral": total, "produtos": produtos}


def _meses_ate(desde, hoje):
    ano, m = int(desde[:4]), int(desde[5:7])
    saida = []
    while (ano, m) <= (hoje.year, hoje.month):
        saida.append(f"{ano:04d}-{m:02d}")
        ano, m = ano + (m == 12), m % 12 + 1
    return saida


def meses_para_sincronizar(gravados, hoje=None, todos=False, desde=None):
    """Mês corrente e anterior sempre (o anterior ainda recebe lançamentos);
    os mais antigos só se faltarem no banco — ou todos, se pedido."""
    hoje = hoje or date.today()
    meses = _meses_ate(desde or VENDAS_DESDE, hoje)
    if todos:
        return meses
    recentes = set(meses[-2:])
    return [m for m in meses if m in recentes or m not in gravados]


# ── Estado (dados/erp_sync.json) ──────────────────────────────────────────────
_lock_estado = threading.Lock()
_rodando = threading.Lock()


def _agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ler_estado():
    try:
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _registrar(parte, **campos):
    with _lock_estado:
        est = _ler_estado()
        atual = est.get(parte, {})
        atual.update(campos, tentativa=_agora())
        if campos.get("ok"):
            atual["ultimo_ok"] = atual["tentativa"]
        est[parte] = atual
        os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
        tmp = ESTADO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(est, f, ensure_ascii=False, indent=1)
        os.replace(tmp, ESTADO)


def _medir(parte, fn):
    """Roda uma sincronização registrando o resultado — sucesso ou falha."""
    t = time.time()
    try:
        res = fn()
    except Exception as e:  # noqa: BLE001 — a falha vira estado, não exceção
        msg = str(e) or e.__class__.__name__
        _registrar(parte, ok=False, msg=msg, segundos=round(time.time() - t, 1))
        print(f"[erp_sync] {parte}: falhou: {msg.encode('ascii', 'replace').decode()}")
        return {"ok": False, "msg": msg}
    res.setdefault("ok", True)
    _registrar(parte, ok=res["ok"], msg=res.get("msg", ""),
               segundos=round(time.time() - t, 1),
               **{k: res[k] for k in ("meses",) if k in res})
    return res


# ── Sincronizações ────────────────────────────────────────────────────────────
def sincronizar_catalogo(usuario=None):
    from scripts import catalogo

    def rodar():
        linhas = erp_sql.ler(SQL_CATALOGO)
        return catalogo.substituir((registro_catalogo(l) for l in linhas),
                                   arquivo=catalogo.ORIGEM_ERP,
                                   usuario=usuario or "sincronização")
    res = _medir("catalogo", rodar)
    if res.get("ok"):
        conferir_estrutura()
        conferir_reclassificacao()
    return res


SQL_GRUPOS = {1: "SELECT CodGrp1 AS cod, NomeGrupo1 AS nome FROM SubGrupo1",
              2: "SELECT CodGrp2 AS cod, NomeGrupo2 AS nome FROM SubGrupo2",
              3: "SELECT CodGrp3 AS cod, NomeGrupo3 AS nome FROM SubGrupo3"}


def ler_grupos_erp():
    """{1: {cod: nome}, 2: {...}, 3: {...}} — os grupos cadastrados no RADGe
    (listas soltas: o ERP não guarda qual seção é de qual departamento)."""
    return {n: {str(r["cod"]): (r["nome"] or "").strip() for r in erp_sql.ler(sql)}
            for n, sql in SQL_GRUPOS.items()}


def conferir_estrutura():
    """Marca cada nó da estrutura (scripts/estrutura.py) como existente ou não
    no ERP. Nó que falta no ERP não serve de destino na reclassificação."""
    def rodar():
        from scripts import estrutura
        r = estrutura.atualizar_situacao_erp(ler_grupos_erp())
        r["msg"] = ("Todos os grupos da estrutura existem no ERP." if not r["falta_no_erp"]
                    else f"{r['falta_no_erp']} grupo(s) da estrutura ainda não cadastrado(s) "
                         "no ERP — não servem de destino até existirem lá.")
        return r
    return _medir("estrutura", rodar)


def conferir_reclassificacao():
    """Com a foto nova do ERP, confere os concluídos da reclassificação: o que
    o ERP não guardou volta como `falhou` (seção 10-B). Protegido — a
    reclassificação fora do ar não derruba a leitura do catálogo."""
    def rodar():
        from scripts import reclassificacao
        r = reclassificacao.banco().conferir_com_catalogo(aplicar=True,
                                                          por="conferência com o ERP")
        if not r.get("ok"):
            raise RuntimeError(r.get("erro") or "conferência falhou")
        n = r.get("reabertos", 0)
        r["msg"] = (f"{r['conferidos']} concluídos conferidos com o ERP; {r['iguais']} iguais"
                    + (f"; {n} que o ERP não guardou foram para 'falharam'" if n else "")
                    + (f"; {r['mudou_depois_valido']} mudaram depois para outra "
                       "classificação válida" if r["mudou_depois_valido"] else "") + ".")
        return r
    return _medir("conferencia", rodar)


def sincronizar_vendas(meses=None, todos=False, usuario=None, hoje=None):
    """Refaz no vendas.db os meses pedidos (ou os automáticos)."""
    from scripts import relatorios_vendas as rv

    def rodar():
        dia = hoje or date.today()
        lista = meses or meses_para_sincronizar(rv.meses_gravados(), dia, todos)
        feitos, vazios = [], []
        conn = erp_sql.conectar()
        try:
            for mes in lista:
                ini, fim = _limites_mes(mes)
                linhas = erp_sql.ler(SQL_VENDAS_MES, (ini, fim, *VENDAS_LOJAS), conn=conn)
                if not linhas:
                    vazios.append(mes)      # mês sem venda no BI: não grava vazio
                    continue
                ult = erp_sql.ler(SQL_VENDAS_ULTIMO_DIA, (ini, fim, *VENDAS_LOJAS), conn=conn)
                ultimo = ult[0]["Data"].date() if ult and ult[0]["Data"] else None
                loja = (ult[0]["Empresa"] or "").strip() if ult else ""
                dados = montar_mes(mes, linhas, ultimo, loja, dia)
                rv.gravar_mes(mes, dados, ORIGEM_VENDAS)
                feitos.append({"mes": mes, "produtos": len(dados["produtos"]),
                               "total": dados["total_geral"], "periodo": dados["periodo"]})
        finally:
            conn.close()
        if feitos:
            # "ativo" na reclassificação = vendeu em 2026 por este banco.
            try:
                from scripts import reclassificacao
                reclassificacao.banco().recalcular_ativos()
            except Exception as e:  # noqa: BLE001
                print(f"[erp_sync] nao recalculei os ativos da reclassificacao: {e}")
        rotulos = ", ".join(rv.rotulo_mes(f["mes"]) for f in feitos) or "nenhum"
        return {"ok": True, "meses": [f["mes"] for f in feitos], "detalhe": feitos,
                "vazios": vazios,
                "msg": f"Vendas do ERP gravadas: {rotulos}."
                       + (f" Sem venda no ERP: {', '.join(vazios)}." if vazios else "")}
    return _medir("vendas", rodar)


def sincronizar_fornecedores(usuario=None):
    """Preenche o nº do RADGe de quem tem CNPJ e não tem número — só quando o
    CNPJ casa com UM fornecedor do ERP. Nunca troca um número já digitado."""
    from scripts import fornecedores

    def rodar():
        por_cnpj = {}
        for l in erp_sql.ler(SQL_FORNECEDORES):
            dig = "".join(c for c in str(l["CGC"]) if c.isdigit())
            if dig:
                por_cnpj.setdefault(dig, set()).add(str(l["CodFor"]))
        preenchidos, ambiguos, recusados = [], [], []
        for f in fornecedores.listar_todos():
            if f["numero"] or not f["cnpj"]:
                continue
            cods = por_cnpj.get("".join(c for c in f["cnpj"] if c.isdigit()))
            if not cods:
                continue
            if len(cods) > 1:
                ambiguos.append(f["nome"])
                continue
            ok, msg, _ = fornecedores.definir_numero(f["id"], next(iter(cods)),
                                                     usuario=usuario or "sincronização")
            if ok:
                preenchidos.append(f["nome"])
            else:
                recusados.append(f"{f['nome']}: {msg}")
        partes = [f"{len(preenchidos)} fornecedor(es) ganharam o nº do RADGe pelo CNPJ"]
        if ambiguos:
            partes.append(f"{len(ambiguos)} com mais de um cadastro no ERP (ficaram sem)")
        if recusados:
            partes.append(f"{len(recusados)} recusado(s)")
        return {"ok": True, "preenchidos": preenchidos, "ambiguos": ambiguos,
                "recusados": recusados, "msg": "; ".join(partes) + "."}
    return _medir("fornecedores", rodar)


def sincronizar_compras(usuario=None, hoje=None):
    """Refaz o `compras.db` com as notas dos últimos `COMPRAS_MESES` meses."""
    from scripts import compras

    def rodar():
        dia = hoje or date.today()
        n = dia.year * 12 + dia.month - 1 - COMPRAS_MESES      # 1º dia, N meses atrás
        desde = date(n // 12, n % 12 + 1, 1)
        ate = datetime.combine(dia, datetime.max.time().replace(microsecond=0))
        conn = erp_sql.conectar()
        try:
            linhas = erp_sql.ler(SQL_COMPRAS, (desde, ate, *VENDAS_LOJAS), conn=conn)
            ultimas = erp_sql.ler(SQL_ULTIMAS_COMPRAS, (ate, *VENDAS_LOJAS), conn=conn)
        finally:
            conn.close()
        regs = [r for r in (registro_compra(l) for l in linhas) if r]
        ult = [r for r in (registro_compra(l) for l in ultimas) if r]
        return compras.substituir(regs, desde=desde.isoformat(), ultimas=ult,
                                  usuario=usuario or "sincronização")
    return _medir("compras", rodar)


def sincronizar_cupons(usuario=None, agora=None):
    """Os dias de cupons que faltam para o painel de vendas (seção 28). Fora
    do horário da loja, todos; com a loja aberta, alguns por volta."""
    from scripts import painel_vendas

    def rodar():
        return painel_vendas.sincronizar_historico(
            limite=painel_vendas.dias_por_rodada(agora))
    return _medir("cupons", rodar)


def sincronizar_notas_debitos(usuario=None, hoje=None):
    """As notas de vencido e de bonificação desde a data de corte de Débitos
    para a fila de conferência. Sem corte definido, não procura nada."""
    from scripts import debitos_erp

    def rodar():
        corte = debitos_erp.data_corte()
        if not corte:
            return {"ok": True, "msg": "Notas para Débitos: defina a data de corte em "
                                       "Débitos para começar a procurar."}
        dia = hoje or date.today()
        ate = datetime.combine(dia, datetime.max.time().replace(microsecond=0))
        desde = datetime.strptime(corte, "%Y-%m-%d")
        linhas = erp_sql.ler(SQL_NOTAS_DEBITOS, (desde, ate))
        notas = [n for n in (debitos_erp.registro_nota(l) for l in linhas) if n]
        return debitos_erp.importar(notas)
    return _medir("notas_debitos", rodar)


PARTES = ("catalogo", "vendas", "fornecedores", "compras", "cupons", "notas_debitos")
SITUACOES = PARTES + ("estrutura", "conferencia")   # rodam junto do catálogo


def sincronizar(partes=PARTES, todos_meses=False, usuario=None):
    """Porta única (tela e agendador). Uma sincronização por vez."""
    if not erp_sql.configurado():
        return {"ok": False, "msg": _motivo_nao_configurado()}
    if not _rodando.acquire(blocking=False):
        return {"ok": False, "msg": "Já há uma sincronização com o ERP em andamento."}
    try:
        res = {}
        if "catalogo" in partes:
            res["catalogo"] = sincronizar_catalogo(usuario)
        if "vendas" in partes:
            res["vendas"] = sincronizar_vendas(todos=todos_meses, usuario=usuario)
        if "fornecedores" in partes:
            res["fornecedores"] = sincronizar_fornecedores(usuario)
        if "compras" in partes:
            res["compras"] = sincronizar_compras(usuario)
        if "cupons" in partes:
            res["cupons"] = sincronizar_cupons(usuario)
        if "notas_debitos" in partes:
            res["notas_debitos"] = sincronizar_notas_debitos(usuario)
        ok = all(r.get("ok") for r in res.values())
        return {"ok": ok, "partes": res,
                "msg": " ".join(r.get("msg", "") for r in res.values()).strip()}
    finally:
        _rodando.release()


def _cupons_desde():
    try:
        from scripts import painel_vendas
        return datetime.strptime(painel_vendas.DESDE, "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:  # noqa: BLE001
        return ""


def _motivo_nao_configurado():
    c = erp_sql.configuracao()
    if c["erro"]:
        return c["erro"]
    if not c["pyodbc"]:
        return "Falta o pacote pyodbc nesta máquina."
    return "Conexão com o ERP não configurada (falta a senha em dados/erp_sql.json)."


# ── Situação ──────────────────────────────────────────────────────────────────
def _fmt(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return ""


def _idade_min(s, agora):
    try:
        return (agora - datetime.strptime(s, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
    except (TypeError, ValueError):
        return None


def saude(agora=None):
    """Situação para a tela e para a faixa "pendente" do menu. Não configurado
    NÃO é atraso: é outra situação, e a tela diz qual."""
    agora = agora or datetime.now()
    est = _ler_estado()
    partes = {}
    for p in SITUACOES:
        e = dict(est.get(p, {}))
        e["tentativa_fmt"] = _fmt(e.get("tentativa"))
        e["ultimo_ok_fmt"] = _fmt(e.get("ultimo_ok"))
        partes[p] = e
    out = {"configurado": erp_sql.configurado(), "config": erp_sql.configuracao(),
           "intervalo_min": INTERVALO_MIN, "hora_vendas": HORA_VENDAS,
           "vendas_lojas": " e ".join(str(n) for n in VENDAS_LOJAS), "vendas_desde": VENDAS_DESDE,
           "compras_meses": COMPRAS_MESES, "cupons_desde": _cupons_desde(),
           "partes": partes, "atrasado": False, "motivo_atraso": ""}
    if not out["configurado"]:
        out["motivo"] = _motivo_nao_configurado()
        return out
    motivos = []
    cat = partes["catalogo"]
    idade = _idade_min(cat.get("ultimo_ok"), agora)
    if cat.get("tentativa") and cat.get("ok") is False:
        motivos.append("a última leitura do catálogo falhou")
    elif idade is not None and idade > ATRASO_CATALOGO_MIN:
        motivos.append(f"catálogo sem atualizar desde {cat['ultimo_ok_fmt']}")
    ven = partes["vendas"]
    idade_v = _idade_min(ven.get("ultimo_ok"), agora)
    if ven.get("tentativa") and ven.get("ok") is False:
        motivos.append("a última leitura das vendas falhou")
    elif idade_v is not None and idade_v > ATRASO_VENDAS_H * 60:
        motivos.append(f"vendas sem atualizar desde {ven['ultimo_ok_fmt']}")
    out["atrasado"] = bool(motivos)
    out["motivo_atraso"] = "; ".join(motivos)
    return out


# ── Agendador ─────────────────────────────────────────────────────────────────
_agendador_iniciado = False


def _vendas_devidas(agora):
    v = _ler_estado().get("vendas", {})
    ultimo = (v.get("ultimo_ok") or "")[:10]
    if not ultimo:
        return True
    return ultimo != agora.strftime("%Y-%m-%d") and agora.hour >= HORA_VENDAS


def rodada(agora=None):
    """Uma volta do agendador: catálogo, cupons que faltam e notas para
    Débitos sempre (nota fechada agora aparece em meia hora); vendas,
    fornecedores e compras 1x/dia."""
    agora = agora or datetime.now()
    partes = ["catalogo", "cupons", "notas_debitos"]
    if _vendas_devidas(agora):
        partes += ["vendas", "fornecedores", "compras"]
    return sincronizar(partes, usuario="sincronização")


def iniciar_agendador(delay_inicial=20):
    """Thread daemon, idempotente. Sem configuração, cada volta só pula — e
    passa a sincronizar sozinha quando a senha for posta, sem reiniciar."""
    global _agendador_iniciado
    if _agendador_iniciado:
        return
    _agendador_iniciado = True

    def _loop():
        time.sleep(delay_inicial)
        while True:
            try:
                if erp_sql.configurado():
                    r = rodada()
                    print(f"[erp_sync] {'ok' if r.get('ok') else 'falha'} "
                          f"{datetime.now():%d/%m %H:%M}")
            except Exception as e:  # noqa: BLE001
                print(f"[erp_sync] falha no agendador: {e}")
            time.sleep(INTERVALO_MIN * 60)

    threading.Thread(target=_loop, name="erp-sync", daemon=True).start()
