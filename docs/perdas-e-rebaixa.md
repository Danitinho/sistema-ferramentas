> Seção 20 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 20. Perdas da loja (`/perdas`) e rebaixa de vencidos (`/vencidos/rebaixas`)

Pedido do usuário (03/11/2026), depois da revisão do sistema. Os dois seguem o
modelo da seção 1: **registrar aqui → marcar "lançado no ERP"**. Nenhum dos
dois mexe em estoque ou preço no RADGe.

### Perdas (`scripts/perdas.py` + `perdas_routes.py` + `templates/perdas/index.html`)
A quebra que NÃO é vencido: avaria, furto/desaparecido, consumo interno,
degustação, uso na produção, doação, outro (`MOTIVOS`). O vencido continua no
`/vencidos`. Persiste em `dados/perdas.db` (ISO, soft-delete, auditoria).
- **Bipou, preencheu**: com o código de barras, produto, custo, venda, código
  interno e departamento vêm do catálogo (`catalogo.consultar`, a regra dos
  zeros); o que a pessoa digitou vence. Fora do catálogo registra igual, sem
  departamento. Sem custo, a perda conta em quantidade mas não em R$ — e o
  painel diz quantas estão assim.
- Data não pode ser futura. Departamento gravado no registro (o do catálogo
  naquele dia).
- **ERP**: nasce `pendente`; "Marcar selecionadas como lançadas" exige a
  referência (nº da nota de perda / ajuste) e vale para várias de uma vez — o
  lançamento costuma ser uma nota só. Lançada não se exclui; desmarca antes.
  `GET /perdas/excel?mes=&lanc=pendente` = a lista para digitar no ERP (plana,
  autofiltro, total).
- **Painel do mês** (`painel`): total em R$ (custo), **perda em % da venda**
  (venda = `relatorios.total_geral` do mês no `vendas.db`), por motivo e por
  departamento. A venda por departamento liga `vendas.codigo` ao
  `catalogo.codigo_interno` (o código interno casa EXATO, inclusive os de
  balança como `6029`; não depende de código de barras). **Vencido baixado como
  `perda`** no `/vencidos` entra como mais um motivo (pela data da baixa), para
  o total ser a perda inteira; devolução (troca) não é perda e fica fora.
- Nenhum número de referência de mercado é mostrado — o sistema não inventa
  benchmark.

### Rebaixa (`scripts/vencidos_rebaixa.py`, tabela `rebaixas` no `vencidos.db`)
Fecha o ciclo da sobra estimada (`vencidos._riscos_para`):
- **Sugestões** = avisos ativos com risco médio/alto (sobra ≥ 20%), vencendo em
  1 dia ou mais, sem rebaixa em andamento; o que vence antes e o que mais sobra
  em R$ primeiro.
- **A sugestão é uma REGRA, escrita na tela** — não há dado de elasticidade e
  o sistema não finge prever: 30% (alto) / 15% (médio), +10 pontos faltando
  ≤ 7 dias, preço terminado em ,99 para baixo, **piso no custo** (a sugestão
  avisa quando o custo segurou o desconto; abaixo do custo só digitando).
- **Registrar** valida: preço abaixo da venda, fim antes do vencimento (padrão:
  véspera), um aviso só tem uma rebaixa em andamento. O preço também vai para
  `avisos.valor_promocional` (o campo que a tela e o relatório já mostram).
- Estados gravados: `a_lancar` → `lancada` (com referência) | `cancelada`.
  **`encerrada` é derivado**: aviso resolvido (virou vencido) ou fim passou.
  Cancelar limpa o `valor_promocional` se ainda for o da rebaixa; se já estava
  lançada, a mensagem manda voltar o preço no ERP.
- Encerrada com aviso resolvido mostra o resultado: N de M unidades venceram.
