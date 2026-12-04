> Seção 24 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 24. Leitura do banco do ERP (`/sistema/erp`)

Pedido do usuário (03/12/2026): parar de exportar relatório à mão e ler direto
do **SQL Server do RADGe**, só lendo, sem atrapalhar quem usa o ERP. Os bancos
locais continuam sendo a fonte de quem os consome — muda só quem os alimenta.

- **Servidor:** `192.168.0.252,51433`, banco `ServidorSQL`, SQL Server 2019,
  login `opcao_leitura` (só `db_datareader`: sem UPDATE nem CREATE, conferido
  com `HAS_PERMS_BY_NAME`). Config em `dados/erp_sql.json` (modelo em
  `dados/erp_sql.exemplo.json`) ou variáveis `ERP_SQL_SERVIDOR/_PORTA/_BANCO/
  _USUARIO/_SENHA` (vencem o arquivo; no serviço, `nssm set SistemaFerramentas
  AppEnvironmentExtra ...`). O arquivo **não vai** para o git nem para o
  backup. Sem senha = "não configurado": a tela explica, o resto segue.
- **`scripts/erp_sql.py`** — a única porta para o banco do ERP. Somente
  leitura em três camadas independentes: o login, `_validar` (só UM
  `SELECT`/`WITH`; recusa INSERT/UPDATE/DELETE/EXEC/INTO/`;`... fora de texto
  entre aspas) e `ApplicationIntent=ReadOnly`. Sessão com `READ UNCOMMITTED`
  (não segura trava sobre o caixa), `LOCK_TIMEOUT 5000`, `DEADLOCK_PRIORITY
  LOW`, `APP=SistemaFerramentas`. Uma leitura grande por vez (`_lock`).
  Driver escolhido sozinho (`DRIVERS`, do 18 ao "SQL Server" do Windows).
  **Nunca escreva no banco do ERP por aqui** — o sistema não é ERP (seção 1);
  o que grava no RADGe é o agente (seção 18), pela tela, com uma pessoa
  autorizando.
- **`scripts/erp_sync.py`** — o que vem de onde (conferido contra o TXT de
  30/10 e os PDFs):
  - **catálogo** ← `Produtos` + `ProdutosTabPreco` + `TabelaNCM` +
    `SubGrupo1/2/3` + `ProdutosCodFor` (fornecedor padrão), ~97 mil produtos
    em ~10 s. **Venda = `ProdutosTabPreco.PrecoVenda` da TABELA 1**
    (`CodTabela = 1`) — o preço de prateleira. Decisões do usuário
    (03/12/2026): "a tabela 1 é o preço correto", e a Coca Zero lata
    (7894900700015) é 4,49, não 4,00. **Não use o `ValorVendaCaixa`** dessa
    tabela: ele traz o desconto de ATACADO (4,00 = 4,49 − 0,49 da faixa em
    `ProdutosTabPrecoPromQtde`; dos 4.389 produtos em que ele é menor que o
    `PrecoVenda`, 4.311 têm faixa de atacado). Nem o `Produtos.ValorVendaCaixa`
    (o do TXT): fica desatualizado, produto novo aparece com 0. O `Promocao='S'`
    do ERP não quer dizer promoção (está em ~19 mil produtos, fim em 2099).
    O preço de atacado e a quantidade mínima vão em `extras`
    (`PrecoAtacado`, `AtacadoAPartirDe`, faixa da tabela 1). A tabela 2 não é
    usada.
    Custo = `Produtos.PrecoCustoAquisicao` (98% igual ao TXT), NCM via
    `CodNCM` (100%), grupos 95% (o resto mudou depois de 30/10).
    Barra2–4, UN, nomes dos grupos, CodFor e Descontinuado também em `extras`.
    Mesmas regras do TXT (`catalogo.substituir`): sem código/nome não entra,
    código repetido fica com quem tem preço, transação única, ERP vazio ou
    fora do ar **mantém** o catálogo anterior.
  - **vendas** ← `TBL_MYBI_VENDAS_ACRESCIMO_DESCONTO`, a tabela de **BI** do
    ERP (recalculada ~02:00; não é a do caixa — `ItensOrcamento`, 14 mi de
    linhas, fica intocada). Filtro **lojas 1 e 3** (`CodLoja IN (1, 3)`,
    `ERP_VENDAS_LOJAS`) e
    `TipoVenda = 'VENDA'`: é exatamente o que a Curva ABC soma (out/2026: 98%
    dos produtos iguais ao centavo; a diferença é venda lançada depois do PDF).
    Hoje só a LJ03 vende; a LJ01 fica no filtro pelos meses antigos (até
    jul/2026 a venda estava nela). A **LJ02 fica de fora** por decisão do
    usuário (03/12/2026; ~R$ 400 mil/mês até abril, nada desde junho) — os
    PDFs também não a somavam. Quantidade
    fracionada (kg) fica — o PDF arredondava. Código de barras =
    `Produtos.Barra1` (o mesmo do PDF em 7.935 de 7.936). Período do mês
    corrente = até o último dia com venda no BI (o ritmo dos vencidos conta
    por dia coberto). Classe ABC pela regra do RADGe, por QUANTIDADE de
    itens: 20% A, 30% B, 50% C (`FATIA_A/B`; out/2026: 7.929 de 7.931 iguais
    ao PDF — os "?" do PDF eram linhas ilegíveis). Mês sem venda no BI não
    vira mês vazio. Depois de
    gravar, recalcula os ativos da reclassificação.
  - **conferência da reclassificação**: depois de cada leitura boa do
    catálogo, `conferir_reclassificacao` manda para `falhou` os concluídos
    que o ERP não guardou (seção 10-B).
  - **nº do fornecedor** ← `Fornecedores.CodFor` pelo CNPJ (`CGC`): só
    preenche quem tem CNPJ e não tem número, só com UM cadastro no ERP com
    aquele CNPJ, e **nunca troca** um número já digitado. Em 03/12/2026 os 18
    fornecedores com CNPJ já tinham número e os 18 batiam com o ERP.
  - **compras** ← `Entradas` + `ItensEntrada` (notas de compra e de
    bonificação dos últimos 13 meses, lojas de `ERP_VENDAS_LOJAS`) →
    `dados/compras.db`, o preço pago por fornecedor que a cotação mostra,
    mais as 5 últimas compras de cada produto em todo o histórico (~16 s).
    Regras (tipos de nota, custo por unidade) na seção 27.
  - **notas para Débitos** ← `Entradas` tipo 3 e 1910/2910 **fechadas**
    (`FECHADO = 2`) com valor, desde a data de corte de Débitos, todas as
    lojas → fila `erp_notas` do `debitos.db` (`debitos_erp.py`). A cada volta
    do agendador (30 min), poucas centenas de linhas. Regras em
    `docs/modulos-e-rotas.md`, "Notas do ERP para conferir".
  - **cupons** ← `Orcamento` + `ItensOrcamento` (as tabelas do CAIXA, não o
    BI), por dia e pela `Data` (índice), para o painel de vendas →
    `dados/painel_vendas.db`. A cada volta, os dias que faltam (com a loja
    aberta, só 15 por volta); hoje, o próprio painel relê ao vivo. Regras na
    seção 28 (`docs/painel-vendas.md`).
- **Agendador** (thread daemon, `iniciar_agendador` no `app.py`): catálogo a
  cada `ERP_SYNC_MINUTOS` (30); vendas, fornecedores e compras 1x/dia depois das 4h
  (e na subida, se ainda não rodou no dia). Meses: corrente e anterior sempre;
  os mais antigos desde `ERP_VENDAS_DESDE` (2026-01) só se faltarem. Sem
  configuração cada volta só pula, e começa sozinha quando a senha aparece.
- **Situação** em `dados/erp_sync.json` (`saude()`): atrasado = última leitura
  falhou, catálogo > 3 rodadas sem atualizar ou vendas > 36 h. A faixa
  "pendente" do menu ganha "Dados do ERP atrasados" só nesse caso (como o
  backup). Não configurado não é atraso.
- **Tela `/sistema/erp`** (card "Dados do ERP" no setor Sistema): situação de
  cada parte, "Atualizar"/"Sincronizar agora" (qualquer usuário: só relê),
  meses de venda com a origem (tracejado = PDF), "Refazer todos pelo ERP"
  (**só admin**, `erp.painel_vendas_todas`: substitui os meses de PDF) e
  "Testar conexão". Endpoints `painel_*`, nunca `api_*`.
- **Testes** (`tests/test_erp_sync.py`): ERP de mentira que responde pelo texto
  do SQL; a trava `_validar` roda junto. `ambiente.py` aponta `erp_sql.CONFIG`
  e `erp_sync.ESTADO` para a pasta temporária, apaga as `ERP_SQL_*` do
  ambiente e desliga o agendador.
- **Para conferir com o ERP real**: `tests.ambiente.montar()` + um
  `erp_sql.json` com a senha dentro de `amb.dados` (o ambiente apaga a
  `ERP_SQL_SENHA` de propósito) + `erp_sync.sincronizar(...)`. Nunca contra
  `dados/`.
- **Consultas pesadas no ERP**: filtre por data (as tabelas de venda têm índice
  em `Data`), leia de BI quando houver, e nada de varrer `ItensOrcamento`/
  `NFEItens` em horário de loja.
