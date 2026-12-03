> Seção 17 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 17. Catálogo de produtos (`/catalogo`)

`scripts/catalogo.py` + `catalogo_routes.py` + `dados/catalogo.db`. Espelho do
cadastro do ERP, **lido do banco do ERP a cada 30 min** (`erp_sync` →
`catalogo.substituir`, seção 24); o TXT exportado ("todos os produtos",
`importar`) ficou como alternativa. Serve
para que **bipar o código de barras já preencha nome, custo e venda** nos
formulários de aviso e de vencido. A página `/catalogo/` (card "Consulta ao
catálogo", setor Cadastro) é a **consulta em lista**: cola-se ou bipa-se uma
lista de códigos e sai código ERP, nome, custo, venda e margem sobre a venda de
cada um, com "Copiar tabela" (TSV pt-BR para colar no Excel) e "Exportar
Excel" (`gerar_excel_lista`, `POST /catalogo/api/consultar/excel`, mesmo corpo;
exporta a consulta EXIBIDA, não o que está no campo). Margem e observação são
calculadas no servidor (`_margem`/`_observacao`), as mesmas na tela e no Excel;
a linha 1 do Excel diz de quando é a foto do catálogo. A atualização do
catálogo continua num modal do `/vencidos`.

**É a FONTE PRIMÁRIA de informação de produto do sistema** (decisão do
usuário, 30/10/2026): nome, custo, venda, NCM, classificação no ERP (`CodGrp`)
e datas do cadastro saem daqui. **Módulo novo que precisar de dado de produto lê
o catálogo** (`consultar` para um código com a regra dos zeros,
`produtos_por_codigos` para o produto completo em lote, `ncm_por_codigos`) —
nunca guarda cópia própria nem pede outro arquivo ao usuário.

**Mas não é a fonte da VERDADE — é uma FOTO** do ERP, com a idade da última
importação. Toda consulta devolve `atualizado_em`, e a tela mostra essa data
junto do preço: um valor de três meses atrás não pode ser apresentado como se
fosse de hoje.

### O modelo de 30/10/2026 (`catalogo_novo.txt`)
96.871 linhas, 26,9 MB, 13 colunas: `Código` · `Barra1` · `Descrição` ·
`ÚltimaEntrada` · `DataCadastro` · `Atualizado` · `CodGrp3` · `CodGrp2` ·
`CodGrp1` · `PrecoKit` · `PrecoCustoAquisição` · `ValorVendaCaixa` ·
`ÚltimaEntradaAnt`. Importa em ~5 s.
- **Preço de venda = `ValorVendaCaixa`** (antes era `PrecoKit`, que não é o
  preço de prateleira: os dois diferem em 5.525 produtos; ex.: leite condensado
  bag 2,5 kg, R$ 23,99 × R$ 55,49). `PrecoKit` fica em `preco_kit`. Arquivo sem
  `ValorVendaCaixa` (o modelo antigo) é **recusado** com mensagem clara e o
  catálogo anterior fica intacto.
- **`CodGrp1/2/3` → `dep`/`sec`/`sub`**: a classificação de HOJE no ERP. A
  curadoria da reclassificação mostra esta, não a da planilha (seção 10-B).
- **Datas** (`ultima_entrada`, `ultima_entrada_ant`, `data_cadastro`,
  `atualizado`) gravadas em ISO. Nenhuma é a última VENDA — esse campo não
  existe no cadastro do RADGe; venda vem do banco de relatórios (seção 7).
- **O modelo não tem `NCM`**: arquivo sem a coluna **mantém o NCM da importação
  anterior** (é do mesmo ERP; a revisão da reclassificação depende dele) e o
  resumo diz em quantos produtos. Para atualizar o NCM, inclua a coluna `NCM`
  no modelo de exportação.
- **Coluna que o sistema não conhece vai para `extras`** (JSON por produto),
  então o relatório pode ganhar campos sem mudar código; usar um campo novo é
  que pede código. Coluna sem nome no cabeçalho é ignorada.
- O relatório de cadastro completo do RADGe (168 colunas, testado no
  `teste.txt`) também importa: traz `Barra2`–`Barra4`, nomes de departamento/
  seção/subseção, marca, `Descontinuado`, estoque — tudo em `extras` por ora.
  Não traz fornecedor do produto.

### O arquivo do ERP (armadilhas medidas em 08/09/2026, valem ainda)
Colunas localizadas **pelo nome no cabeçalho**
(`COLUNAS`) — layout diferente falha com mensagem clara em vez de ler a coluna
errada calado.
- **UTF-16 LE com BOM**, não UTF-8 (`_detectar_encoding` cobre as outras formas).
- Campos entre aspas e separados por `|`, mas **as aspas não têm escape**:
  descrição com polegadas (`FACAO M0727N 18"`) faz o `csv` padrão juntar colunas
  e ler o preço errado. Por isso o parse é `split('|')` + remoção das aspas
  externas — **nunca `csv.reader`**.
- Uma linha traz **quebra de linha dentro do campo**: `_registros` acumula até
  fechar os campos do registro.
- `R$0,00` é produto sem preço no ERP (11.375 sem venda, 345 sem custo) e vira
  **NULL**. Gravar 0,00 num vencido subestimaria a perda no relatório.
- Código de barras é limpo para **só dígitos** (resgata `V789…`, `7 898685 …`,
  `16,007896…`); o que sobra vazio é descartado.

### Duas decisões que mordem
1. **A busca é EXATA.** Zero à esquerda distingue cadastros de verdade:
   `78924345` (R$ 11,99) e `0000078924345` (R$ 9,39) são produtos diferentes,
   com 164 pares assim no arquivo. Normalizar encheria o formulário com o preço
   do cadastro errado. Quando o código exato não existe mas há variantes só de
   zeros: **uma** → preenche marcada como `exato=False` e a tela diz com qual
   cadastro casou; **mais de uma** → `ambiguo`, sem preencher nada.
2. **Código repetido: vence quem TEM preço de venda** (empate: o último). São 9
   no arquivo, e em 3 deles a segunda linha vem com `R$0,00` — ficar com ela
   deixaria o produto sem preço à toa. O número de repetidos aparece no resumo
   da importação, nunca some calado.

### Importação
`importar()` **substitui o catálogo inteiro** numa transação só (o arquivo é a
foto completa do cadastro): produto que saiu do ERP some daqui, e não sobra
preço fantasma de exportação antiga. Se o arquivo falhar no meio — inclusive
"nenhum produto válido" —, o `ROLLBACK` devolve o catálogo anterior inteiro.
Medido: 95.739 produtos em ~1,6 s pela rota, banco de ~14 MB; reimportar é
idempotente. A tabela `importacoes` é a trilha de auditoria (quem trocou,
quando, com qual arquivo e o que foi descartado) — por isso `produtos` não tem
soft-delete: a linha não é fato histórico, é a foto de agora.

**Retenção de backup**: `backup.RETENCAO_POR_BANCO` guarda **2** cópias deste
banco em vez de 30 — é dado derivado, e 30 × 14 MB não se justifica.

### Preenchimento no /vencidos
`vencidos.checar_aviso` devolve o aviso prévio **e** o catálogo na mesma
resposta: é uma ida à rede por bipada, e quem digita não espera duas (import
protegido — catálogo fora do ar não impede ninguém de registrar um vencido).
Regras da tela (`aplicarCatalogo` no template):
- **só preenche campo vazio**; o **aviso casado tem precedência** sobre o
  catálogo (é o dado que a seção informou para aquele item);
- o banner sempre diz de onde veio e **de quando é a foto**, e destaca em
  âmbar o que falta (`sem custo no catálogo`) ou o que exige conferência
  (casamento por zeros à esquerda);
- em modo edição não preenche nada, como já fazia a checagem de aviso.
> O formulário de **vencido não tem campo de venda** (a tabela `vencidos` só
> guarda `custo`) — ali o catálogo preenche produto e custo. O de **aviso**
> recebe produto, custo e venda.

### Consulta em lista (`consultar_lista`)
Mesmas regras de `consultar` — o miolo é um só (`_buscar`), numa conexão só:
exato; variante única de zeros sai marcada para conferir (linha âmbar); mais de
uma é `ambiguo` e não mostra preço. Mantém a ordem digitada, código repetido sai
uma vez (conta em `repetidos`), teto de `MAX_LISTA` (2000). A margem é calculada
na tela e fica em branco sem custo ou sem venda — nunca 0% ou 100% inventado.

### Rotas
`GET /catalogo/` · `POST /catalogo/api/consultar {codigos[]}` ·
`POST /catalogo/api/consultar/excel {codigos[]}` ·
`GET /catalogo/api/produto?cb=` · `GET /catalogo/api/status` ·
`POST /catalogo/api/importar` (multipart, campo `arquivo`; grava em `uploads/`,
importa e apaga). Todas exigem login: só `reclassificacao.api_` e
`agente.api_` estão em `PREFIXOS_PUBLICOS`, então a guarda global de sessão
cobre este blueprint normalmente (deslogado, o `fetch` recebe 401 JSON por causa
do `/api/` no caminho).
