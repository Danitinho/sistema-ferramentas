# -*- coding: utf-8 -*-
"""
agente/geral.py
Agente GERAL do ERP: programa sem tela na máquina de quem usa o RADGe. Executa
PEDIDOS avulsos feitos pelo sistema (painel /agente, e depois outros módulos),
um de cada vez, e devolve o resultado.

Diferente do agente da reclassificação (lote de milhares de produtos), aqui
cada pedido é uma tarefa curta com uma pessoa esperando o resultado na tela.

Uso (na máquina):
    python -m agente.geral                 (lê agente/config.json)
    python -m agente.geral outro.json

config.json: nada a preencher. Sem token, o agente pede acesso sozinho e
espera o admin aprovar em /agente (ver agente/pareamento.py); o token da
MÁQUINA fica gravado em `token_maquina` e serve também à reclassificação.

Capacidades (o agente declara no /api/status; o servidor só entrega o que ele
declarou):
  nf.abrir_ultima {tipo, fornecedor}  abre no ERP a nota ABERTA mais recente
                                      daquele fornecedor e tipo de entrada
  nf.abrir_perda {dcpoa}              o mesmo, filtrando só pelo DCPOA
                                      ("%perda%vencidos"): a nota de perda
                                      de vencidos da loja
  nf.incluir_itens {itens, nota}      inclui produtos na nota carregada
  nf.criar_nota {tipo, fornecedor,    cria a nota interna (vencido do
    meses, dcpoa?, simular}           fornecedor ou perda da loja) se nao
                                      houver uma aberta no periodo

Para interromper um pedido no meio, SEGURE ESC por um segundo.
"""
import json
import os
import socket
import sys
import threading
import time

from agente import erp as erp_base
from agente import entradas
from agente import pareamento
from agente.entradas import DriverEntradas, _data, _int
from agente.servidor import Cliente, ErroServidor, TokenInvalido
from agente.tecla_esc import esc_segurado

VERSAO = "1.7"
PASTA = os.path.dirname(os.path.abspath(__file__))


class Interrompido(Exception):
    """ESC segurado na máquina no meio de um pedido."""


class ErroPedido(Exception):
    """O pedido não pôde ser feito; a mensagem vai para quem pediu."""


# Prefixo do erro de um pedido que grava e falhou ANTES de tocar em qualquer
# dado do ERP. Contrato com scripts/vencidos_notas.py: com ele, os itens voltam
# à fila; sem ele, ficam "conferir no ERP".
NADA_GRAVADO = "nada gravado:"


# ── capacidades ──────────────────────────────────────────────────────────────
BUSCA_PERDA = "%perda%vencidos%"   # a nota nova leva "perda vencidos MM/AAAA"


def nf_abrir_perda(ag, params):
    """A nota de perda de vencidos é da LOJA, sem fornecedor nem tipo: acha-se
    pelo DCPOA. Daí em diante é a mesma varredura da nota do fornecedor."""
    return nf_abrir_ultima(ag, {"dcpoa": str(params.get("dcpoa") or BUSCA_PERDA)})


def nf_abrir_ultima(ag, params):
    """Abre a nota ABERTA mais recente (pela data de entrada) do fornecedor —
    ou, com `dcpoa`, a que casa com aquele texto no DCPOA.

    Passos: tela certa -> Limpar (conferido) -> filtro (tipo + fornecedor, ou
    só o DCPOA) -> busca -> grade -> varre as linhas (lendo cada registro) ->
    escolhe -> posiciona -> volta ao Form -> confere fornecedor e datas.
    """
    dcpoa = str(params.get("dcpoa") or "")
    tipo = "" if dcpoa else str(params.get("tipo") or "3")
    forn = "" if dcpoa else str(params.get("fornecedor") or "")
    if not dcpoa and not forn:
        raise ErroPedido("pedido sem fornecedor")
    drv = ag.driver()
    drv.conferir_tela()
    drv.limpar(obrigatorio=True)
    if dcpoa:
        drv.filtrar_texto("dcpoa", dcpoa)
        nome = ""                       # nota da loja: não há fornecedor a conferir
    else:
        nome = drv.filtrar(tipo, forn)
    caixa = drv.buscar()
    if caixa:
        ag.log(f"O ERP respondeu à busca: {caixa}")
    if "nenhum registro" in erp_base.normalizar(caixa):
        linhas = []                     # o próprio ERP disse que não há nota: nem abre a grade
    else:
        drv.abrir_grade()
        linhas = drv.varrer()
    abertas = [l for l in linhas if l["aberta"]]
    ag.log(f"{len(linhas)} nota(s) na lista, {len(abertas)} aberta(s).")
    base = {"tipo": tipo, "fornecedor": forn, "fornecedor_nome": nome,
            "total": len(linhas), "abertas": len(abertas), "linhas": linhas}
    if dcpoa:
        base["dcpoa"] = dcpoa
    if not abertas:
        drv.abrir_form()
        drv.limpar(obrigatorio=False)
        return {"encontrada": False, **base,
                "msg": (f"nenhuma nota aberta com DCPOA '{dcpoa}'" if dcpoa else
                        "nenhuma nota aberta desse tipo para esse fornecedor")}
    # mais recente = maior data de entrada; empate, o maior lançamento
    nota = max(abertas, key=lambda l: (_data(l["entrada"]), _int(l["lancamento"])))
    drv.ir_para(nota)
    drv.abrir_form()
    conf = drv.ler_campos(["fornecedor", "emissao", "entrada", "lancamento", "numero"])
    divergente = [k for k in ("emissao", "entrada", "lancamento", "numero")
                  if (conf.get(k) or "") != (nota.get(k) or "")]
    if nome and conf.get("fornecedor") and conf["fornecedor"] != nome:
        divergente.append("fornecedor")
    if divergente:
        raise ErroPedido(f"a nota aberta no Form não confere com a escolhida na grade "
                         f"({', '.join(divergente)}): tela {conf}, esperado {nota}")
    ag.log(f"Mais recente: nota {nota['numero']} (lancamento {nota['lancamento']}) "
           f"de {nota['entrada']} (linha {nota['i']}).")
    return {"encontrada": True, **base, "nota": nota,
            "conferencia": {k: conf.get(k) for k in ("fornecedor", "emissao", "entrada")}}


def nf_incluir_itens(ag, params):
    """Inclui itens (código de barras + quantidade em `qtd_caixa`) na nota
    ABERTA carregada na tela Entradas — ou, com `fornecedor`, na última nota
    aberta dele, que é aberta antes.

    Cada item: Incluir (se preciso) -> F9 -> código + Enter -> confere o
    produto da linha -> quantidade (relida) -> Gravar, ou Cancelar se for
    simulação. Item que falha é cancelado e o próximo segue. No fim, sai do
    modo de inclusão sempre.

    Travas: pedido sem `autorizado_por` não roda (o servidor já exige; aqui é a
    segunda chave); `forcar_simulacao` no config.json da máquina vence o
    pedido; nota fechada é recusada antes do Incluir.
    """
    # Tudo até a lista começar é conferência: nada foi digitado no ERP. O erro
    # sai com o prefixo NADA_GRAVADO, e quem pediu (o /vencidos) sabe que pode
    # devolver os itens à fila em vez de mandar alguém conferir a nota.
    try:
        pedido = ag.pedido_atual or {}
        if not pedido.get("autorizado_por"):
            raise ErroPedido("pedido de gravação sem autorização de uma pessoa")
        itens = params.get("itens") or []
        if not itens:
            raise ErroPedido("pedido sem itens")
        simular = bool(params.get("simular")) or ag.forcar_simulacao
        if params.get("fornecedor"):
            aberta = nf_abrir_ultima(ag, params)
            if not aberta.get("encontrada"):
                raise ErroPedido(f"fornecedor {params['fornecedor']}: {aberta.get('msg')}")
        drv = ag.driver()
        drv.conferir_tela()
        nota = drv.nota_atual()
        if not (nota["numero"] or nota["lancamento"]):
            raise ErroPedido("não há nota carregada na tela Entradas: abra a nota antes")
        if not nota["aberta"]:
            raise ErroPedido(f"a nota {nota['numero'] or nota['lancamento']} está FECHADA; "
                             "o ERP não aceita item em nota fechada")
        alvo = str(params.get("nota") or "")
        if alvo and _int(alvo) not in (_int(nota["numero"]), _int(nota["lancamento"])):
            raise ErroPedido(f"a nota na tela é {nota['numero']} (lançamento "
                             f"{nota['lancamento']}), não a {alvo} pedida")
    except (ErroPedido, erp_base.ErroERP) as e:
        raise ErroPedido(f"{NADA_GRAVADO} {e}")
    ag.log(f"Nota {nota['numero'] or nota['lancamento']} ({nota['fornecedor']}) — "
           f"{len(itens)} item(ns)" + (", em SIMULACAO." if simular else "."))
    res = {"nota": nota, "simulado": simular, "total": len(itens), "gravados": 0,
           "simulados": 0, "pulados": 0, "falhados": 0, "itens": [],
           "interrompido": "", "apos_cancelar": None}
    try:
        for n, it in enumerate(itens, 1):
            ag._checar_interrupcao()
            cb, qtd = str(it.get("codigo")), float(it.get("qtd"))
            esperado = it.get("esperado") or {}
            linha = {"codigo": cb, "qtd": qtd}
            res["itens"].append(linha)
            ag.log(f"Item {n}/{len(itens)}: codigo {cb}, qtd {entradas.fmt_qtd(qtd)}.")
            # fase: só uma falha DEPOIS de clicar em Gravar deixa dúvida sobre o
            # que entrou na nota; antes disso o item certamente não foi gravado
            fase = "incluir"
            try:
                drv.entrar_inclusao()
                fase = "buscar"
                antes = drv.ler_linha_item()
                drv.buscar_produto(cb)
                prod = drv.ler_linha_item()
                # o rótulo da descrição no RADGe não expõe o texto (sai vazio):
                # a descrição mostrada é a do catálogo, conferida pelo código
                linha.update(produto=prod["descricao"] or esperado.get("descricao", ""),
                             codigo_erp=prod["codigo"])
                if not prod["codigo"]:
                    raise entradas.ErroItem("a busca fechou e a linha ficou sem produto")
                if esperado.get("codigo"):
                    if not entradas.mesmo_codigo(prod["codigo"], esperado["codigo"]):
                        raise entradas.ErroItem(
                            f"a linha ficou com outro produto (codigo '{prod['codigo']}', "
                            f"'{prod['descricao']}'); o catálogo espera '{esperado['codigo']}' "
                            f"'{esperado.get('descricao', '')}'")
                    linha["detalhe"] = ""
                else:
                    # sem catálogo: só vale se a linha estava vazia e mudou
                    if antes["codigo"] and entradas.mesmo_codigo(antes["codigo"], prod["codigo"]):
                        raise entradas.ErroItem(
                            f"a linha já tinha o produto '{prod['codigo']}' antes da busca; "
                            "sem o catálogo não dá para saber se a busca pegou")
                    linha["detalhe"] = "sem conferência pelo catálogo"
                drv.escrever_qtd(qtd)
                ag._checar_interrupcao()     # última chance de o ESC impedir a gravação
                if simular:
                    drv.cancelar_item()
                    linha["situacao"] = "simulado"
                    res["simulados"] += 1
                    ag.log("  -> simulado (cancelado, nada gravado)")
                else:
                    fase = "gravar"
                    linha["apos_gravar"] = drv.gravar_item()
                    linha["situacao"] = "gravado"
                    res["gravados"] += 1
                    ag.log("  -> gravado")
            except entradas.ItemPulado as e:
                # não cadastrado: a caixa já levou Não; registra e segue
                linha.update(situacao="pulado", detalhe=str(e))
                res["pulados"] += 1
                ag.log(f"  -> ERRO, produto nao cadastrado, pulado: {e}")
                drv.cancelar_item()
            except entradas.ErroTela as e:
                # estado do ERP incerto: para a lista aqui, mas devolve o que
                # já foi feito — perder a conta dos gravados seria pior
                linha.update(situacao="falhou", detalhe=f"parei aqui: {e}")
                res["falhados"] += 1
                res["interrompido"] = f"ERP em estado incerto: {e}"
                ag.log(f"  -> PAREI: {e}")
                break
            except entradas.ErroItem as e:
                linha.update(situacao="falhou", detalhe=str(e))
                res["falhados"] += 1
                ag.log(f"  -> falhou: {e}")
                drv.cancelar_item()
            except erp_base.ErroERP as e:
                # campo não achado, ERP sumiu... O ERP não está num estado em que
                # dê para seguir a lista. Para aqui, mas com o resultado parcial:
                # sem ele, TODO item do pedido viraria "conferir no ERP".
                if fase == "gravar":
                    linha.update(situacao="falhou", detalhe=f"parei aqui: {e}")
                else:
                    linha.update(situacao="falhou", detalhe=f"não gravado ({fase}): {e}")
                res["falhados"] += 1
                res["interrompido"] = f"erro do ERP: {e}"
                ag.log(f"  -> PAREI ({fase}): {e}")
                break
    except Interrompido as e:
        res["interrompido"] = str(e)
        ag.log(f"Interrompido: {e}")
    finally:
        # fim da lista: SEMPRE o Cancelar do formulário, para sair do modo de
        # inclusão (pedido do usuário) — e dizer a verdade se não saiu
        try:
            res["apos_cancelar"] = drv.cancelar_item()
            if res["apos_cancelar"]["cancelado"]:
                ag.log("Fora do modo de inclusao.")
            else:
                ag.log("ATENCAO: cliquei em Cancelar e o ERP continua em modo de inclusao; "
                       "clique em Canc na tela.")
        except Exception as e:
            res["apos_cancelar"] = {"cancelado": False, "caixa": f"erro: {e}"}
            ag.log(f"ATENCAO: nao consegui sair do modo de inclusao ({e}); confira o ERP.")
    return res


def _mes_da(data_br):
    d = _data(data_br)
    return d.strftime("%Y-%m") if d.year > 1 else ""


def nf_criar_nota(ag, params):
    """Cria na tela Entradas uma nota interna (tipo 3) — de vencido do
    fornecedor ou, com `dcpoa`, a de perda de vencidos da loja — e a deixa
    carregada. Devolve o mesmo formato do nf.abrir_ultima, com `criada`.

    Antes de criar, PROCURA: se já há nota aberta com entrada num dos `meses`
    (o mês corrente e o anterior), devolve essa e não cria nada. É o que
    impede duas notas quando um pedido cai depois do Salvar e é repetido.

    Passos: Limpar -> Incluir (da nota) -> Tipo NF + Enter (a caixa do CFOP
    leva OK) -> Estoque Origem -> Fornecedor -> Modelo (setas, conferido
    "1B") -> Série -> [DCPOA] -> Salvar. Simulação = tudo igual e Cancelar no
    lugar do Salvar. Falha antes do Salvar cancela a inclusão: nada criado.
    """
    try:
        pedido = ag.pedido_atual or {}
        if not pedido.get("autorizado_por"):
            raise ErroPedido("pedido de gravação sem autorização de uma pessoa")
        tipo = str(params.get("tipo") or "3")
        forn = str(params.get("fornecedor") or "")
        if not forn:
            raise ErroPedido("pedido sem fornecedor")
        dcpoa = str(params.get("dcpoa") or "")
        busca = str(params.get("busca_dcpoa") or "")
        meses = set(params.get("meses") or [])
        simular = bool(params.get("simular")) or ag.forcar_simulacao
        achada = nf_abrir_ultima(ag, {"dcpoa": busca} if busca
                                 else {"tipo": tipo, "fornecedor": forn})
        if achada.get("encontrada") and (
                not meses or _mes_da(achada["nota"].get("entrada")) in meses):
            n = achada["nota"]
            ag.log(f"Ja existe nota aberta do periodo: {n['numero']} (lancamento "
                   f"{n['lancamento']}, entrada {n['entrada']}). Nao criei outra.")
            return {**achada, "criada": False, "ja_existia": True}
        drv = ag.driver()
        drv.limpar(obrigatorio=True)
        ag._checar_interrupcao()
        drv.incluir_nota()
    except (ErroPedido, erp_base.ErroERP) as e:
        raise ErroPedido(f"{NADA_GRAVADO} {e}")
    except Interrompido as e:
        raise ErroPedido(f"{NADA_GRAVADO} interrompido: {e}")

    ag.log(f"Criando nota tipo {tipo}, fornecedor {forn}"
           + (f", DCPOA '{dcpoa}'" if dcpoa else "") + (", em SIMULACAO." if simular else "."))
    preenchido = {}

    def desistir(motivo):
        """Sai da inclusão sem gravar e diz se conseguiu."""
        try:
            c = drv.cancelar_nota()
        except Exception as e:
            c = {"cancelado": False, "caixa": f"erro: {e}"}
        if c["cancelado"]:
            ag.log("Inclusao da nota cancelada; nada foi criado.")
            return f"{NADA_GRAVADO} {motivo}"
        ag.log("ATENCAO: a nota continua em edicao no ERP; clique em Cancelar na tela.")
        return (f"{NADA_GRAVADO} {motivo} — e a nota continua em edição no ERP: "
                "clique em Cancelar na tela Entradas")

    try:
        preenchido["tipo"] = drv.tipo_nf(tipo)
        ag._checar_interrupcao()
        preenchido["estoque"] = drv.escrever_campo("estoque_origem", "Estoque Origem",
                                                   str(params.get("estoque") or "1"))
        ag._checar_interrupcao()
        preenchido["fornecedor_nome"] = drv.fornecedor_nota(forn)
        ag._checar_interrupcao()
        preenchido["modelo"] = drv.modelo_nota(int(params.get("modelo_setas") or 9),
                                               str(params.get("modelo") or "1B"))
        ag._checar_interrupcao()
        preenchido["serie"] = drv.escrever_campo("serie", "Serie",
                                                 str(params.get("serie") or "1"))
        if dcpoa:
            drv.escrever_campo("dcpoa", "DCPOA", dcpoa, depois="{TAB}")
            preenchido["dcpoa"] = dcpoa
        ag._checar_interrupcao()       # última chance de o ESC impedir o Salvar
        if simular:
            msg = desistir("simulação: a nota foi preenchida e cancelada, nada foi criado")
            return {"encontrada": False, "criada": False, "simulado": True,
                    "tipo": tipo, "fornecedor": forn, "dcpoa": dcpoa,
                    "preenchido": preenchido, "msg": msg[len(NADA_GRAVADO):].strip()}
    except Interrompido as e:
        raise ErroPedido(desistir(f"interrompido: {e}"))
    except (ErroPedido, erp_base.ErroERP) as e:
        raise ErroPedido(desistir(str(e)))

    try:
        nota = drv.salvar_nota()
    except entradas.NotaRecusada as e:
        raise ErroPedido(desistir(f"o ERP não salvou a nota, ficou informação pendente: {e}"))
    except erp_base.ErroERP as e:
        # depois do clique em Salvar: não se sabe se a nota existe
        raise ErroPedido(f"cliquei em Salvar e não sei se a nota foi criada ({e}); "
                         "confira a tela Entradas antes de pedir de novo")
    if not (nota["numero"] or nota["lancamento"]):
        raise ErroPedido("salvei, mas a nota não mostra número nem lançamento; "
                         "confira a tela Entradas")
    if not nota["aberta"]:
        raise ErroPedido(f"a nota {nota['numero'] or nota['lancamento']} foi criada, mas "
                         "aparece FECHADA; confira a tela Entradas")
    conf = drv.ler_campos(["fornecedor", "emissao", "entrada"])
    nota_res = {"numero": nota["numero"], "lancamento": nota["lancamento"],
                "entrada": nota["entrada"] or conf.get("entrada") or "",
                "emissao": conf.get("emissao") or "", "valor": nota["valor"],
                "aberta": True, "i": -1}
    ag.log(f"Nota criada: {nota_res['numero']} (lancamento {nota_res['lancamento']}), "
           f"entrada {nota_res['entrada']}.")
    return {"encontrada": True, "criada": True, "tipo": tipo, "fornecedor": forn,
            "fornecedor_nome": preenchido.get("fornecedor_nome") or nota["fornecedor"],
            "dcpoa": dcpoa, "nota": nota_res, "preenchido": preenchido,
            "conferencia": {k: conf.get(k) for k in ("fornecedor", "emissao", "entrada")}}


CAPACIDADES = {
    "nf.abrir_ultima": nf_abrir_ultima,
    "nf.abrir_perda": nf_abrir_perda,
    "nf.incluir_itens": nf_incluir_itens,
    "nf.criar_nota": nf_criar_nota,
}


# ── o agente ─────────────────────────────────────────────────────────────────
class AgenteGeral:
    def __init__(self, cfg, fabrica_driver=None, esc=esc_segurado, capacidades=None):
        token = cfg.get("token_maquina") or cfg.get("token_geral") or cfg.get("token_agente")
        self.cli = Cliente(cfg["servidor_url"], token)
        self.maquina = socket.gethostname()
        self.fabrica_driver = fabrica_driver or (lambda mapa, log: DriverEntradas(mapa, log))
        self.capacidades = capacidades or CAPACIDADES
        self.esc = esc
        self.mapa_local = cfg.get("mapa_erp")
        # trava da máquina: com ela nada é gravado, diga o pedido o que disser
        self.forcar_simulacao = bool(cfg.get("forcar_simulacao"))
        # depois de cada pedido, o foco volta ao navegador com o sistema
        self.voltar_foco = cfg.get("voltar_foco_navegador", True) is not False
        self.marca_navegador = cfg.get("navegador_titulo") or erp_base.MARCA_TITULO
        self.pedido_atual = None
        self.cfg = {}
        self.estado, self.msg = "iniciando", ""
        self.encerrar = False
        self._esc_visto = False
        self._drv = None
        self._mapa_drv = None
        self._log = []
        self._lock = threading.Lock()

    def log(self, texto):
        texto = str(texto)
        try:
            print(time.strftime("%H:%M:%S"), texto, flush=True)
        except Exception:
            pass
        with self._lock:
            self._log.append(texto)

    def status(self, estado=None, msg=None):
        if estado is not None:
            self.estado = estado
        if msg is not None:
            self.msg = msg
        with self._lock:
            lote, self._log = self._log[:50], self._log[50:]
        try:
            cfg = self.cli.post("/agente/api/status", {
                "estado": self.estado, "msg": self.msg, "versao": VERSAO,
                "capacidades": sorted(self.capacidades), "maquina": self.maquina,
                "log": lote})
        except TokenInvalido:
            raise
        except ErroServidor as e:
            with self._lock:
                self._log[:0] = lote
            print("sem contato com o servidor:", e, flush=True)
            return None
        self.cfg = cfg
        return cfg

    def _mapa(self):
        m = self.cfg.get("mapa_erp") or self.mapa_local
        if isinstance(m, str):
            m = json.loads(m) if m.strip() else None
        return m

    def driver(self):
        """Driver da tela, (re)criado quando o mapa muda; conecta se preciso."""
        mapa = self._mapa()
        if not mapa:
            raise ErroPedido("sem mapa do ERP: cole o mapa no painel /agente")
        if self._drv is None or mapa != self._mapa_drv:
            if self._mapa_drv is not None:
                self.log("Mapa do ERP atualizado pelo painel.")
            self._drv = self.fabrica_driver(mapa, self.log)
            self._mapa_drv = mapa
        self._drv.checar = self._checar_interrupcao
        if not self._drv.viva():
            try:
                self.log(f"Conectado ao ERP: {self._drv.conectar()}")
            except erp_base.ErroERP:
                raise ErroPedido("não achei a janela do ERP; abra o RADGe nesta máquina")
        return self._drv

    def _vigiar_esc(self):
        while not self.encerrar:
            if self.esc():
                self._esc_visto = True
                time.sleep(1.5)
            time.sleep(0.05)

    def _checar_interrupcao(self):
        if self._esc_visto:
            raise Interrompido("ESC segurado na maquina")

    def rodar(self):
        self.log(f"Agente geral do ERP iniciado (v{VERSAO}). Quem manda e o painel.")
        threading.Thread(target=self._vigiar_esc, daemon=True).start()
        while not self.encerrar:
            try:
                cfg = self.status()
            except TokenInvalido as e:
                self.log(str(e))
                return
            if cfg is None:
                time.sleep(10)
                continue
            self._esc_visto = False         # ESC fora de pedido não tem o que parar
            if cfg.get("comando") != "ativo":
                if self.estado != "pausado":
                    self.status("pausado", "pausado no painel")
                time.sleep(3)
                continue
            try:
                r = self.cli.post("/agente/api/pegar", {"capacidades": sorted(self.capacidades)})
            except TokenInvalido as e:
                self.log(str(e))
                return
            except ErroServidor as e:
                self.log(f"Não consegui pedir trabalho: {e}")
                time.sleep(10)
                continue
            pedido = r.get("pedido")
            if not pedido:
                if self.estado != "ocioso":
                    self.status("ocioso", "aguardando pedido")
                time.sleep(float(cfg.get("pausa_s") or 2))
                continue
            self.executar(pedido)

    def executar(self, pedido):
        pid, tipo = pedido["id"], pedido["tipo"]
        self.log(f"Pedido #{pid}: {tipo} (de {pedido.get('criado_por') or '?'})")
        self.status("executando", f"pedido #{pid}: {tipo}")
        ok, resultado, erro = False, None, ""
        try:
            fn = self.capacidades.get(tipo)
            if fn is None:
                raise ErroPedido(f"esta máquina não sabe fazer '{tipo}'")
            self._esc_visto = False
            self.pedido_atual = pedido
            resultado = fn(self, pedido.get("params") or {})
            ok = True
        except Interrompido as e:
            erro = f"interrompido: {e}"
        except (ErroPedido, erp_base.ErroERP) as e:
            erro = str(e)
        except Exception as e:              # pywinauto/Win32: handle inválido etc.
            erro = f"erro inesperado: {e!r}"[:500]
            if self._drv is not None:
                self._drv.j.esquecer()
        if ok:
            self.log(f"Pedido #{pid} concluido.")
        else:
            self.log(f"Pedido #{pid} falhou: {erro}")
        # Terminou (bem ou mal): o foco volta ao navegador ANTES de entregar o
        # resultado, para a pessoa ver a resposta e poder falar/clicar de novo
        # sem caçar a janela (pedido do usuário, 08/10/2026).
        self._voltar_foco()
        for tentativa in range(3):
            try:
                self.cli.post("/agente/api/concluir",
                              {"id": pid, "ok": ok, "resultado": resultado, "erro": erro})
                break
            except TokenInvalido:
                raise
            except ErroServidor as e:
                self.log(f"Não consegui entregar o resultado do #{pid} ({e}); tentando de novo.")
                time.sleep(3)
        self.status("ocioso", "aguardando pedido")


    def _voltar_foco(self):
        if not self.voltar_foco:
            return
        titulo = erp_base.focar_navegador(self.marca_navegador)
        if titulo:
            self.log(f"Foco devolvido ao navegador: {titulo}")
        else:
            self.log("Nao achei a janela do navegador para devolver o foco.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    caminho = argv[0] if argv else os.path.join(PASTA, "config.json")
    try:
        token = pareamento.obter_token(caminho, programa=f"geral v{VERSAO}",
                                       extras=("token_agente",))
    except KeyboardInterrupt:
        print("Encerrado.")
        return 0
    if not token:
        return 2
    cfg = pareamento.carregar(caminho)
    cfg["token_maquina"] = token
    agente = AgenteGeral(cfg)
    try:
        agente.rodar()
    except KeyboardInterrupt:
        agente.encerrar = True
        try:
            agente.status("parado", "agente encerrado")
        except ErroServidor:
            pass
        print("Encerrado.")
    if agente.cli.recusado:
        pareamento.esquecer_token(caminho, ("token_agente",))
        print("Acesso revogado no servidor. Ao abrir o agente de novo, ele pede acesso outra vez.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
