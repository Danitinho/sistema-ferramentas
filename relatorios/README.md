# Relatórios avulsos

Pasta para relatórios e documentos pedidos sob demanda ao Claude Code
("faça um relatório de …") a partir dos dados do sistema. **Não faz parte do
sistema web**: nada aqui é importado pelo `app.py`, nenhuma rota, nenhum
template — e nenhum relatório muda o código-fonte do projeto.

Não confundir com o módulo `/relatorios` (Curva ABC, `scripts/relatorios_*`)
nem com `dados/relatorios/` (onde mora o `vendas.db`).

## Regras

1. **Só leitura.** Todo acesso a dado passa por `_base.py`, que abre os bancos
   com `mode=ro` + `PRAGMA query_only` — o SQLite recusa qualquer escrita.
2. **Nunca importar o `app` nem `scripts/*`** (importar o app roda migrações
   nos bancos de produção). As consultas são SQL direto.
3. **Um relatório = um script** nesta pasta, com nome
   `AAAA-MM-DD_<tema>.py`. Fica guardado para poder rodar de novo com os dados
   do dia. Apoio de um relatório específico vai em `_<tema>_dados.py`.
4. **Saídas em `saida/`** (Excel, PDF, CSV, MD). A pasta não vai para o git —
   tem dado da loja.
5. Todo relatório diz **de quando são os dados**: o catálogo é uma foto do ERP
   (`foto_catalogo()`), as vendas vão até o último mês importado.

## Relatórios feitos

| Script | O que gera |
|---|---|
| `2026-11-06_exemplo_catalogo.py` | modelo: venda do último mês por departamento |
| `2026-11-06_acougue_3meses.py` | vendas do açougue nos 3 últimos meses completos × os 3 anteriores: mês a mês, subseção, ranking, altas/quedas, novos e sumidos (PDF + Excel) |
| `2026-11-06_acougue_set_out.py` | açougue em set e out/2026, granel (todo código de barras de 4 dígitos, ovos inclusive) × empacotado: mês a mês, subseção, listas de produtos vendidos separadas (todo o granel, depois todo o empacotado), cada uma por grupo (bovino, frango, suíno, embutidos, ovos e outros) do mais ao menos vendido, altas/quedas e gráfico mensal do ano por tipo (PDF + Excel) |
| `2026-12-07_acougue_2_ultimos_meses.py` | o mesmo de set/out, sempre para os **dois últimos meses fechados** (anteriores ao mês corrente e não parciais), escolhidos a cada execução; rótulos, dias do mês e notas saem dos meses. Saída `acougue_<mês1>_<mês2>` |
| `2026-11-10_pneus_titan_fan.py` | pneus de moto com "Titan"/"Fan" no nome, 3 últimos meses completos × os 3 anteriores: ranking por unidades, posição/medida, marca, sem venda e os de mesma medida sem o termo no nome (PDF + Excel). Quantidade 0 com valor na Curva ABC é estimada pelo preço (marcada com *) |
| `2026-11-11_vencidos_friobom.py` | vencidos da FRIOBOM registrados de 01/08/2026 em diante: mês a mês, por nota de vencido no ERP, por produto e a lista completa com situação da baixa (PDF + Excel). `FORNECEDOR`/`DESDE` no topo trocam o fornecedor e o início |
| `2026-11-06_acougue.py` | açougue + visão dos perecíveis: mês a mês, destaques, parados, pontos de atenção (PDF + Excel). O universo é a classificação EFETIVA na estrutura nova (ERP se o trio já é válido, senão o destino do lote de reclassificação) |

## Rodar

```bash
python relatorios/2026-11-06_exemplo_catalogo.py
```

## Onde está cada dado (`_base.BANCOS`)

| Apelido | Banco | O que tem |
|---|---|---|
| `catalogo` | `dados/catalogo.db` | `produtos`: código de barras, código interno, descrição, custo, venda, NCM, dep/sec/sub, datas de entrada/cadastro; `importacoes` |
| `vendas` | `dados/relatorios/vendas.db` | `relatorios` (um por mês, total geral) e `vendas` (mês, código, código de barras, descrição, qtd, valor, classe ABC) |
| `vencidos` | `dados/vencidos.db` | `avisos`, `vencidos`, `rebaixas` |
| `perdas` | `dados/perdas.db` | `perdas` |
| `debitos` | `dados/debitos.db` | `empresas`, `debitos`, `pagamentos`, `alocacoes` |
| `fornecedores` | `dados/fornecedores.db` | `fornecedores` (nº no RADGe, CNPJ) |
| `reclassificacao` | `dados/reclassificacao.db` | `itens` do lote de reclassificação |
| `agente` | `dados/agente.db` | pedidos e log do agente do ERP |

Ligações úteis:
- vendas ↔ catálogo: `vendas.codigo = produtos.codigo_interno` (exato,
  inclusive balança). Por código de barras, os zeros à esquerda diferem
  (`0000042360407` × `42360407`) — compare sem os zeros, sabendo que no
  catálogo o zero às vezes separa cadastros diferentes.
- Nomes de departamento/seção/subseção: `nome_dep`, `nome_sec`, `nome_sub`
  (de `dados/estrutura_grupos.json`).
- Cruzar bancos **em memória** (dict pelo código), não com `anexar` + JOIN:
  o catálogo não tem índice em `codigo_interno` e, só leitura, não dá para
  criar — o JOIN vendas × catálogo leva ~2 min; o dict, segundos.

Bibliotecas já instaladas no projeto e liberadas para os relatórios:
`openpyxl` (Excel) e `reportlab` (PDF).
