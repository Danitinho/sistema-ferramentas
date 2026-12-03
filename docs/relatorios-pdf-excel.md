> Seção 16 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 16. Relatórios em PDF (apresentação) e Excel (trabalho)

Dois relatórios seguem o mesmo desenho, sobre uma base comum:

| | Vencidos | Débitos e bonificações |
|---|---|---|
| **dados** (fonte única) | `vencidos_relatorio.montar_relatorio` | `debitos_relatorio.montar_relatorio` |
| **PDF** (apresentação) | `vencidos_pdf.py` · `GET /vencidos/pdf` | `debitos_pdf.py` · `GET /debitos/relatorio/pdf` |
| **Excel** (trabalho) | `gerar_excel_vencidos` · `GET /vencidos/excel` | `gerar_excel_relatorio` · `GET /debitos/relatorio/excel` |
| **base visual** | `scripts/relatorio_pdf.py` | `scripts/relatorio_pdf.py` |

**A regra que organiza tudo:** `montar_relatorio` é a fonte única e os
renderizadores são burros — **nenhuma regra de negócio mora num renderizador**.
PDF apresenta, Excel analisa; cada formato faz bem uma coisa. Ambos geram **em
memória** (BytesIO) — no Windows um temporário aberto pelo `send_file` não pode
ser apagado depois.

**Por que PDF e não Excel para apresentar:** o Excel muda de cara conforme a
versão, o zoom e o aparelho de quem abre (e perde a formatação no celular ou no
Google Sheets). O PDF é fixo. Os dois relatórios já tiveram um Excel formatado
para impressão (o de débitos chegou a caber numa página A4 medida a régua) e os
dois perderam isso de propósito: **planilha que vira documento perde o
autofiltro** (mesclagem e sub-linha quebram o filtro) **e não ganha a fidelidade
de um PDF**. Se algum dia precisar daquela página A4 de novo, ela está no git.

### `scripts/relatorio_pdf.py` — a base
Paleta do app, registro de fontes, estilos, formatação pt-BR, `esc()`,
`BarraEmpilhada`, `cartoes_kpi`, `alertas`, `tabela_ranking`, `barra_secao`,
`estilo_tabela`, `linha_detalhe`, `linha_total`, `fabrica_canvas` e `construir`.
- **Mexer aqui mexe em TODOS os relatórios** — é o preço de terem a mesma cara.
  Mudança nesta base pede reteste de todos.
- **`reportlab` importado de forma PROTEGIDA**: sem ele, `DISPONIVEL=False`, as
  rotas de PDF respondem **503 com instrução** e nada mais sai do ar. Instale com
  o python do serviço (armadilha da seção 11) e reinicie o serviço.
- **Fontes**: registra a **Segoe UI** de `%WINDIR%\Fonts` (a do app) e cai para
  Helvetica se não achar. O texto do PDF **usa acentos normalmente** — a regra
  "só ASCII" da seção 8 vale para `print()` no stdout cp1252, não para documento.
- **Grade em MILÍMETROS** somando 182 (A4 retrato, margem de 14 mm). Coluna que
  estoura empurra a tabela para fora da folha.
- `linha_detalhe` amarra o par item+sub-linha com **`NOSPLIT`** para o detalhe
  não ficar órfão na virada de página. **Cuidado**: um bloco NOSPLIT mais alto
  que a página não tem como ser quebrado — quando o item pode ter MUITAS
  sub-linhas (os pagamentos de um débito), amarre só a primeira (`nosplit=False`
  nas demais), que é o que o `debitos_pdf` faz.
- `fabrica_canvas` é um canvas de **duas passadas**: o total de páginas do
  "Página X de Y" só se sabe no fim.

### Estrutura dos dois documentos
**Página 1 é uma CAPA EXECUTIVA** — é o motivo de o PDF existir. Quatro KPIs,
uma barra empilhada, duas caixas de alerta e dois blocos de ranking. Depois, as
partes como detalhamento.

- **Vencidos** — KPIs: valor total, perda efetiva, devolvido, % avisado. Barra:
  devolvido / perda / baixa pendente. Alertas: baixas paradas e valor em risco no
  mês seguinte. Blocos: fornecedores com maior perda e produtos reincidentes
  (janela **fixa de 6 meses**, não o mês do relatório — o rótulo diz isso).
- **Débitos** — KPIs: débito total, total abatido, saldo em aberto, dívidas em
  aberto. Barra: abatido / em aberto do mês / em aberto do mês anterior — a
  terceira fatia é o **atraso**, porque as notas do mês anterior já deveriam ter
  sido pagas. Alertas: saldo atrasado e crédito livre parado. Blocos: maiores
  saldos por dívida (só quando `mostrar_quebra`) e **como a dívida está sendo
  abatida** (`rel["por_tipo"]`). A capa traz a **regra de competência escrita** —
  é a coisa mais fácil de o leitor entender errado.
- **Alerta com valor ZERO vira caixa verde**, com o texto da boa notícia. Uma
  caixa vermelha escrita "R$ 0,00" assusta à toa e ensina o leitor a ignorá-la.
- **Parte vazia não gasta uma folha**: só parte com item abre página nova (a
  parte 1 sempre abre, para não colar na capa). Um mês de vencidos sem nada sai
  em 2 páginas em vez de 6.

### As partes
- **Vencidos, 5 partes**: geral · com troca (`baixa_tipo=devolucao`) · sem troca
  (`perda`) · sem troca e sem aviso (`perda` + `foi_avisado=0`) · avisos de
  vencimento (mês do relatório **e o seguinte**, só o que vence **depois** da
  geração, com venda/mês, sobra estimada e risco). As partes 2–4 são recortes da
  1; quem está com baixa **pendente** não tem tipo e só aparece na parte 1.
  Produto sem venda registrada fica **sem estimativa** ("—", nunca zero).
- **Débitos, 3 partes**: débitos do mês · débitos do mês anterior · consolidado,
  mais o crédito não aplicado. Cada débito leva uma sub-linha de contexto e uma
  sub-linha por pagamento aplicado (o acompanhamento NF a NF).

### Os Excel de trabalho
Tabela **plana**: uma linha por registro, **autofiltro**, painel congelado em
`A3`, linha de TOTAL. Nome de aba ≤31 caracteres (limite do Excel).
- **Vencidos** — 5 abas, uma por parte; a de avisos tem colunas próprias (prazo,
  venda/mês, sobra, risco, antecedência).
- **Débitos** — 4 abas: *Débitos* (as duas partes numa tabela só, com a coluna
  "Mês de referência" para separar no filtro), *Pagamentos aplicados* (uma linha
  por **alocação** — a unidade real, porque um pagamento pode se repartir entre
  débitos de meses diferentes; vem de `alocacoes_planas`), *Resumo por dívida* e
  *Crédito não aplicado*.
