"""
scripts/protocolo_pdf.py
Renderizador do protocolo semanal em PDF, sobre a base comum dos relatórios
(`relatorio_pdf.py`). Burro de propósito: tudo vem de `protocolo.montar`.

A folha segue a planilha que se fazia à mão (uma linha por nota, as parcelas
logo abaixo, "Uso consumo" à parte) e termina com o recibo: quem entregou e
quem recebeu no financeiro.
"""
from scripts import marca
from scripts import relatorio_pdf as base
from scripts.relatorio_pdf import brl, esc

if base.DISPONIVEL:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, LongTable, Paragraph, Spacer, Table, TableStyle

# Grade em mm, somando 182 (A4 retrato, margem de 14 mm).
_COLS = [56, 21, 23, 11, 23, 19, 29]
_TITULOS = ["Empresa", "Nº da nota", "Valor da nota", "Parc.", "Valor parcela",
            "Vencimento", "Observação"]


def _cabecalho(est):
    alin = ["th", "th", "th_dir", "th_c", "th_dir", "th_dir", "th"]
    return [Paragraph(esc(t), est[a]) for t, a in zip(_TITULOS, alin)]


def _tabela(itens, est, f):
    """Uma linha por nota; as parcelas empilhadas na mesma célula (valor e
    vencimento lado a lado), para a nota nunca se separar das parcelas."""
    dados = [_cabecalho(est)]
    estilo = base.estilo_tabela(f, num_a_partir=2)
    estilo += [("ALIGN", (3, 0), (3, -1), "CENTER"), ("ALIGN", (6, 0), (6, -1), "LEFT")]
    for pos, it in enumerate(itens):
        empresa = esc(it["empresa"])
        if it["semana_anterior"]:
            empresa += f'<br/><font size="6.6" color="{base.MUTED}">entrada {esc(it["entrada_fmt"])}</font>'
        aviso = it["sem_parcela"] or it["soma_difere"]
        e_dir = est["td_dir_aviso"] if aviso else est["td_dir"]
        if it["parcelas"]:
            valores = "<br/>".join(brl(p["valor"]) for p in it["parcelas"])
            vencs = "<br/>".join(p["venc_fmt"] for p in it["parcelas"])
        else:
            valores = vencs = "--"
        dados.append([Paragraph(empresa, est["td"]), it["numero"], brl(it["valor"]),
                      it["parcelas_rotulo"], Paragraph(valores, e_dir), Paragraph(vencs, e_dir),
                      Paragraph(esc(it["obs"] or ""), est["td_sec"])])
        r = len(dados) - 1
        estilo.append(("LINEBELOW", (0, r), (-1, r), 0.4, colors.HexColor(base.LINHA)))
        if pos % 2 == 1:
            estilo.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor(base.ZEBRA)))
        if aviso:
            estilo.append(("TEXTCOLOR", (3, r), (3, r), colors.HexColor(base.AMBAR)))
    t = LongTable(dados, colWidths=[c * mm for c in _COLS], repeatRows=1)
    t.setStyle(TableStyle(estilo))
    return t


def _recibo(rel, est):
    """Quem entregou e quem recebeu: é o que faz a folha ser um protocolo."""
    linha = "_" * 34
    t = Table([
        [Paragraph("Entregue por", est["td_sec"]), "", Paragraph("Recebido no financeiro por", est["td_sec"])],
        [linha, "", linha],
        [Paragraph("Data: ____/____/________", est["td_sec"]), "",
         Paragraph("Data: ____/____/________", est["td_sec"])],
    ], colWidths=[84 * mm, 14 * mm, 84 * mm])
    t.setStyle(TableStyle([("TOPPADDING", (0, 1), (-1, 1), 9 * mm),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return KeepTogether([Spacer(1, 12 * mm), t])


def gerar_pdf(rel, destino):
    base.verificar()
    f = base.registrar_fontes()
    est = base.estilos(f)
    est["th_c"] = ParagraphStyle("th_c", parent=est["th"], alignment=TA_CENTER)
    est["td_dir"] = ParagraphStyle("td_dir", parent=est["td"], alignment=TA_RIGHT)
    est["td_dir_aviso"] = ParagraphStyle("td_dir_aviso", parent=est["td_dir"],
                                         textColor=colors.HexColor(base.AMBAR))
    r = rel["resumo"]

    sub = f"Data {rel['data_fmt']} · semana de {rel['semana_rotulo']}"
    if rel["situacao"] != "confirmado":
        sub += " · RASCUNHO (não confirmado)"
    carimbo = (f"{marca.assinatura()} · gerado em {rel['gerado_em']}"
               + (f" · confirmado por {rel['confirmado_por']} em {rel['confirmado_em']}"
                  if rel["situacao"] == "confirmado" else ""))
    story = base.cabecalho_documento("PROTOCOLO GERAL", sub, carimbo, est)
    story += [Spacer(1, 5 * mm), base.cartoes_kpi([
        (str(r["notas"]), "NOTAS", f"{r['bonificacoes']} bonificação(ões)", base.INK),
        (brl(r["total"]), "VALOR DAS NOTAS", "soma do valor total", base.NAVY),
        (brl(r["a_pagar"]), "A PAGAR", f"{r['parcelas']} parcela(s)", base.VERM),
        (str(r["anteriores"]), "DE SEMANAS ANTERIORES", "lançadas depois do protocolo", base.MUTED),
    ], est, altura=22 * mm), Spacer(1, 6 * mm)]

    for sec in rel["secoes"]:
        if not sec["itens"]:
            continue
        story += [base.barra_secao(f"{sec['titulo']} · {len(sec['itens'])} nota(s)", est),
                  Spacer(1, 2 * mm), _tabela(sec["itens"], est, f), Spacer(1, 5 * mm)]
    if not rel["itens"]:
        story.append(Paragraph("Nenhuma nota neste protocolo.", est["vazio"]))
    story.append(base.linha_total(
        [f"{r['notas']} nota(s)",
         f"Notas {brl(r['total'])}   ·   a pagar {brl(r['a_pagar'])}"], est))
    if r["avisos"]:
        story += [Spacer(1, 2 * mm), Paragraph(
            "Em âmbar: nota sem parcela lançada no ERP ou com parcelas que não somam o valor "
            "da nota — confira o boleto.", est["nota"])]
    story.append(_recibo(rel, est))
    return base.construir(destino, story, titulo=f"{rel['nome_arquivo']}",
                          rodape_esq=f"Protocolo geral · {rel['data_fmt']}",
                          gerado_em=rel["gerado_em"], assunto="Protocolo semanal de notas")
