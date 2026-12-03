> Seção 27 do CLAUDE.md.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 27. Cotação de compra (`/cotacao`)

Pedido do usuário (03/12/2026). Como a loja cota: monta-se uma **lista** de
produtos a negociar e os vendedores se reúnem (presencialmente ou por chamada)
com o comprador para disputar quem dá o menor preço ou o melhor negócio —
preço + bonificação ou benefício. É um **leilão reverso ao vivo**.

Decisões do usuário:
- **Só o comprador digita** as ofertas (a tela pode ficar projetada; outro
  aparelho com a página aberta se atualiza a cada 10 s enquanto a cotação
  está aberta). Vendedor não acessa o sistema — ele só existe na rede da loja.
- **Um vencedor por item** (a quantidade não se divide).
- **Bonificação/verba acordada vai para Débitos** por um botão no fechamento.

Segue o modelo da seção 1: registra a negociação; o pedido é lançado no RADGe
e aqui só se marca "pedido lançado no ERP nº ___". Nada de sugestão de compra
nem estoque.

### Arquivos
`scripts/cotacao.py` (lógica, `dados/cotacao.db`) + `cotacao_routes.py`
(Blueprint, endpoints JSON `painel_*`) + `templates/cotacao/index.html` (lista
de cotações) e `cotacao.html` (a tela da reunião, montada no cliente a partir
de `GET /cotacao/painel/<id>/estado`). Card "Cotação de compra" no setor
Cadastro. Testes em `tests/test_cotacao.py`.

### Modelo (`dados/cotacao.db`)
- `cotacoes` — nº sequencial, nome, data da reunião, `aberta | fechada |
  cancelada`.
- `itens` — produto do catálogo (bipado, colado em lista ou buscado pelo nome
  — `catalogo.buscar_por_nome`), ou só pelo nome (fora do catálogo, sem
  referência). `quantidade` de referência e **unidade negociada** (`unidade` +
  `embalagem` = unidades por caixa/fardo). Produto repetido é recusado.
- `participantes` — fornecedor do cadastro central (seletor buscar-ou-cadastrar)
  + vendedor, prazo de pagamento (texto), **verba** do negócio todo (R$ + para
  que é). O `cod_for` (nº no RADGe) casa o histórico de compras.
- `ofertas` — cada lance. **Lance novo do mesmo fornecedor no mesmo item
  substitui o anterior**, que fica guardado (`substituida_em`) — a tela mostra
  "2 lances" e a sequência. Se o lance substituído era o vencedor, o novo
  herda. Retirar = soft-delete e desfaz a decisão do item.
- ISO, soft-delete, `auditoria`, `busy_timeout` (seção 6).

### A conta (`custo_efetivo`, por unidade negociada)
```
preço × compra / (compra + ganha)        bonificação na nota (10 + 1)
− bonificação à parte (R$) / quantidade  só se o item tem quantidade
```
Prazo de pagamento e benefício sem valor (ponta de gôndola, troca) **não
entram na conta** — o sistema não inventa taxa de juros nem preço de
exposição; aparecem escritos ao lado. Menor custo efetivo = "melhor" (borda
verde); empate → quem ofereceu primeiro.

### Referências ao lado de cada item
- **Último preço pago** e **menor do período** (com fornecedor e data), do
  histórico de compras do ERP (`compras.db`, abaixo), convertidos pela
  embalagem. Cada oferta mostra a diferença em % para o último pago.
- Na célula vazia de um fornecedor: **o último preço que ELE vendeu** esse
  produto à loja (pelo `cod_for`) — argumento de negociação.
- Custo do cadastro (quando não há compra no período) e **venda média por
  mês** (média dos últimos 3 meses fechados do `vendas.db`, pelo código
  interno), na unidade negociada.

### Item a item (visão padrão da reunião)
Pedido do usuário (03/12/2026): a cotação mostra **item a item, na ordem da
lista**, o histórico de cada um. Botões Anterior/Próximo, setas ← → do teclado,
seletor para pular e `?item=N` na URL. A visão escolhida (item a item × mapa)
e o item atual ficam no `localStorage` do aparelho. Para cada item
(`historico_item`, pura):
- **"De quem compramos e por quanto"** (primeiro bloco, sempre visível;
  pedido do usuário, 03/12/2026): uma linha por fornecedor com a data da
  última compra, o último valor, o menor valor e o nº de compras
  (`fornecedores_do_item`, que junta o espelho de 13 meses com as últimas
  compras de todo o histórico; quem só vendeu antes disso sai marcado "há mais
  de um ano"). Marca "na disputa" quem está na cotação e mostra o que cada um
  bonificou. O "já vendeu à loja" dos lances usa a mesma fonte.
- **Compras dos últimos M meses** (`meses_compra`, padrão 6): data, empresa,
  NF, quantidade e custo na unidade negociada (e por unidade), até 10 linhas.
  Bonificação e linha "fora da curva" aparecem apagadas e não entram na faixa
  paga (menor–maior) nem na lista de empresas.
- **Sem compra na janela → aviso** com a **última entrada no ERP**
  (`catalogo.ultima_entrada`) e a tabela **"Últimas compras registradas"**:
  as 5 compras mais recentes do produto em TODO o histórico do ERP (data,
  fornecedor, NF, quantidade, custo), da tabela `ultimas` do `compras.db`.
  Pedido do usuário (03/12/2026): o produto sem compra recente tem de mostrar
  de quem e por quanto foi comprado.
- **Vendas dos últimos N meses** (`meses_venda`, padrão 6), mês a mês
  (`vendas_mensais`), com o mês corrente marcado "até hoje" e mês fora do
  `vendas.db` como "sem dado" (sem dado não é zero). Média dos meses fechados
  em unidades e na unidade negociada.
- Sem compra ou sem venda na janela → **últimas vendas registradas** (os 3
  meses mais recentes com venda, em qualquer época do banco).
- Embaixo, os lances do item com "Lançar/Alterar" e "Escolher vencedor".
A janela é **por cotação** (`cotacoes.meses_venda`/`meses_compra`,
`configurar`, `POST /cotacao/painel/<id>/janela`), muda em qualquer situação
(é só exibição). O mapa continua com as referências de sempre (último e menor
dos ~13 meses do espelho).

### Decisão e fechamento
- Vencedor por item: escolher outro que não o de menor custo **exige motivo**
  (fica no resumo e no Excel). "Não comprar" também é decisão. Botão "Escolher
  o menor custo nos itens sem decisão".
- **Fechar** exige todos os itens decididos; fechada, nada de lance/item/
  fornecedor muda. **Reabrir** é barrado se já há pedido marcado ou débito
  gerado.
- **Resumo por fornecedor** (só quem ganhou ao menos um item — a verba de quem
  não levou nada não conta): itens, total (preço × quantidade; item sem
  quantidade fica fora do total), **a receber** = bonificação à parte dos
  itens ganhos + verba, e o **texto para o WhatsApp** ("Copiar resumo").
- **Pedido no ERP**: nº do pedido por fornecedor (marcar/desmarcar).
- **Mandar para Débitos**: cria UM débito tipo **`acordo`** ("Acordo
  comercial") no fornecedor, com o valor a receber, período = mês da reunião,
  vendedor do participante e o detalhe na observação
  (`debitos.adicionar_debito_acordo`). Exige CNPJ no cadastro de fornecedores
  (débitos é por CNPJ) e garante a linha em `empresas` (invariante da seção
  14). Se o débito for excluído em Débitos, pode gerar de novo.
- O débito `acordo` é guardado como a rebaixa (descrição em `produto`, 1 ×
  valor): a edição e o relatório do fechamento tratam igual; muda o rótulo.

### Excel (`GET /cotacao/<id>/excel`)
Aba "Mapa" (item × fornecedor em custo efetivo, menor em verde, comentário com
preço/bonificação/benefício, vencedor e motivo) e aba "Por fornecedor" (os
itens ganhos, verba, pedido).

### Histórico de compras do ERP (`scripts/compras.py`, `dados/compras.db`)
Espelho das notas de entrada, parte **"compras"** do `erp_sync` (1×/dia junto
das vendas; botão na tela `/sistema/erp`). `Entradas` + `ItensEntrada` dos
últimos `ERP_COMPRAS_MESES` (13) meses, das lojas de `ERP_VENDAS_LOJAS`:
- só `CodTipoNF` de **compra** (1102, 2102, 1403, 2403) e de **bonificação**
  (1910, 2910); devolução (5xxx), transferência e tipos internos fora; nota
  cancelada fora; `Entrada <= hoje` corta data digitada errada (há "2048");
- custo por unidade = `(ValorTotal + ValorIPI + ValorICMSST) / (QtdCx ×
  QtdEmbalag)` — `ValorCaixa / QtdEmbalag` bate com o custo do cadastro
  (135/12 = 11,25). O `CustoLiquido` do ERP vem vazio nas notas recentes;
- bonificação não é preço: não entra em último/menor, só em `bonificado_un`;
- **embalagem trocada na nota**: há notas com a caixa lançada como 1 unidade
  (6 un a R$ 125 de um item de R$ 5/un). Último e menor **ignoram** o custo
  mais de 3× acima/abaixo da mediana do produto (`FORA_DA_CURVA`); a linha
  fica no banco e conta em `fora_da_curva`. No ERP real (03/12/2026): 772
  linhas em 293 de 13.341 produtos. Hortifrúti sazonal (R$ 1,35 com mediana
  R$ 3,60) continua valendo. No mesmo dia, vale a linha de maior quantidade;
- foto inteira trocada numa transação; ERP vazio mantém a anterior. ~45 mil
  linhas, < 1 s (03/12/2026). Backup guarda 2 cópias (é espelho).
- tabela **`ultimas`**: as `ULTIMAS_POR_PRODUTO` (5) compras mais recentes de
  cada produto em todo o histórico (`SQL_ULTIMAS_COMPRAS`, `ROW_NUMBER` por
  `CodProd`, só compra). No ERP real: 216 mil linhas, 92 mil produtos, desde
  2007; a parte "compras" inteira passou a levar ~16 s (1×/dia, às 4h).
  `ultimas_compras` marca `fora_da_curva` pela mediana do produto (com 3+
  valores).

### Dados que NÃO existem (conferido no ERP, 03/12/2026)
- Fornecedores do ERP sem e-mail (0 de 904; 603 com telefone) e
  `ContatosFornecedores` vazia — por isso o resumo sai como texto para WhatsApp.
- O módulo de cotação do próprio RADGe (`Cotacao`/`CotacaoItens`) foi usado
  2 vezes em 2024, sem preço preenchido. `ProdutosConcorrentes` (pesquisa de
  preço da concorrência) está vazia.
