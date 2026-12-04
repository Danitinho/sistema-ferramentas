> Seção 29 do CLAUDE.md. "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 29. Protocolo semanal (`/protocolo`)

Pedido do usuário (04/12/2026): o relatório de todas as notas que deram
entrada na semana — empresa, nº da nota, valor total, quantidade de parcelas,
valor e vencimento de cada parcela e uma observação — que o escritório entrega
ao financeiro. Substitui a planilha feita à mão ("PROTOCOLO GERAL
2111_2026.xlsx", na pasta Downloads do PC de desenvolvimento, foi o modelo).

`scripts/protocolo.py` (lógica + Excel) · `protocolo_pdf.py` · `protocolo_routes.py`
· `templates/protocolo/` · `dados/protocolo.db` · `tests/test_protocolo.py`.

### Regras
- **Semana = segunda a sábado.** O protocolo leva a data do sábado e o arquivo
  se chama **"PROTOCOLO GERAL DDMM_AAAA"** (`nome_arquivo`). Domingo pertence
  à semana que acabou. Na tela dá para escolher **esta semana** ou a
  **passada** (se ainda não tem protocolo — esqueceu no sábado, gera na
  segunda; nesse caso ela já vem marcada).
- **O que entra** (`ler_erp`, só SELECT): `Entradas` **fechadas** (`FECHADO =
  2`) das lojas da venda. Compra **1102/2102/1403/2403**, bonificação
  **1910/2910** e uso e consumo **1556/2556** (seção "Uso consumo", à parte,
  como na planilha) entram **sempre**.
- **Qualquer outro tipo de entrada** (`TipoNF.ES = 0`: ajuste de entrada 5,
  outras entradas 1949, ativo imobilizado 2551, entrada 1…) **só entra se
  tiver boleto** no contas a pagar — decisão do usuário (04/12/2026), sem olhar
  o fornecedor. Caso real: a linha "SERTAO NORTE — PEDIDO" da planilha de 21/11
  é a entrada 5109 tipo 5 (3 × 308,26); em 2026, 22 de 183 ajustes de entrada
  tinham boleto (2 deles lançados com a própria loja como fornecedor — entram
  também). O tipo 5 entra com a observação "SEM NOTA FISCAL" e a etiqueta
  "Ajuste de entrada (sem NF)"; os outros, "Outra entrada (tipo N)". Sem
  boleto, não aparece nem na lista de abertas.
- **Nota de saída nunca entra** (`TipoNF.ES = 1`): devolução 5202/6202/5411,
  perda 5927, outras saídas 5949, vencidos 3, ajuste de saída 6. Conferido
  contra a planilha de 21/11/2026: as 87 linhas dela são essas notas mais a
  Laticínios São Benedito 967 ("ABATER NOTA MERCADO"), que não existe no ERP.
- **Nenhuma nota fica de fora.** O protocolo pega TODA nota com entrada até o
  sábado que ainda não está em outro protocolo — da semana e de antes (lançada
  no sábado depois de gerado o protocolo, ou só fechada depois; elas aparecem
  com a etiqueta **"Semana anterior"**). Nota com entrada depois do sábado fica
  para o próximo. O limite para trás é o **`inicio`** (`config` do banco),
  pedido no 1º protocolo ("Pegar notas a partir de": use o dia seguinte ao
  último protocolo feito à mão).
- **Nota ainda aberta no ERP não entra** (o valor pode mudar): é listada à
  parte ("ainda aberta no ERP") e entra no protocolo em que estiver fechada.
- **Parcelas** = `contasapagar_tab` pela `COD_ENTRADA` + `CodLoja` (`NP`,
  `Vencimento`, `ValorDoc`). Bateram com a planilha em 66 de 77 notas; as
  diferenças eram erro de digitação na planilha (valor trocado, 2026 no lugar
  de 2027). O `Pagamento` do ERP vem vazio — "BOLETO PAGO" é observação manual.
- **"Para conferir"**: nota de compra sem parcela no ERP (sai "--") ou com
  parcelas que não somam o valor da nota (tolerância R$ 0,05). Em âmbar na tela
  e no PDF.
- Bonificação nasce com a observação **"BONIFICAÇÃO"** e parcelas "--".

### Rascunho → confirmado
- No máximo **um rascunho** por vez; uma semana tem um protocolo só (índice
  único em `semana_fim`).
- No rascunho: **Atualizar do ERP** (entra nota nova; sai a que foi reaberta ou
  cancelada; valor e parcelas do ERP se renovam; **observação, parcelas
  corrigidas, adiadas e linhas manuais ficam**), observação por nota (salva ao
  sair do campo), **Parcelas** (corrige à mão, com "Dividir o valor" em N
  parcelas a cada X dias — o centavo que sobra vai na 1ª; "Usar as do ERP"
  desfaz), **Adiar** (tira a nota deste protocolo; ela entra no próximo) e
  **Linha sem nota no ERP** (um "PEDIDO", uma nota que não chegou). Nota do ERP
  não se exclui (só adia); linha manual se exclui (soft-delete).
- **Verduras no topo** (convenção da casa): campo "Notas de verdura" com a
  lista de nºs (espaço, vírgula ou linha; zero à esquerda não importa). Essas
  notas abrem "Notas da semana", **na ordem digitada**, na tela, no PDF e no
  Excel. Verdura é sempre nota normal (nunca uso e consumo). Nº que não está no
  protocolo fica guardado e é avisado ("ainda aberta no ERP, adiada ou número
  errado") — se a nota entrar depois, já sobe. A lista é POR protocolo
  (`protocolos.verduras`).
- **Mover de seção** ("Mover para uso e consumo" / "para notas da semana"),
  para quando o tipo da nota no ERP não diz a verdade. Fica em
  `itens.secao_manual` (NULL = a do tipo) e o "Atualizar do ERP" não desfaz;
  aparece "Movida à mão". As duas colunas entram por migração no banco que já
  existia.
- **Confirmar** congela: nada muda e as notas ficam "protocoladas". Protocolo
  vazio não confirma. **Reabrir** = só admin (`protocolo.painel_reabrir` em
  `ENDPOINTS_ADMIN`), e só o mais recente (o seguinte já teria considerado as
  notas dele).

### Saídas (`montar` é a fonte única — seção 16)
- **PDF** (`protocolo_pdf.py`, base `relatorio_pdf.py`): cabeçalho "PROTOCOLO
  GERAL" com a data e a semana (e "RASCUNHO" se não confirmado), 4 cartões
  (notas, valor das notas, a pagar, de semanas anteriores), uma linha por nota
  com as parcelas **empilhadas na mesma célula** (a nota nunca se separa das
  parcelas na virada de página), total e o **recibo** (entregue por / recebido
  no financeiro por, com data). Grade 56+21+23+11+23+19+29 = 182 mm.
- **Excel** (`gerar_excel`): o desenho da planilha de sempre — "DATA:" no
  alto, uma linha por nota com as parcelas nas linhas seguintes, "USO CONSUMO"
  como faixa, aba com o nome da loja. É o arquivo de trabalho do financeiro.

### Conferido com o ERP real (04/12/2026, cópia isolada)
Semana 16–21/11, início 14/11: 89 notas (85 da planilha + 2 lançadas no
sábado depois dela + 3 do sábado 14/11), 158 parcelas, 1 para conferir (Novo
Atacado 308, sem parcela no ERP — na planilha foi digitada à mão). PDF em 4
páginas.
