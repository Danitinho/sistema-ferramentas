> Seção 28 do CLAUDE.md.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 28. Painel de vendas (`/painel-vendas`, só admin)

Pedido do usuário (04/12/2026): um painel do dia que se atualiza em tempo
real, com vendas, produtos que mais vendem, quantidade, estatísticas e
gráficos comparando com períodos anteriores; o histórico desde jan/2026
carregado e crescendo sozinho. Mockup aprovado:
https://claude.ai/artifact/7xmQ8SFCg2JbYPRZX5X1xR

Decisões do usuário:
- **Admin e usuário "só painel"** (mostra faturamento, margem e venda por
  operador): o módulo inteiro está em `PREFIXOS_PAINEL` (`auth_routes`,
  exige `perm.painel`), e o card do menu só aparece com `perm.admin`. O
  usuário comum não vê. O papel `painel` (04/12/2026) entra direto aqui e não
  sai — `docs/login-backup-vencidos.md`.
- **Mostra a margem** e o **nome do operador** (o do ERP).

Continua dentro do escopo (seção 1): só LÊ o ERP e mostra; não grava nada lá.

### De onde vem (conferido no ERP em 04/12/2026)
- **Não** da tabela de BI das vendas mensais (seção 24): ela não tem o número
  do cupom e só é refeita de madrugada. Vem das tabelas do caixa:
  `Orcamento` (um cupom por linha) + `ItensOrcamento` (pelo `NumOrc` +
  `CodLoja`). Ler um dia são duas consultas pela `Data` (índice
  `IX_OrcCabDataECFLoja`): ~800 cupons, ~4.300 itens, 14 ms no teste.
- **Venda** = `Fechado = 2` e `CodTipoVenda = 1`. Cancelado fica com
  `Fechado = 0` + `DataCupomCancelado`; `CodTipoVenda = 2` é devolução; cupom
  aberto (no meio da passagem) tem `Fechado = 0` sem cancelamento — tudo fora.
- **Valor** = `TotalOrc − Desconto` (desconto dado no fechamento). No item, o
  desconto do cupom é rateado pelo valor. Conferência: 02/12 = R$ 57.213,35,
  o BI ao centavo; novembro = R$ 1.470.787,40 contra R$ 1.470.780 do BI.
- **Custo** = `Quantidade × ValorCustoCC`, o mesmo custo do BI do ERP
  (`PrecoCusto`): 02/12 = R$ 32.757,94 contra 32.757,89. **Margem bruta** =
  (venda − custo) / venda, ANTES dos impostos da venda (o `MLIQUIDA` do ERP
  ainda desconta PIS/COFINS, que não vêm no item). Item sem custo no ERP
  (~1%) fica fora da margem dos dois lados.
- **Operador** = `Funcionarios.NomeFuncionario` pelo `CodFunc` do cupom. O
  `ECF`/`IDCaixa` não diz o caixa físico (o `IDCaixa` é a abertura de caixa
  do operador), por isso a tabela é por operador.
- Lojas de `erp_sync.VENDAS_LOJAS` (1 e 3).

### Persistência (`dados/painel_vendas.db`, espelho do ERP)
- `cupons` (loja, num_orc, data, hora, operador, itens, total);
- `produtos_hora` (data, **hora**, cod, quantidade, valor, custo,
  valor_custo), `WITHOUT ROWID`, sem o nome — o nome vem do catálogo, e
  `nomes` guarda o do cupom para quem saiu do catálogo;
- `dias` (data, lido_em, completo).
Cada dia é trocado inteiro numa transação (`gravar_dia`). ~7 MB por mês
(~80 MB/ano); backup com retenção 2, como `catalogo.db` e `compras.db`.

**Por que por HORA:** a comparação é sempre "até o mesmo horário". Na
primeira versão o produto era por dia, e a referência era escalada pela fração
do dia vendida até a hora — carne e pão (que vendem de manhã) apareciam
"em alta" com +500% toda manhã. Com a hora, o período de comparação soma as
horas cheias antes do corte e a hora em andamento pela fração dos minutos.

### Carga
- **Histórico**: parte `cupons` do `erp_sync` (aparece em `/sistema/erp`),
  em toda volta do agendador (30 min). Lê os dias de `PAINEL_VENDAS_DESDE`
  (2026-01-01) até ontem que ainda não foram lidos DEPOIS de terminar, os mais
  recentes primeiro. Fora do horário da loja (21h–6h) lê todos; com a loja
  aberta, `DIAS_POR_RODADA` (15) por volta, com pausa entre os dias. ~0,4 s
  por dia → o ano inteiro em ~2 min de madrugada.
- **Hoje ao vivo**: `atualizar_hoje()`, chamado pela própria API quando o
  período inclui hoje. Relê o dia do ERP se passou `INTERVALO_S` (60 s) — UMA
  leitura por processo, não importa quantas telas abertas; ninguém com o
  painel aberto = nenhuma leitura. A tela espera até 8 s (o `erp_sql` faz uma
  leitura por vez; se o catálogo estiver sendo lido, segue com a anterior). O
  dia de hoje fica `completo = 0` e é relido inteiro na primeira volta depois
  da meia-noite.
- A tela consulta a API a cada 30 s com `intervaloVisivel`.

### A tela
Filtros: período (hoje, ontem, 7 dias, este mês, datas) e "comparar com":
- um dia: **média de 4 [mesmo dia da semana]** (padrão), o mesmo dia da semana
  passada, o mesmo dia do mês passado;
- vários dias: período anterior de mesma duração (padrão), mesmo período do
  mês passado.
Comparação que cai em dia fora do histórico é descartada (a tela diz quantas
valeram). Período que inclui hoje compara tudo **até o mesmo horário**.

Blocos (tudo calculado em `painel()`, a tela só desenha): resumo (vendido,
cupons, ticket, itens/cupom, margem em p.p., projeção do dia = vendido ×
dia inteiro da comparação / comparação até agora); acumulado em baldes de
15 min com projeção (por dia, em períodos de vários dias); mês até hoje com
projeção (= no ritmo do mês anterior até o mesmo dia); vendas por hora; mapa
dia × hora e média por dia da semana (8 semanas até ontem); últimos 30 dias;
meses; ticket e itens por mês; produtos (top por valor e por quantidade,
variação, margem, 14 dias); em alta / maiores quedas (só produto cuja
comparação passa de `ALTA_MIN_REF_DIA` = R$ 30 por dia — senão a peça de moto
vendida uma vez no mês aparecia com +6.000%); departamentos (o de HOJE no
catálogo, extras "Departamento"); faixas de valor do cupom; operadores
("Vendendo" = cupom nos últimos 20 min); últimos cupons.

### Testes (`tests/test_painel_vendas.py`)
ERP de mentira pelo texto do SQL (com a trava `_validar` valendo): conversões
(TotalOrc − Desconto, hora, operador sem nome), carga do que falta com limite
e mais recentes primeiro, dia regravado inteiro, hoje incompleto e o
intervalo de 60 s, a parte `cupons` no `erp_sync`; a conta do painel numa
sexta às 15:00 contra 4 sextas (até o mesmo horário, projeção, margem sem os
itens sem custo, referência do produto por hora e pela fração da hora em
andamento, operador vendendo/parado), comparação fora do histórico, todos os
períodos, e só-admin (página, API e card do menu).
