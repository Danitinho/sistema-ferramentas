> Seção 23 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 23. Relatórios avulsos (`relatorios/`)

Pasta para relatórios e documentos pedidos sob demanda ("faça um relatório
de …") sobre os dados da loja. **Não é parte do sistema web** e **não muda o
código-fonte**: pedido de relatório avulso nunca mexe em `scripts/`,
`templates/`, `app.py` nem nos bancos. Detalhes em `relatorios/README.md`.
- Um script por relatório: `relatorios/AAAA-MM-DD_<tema>.py`, rodado da raiz
  (`python relatorios/<arquivo>.py`). Saída em `relatorios/saida/` (fora do git).
- Dado só por `relatorios/_base.py` (`ler`, `conectar`): bancos abertos com
  `mode=ro` + `query_only` — escrita é recusada pelo SQLite. Nunca importar o
  `app` nem `scripts/*` (roda migrações).
- Cruzar bancos em memória (dict), não com JOIN via ATTACH: o catálogo não
  tem índice em `codigo_interno` e o JOIN com vendas leva ~2 min.
- Todo relatório diz de quando é o dado (`foto_catalogo()`, último mês de vendas).
