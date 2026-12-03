> Seção 15 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 15. (Removido) Módulo Fiscal — custo real por NF-e

**Removido em 30/10/2026**, a pedido do usuário. Importava XMLs de NF-e de
compra, calculava o custo líquido real (créditos de ICMS e PIS/COFINS) e
sugeria preço de venda. Não chegou a ser usado de verdade: o banco tinha 1 nota
de teste (40 itens) e nenhum produto, NCM, parâmetro ou preço publicado.

- O código (`scripts/fiscal*.py`, `templates/fiscal/`) saiu do repositório; está
  no histórico do git, no commit anterior à remoção, se um dia voltar.
- **`dados/fiscal.db` foi mantido** (160 KB, sem uso). Nada o lê nem o grava, e
  o backup automático continua copiando-o, como faz com todo `.db` de `dados/`.
  Pode ser apagado à mão quando quiser — há cópias em `C:\BackupsSistema`.
- O NCM que a reclassificação usa vem do **catálogo** (seção 17), não daqui.
- `/fiscal` agora responde 404. Quem tiver a página salva nos favoritos cai no
  erro; a calculadora e o menu já não apontam para lá.
