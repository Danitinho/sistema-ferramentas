> Seção 7 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 7. Módulo Relatórios de Venda (detalhado)

Converte relatórios "Curva ABC de Vendas de Produtos" (sistema RADInfo) de PDF
para Excel **e** consolida tudo num SQLite, permitindo consultar quanto cada
produto vendeu mês a mês por código de barras.

> **Desde 03/12/2026 os meses vêm do banco do ERP** (`erp_sync`, seção 24),
> todo dia, no mesmo formato de `vendas`/`relatorios` (Curva ABC refeita no
> `montar_mes`; `relatorios.arquivo = "ERP (SQL Server)"`). O fluxo de PDF
> abaixo continua valendo como alternativa e o `curva_abc.py` não mudou — só
> passou a ser importado dentro de `processar_entrada`, para a sincronização
> não depender do pdfplumber.

### Arquivos
- `scripts/curva_abc.py` — **extração por coordenadas (X/Y) do PDF** + geração
  do Excel mensal. **É código testado e validado em produção. NÃO REESCREVER a
  lógica de extração** (`parse_page`, `extrair_dados`, `COL_BOUNDS`,
  `VALOR_PAT`, `PERC_PAT`). Mexer aqui quebra a leitura de PDFs reais. Se
  precisar de outro layout de PDF, adicione um caminho novo, não altere o atual.
- `scripts/relatorios_vendas.py` — orquestração: SQLite, processamento da pasta
  de entrada, consulta por código de barras, Excel da consulta.
- `scripts/relatorios_routes.py` — Blueprint `/relatorios` (página + APIs).
- `templates/relatorios/index.html` — UI: consulta em destaque; o
  processamento de PDFs fica num **modal** disparado por um botão discreto
  ("⚙️ Atualizar banco de dados — uso mensal"), para evitar que arrastem um PDF
  errado por acidente.

### Fluxo de pastas (`dados/relatorios/`, criadas em runtime)
`entrada/` (PDFs novos) → processa → `saida/` (Excel mensal `curva_abc_AAAA-MM.xlsx`)
+ grava no `vendas.db` → move o PDF para `processados/`. PDF com erro **não** é
movido (fica na entrada para inspeção).

### Esquema SQLite
- `relatorios(mes PK, periodo, loja, total_geral, arquivo, processado_em)`
- `vendas(mes FK, intervalo, codigo, codigo_barras, descricao, qtd, valor_total, perc, classe)`
- índices em `codigo_barras`, `codigo`, `mes`.

### Regras de negócio confirmadas com o usuário
- **Mês** identificado pela **data inicial** do período dentro do PDF (`AAAA-MM`).
- **Reprocessar** um mês **substitui** os dados daquele mês (delete + insert;
  reprocessar é idempotente, não duplica).
- Na consulta, mostrar a **descrição mais recente** entre os meses.
- Resultado da consulta sai **na tela e em Excel** (botão baixar).

### Janela de meses da consulta (`meses=` nas duas APIs)
Os meses se acumulam (7 hoje, e crescendo), então a consulta é recortável:
`consultar_codigos(codigos, meses=None)` + `filtrar_meses`. A janela vale para os
**três** destinos ao mesmo tempo — tabela, gráfico e Excel —, porque a resposta
já vem só com os meses escolhidos.
- **`meses` vazio/None = todos** e é o padrão. Foi escolha: assim um mês recém
  importado nunca fica de fora sem alguém pedir. Por isso também **não há
  persistência** da seleção entre visitas — uma lista salva em `localStorage`
  esconderia silenciosamente o mês seguinte.
- Mês pedido que não existe no banco é **ignorado**; se sobrar nada, cai em
  todos (rede de segurança do servidor — a tela barra antes, com aviso).
- O código continua **"encontrado" mesmo sem venda na janela**: ele existe no
  banco, só não vendeu no período. Dizer "não encontrado" ali seria mentira.
  Daí a descrição vir do último mês com registro (qualquer um), enquanto `qtds`
  e `total` olham só a janela.
- `escopo_consulta` monta o rótulo da janela **num lugar só** (tela e Excel dizem
  a mesma coisa, campo `escopo` da resposta). Seleção **não contígua** é listada
  mês a mês — "jan/2026 a jul/2026" para uma escolha de jan+jul seria mentira
  (`_sequencia_continua`).
- O Excel ganhou **linha 1 de escopo** (e por isso o cabeçalho foi para a linha
  2, congelamento em `D3`); o nome do arquivo carrega a janela
  (`consulta_vendas_2026-05_a_2026-07.xlsx`). Sem isso, duas exportações de
  janelas diferentes ficariam indistinguíveis.
- Na tela, chips de mês (`.mes-chip`) + atalhos **Todos / Últimos 3 / 6 / 12** —
  o atalho só aparece quando encurta algo (com 7 meses, "Últimos 12" some).
  Depois de processar PDFs os chips são redesenhados preservando a marcação, e
  **mês novo entra marcado**. O botão de Excel exporta a janela **da consulta
  exibida** (`_consulta.meses`), não a dos chips: mexer nos chips sem
  reconsultar não pode gerar um arquivo diferente do que está na tela.

### Rotas
`GET /relatorios/` · `GET /relatorios/api/status` ·
`POST /relatorios/api/upload` (envia PDFs p/ a fila) ·
`POST /relatorios/api/processar` (processa a fila) ·
`POST /relatorios/api/consultar` (JSON `{codigos, meses?}`) ·
`POST /relatorios/api/consultar/excel` (mesmo corpo; baixa Excel pivotado).
