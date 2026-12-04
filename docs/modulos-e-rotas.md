> Seção 5 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 5. Módulos e rotas

### Menu e setores simples (`app.py`)
- `GET /` → menu principal (`index.html`).
- `GET /cadastro/calculadora` + `POST /cadastro/calculadora/calcular`
  → calcula preço de venda por margem e imposto (lógica inline no `app.py`).
  `tipo_margem`: `custo` (padrão, **markup**: custo × (1+m) — o de sempre) ou
  `venda` (a margem é a fatia do preço: custo ÷ (1−m), a mesma leitura do
  catálogo). `arredondamento`: `99` | `90` | `49_99`, **sempre para cima**
  (`arredondar_preco`, em centavos). A resposta e a tela mostram as DUAS
  leituras do preço final (markup e margem sobre a venda). A tela repete as
  contas em JS (`calcularPreco`): mude os dois lados juntos. Centavos no
  arredondamento comercial (`_rs`, meio centavo sobe) — o `round()` do Python
  dava 11,38 onde a tela mostra 11,39; conferido em 1.152 combinações.
  **Tela** (03/11/2026; mockups em https://claude.ai/artifact/Wav5Ak2bnvNMRDgBvB9sq5):
  feita para vários produtos seguidos, com a janela encostada ao lado do RADGe
  (~500 px). Calcula enquanto digita (sem botão) e o **preço nunca sai da
  tela**: no topo em janela estreita, coluna da direita a partir de 720 px de
  CARTÃO (container query). **Enter no custo = próximo produto** (limpa só o
  custo); Enter na margem/desconto volta ao custo. Origem, tipo de margem e
  arredondamento = "configurações do lote": uma linha com Alterar na janela
  estreita, sempre abertas na larga; lembradas no aparelho (`calc_pref`). A
  margem NÃO é lembrada. Copiar copia "29,99" (sem milhar) e funciona por
  http:// (cai no `execCommand` sem `navigator.clipboard`). Sem histórico e
  sem código de barras: decisão do usuário.
- `GET /cadastro/placas-hortifruti` + `POST .../gerar` → **placeholder**.
- `GET /cadastro/registro-perda` + `POST .../salvar` → **placeholder**.
- `GET /loja/lote-vencimento` + `POST .../consultar` → **placeholder**.
- `GET /assets/<arquivo>` → serve estáticos da pasta `assets/`.

### Placas de oferta — Blueprint `/layouts` (`layouts_routes.py` + `gerador_layouts.py`)
Editor/gerador de placas de preço a partir de uma lista de produtos, usando
**Pillow**. Layouts são definições em `assets/layouts/*.json`. Rotas principais:
listar (`/`), cadastrar, editar/excluir layout, gerar (`/<id>/gerar`),
PDF (`/pdf/<arquivo>`), imprimir, preview. O template `cadastro/placas_ofertas.html`
existe mas a geração efetiva passa pelo blueprint `/layouts`.
- **Cada geração tem arquivos próprios** (03/11/2026): lista
  `uploads/produtos_<id>.txt`, imagens em `outputs/ofertas_geradas/<id>/` (as
  duas apagadas no fim) e `outputs/ofertas_<id>.pdf` (guardado 1 dia, para a
  prévia e a reimpressão). Antes tudo era fixo e a pasta era apagada a cada
  geração: duas pessoas ao mesmo tempo recebiam as placas uma da outra.
  `/pdf/` e `/imprimir/` só aceitam esse padrão de nome.
- **A lista TXT é lida em qualquer codificação** (`gerador_layouts.ler_texto`):
  o RADGe exporta UTF-16 com BOM, e ler como UTF-8 derrubava a geração.
- `:` separa os campos da lista; dentro de um valor digitado ele vira espaço.
- **Puxar do catálogo** (tela de gerar): bipa/cola códigos e cada um vira uma
  linha. O layout não diz qual campo é nome e qual é preço, então a regra é
  pelo TIPO e fica escrita na tela: nome no 1º campo `texto`; preço de venda no
  `texto_riscado` (o "de") se houver, senão no 1º campo de preço.

### Débitos, pagamentos e alocações — Blueprint `/debitos` (`debitos_routes.py` + `debitos.py`)
Controle por empresa (CNPJ) com **acompanhamento de quitação NF-a-NF**.
Persistido em `dados/debitos.db` (SQLite). Modelo:
- `debitos` — o que a empresa deve (vencimento por NF, rebaxa ou **acordo** —
  bonificação/verba combinada numa cotação, criada pelo `/cotacao`, seção 27;
  guardada como a rebaixa: descrição × 1 × valor). Acumula
  `valor_pago`; o status (aberto/parcial/quitado) é derivado.
- `pagamentos` — abatimentos, de três **`tipo`**s: `bonificacao` (NF),
  `troca` (troca direta de produtos) ou `desconto_boleto`. Cada um tem uma
  `referencia` (nº NF / nº boleto / descrição — rótulo em `REF_LABEL`). Acumulam
  `valor_alocado`; o resto é o crédito disponível.
- `alocacoes` — ligação N:N: "R$ X do pagamento P quitou o débito D". Excluir um
  débito ou pagamento **reverte automaticamente** suas alocações (soft-delete).

**Fluxo (débito-first):** `adicionar_pagamento(cnpj, valor, tipo, referencia,
..., debito_id=?)`. Com `debito_id`, o valor abate aquele débito e o **excedente
vira crédito** automaticamente; sem `debito_id`, entra como **crédito avulso**.
O crédito (pagamento com `disponivel > 0`, ver `listar_creditos`) pode depois
quitar outro débito via `alocar` (manual) ou `alocar_automatico` (FIFO). Só a
NF de **bonificação** é barrada contra duplicata; troca/desconto podem repetir.
Na tela, cada débito é um **bloco** com seus pagamentos dentro; há um **pool de
crédito** no topo. (O antigo `pagamentos.nf_numero` foi migrado para `referencia`
com rebuild não destrutivo da tabela; a antiga `bonificacoes` já vira `tipo=bonificacao`.)

**Vendedor (dívidas separadas na mesma empresa):** uma empresa pode ter mais de
um vendedor, um por setor, e **cada um responde pelos próprios débitos** — são
dívidas separadas que só compartilham o CNPJ. `debitos.vendedor` e
`pagamentos.vendedor` (colunas por migração, **opcionais** — em branco = empresa
de vendedor único, e é o caso dos débitos antigos). Regras:
- o nome é gravado **como digitado**, mas todo agrupamento e comparação usam a
  **chave normalizada** (`vendedor_chave` = maiúsculas, sem espaço sobrando);
  `_canon_vendedor` ainda reaproveita a grafia já usada naquela empresa, para
  "Vanusa"/"VANUSA" não aparecerem como dois nomes;
- o pagamento **herda o vendedor do débito** que abate; só o **crédito avulso**
  pergunta o vendedor (campo aparece apenas nesse modo no modal);
- `alocar` **barra** crédito de um vendedor em débito de outro (inclusive em
  débito sem vendedor) e `alocar_automatico` só faz FIFO **dentro do mesmo
  vendedor** — foi decisão explícita bloquear, não só avisar;
- trocar o vendedor de um débito **não** mexe nos pagamentos já alocados (eles
  foram lançados sob o vendedor de então);
- `listar_debitos`/`listar_creditos`/`calcular_saldo` aceitam `vendedor=`
  (`'sem'` = os sem vendedor); `vendedores_empresa(cnpj)` alimenta o seletor de
  filtro e o `<datalist>` de sugestão do formulário.

**Período do débito:** cada débito tem um período de referência (obrigatório ao
criar) — `periodo_tipo` (`mes` | `intervalo`) + `periodo_inicio`/`periodo_fim`
(datas ISO). "Mês fechado" vira 1º→último dia do mês; "intervalo" guarda as duas
datas. O `periodo_label` (ex.: "junho/2026" ou "05/04/2026 a 30/06/2026") aparece
no bloco. A página filtra por mês (seletor no topo, `?mes=AAAA-MM` server-side):
um débito com **intervalo aparece em TODOS os meses que cobre** (sobreposição
`inicio <= último_dia_do_mes AND fim >= primeiro_dia`). `meses_debitos(cnpj)` lista
os meses presentes; `?mes=sem` traz débitos antigos sem período. Débitos antigos
recebem as colunas por migração (ficam sem período).

API JSON em `/debitos/api/...`: `debito/vencimento`, `debito/rebaxa`,
`debito/<id>/editar` (corrige NF/valor/produto/descrição/período dentro do mesmo
tipo; barra NF duplicada de outro débito e valor abaixo do já pago; ação `editar`
na auditoria), `pagamento` (aceita `tipo`, `referencia`, `debito_id`), `alocar`,
`alocar/auto`, `desalocar` (+ DELETEs). `/api/bonificacao` segue como **alias
legado** de `/api/pagamento` (mapeia `nf_numero`→`referencia`, `tipo=bonificacao`).
Na tela, cada bloco de débito tem os botões **excluir** e **editar** empilhados;
a edição reaproveita o modal de cadastro em modo `editar` (tipo fixo, campos
pré-preenchidos).
> **Atenção:** a rota é `POST /debitos/api/debito/rebaxa` (grafia "rebaxa", sem
> "i"). É um typo que o frontend já consome — **não "corrija" sem atualizar o
> JS correspondente**, senão quebra.

**Notas do ERP para conferir** (`scripts/debitos_erp.py` + `/debitos/erp`,
04/12/2026). O sistema acha no banco do ERP as notas de vencido e de
bonificação das empresas de Débitos; **nada entra sozinho** (decisão do
usuário): a pessoa registra ou ignora cada uma.
- **O que conta** (conferido no ERP real): vencido = entrada **tipo 3
  fechada** (`FECHADO = 2`; 1 = aberta) com valor — o nº digitado no débito é
  o nº da nota (= `Cod_Entrada`); bonificação = **1910/2910 fechada** com
  valor, nº = NF do fornecedor. Zerada fica de fora (há tipo 3 fechada sem
  item, 05/11). Nota de perda (fornecedor **3100**, a loja) nunca entra. Só
  empresas cadastradas em Débitos, casadas pelo CNPJ (dígitos).
- **Data de corte** (`config.erp_corte` do `debitos.db`, **só admin**,
  `debitos.erp_corte` em `ENDPOINTS_ADMIN`): sem ela nada é procurado. Mudar
  não mexe no que já foi registrado/ignorado.
- **Fila** = tabela `erp_notas` (PK loja + `Cod_Entrada`): `pendente`,
  `registrada` (com `registro_tipo`/`registro_id`) ou `ignorada` (com motivo).
  É um reflexo do ERP: pendente que não vem mais na leitura (reaberta,
  zerada, antes do corte novo) é apagada; nota com o mesmo nº já digitada à
  mão entra/vira `registrada` sozinha ("já digitada à mão"); registro excluído
  em Débitos faz a nota voltar a pendente.
- **Sugestões**: mês do débito = o escrito na observação (DCPOA: "FRANCAL
  SETEMBRO/2026", "REF. JUNHO DE 2026", "11/2026"), senão o mês da entrada
  (`mes_sugerido`); vendedor = o da empresa cujo nome aparece no DCPOA
  ("FABIOLA SETEMBRO/2026"). A bonificação não diz o vendedor no ERP: na
  empresa com vendedores, a tela exige escolher (ou "Sem vendedor").
- **"Parece já registrada"**: débito/bonificação da empresa com o **mesmo
  valor e outro nº** que nenhuma nota explica (caso real: bonificação LP
  742526 digitada para a NF 742426). Só avisa; a pessoa ignora.
- **Registrar**: vencido → `adicionar_debito_vencimento` (período = mês
  escolhido, obs "Do ERP: nota N de DD/MM/AAAA · DCPOA"); bonificação →
  `adicionar_pagamento` + `alocar_automatico` (abate o mais antigo do mesmo
  vendedor; sobra = crédito). "Registrar os N vencidos sem aviso" faz o lote.
- **"Vencidos de empresas que não estão em Débitos"** (`config.erp_vencidos_fora`,
  da última procura): provável débito esquecido; "Cadastrar em Débitos" abre o
  modal de empresa já preenchido (`/debitos/?nova_cnpj=&nova_razao=`).
- Aviso nas páginas de Débitos (`_aviso_erp.html`) e item na faixa "pendente"
  do menu (`/debitos/erp/resumo`), só quando há nota. Endpoints `erp_*`.
- **"Mais antigo" no `alocar_automatico` = o PERÍODO do débito** (desde
  04/12/2026; a data de digitação só desempata). Antes era a digitação, e um
  débito de agosto trazido do ERP em dezembro seria quitado depois dos de
  novembro. Vale também para o botão "Aplicar".
- Conferido com o ERP real numa cópia isolada (corte 01/06/2026): 80 notas, 48
  já digitadas reconhecidas, 32 para conferir. Testes em `tests/test_debitos_erp.py`.

**Relatório do fechamento** (`scripts/debitos_relatorio.py` + `GET /debitos/relatorio`
e `/relatorio/excel`): fecha o mês juntando os débitos do mês **e os do mês anterior**
— as notas de junho são pagas ao longo de julho. Só leitura, nenhuma tabela nova.
Regra de competência, que é o coração do módulo:
- o **débito** pertence ao mês do seu **período de referência**, nunca ao
  `debitos.data` (as notas de julho são digitadas em agosto — a data de
  digitação mentiria);
- o **pagamento herda o mês do débito que abate**, então uma bonificação
  digitada depois do fechamento ainda conta no mês certo;
- como um pagamento pode se repartir entre débitos de meses diferentes
  (`alocar_automatico` faz FIFO), a **unidade é a ALOCAÇÃO, não o pagamento** —
  cada linha traz o valor aplicado e o total de origem (`parcial`);
- dinheiro **sem débito** (crédito avulso, sobra de pagamento, abatimento de
  débito antigo sem período) não tem mês por essa regra: cai no mês em que foi
  **lançado**, na seção "crédito não aplicado", **fora dos totais** do fechamento.
A unidade do resumo é a **dívida = (empresa, vendedor)**, não a empresa: uma
empresa com dois vendedores rende duas linhas, "MARQUES E MELO (VANUSA)" e
"MARQUES E MELO (FABIOLA)" (`_grupo`). A coluna "Vendedor" só entra nas abas
quando alguma dívida do período tem um (`tem_vendedor`).
Débito com período em **intervalo** que cobre os dois meses conta **uma vez só**,
no mês do relatório (senão o total dobra). Mês padrão = **mês anterior ao
corrente** (é o fechamento em pauta). **Escopo de empresas** (`cnpj` na query,
**repetível**): nenhum = todas; um = a empresa só (a coluna "Empresa" some);
dois ou mais = **as empresas selecionadas** (13/10/2026). `montar_relatorio`
aceita `cnpj` como string ou lista e expõe `todas_empresas`, `selecao` e
`varias_empresas` (todas OU seleção) — **os renderizadores decidem a coluna 1
por `varias_empresas`**, nunca por `todas_empresas`, senão uma seleção sairia
sem dizer de quem é cada linha. O `escopo` fica curto de propósito (vai no
rodapé de toda folha e no título das abas): até 3 nomes, depois "N empresas
selecionadas"; a lista completa vai no carimbo da tela e na **capa do PDF**
(até 12 nomes + "e mais N") — inclusive as que não têm débito no mês e por isso
não aparecem em tabela nenhuma. Na tela, um botão abre o modal com caixas de
marcação (busca por nome/CNPJ).
**Histórico de seleções** (`relatorio_selecoes` no `debitos.db`,
`registrar_selecao`/`listar_selecoes`/`remover_selecao`): abrir a página com 2+
empresas guarda o CONJUNTO (chave = CNPJs ordenados; repetir só renova
`usado_em`/`vezes`), e as 8 mais recentes voltam como atalhos "Seleções salvas".
Só a página grava — PDF/Excel não. Tirar do histórico é soft-delete
(`POST /debitos/api/relatorio/selecao/remover {chave}`); usar a mesma seleção de
novo a traz de volta. Empresa excluída sai da seleção; com menos de duas, o
atalho some. O relatório **não** abre sozinho na última seleção: mês novo com
empresa nova ficaria de fora sem ninguém pedir.
O relatório é **retroativo** por natureza (novo lançamento muda um mês já
impresso), por isso é carimbado com `gerado_em`.

**Leitura em 3 partes** (`rel["partes"]` + `rel["consolidado"]`) — e **nenhum
número somado dos dois meses aparece antes da parte 3**, que foi o pedido
explícito: (1) débitos do mês, (2) débitos do mês anterior, onde estão os
pagamentos mandados ao longo do mês, (3) consolidado. Cada parte é fechada em si:
totais próprios + quebra por dívida (`_por_empresa_parte`); o consolidado usa
`_por_empresa_consolidado`, com as duas colunas de mês. O **crédito livre não
entra no "total pago"** — ainda não abateu nada, somá-lo inflaria o abatimento;
aparece numa linha à parte. `mostrar_quebra` esconde a quebra quando ela não
informa nada (uma empresa só, sem vendedores).

**Saídas** (`GET /debitos/relatorio/pdf` e `/relatorio/excel`, ambas BytesIO):
o **PDF** é o documento de apresentação (capa executiva + as 3 partes) e o
**Excel** é a planilha de análise (4 abas planas com autofiltro). Detalhes na
seção 16 — inclusive por que o antigo Excel de UMA página A4 foi aposentado.
A coluna 1 das tabelas é adaptativa (`_rotulo_linha`/`_titulo_col1` no
`debitos_pdf.py`): "Empresa / vendedor" no consolidado, "Vendedor" na empresa
única com vendedores, "Tipo" quando nenhum dos dois informa nada.

`rel["por_tipo"]` (`_abatimento_por_tipo`) agrega o abatimento por forma de
pagamento (bonificação/troca/desconto) para a capa do PDF. A unidade é a
**alocação**: crédito ainda livre não abateu nada e fica de fora.

### Relatórios de venda — Blueprint `/relatorios` (ver seção 7, é o mais novo)

### Reclassificação merceológica — Blueprint `/reclassificacao` (ver seção 10-B)

Fila do lote de reclassificação do cadastro, **a curadoria dos destinos** e o
**console das máquinas**. A outra metade é um agente sem tela que roda na máquina
do operador e controla o ERP; ele obedece ao que é decidido aqui. **A seção 10-B
tem o contrato da API que esse agente consome** — mudar campo ali quebra ele sem
aviso.
