# CLAUDE.md — Sistema de Ferramentas

Guia de contexto para desenvolvimento assistido (Claude Code). Descreve a
arquitetura, convenções e armadilhas reais deste projeto. Leia antes de editar.

---

## 1. Visão geral

Aplicação web interna de um supermercado, em **Flask**, que reúne várias
ferramentas operacionais numa só interface. Roda num PC da loja e é acessada
pelo navegador de outros dispositivos (celulares/tablets/PCs) pela **rede
local**. Idioma do projeto: **português (pt-BR)** — nomes de rotas, variáveis,
templates e mensagens são em português; mantenha esse padrão.

> **O sistema NÃO é um ERP** (decisão do usuário, 03/11/2026). Ele é o registro
> das atividades do escritório que depois são **lançadas no ERP** (RADGe):
> perda, rebaixa, vencido, débito. Não faz entrada de mercadoria, estoque nem
> pedido de compra. Funcionalidade nova segue o mesmo modelo: **registrar aqui
> → marcar "lançado no ERP" com a referência**. Proposta que transforme o
> sistema em ERP (ruptura, sugestão de compra, validade no recebimento) está
> fora de escopo.

Ferramentas atuais, agrupadas por setor:
- **Cadastro:** calculadora de preço, placas de oferta, placas hortifruti,
  relatórios de venda, **controle de vencidos** (avisos → vencidos → baixa),
  **rebaixa de vencidos** e **perdas da loja** (seção 20).
- **Loja:** lote e vencimento.
- **Financeiro:** débitos, pagamentos e alocações (acompanhamento de quitação
  NF-a-NF).
- **Sistema:** login/usuários, backup/restauração e o certificado do HTTPS.

Algumas ainda são *placeholders* (ver seção 10).

> **Dados de produto e de venda vêm do banco do ERP** (03/12/2026, seção 24):
> o sistema LÊ o SQL Server do RADGe (somente leitura) e mantém as cópias
> locais `catalogo.db` e `vendas.db` atualizadas sozinho. O que é da loja
> (vencidos, avisos, débitos, perdas, rebaixas...) continua só nos bancos
> locais. O TXT do catálogo e o PDF da Curva ABC ficaram como alternativa.

> **Acesso protegido por login.** Há uma guarda global (`before_request`) que
> exige sessão para tudo, menos `/login`, `/setup` e estáticos. No primeiro
> acesso (banco de usuários vazio) o sistema leva para `/setup` para criar o
> administrador. A guarda é **fail-closed** desde 03/11/2026: se o módulo de
> auth não carregar, as telas respondem 503 (só a API dos agentes, que tem
> token próprio, continua). Antes era fail-open — o sistema ficava no ar SEM
> login, com débitos abertos para a rede.

---

## 2. Stack e como rodar

- **Python 3.13**, Flask 3.
- **Dois entrypoints:**
  - `app.py` — desenvolvimento. Sobe o servidor de dev do Flask na **porta
    5000** (`python app.py`). Mostra o IP local no terminal.
  - `server.py` — produção. **waitress** na **porta 80** (HTTP) e **cheroot**
    na **porta 443** (HTTPS com a CA da loja, seção 21), no mesmo processo, 16
    threads (`SERVIDOR_THREADS`). É este que roda como serviço Windows via
    NSSM. Erros também vão para `logs/sistema.log` (rotação 5 × 5 MB).
- **Persistência:** sem banco central único, mas o padrão hoje é **SQLite** por
  módulo (ver seção 6). Débitos, relatórios, usuários e vencidos usam SQLite;
  layouts de placa usam JSON. Todos os bancos SQLite ganham backup automático
  (ver seção 13).

Rodar em desenvolvimento:
```bash
pip install -r requirements.txt
python app.py          # http://localhost:5000
```

Rodar como em produção (local):
```bash
python server.py       # http://localhost:80 e https://localhost:443
```

Testes (seção 22) — nunca tocam em `dados/`:
```bash
python -m unittest discover -s tests -t .
```

### Dependências (`requirements.txt`)
**Versões fixas** (`==`, 03/11/2026): reinstalar numa máquina nova não pode
trazer uma versão diferente calada. Para atualizar: sobe a versão, roda os
testes, reinicia o serviço.
- `flask` (+ `werkzeug`, `jinja2`) — framework web.
- `waitress` — servidor de produção, HTTP (porta 80).
- `cheroot` — HTTPS (porta 443). Sem ele o HTTP sobe sozinho.
- `cryptography` — gera a CA da loja e o certificado do servidor.
- `pillow` — geração/manipulação de imagens das placas de oferta.
- `pdfplumber` — extração dos relatórios Curva ABC em PDF.
- `openpyxl` — leitura/escrita de planilhas Excel.
- `reportlab` — relatórios em PDF.
- `pyodbc` — leitura do banco do ERP (seção 24). O driver ODBC "SQL Server"
  que vem com todo Windows basta. Sem o pacote, nada sai do ar.

---

## 3. Estrutura de pastas

```
sistema_ferramentas_refatorado/
├── app.py                 # entrypoint dev + rotas diretas (menu, cadastro, loja)
├── server.py              # entrypoint produção (waitress, porta 80)
├── requirements.txt
├── CLAUDE.md              # este arquivo
│
├── scripts/               # CAMADA DE LÓGICA (sem Flask, exceto *_routes.py)
│   ├── __init__.py
│   ├── debitos.py             # lógica + persistência (SQLite) de débitos
│   ├── debitos_routes.py      # Blueprint /debitos
│   ├── fornecedores.py        # cadastro central de fornecedores (seção 14)
│   ├── fornecedores_routes.py # Blueprint /fornecedores (página + APIs do seletor)
│   ├── gerador_layouts.py     # motor de layouts de placas (Pillow)
│   ├── gera_imagem.py         # geração de imagem de oferta (modelo antigo)
│   ├── gera_imagem_v2.py      # geração de imagem de oferta (modelo novo)
│   ├── gera_pdf.py            # monta PDF final das placas
│   ├── gira_imagem.py         # rotaciona/adiciona borda às imagens
│   ├── layouts_routes.py      # Blueprint /layouts (placas de oferta)
│   ├── curva_abc.py           # EXTRAÇÃO TESTADA de PDF Curva ABC (NÃO ALTERAR — seção 7)
│   ├── relatorios_vendas.py   # lógica + persistência (SQLite) de relatórios
│   ├── relatorios_routes.py   # Blueprint /relatorios
│   ├── reclassificacao.py     # fila + curadoria + controle do agente (seção 10-B)
│   ├── reclassificacao_estrutura.py  # estrutura merceológica e validação do trio
│   ├── reclassificacao_routes.py  # Blueprint /reclassificacao + API por token
│   ├── db_util.py             # preparo do esquema SQLite uma vez por processo
│   ├── perdas.py / perdas_routes.py   # perdas da loja (seção 20)
│   ├── vencidos_rebaixa.py    # rebaixa do que vai sobrar no vencimento (seção 20)
│   ├── erp_sql.py             # conexão SOMENTE LEITURA ao SQL Server do ERP (seção 24)
│   ├── erp_sync.py            # ERP -> catalogo.db / vendas.db / nº de fornecedor
│   ├── erp_routes.py          # Blueprint /sistema/erp (situação + sincronizar agora)
│   ├── estrutura.py / estrutura_routes.py  # estrutura merceológica editável (seção 25)
│   └── certificado.py / certificado_routes.py  # CA da loja + /certificado (seção 21)
│
├── templates/             # CAMADA DE VIEW (Jinja2, todas estendem base.html)
│   ├── base.html              # layout + DESIGN SYSTEM (paleta, responsivo) — seção 8
│   ├── index.html             # menu principal (grade de ferramentas + busca)
│   ├── cadastro/              # calculadora, placas_ofertas, placas_hortifruti, registro_perda
│   ├── loja/                  # lote_vencimento
│   ├── debitos/               # debitos_index, debitos_empresa
│   ├── layouts/               # index, cadastrar, gerar
│   ├── relatorios/            # index (processar PDFs + consultar por código de barras)
│   └── reclassificacao/       # painel do lote + console das máquinas, curadoria
│
├── agente/                # AGENTES SEM TELA que controlam o RADGe na máquina do
│   │                      #   operador (pywinauto) — ver agente/README.md
│   ├── reclassificacao.py     # agente da reclassificação (seção 10-B)
│   └── erp.py                 # base comum: mapa -> controle, digitar, diálogos
│
├── assets/                # estáticos servidos em /assets/<arquivo>
│   ├── *.ttf                  # fontes das placas (Anton, ChelseaMarket, impact)
│   ├── fonts/                 # IBM Plex woff2 da interface (seção 8) — único
│   │                          #   pedaço de /assets acessível sem login
│   ├── *.png/.jpeg            # modelos de placa
│   └── layouts/*.json         # DEFINIÇÕES DE LAYOUT das placas (dados persistidos)
│
├── dados/                 # dados de runtime
│   ├── debitos.xlsx           # base de débitos/bonificações
│   ├── reclassificacao.db     # estado do lote de reclassificação (seção 10-B)
│   ├── estrutura_grupos.json  # departamentos > seções > subseções (referência)
│   └── relatorios/            # criado em runtime pelo módulo de relatórios
│       ├── entrada/  processados/  saida/   # fluxo de PDFs
│       └── vendas.db          # banco SQLite consolidado
│
├── uploads/               # uploads temporários (ex.: lista de produtos das placas)
├── outputs/               # saídas geradas (ofertas_<id>.pdf, guardados 1 dia)
└── tests/                 # unittest; ambiente.py isola os bancos (seção 22)
```

---

## 4. Arquitetura — padrão de 3 camadas

Cada módulo grande segue a mesma separação. **Siga este padrão ao criar um
módulo novo.**

1. **Lógica** (`scripts/<modulo>.py`): regras de negócio + persistência. Não
   importa Flask. Funções puras e testáveis.
2. **Rotas** (`scripts/<modulo>_routes.py`): um **Blueprint** Flask com
   `url_prefix="/<modulo>"`. Só orquestra request/response e chama a camada de
   lógica. Registrado em `app.py`.
3. **View** (`templates/<modulo>/*.html`): estende `base.html` e preenche os
   blocos. JS de página no bloco `extra_scripts`.

Blueprints registrados em `app.py` via **registro tolerante** (`registrar_modulos`):
cada módulo é importado isoladamente num try/except. Se um módulo tiver erro de
import/sintaxe, ele é **pulado com um aviso** (`MODULOS_COM_FALHA`) e os demais
continuam funcionando — mexer num módulo não derruba o sistema inteiro. A lista
de módulos fica em `MODULOS`:
```python
MODULOS = [
    ("scripts.auth_routes",       "auth_bp"),       # /login, /setup, /sistema/usuarios
    ("scripts.debitos_routes",    "debitos_bp"),     # /debitos
    ("scripts.layouts_routes",    "layouts_bp"),     # /layouts
    ("scripts.relatorios_routes", "relatorios_bp"),  # /relatorios
    ("scripts.vencidos_routes",   "vencidos_bp"),     # /vencidos
    ("scripts.fornecedores_routes", "fornecedores_bp"), # /fornecedores (APIs)
    ("scripts.catalogo_routes",   "catalogo_bp"),     # /catalogo (APIs)
    ("scripts.backup_routes",     "backup_bp"),       # /sistema/backup
    ("scripts.reclassificacao_routes", "reclassificacao_bp"),  # /reclassificacao
    ("scripts.agente_erp_routes", "agente_bp"),       # /agente (seção 18)
    ("scripts.certificado_routes", "certificado_bp"),  # /certificado (público)
    ("scripts.perdas_routes",     "perdas_bp"),       # /perdas (seção 20)
    ("scripts.erp_routes",        "erp_bp"),          # /sistema/erp (seção 24)
    ("scripts.estrutura_routes",  "estrutura_bp"),    # /estrutura (seção 25)
]
```
Ao adicionar um módulo novo, some uma entrada aqui — **não** volte a importar o
blueprint no topo do arquivo. As rotas de `cadastro/*` (calculadora) e `loja/*`
ainda estão diretas no `app.py`; ao evoluí-las, considere movê-las para
blueprints próprios.

---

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
- `debitos` — o que a empresa deve (vencimento por NF ou rebaxa). Acumula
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

---

## 6. Persistência (mista — atenção)

Não há um banco único. Cada módulo persiste de um jeito:

| Módulo            | Onde                          | Formato |
|-------------------|-------------------------------|---------|
| Débitos/pagamentos/alocações | `dados/debitos.db` | SQLite |
| Fornecedores (cadastro central) | `dados/fornecedores.db` | SQLite |
| Catálogo de produtos (espelho do ERP, lido do SQL do ERP) | `dados/catalogo.db` | SQLite |
| Produtos vencidos + rebaixas | `dados/vencidos.db`  | SQLite |
| Perdas da loja    | `dados/perdas.db`             | SQLite |
| CA da loja e certificado HTTPS | `dados/tls/`     | PEM (a chave da CA vai no backup, nunca no git) |
| Usuários + SECRET_KEY | `dados/sistema.db` + `dados/secret.key` | SQLite + arquivo |
| Layouts de placa  | `assets/layouts/*.json`       | JSON |
| Relatórios venda (lido do SQL do ERP) | `dados/relatorios/vendas.db`  | SQLite |
| Conexão com o banco do ERP (tem a senha) | `dados/erp_sql.json` | JSON (fora do git e do backup) |
| Situação da sincronização com o ERP | `dados/erp_sync.json` | JSON |
| Reclassificação merceológica | `dados/reclassificacao.db` | SQLite |
| Agente geral do ERP (máquinas, pedidos, log, mapa) | `dados/agente.db` | SQLite |
| Estrutura merceológica (editável, seção 25) | `dados/estrutura.db` | SQLite |
| Semente da estrutura (versionada; só lida quando o banco nasce) | `dados/estrutura_grupos.json` | JSON |
| Backups           | `backups/<banco>/*.db`        | cópias SQLite datadas |
| Uploads temporários | `uploads/`                  | arquivos soltos |
| Saídas geradas    | `outputs/`                    | PDF/imagens |

> O antigo `dados/debitos.xlsx` é legado e não é mais usado. A tabela
> `bonificacoes` foi migrada (não destrutivamente) para `pagamentos`; a
> migração roda sozinha ao abrir o banco e é idempotente.

**Convenções de confiabilidade (siga em módulos que gravam dado que importa):**
- Datas em **ISO** (`AAAA-MM-DD HH:MM:SS`) para ordenação correta; formate para
  exibição com um `data_fmt`.
- **Soft-delete** (`excluido_em`/`excluido_por`), nunca `DELETE` físico; filtre
  `WHERE excluido_em IS NULL` nas consultas.
- **Auditoria**: registre criar/excluir na tabela `auditoria` com o `usuario`
  (vindo de `session.get("usuario")` na camada de rotas).
- `PRAGMA busy_timeout = 5000` na conexão (evita erro imediato sob concorrência).
- **Esquema preparado UMA vez por processo**: no `_conn()`, chame
  `db_util.preparar(conn, BANCO, _init_schema)` em vez de `_init_schema(conn)`.
  Antes cada conexão rodava CREATE/ALTER/backfill — o de usuários, em TODA
  requisição. `preparar` é reentrante (o init de vencidos abre o banco de
  fornecedores) e `backup.restaurar` chama `db_util.esquecer` (a cópia pode
  ter um esquema mais antigo).

Ao criar um módulo novo, prefira **SQLite** quando houver consulta/cruzamento de
dados (é o caminho adotado no módulo mais recente). Excel/JSON só quando o
artefato em si precisa ser aberto por humanos.

---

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

---

## 8. Design system / frontend

Todo o visual mora em `templates/base.html`. **Mudar os tokens lá reskinna o
sistema inteiro**, pois todos os templates estendem `base.html`.

### Direção atual — "Painel de precisão" (30/10/2026)
Substituiu o "Corporativo Navy". Mockups aprovados:
https://claude.ai/artifact/HfNZB6pLA9zPw8AS6GZqPX
- **Base neutra levemente esverdeada e UM acento só, azul-cobalto `#2443C4`,
  reservado para ação e link** (botão primário, link, foco, item ativo do menu,
  o destino proposto na curadoria). O navy saiu. Estado/seleção NÃO usa o
  cobalto cheio: `.seg`/`.fseg` marcados "levantam" para a superfície com
  borda; chip de mês marcado é `--accent-soft` + borda.
- **Barra superior = a própria superfície** (branca no claro, grafite no
  escuro) com borda inferior de 1px. Nada de fundo de cor fixa.
- **Forma:** `--radius` 6px (cartão) / `--radius-sm` 4px (botão, campo, pill);
  bordas de 1px; **quase nenhuma sombra** — só o que flutua (modal, menus,
  painel de voz) usa `--shadow-pop`.
- **Títulos de seção:** texto pequeno em `--muted` **sobre uma linha de 2px em
  `--ink`** (`.card-title`, `.card-head`, cabeçalho do `.modal`, do `.ledger` e
  das tabelas). **Sem caixa alta espaçada em lugar nenhum** — rótulo, pill, tag,
  badge, cabeçalho de tabela: tudo em caixa normal. Valor que vem do banco em
  maiúsculas (confiança "ALTA") é reescrito na tela ("Alta").
- **Pesos:** 400/500/600 — são os arquivos de fonte que existem. 650/700 caem
  em 600 de qualquer jeito; não use.

### Tokens (mesmos nomes de antes)
Definidos no `:root` de `base.html`; o escuro em `html[data-theme="escuro"]`
(switch no header, persistido em `localStorage.tema`, aplicado antes do paint
por um script inline no `<head>`). **O tema claro é o padrão.**
- Superfícies: `--bg`, `--surface`, `--surface-2`, `--surface-3`, `--line`, `--line-2`.
- Texto: `--ink`, `--ink-2`, `--muted`.
- Marca: `--brand`/`--accent` (cobalto) + `--brand-2`/`--accent-2` (hover),
  `--accent-soft` (fundo suave), `--on-brand`, `--glow` (anel de foco).
- Barra: `--appbar: var(--surface)`, `--appbar-ink: var(--ink)`,
  `--appbar-muted: var(--muted)`. São resolvidos no próprio `<html>`, então
  acompanham o tema escuro sem ser redefinidos no bloco escuro.
- Semânticas: `--success`, `--warning`, `--danger` (+ `-bg`).
- Aliases mantidos: `--amber`→`--accent`, `--amber-btn`→`--brand`,
  `--amber-ink`→`--on-brand`, `--amber-2`→`--accent-2` (+ `--graphite`,
  `--gray`, `--border`...). Template antigo que usa âmbar vira cobalto sozinho
  — em código novo, use os nomes novos.
**Use sempre as variáveis, nunca hex cravado** — um hex claro cravado quebra o
tema escuro (e vice-versa). Ambos os temas precisam funcionar em toda tela nova.
Hex que sobraram de propósito: o overlay escuro de seleção de área e as cores
de pré-visualização do editor de placas (`layouts/cadastrar.html`), e
sombras/fundos pretos translúcidos — escuros nos dois temas por desenho.

### Tipografia
- **IBM Plex Sans** (texto, `--sans`) e **IBM Plex Mono** (`--mono`), com
  fallback Segoe UI / Consolas. Corpo 16px.
- **Auto-hospedadas** em `assets/fonts/` (woff2, subconjunto latin, que cobre
  os acentos do português; licença em `assets/fonts/OFL.txt`): Sans 400/500/600
  e Mono 400/500, via `@font-face` com `font-display: swap`. **Nada de Google
  Fonts nem CDN** — os aparelhos da loja podem estar sem internet.
- **A tela de login carrega as fontes sem sessão**: `ASSETS_PUBLICOS =
  ("fonts/",)` em `auth_routes.py` libera SÓ `assets/fonts/`. **Nunca libere o
  endpoint `assets` inteiro** — a pasta guarda também planilha de vendas da
  loja (`PLANILHA VENDAS PERÍODO PROMOCIONAL.xlsx`).
- **Mono é para VALOR** (dinheiro, quantidade, NF, código de barras, CNPJ,
  CodGrp) — classe `.num`. Rótulo pequeno não vai em mono.
- **Algarismos tabulares em todo valor**: `font-variant-numeric: tabular-nums`
  já está no `body`, e o `.num` repete.

### Componentes (`base.html`)
Reutilize antes de criar novos.
- `.card` (+ `.card-flush`/`.card-head`/`.card-body`/`.card-title`).
- `.btn`: `.btn-primary` = cobalto, `.btn-secondary` = superfície com borda
  `--line-2`, `.btn-danger`, `.btn-sm`. `<a class="btn">` não fica sublinhado.
- `.pill` (`p-aberto`/`p-parcial`/`p-quitado`): a cor sobre o próprio `-bg`,
  sem borda. Escreva o texto em caixa normal ("Quitado").
- `.stat-card` (`s-danger`/`s-success`/`s-amber`): número grande em mono e a cor
  do estado **no próprio número** (a faixa colorida no topo saiu). O número
  encolhe com a largura do cartão (`container-type` + `cqi`) em vez de quebrar a
  linha — "R$ 9.190,43" num cartão de grade de 6 colunas não cabe a 26px.
- **`.resumo`** (novo): poucos números grandes numa faixa só, separados por
  1px (`.resumo-item` / `.resumo-rot` / `.resumo-v` [`v-danger`/`v-success`/
  `v-zero`] / `.resumo-sub`; `--n` = colunas). Para números que contam uma
  história junta (em aberto, abatido, crédito livre); `.stat-card` fica para
  painéis de muitos indicadores.
- `.seg` / `.fseg` (marcado = superfície + borda, não cobalto), `.chip`, `.tag`,
  `.badge`, `.alertx`, `.search`, `.ingrp` (prefixo R$), `.ledger`
  (`.lg-head`/`.lg-row`), `.metric`, `.result-box`, `.upload-area`,
  `.spinner`, `.btn-lixo`, `.icon-btn`, `.empty-state`.
- **Modal global** (`.modal-overlay`/`.modal` + `abrirModal`/`fecharModal`/
  `fecharSeFundo`): o fundo só fecha se o clique **começou** no fundo
  (`window._pressAlvo`, evita perder o formulário ao arrastar seleção para fora)
  e **Esc com campo focado não fecha**, só tira o foco (protege digitação e
  leitores de código de barras com sufixo ESC). O módulo de relatórios tem
  handlers próprios com a mesma regra.
- Foco de teclado: anel `--glow` (`:focus-visible`); `prefers-reduced-motion`
  desliga transições e animações.

### Responsividade
- `--maxw: 1120px` (largura do app no desktop), `--maxw-read: 880px` (coluna de
  leitura p/ formulários), `--pad-x` fluido via `clamp()`.
- Cartões de conteúdo (`main > .card`) ficam numa coluna centralizada legível.
  Para um bloco ocupar a largura toda, use `.full` (atenção: ela é
  `max-width: none !important` e anula qualquer `max-width` do próprio
  elemento).
- **Nada pode empurrar a página para o lado no celular.** Abaixo de 600px os
  botões da página (`header_actions`) descem para baixo do título e a barra de
  cima esconde "· Ferramentas" e o nome do usuário (fica a inicial).

### Padrões das telas (decididos no redesign)
- **Menu (`index.html`)**: índice por setor (lista com ícone, nome e uma linha
  de descrição; 1 → 2 → 3 colunas) e, no topo, a **faixa "pendente"** — o único
  destaque da página. Ela lê, no navegador, as APIs que as telas já usam:
  curadoria (`/reclassificacao/curadoria/api/fila?so_ativos=1&limite=1` →
  `resumo.pendentes_ativos`) e máquinas (`/agente/painel/api/estado`, só com
  `perm.agente`). O fechamento de débitos é um lembrete do mês anterior **sem
  número**: débitos não têm API de resumo, e a faixa não inventa dado. API que
  falha vira "—", e o item continua sendo link. Cada item mantém `data-nome`
  (a busca depende dele) e os `id="setor-*"` (o menu de cima aponta para eles).
- **Débitos**: `.resumo` com em aberto / abatido / crédito livre. Na página da
  empresa, "Abatido no mês" é a soma do pago **nos débitos do mês filtrado**
  (regra de competência do relatório); sem filtro, "em todos os meses". A lista
  de empresas não tem mês, então lá é sempre "todos os meses". O **aviso de
  crédito livre cruza os vendedores antes de prometer**: só oferece "Aplicar"
  quando há crédito e débito em aberto do MESMO vendedor (o "Aplicar" chama
  `alocar/auto` só para esses créditos); com vendedores diferentes, explica por
  que não dá; com filtro de mês, manda ver todos os meses em vez de afirmar.
  Cada débito tem barra de quitação ("pago X de Y") e os pagamentos dentro do
  bloco.
- **Curadoria (conferência)**: produto grande; "Hoje no ERP" ao lado do
  "Destino proposto" — só o destino leva a borda de 2px no acento. Teclas
  visíveis nos botões (Enter, D, P, X, Z, H; L na oferta de lote). **Abaixo de
  600px os botões viram barra fixa no pé da tela** e as letras dos atalhos somem
  (celular não tem teclado).
- **Relatórios**: a consulta é uma **tabela pivotada** produto × mês, montada no
  cliente com o que a API já devolve (mesma janela do Excel). **Produto preso à
  esquerda e Total preso à direita** — com 10 meses a tabela não cabe nem a
  1280px e só os meses rolam. "—" = sem venda no mês (o produto existe). Clicar
  no produto abre o gráfico numa linha logo abaixo.

### Convenções de template
Todo template começa com:
```jinja
{% extends "base.html" %}
{% block title %}...{% endblock %}
{% block header_title %}...{% endblock %}
{% block breadcrumb %}<a href="/">Menu principal</a> · ...{% endblock %}
{% block extra_head %}<style>...</style>{% endblock %}
{% block content %}...{% endblock %}
{% block extra_scripts %}<script>...</script>{% endblock %}
```
Helpers globais já disponíveis em `base.html`: `postJSON(url, data)`,
`brl(valor)` (moeda BRL), o drag-and-drop automático de `.upload-area`, o
seletor de fornecedor `fornecedorPicker(input, opts)` (CSS `.fpick` — seção 14)
e **`intervaloVisivel(fn, ms)`** — use-o em vez de `setInterval` para consultar
o servidor: com a aba escondida não roda nada e, ao voltar, atualiza na hora.
Abas esquecidas consultando a cada 4 s esgotavam as threads do servidor.
Filtros Jinja do `app.py`: `brl` e **`num_br`** (`2.5` → `2,5`; `num_br(1)` fixa
as casas) — número na tela leva vírgula, nunca `'%g' | format`.

### Outras regras de UI
- **Ícones:** SVG **inline** de linha (não emoji, não CDN). Decisão
  intencional: os aparelhos da loja podem não ter internet. Ao adicionar um item
  no menu, copie o padrão de `<svg>` já usado em `index.html`.
- O header some numa tela ao sobrescrever `{% block header %}{% endblock %}`
  (usado em login/setup).
- **Prints em `scripts/*.py`: só ASCII.** Com stdout em cp1252 (terminal
  Windows), um `print("✓")` derruba a requisição inteira com UnicodeEncodeError.
- **Produção guarda o template em cache.** O waitress roda sem debug: cada
  template é compilado na primeira vez que alguém abre a página e fica assim até
  o serviço reiniciar. Mexeu em template com o serviço no ar? Ele pode mostrar
  uma mistura de telas antigas e novas até o `nssm restart`.

### Como conferir uma tela
Nunca suba o app apontando para os bancos de `dados/` (o serviço da porta 80
está com eles abertos, e importar o `app` roda migrações). Copie o projeto e
os `.db` (pela API de backup do SQLite) para uma pasta à parte e sirva a cópia
numa porta própria. Screenshot pelo Edge sem janela:
`msedge --headless=new --window-size=1280,900 --screenshot=x.png <url>`.
**Ele não desce de 492px de largura**: para ver o celular de verdade, ponha a
página num `<iframe>` de 390px (o iframe tem viewport próprio, então as media
queries valem). Confira sempre os dois temas.
O jeito mais curto de servir uma cópia é `tests/ambiente.py` (`montar()` aponta
todos os bancos para uma pasta temporária) + `werkzeug.serving.make_server`;
para pular o login nessa cópia, ponha um `before_request` que preenche a
sessão NA FRENTE da guarda (`app.before_request_funcs[None].insert(0, f)`).

---

## 9. Convenções de código

- Português em nomes, comentários e mensagens ao usuário.
- Camada de lógica (`scripts/<modulo>.py`) **não importa Flask**.
- Caminhos sempre relativos à raiz do projeto via
  `BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))`
  (padrão já usado em `debitos.py`, `relatorios_vendas.py`, `gerador_layouts.py`).
- Pastas de runtime criadas com `os.makedirs(..., exist_ok=True)` — não comite
  conteúdo gerado.
- APIs JSON retornam `{"ok": bool, ...}` ou `{"erro": "..."}`; o frontend
  consome com `postJSON`.

---

## 10. Pendências e dívidas conhecidas

- **Placeholders** (retornam `{"status": "em breve"}`): `placas-hortifruti/gerar`,
  `lote-vencimento/consultar`. As telas existem; falta a lógica. (O antigo
  placeholder `registro-perda` foi substituído pelo módulo real `/vencidos`; a
  rota antiga ainda existe no `app.py` mas o menu já aponta para `/vencidos`.)
- `cadastro/*` (calculadora) e `loja/*` ainda são rotas diretas no `app.py` —
  candidatas a virar blueprints.
- Typo proposital/legado: rota `/debitos/api/debito/rebaxa` (ver seção 5).
- Perdas: sem edição (pendente se exclui e registra de novo; lançada se
  desmarca antes). Departamento = o do catálogo HOJE, que muda com a
  reclassificação.
- Os agentes não se atualizam sozinhos: o `/agente` só AVISA a máquina com
  versão diferente da `agente/geral.py` do servidor.
- Sessão de 7 dias mantida de propósito (aparelhos da loja); a sessão de conta
  excluída cai na hora.
- Há arquivos de mídia do WhatsApp (`.ogg`, `.mp4`) espalhados na raiz, em
  `scripts/` e `templates/layouts/` — são lixo de desenvolvimento e podem ser
  removidos (o `.gitignore` já os ignora).

---

## 10-B. Reclassificação merceológica (`/reclassificacao`)

Incorporado em 28/08/2026, vindo do projeto `C:\dev\pythonprojects\reclassificador`.
Esta seção é autossuficiente: dá para desenvolver o módulo sem abrir o outro
projeto. O que estiver marcado como **contrato** é consumido por um programa que
mora fora daqui — mudar quebra ele em silêncio.

### O problema de negócio

O supermercado está migrando o cadastro para uma estrutura merceológica nova.
**65.876 produtos** estão em departamentos legados e precisam de departamento,
seção e subseção corrigidos no ERP RADGe. À mão, produto por produto, é
inviável.

Volumes: 27.414 ativos. Por confiança da sugestão: ALTA 38.506 · MÉDIA 18.710 ·
BAIXA 4.657 · REVISAR 4.003. O trabalho real são **26.096 ativos com destino**,
e **nenhum deles já está correto** — todo item da lista precisa mesmo mudar.
Desses, 16.852 são ALTA (podem rodar no automático) e 9.244 são MÉDIA/BAIXA, que
exigem confirmação humana e são o gargalo de verdade. O departamento 12 sozinho
é 47% do lote. A ~3 s por produto, são mais de 21 horas de máquina.

### A inversão (28/08/2026) — leia antes de tudo

O sistema tinha duas metades: esta, web, e um **programa de mesa** com janela
tkinter na máquina do operador. A janela sumiu. Não foi maquiagem:

```
ANTES  reservar -> [o operador confirma produto a produto, ERP parado] -> gravar
AGORA  curadoria no navegador -> reservar -> gravar sem parar para perguntar
```

A confirmação humana **não desapareceu; mudou de momento**. Continua havendo uma
pessoa por trás de cada gravação — só que ela decide antes, em lote, e não com o
ERP travado esperando. Três consequências que explicam quase todo o desenho
atual:

1. **`itens.pronto` é a fronteira, e ela é intransponível sem uma pessoa.**
   `reservar` só entrega `pronto=1`, e **nada nasce pronto** — nem os de
   confiança ALTA. Todo produto do lote espera confirmação em `/curadoria`.
2. **O programa da máquina virou um agente sem tela.** Ele pergunta o que fazer,
   executa e conta o que aconteceu. Ligar, pausar, configurar, ver o log: tudo
   no navegador.
3. **O gargalo virou trabalho paralelizável.** Ninguém mais precisa ficar
   sentado ao lado do ERP; qualquer pessoa cura de qualquer tela, inclusive fora
   do horário da loja.

### A confiança é indicativa, não é autorização

Decisão explícita do usuário (29/08/2026), depois de uma versão que liberava os
ALTA sozinhos: **nenhum produto é gravado no ERP sem alguém confirmar.**
ALTA/MÉDIA/BAIXA/REVISAR ordena a fila, escolhe a cor do rótulo e diz o quanto o
palpite da planilha merece atenção — só isso.

O porquê: o palpite acerta muito, mas "muito" não é "sempre", e `concluido` é
terminal. Um cadastro gravado errado no automático não tem desfazer, e ninguém
saberia que ele existe. 38.504 produtos ALTA gravados sem revisão é uma aposta
grande demais para um ganho que a curadoria em lote já entrega barato.

`_migrar` tem uma migração de uma vez só (marcada em
`config.migracao_curadoria_total`) que devolveu à curadoria os `pronto=1` sem
`curado_em` — isto é, os que a versão anterior tinha liberado sem ninguém olhar.
Itens já trabalhados e já curados não foram tocados.

### O que este módulo NÃO faz

**Ele não mexe no ERP.** Quem edita o RADGe é um **agente** (pywinauto) que roda
na máquina de cada operador e controla a janela do ERP por Win32 — coisa que
servidor web não alcança. **Desde 25/09/2026 ele mora neste repositório, em
`agente/`** (`reclassificacao.py` + a base `erp.py`; ver `agente/README.md`).
O projeto antigo `C:\dev\pythonprojects\reclassificador` queimou junto com o
HD em 24/09/2026 e não tinha cópia — o agente foi reescrito a partir deste
contrato, do log gravado no `agente_log` e do `config.mapa_erp`. É a **única**
parte que não roda no servidor; o código, porém, fica aqui para não se perder
de novo.

Na máquina do operador não se configura nada: o agente pede acesso sozinho e o
admin aprova no `/agente` (**pareamento**, seção 18). O `config.json` só guarda
o que o próprio agente grava (`servidor_url` padrão e `token_maquina`). Bloco,
simulação, limiar e até o **mapa dos campos do RADGe** vêm do servidor.

### Arquivos

- `scripts/reclassificacao.py` — fila, máquina de estados, curadoria, controle
  remoto do agente, tokens, leitura do xlsx e exportação. Sem Flask.
- `scripts/reclassificacao_estrutura.py` — a estrutura merceológica válida e a
  validação do trio (ver a armadilha abaixo). Sem Flask.
- `dados/estrutura.db` — a estrutura (departamentos, seções, subseções),
  **editável desde 03/12/2026** pela tela `/estrutura` (seção 25).
  `dados/estrutura_grupos.json` (8 · 35 · 114, no git) virou a semente dele e a
  reserva de `reclassificacao_estrutura` se o banco não abrir.
- `scripts/reclassificacao_routes.py` — blueprint: páginas das pessoas + API do
  agente.
- `templates/reclassificacao/index.html` — painel do lote e **console das
  máquinas** (estado ao vivo, botões, parâmetros, log).
- `templates/reclassificacao/curadoria.html` — a bancada de decisão.
- `dados/reclassificacao.db` — estado do lote. Entra no backup automático
  sozinho, porque o agendador varre todo `.db` dentro de `dados/`.

### A armadilha dos códigos (leia antes de mexer em destino)

O ERP guarda a classificação em três campos: `CodGrp1` = departamento,
`CodGrp2` = seção, `CodGrp3` = subseção. **Os códigos se repetem entre níveis
com significados diferentes:**

| Código | Como seção | Como subseção |
|---|---|---|
| 3 | Higiene Pessoal | Controle de Pragas |
| 22 | Cervejas | Bovinos |
| 28 | Casa Geral | Alimentos Naturais |
| 36 | Cozinha | Salgados |
| 82 | Cosméticos e Perfumaria | Sucos e Néctares |

Também colidem `6`, `7` e `9` entre departamento e seção/subseção.

Consequência: **um trio na ordem errada produz cadastro que o ERP aceita sem
reclamar e que está semanticamente errado.**

Isto **agora é validado no servidor**, em `reclassificacao_estrutura.Estrutura.
validar()`, chamada dentro de `curar` e de `aceitar_sugestao` — não na tela. O
`<select>` em cascata do navegador ajuda o curador a escolher certo; ele não é
quem garante. Quem grava é a API. Se o JSON sumir, `carregada` fica falso,
`validar` reprova tudo com mensagem clara e a curadoria trava — de propósito:
melhor recusar do que aceitar trio não verificado. (Conferido: os 61.871
destinos sugeridos pela planilha passam todos na validação.)

### Contrato da planilha de entrada

Arquivo `RECLASSIFICACAO_PRODUTOS_V3.xlsx`, aba `Lista de Trabalho`. As colunas
são localizadas **pelo nome no cabeçalho**, nunca pela posição (`COLUNAS` em
`reclassificacao.py`): se o layout mudar, o carregamento falha com mensagem
clara em vez de ler a coluna errada calado.

`Cód. Barras` (chave; texto, pode ter zero à esquerda, de 4 a 13 dígitos) ·
`Produto` · `Ativo` (SIM/não) · `Últ. mov.` · `CodGrp1/2/3 atual` ·
`CodGrp1/2/3` (destino) · `Confiança` (ALTA|MÉDIA|BAIXA|REVISAR) ·
`Base da sugestão`.

**"Ativo" = VENDEU de jan/2026 em diante** (30/10/2026), pelo banco de vendas
do módulo de relatórios (`dados/relatorios/vendas.db`, Curva ABC) —
`VENDA_DESDE` + `codigos_com_venda` em `reclassificacao.py`. Nem a coluna
`Ativo` nem a `Últ. mov.` da planilha valem mais (ambas continuam exigidas no
cabeçalho e guardadas, mas são ignoradas). Por que não a `Últ. mov.`: medido,
ela não é a última venda — 2.048 itens com "2025" venderam entre jan e jul/2026
e 437 com "2026" não venderam nada (movimentação de entrada/estoque, insumo de
padaria, unidade de compra como "BATATA DOCE CX 22KG"). Com a regra nova são
5.089 ativos (eram 2.248).
- Casamento por código **sem zeros à esquerda nos dois lados** (`_chave_cb`):
  `0000042360407` na planilha é `42360407` nas vendas. Aqui o falso positivo é
  barato (um item a mais na curadoria); no catálogo, onde o zero separa preço,
  a busca continua exata.
- Recalcula sozinho quando muda a **assinatura** das vendas (último mês +
  quantos códigos venderam; `config.ativo_criterio`): ao subir o sistema, ao
  importar a planilha e logo depois de **processar PDFs no /relatorios**
  (`recalcular_ativos`, chamado protegido em `relatorios_routes.api_processar`).
  Sem banco de vendas, ou sem mês de 2026 nele, **não mexe em nada** — zerar os
  ativos esconderia a curadoria inteira.
- Só a coluna `ativo` muda; estado, curadoria e reservas ficam. Item já
  confirmado que deixa de ser ativo continua confirmado, mas a rodada "só
  ativos" não o pega mais (21 de 111 na troca de critério).
- O caminho do `vendas.db` é montado aqui, sem importar `relatorios_vendas`:
  aquele módulo puxa o `pdfplumber`, e a reclassificação não pode cair por ele.

**Produtos que a planilha não trouxe** (30/10/2026; `incluir_do_catalogo`):
cruzando o catálogo, 7.410 produtos estavam com classificação fora da estrutura
nova e fora do lote — o departamento 3 inteiro (seção 35, um "balaio" de ~7 mil
itens: biscoito, chinelo, panela, tinta) e 306 trios inconsistentes dentro dos
departamentos novos (a armadilha dos códigos: `6/51/28`, `12/28/207`). Por
decisão do usuário entraram **só os 338 que venderam em 2026** (prioritários):
ativos, `pronto=0`, `REVISAR`, com o motivo em `sug_base` ("incluído do catálogo
em …: no ERP está em X, fora da estrutura nova (motivo)"); o motor de revisão
rodou só para eles (`revisar(somente=…)`) e sugeriu destino para 244. Repetir é
seguro (pula quem já está no lote, inclusive variante só de zeros). Os outros
~7.070 sem venda continuam fora; `incluir_do_catalogo(so_com_venda=False)` os
traria. Na curadoria, o "Hoje no ERP" de trio inconsistente mostra o motivo em
vez de nomes soltos de cada nível, que pareceriam uma classificação válida.

A planilha é **semente, não estado**: depois da importação o que vale é o banco.
Reimportar é seguro — só acrescenta código que ainda não está lá e não encosta em
nada já trabalhado.

Duas armadilhas conhecidas: itens **REVISAR não têm destino** e entram como
`sem_destino` (e caem na curadoria, sem sugestão); e há **dois códigos de barras
repetidos** (`7898056270316`, `7896183901325`). Como `cod` é chave primária, a
segunda linha é descartada. Hoje os destinos das duplicatas são idênticos, então
não há perda — **se uma planilha futura trouxer duplicata com destinos
diferentes, isso precisa virar erro em vez de descarte silencioso.**

### A curadoria (`/reclassificacao/curadoria`)

**"Hoje no ERP" vem do catálogo** (30/10/2026; `_classificacao_do_erp` em
`reclassificacao_routes.py`), a foto do ERP, e não da planilha de agosto.
Quando o ERP diverge da planilha, a ficha diz o que a planilha dizia; quando o
ERP **já está no destino proposto**, avisa (aprovar só confirma o que já foi
gravado). Só leitura, só na tela — `dep_atual` no banco e o contrato do agente
não mudam. Catálogo fora do ar ou sem grupo: fica a da planilha.

É a metade que antes era o painel de confirmação do programa de mesa.

**A unidade da decisão é o produto, não o grupo.** A tela principal é uma
**conferência um a um**: um produto por vez, grande, com a classificação de hoje
e o destino proposto lado a lado, e uma tecla por decisão — `Enter` aprova, `D`
muda o destino, `P` pula, `X` descarta, `Z` desfaz o último.

Foi uma correção de rumo. Uma versão anterior era só a lista com "Confirmar
todos os N", e isso não é aprovação individual: é aprovação automática com um
nome atribuído — o mesmo que se acabara de tirar dos ALTA, com um clique a mais.

**O lote continua existindo, mas é oferecido, não oferecido de graça.** Depois de
`SEGUIDOS_PARA_OFERECER` (3) aprovações **seguidas para o mesmo destino**,
aparece "você aprovou 3 seguidos para X, faltam N iguais — aprovar o resto?"
(tecla `L`). A sequência é do **destino**, não do produto, e **qualquer coisa que
não seja aprovar a quebra** (`quebrarSequencia`): pular, corrigir o destino,
descartar, trocar de filtro. A oferta afirma "você viu N deste grupo e estavam
certos"; uma correção no meio torna essa afirmação falsa.

Detalhes que fazem o fluxo aguentar 27 mil produtos:

- **O `Enter` não espera a rede.** As aprovações entram numa fila local e sobem
  em lotes de 8 (ou a cada 1,5 s). Se o navegador fechar antes de subir, o
  produto continua pendente — o erro cai para o lado seguro, que é não aprovar
  nada sem querer.
- **A fila é buscada 200 por vez e recarregada quando faltam 25.** O `Enter`
  nunca encosta na latência.
- **O histórico (`H`) é a trilha das confirmações**, da mais recente para a
  mais antiga (`historico_curadoria`). Existe porque o `Z` alcança só o último,
  e o erro costuma ser percebido dois ou três produtos depois. Cada linha traz o
  **estado atual**, não só o que foi decidido: é ele que diz se ainda dá para
  mexer, e a tela **não oferece botão** no que já saiu de `livre` — mostrar um
  botão que vai falhar é pior do que não mostrar nenhum.
  - **`recurar(cod, dep, sec, sub)`** corrige o destino de um item **já
    confirmado** e ainda não trabalhado. Precisou existir porque `curar` recusa
    item confirmado de propósito (cai em `ja_curados`), e é essa recusa que
    impede dois curadores de se sobrescreverem. Corrigir é outra intenção.
  - **O desfazer do histórico passa `deliberado=True`.** O `Z` é cego (desfaz "o
    último", sem ver de quem é) e por isso exige dono; o botão do histórico
    mostra produto, destino e autor antes do clique, e avisa em voz alta quando
    a decisão é de outra pessoa. Gestos diferentes, regras diferentes.
- **`descurar(cods)` é o desfazer** e só funciona enquanto o item está `livre`.
  Assim que um agente reserva ou fecha, a janela fecha: voltar atrás no banco não
  desfaz o que já foi escrito no ERP. A tela mostra "tarde demais" com o estado.
  Sem desfazer, um fluxo de uma tecla ensinaria o curador a hesitar — que é
  exatamente o que o torna lento.
- Os atalhos **não disparam com um modal aberto nem com o foco num campo**: o
  "D" de "DOCE" digitado no motivo do descarte não pode abrir a tela de destino.

A **vista em lista** (`/curadoria/lista`) continua, para achar um produto pelo
nome ou varrer um departamento inteiro. Ela confirma em lote sem exigir a
sequência, e é de propósito: quem chega por busca já sabe o que está olhando.

```
sem_destino ─┐
             ├─curar / aceitar_sugestao─> livre + pronto=1  (agente pode pegar)
livre p=0   ─┘
             └─descartar────────────────> descartado        (fora do lote)
```

- **`aceitar_sugestao(cods)`** confirma o destino que a planilha sugeriu, para
  os itens marcados na tela. Passa pela validação mesmo assim: aceitar em lote é
  exatamente onde um trio inválido passaria batido. O que não valida volta em
  `recusados`, com o motivo.
- **A aprovação em lote mostra QUAIS produtos antes de gravar.** Era a única
  decisão cega que restava: o texto dizia quantos, nunca quais, e um item que
  caiu no grupo por engano passava junto sem ninguém saber. Hoje a tecla `L`
  abre a lista (`itens_do_destino`) com uma caixa por produto, todas marcadas, e
  o que for desmarcado **não vai**. A confirmação então usa
  `/curadoria/api/aceitar` com os códigos escolhidos — não `aceitar-destino` —,
  porque é isso que faz o desmarcar valer alguma coisa.
  - **A contagem vem da lista, não de aritmética.** Antes o botão mostrava
    `no_destino - _seguidos`, com `no_destino` medido quando a fila foi
    carregada; entre aquilo e o clique o curador já aprovou alguns e outra
    pessoa pode ter mexido no grupo. Ler os pendentes no momento do clique é a
    única forma de o número bater com a ação.
  - **Os desmarcados vão para a frente da fila local** (`_frente`), não para o
    fim: na ordem natural voltariam centenas de produtos depois (medido:
    posições 441 e 1300 num caso real), e quem desmarcou notou alguma coisa —
    decidir agora, com o grupo fresco, é o motivo de a caixa existir. Precisa
    ser lista à parte e não um `splice` em `_fila`: a fila é reconstruída a cada
    `carregar()`, e um item enfiado nela some no primeiro refetch.
- **`aceitar_destino(dep, sec, sub, confianca, so_ativos)`** confirma **todos**
  os pendentes daquele destino sem passar pela lista. Continua sendo o que o
  botão da **vista em lista** chama. Existe
  porque os grupos são grandes: o maior tem 1.216 itens e nenhuma página cabe
  isso. Os filtros passados são os mesmos da tela, e por isso o número do botão
  bate com o que a ação faz (verificado nas três combinações). O texto de
  confirmação repete os filtros em voz alta: confirmar centenas de produtos não
  pode depender de o curador lembrar que marcou "só ativos" minutos atrás.
- **`descurar(cods)`** desfaz uma confirmação ainda não trabalhada. Recusa o que
  já saiu de `livre` e devolve o estado em `tarde_demais`.
- **`curar(cods, dep, sec, sub)`** grava um destino escolhido à mão. É o caminho
  dos 4.003 REVISAR, que não têm sugestão.
- **`descartar(cods, motivo)`** tira do lote sem editar no ERP; some da vista,
  não da história (`reverter_descarte` traz todos de volta).
- A lista sai **na mesma ordem da fila de execução** (confiança, depois
  destino), de propósito: o lote vem agrupado por destino. Duas contagens por
  grupo, e elas querem dizer coisas diferentes: `iguais_a_seguir` é o que dá para
  marcar **nesta página**; `no_destino` é o tamanho do grupo **no lote inteiro**,
  e é ele que aparece no botão "Confirmar todos os N". Foi assim que o
  "confirmar em série" saiu do papel.
- **A tela começa escondendo os inativos** (`so_ativos`, marcado por padrão).
  Dois terços da fila são produtos inativos (38.462 de 65.874) e o agente nunca
  os pede — a rodada tem "só ativos" ligado. Curá-los é trabalho que não
  desbloqueia nada. Os números do topo contam só os ativos, com o total ao lado.
- **Concorrência entre curadores** é resolvida por não-sobrescrita, não por
  trava: `_aplicar_curadoria` só mexe em item ainda pendente e devolve
  `ja_curados` para o resto. Os filtros por departamento existem para elas se
  dividirem. Medido com dois curadores simultâneos (31/08/2026):
  - **aprovar o mesmo produto**: exatamente uma aprovação conta, a outra volta
    em `ja_curados`. Sem duplicar, sem apagar.
  - **item já reservado por um agente**: protegido nos dois caminhos —
    `descurar` devolve `tarde_demais`, `descartar` não altera nada.
  - **`descurar` só desfaz o que é seu.** Isto foi um defeito real: as duas
    telas entregam a MESMA lista, na mesma ordem, então ambas começam pelo mesmo
    produto. O segundo Enter vira no-op — e o `Z` seguinte desfazia a aprovação
    do primeiro, que não saberia de nada. Hoje `descurar` compara `curado_por` e
    devolve `de_outro`.
  - **A conferência mostra o trabalho perdido.** O contador desconta os
    `ja_curados` e avisa: sem isso a segunda pessoa aperta Enter, vê o número
    subir e descobre horas depois que não aprovou nada.

### Revisão das sugestões pelo histórico (30/10/2026)

`scripts/reclassificacao_revisao.py` (motor, sem Flask) + `FilaBanco.revisar`
+ botão "Revisar sugestões pelo histórico" no painel (prévia em modal, depois
"Aplicar"; rotas `/revisao/api/previa` e `/aplicar`, em `ENDPOINTS_AGENTE`).
Troca a **sugestão** dos pendentes ativos; **não aprova nada**. Na conferência,
o "vai" mostra a nova com a marca "sugestão revista pelo histórico".

- **Motor:** vizinhos por descrição (palavras pesadas pela raridade) com a
  semelhança **multiplicada** quando o NCM bate (8 > 6 > 4 dígitos). Votam
  confirmados (peso 8) e palpites da planilha (peso 1). Troca só com ≥60% dos
  votos e apoio ≥2. O NCM vem do **catálogo** (coluna opcional `ncm`, seção 17).
- **Por que assim (medido):** a planilha acertava 88,8% dos 4.186 confirmados;
  a revisão, 94,8% (conserta 291 dos 467 corrigidos à mão, troca para pior 42
  dos 3.719 certos). Duas versões anteriores falharam e explicam as regras:
  NCM **somado** como voto piorava (NCM largo puxa item de nome diferente);
  só confirmados como base dava trocas absurdas (vela → Puericultura) porque
  eles cobrem 71 das 114 subseções — por isso a planilha inteira vota, fraco.
- **`sug_*` guarda o palpite ORIGINAL da planilha**, e é ele que vota — nunca
  `dep_novo` já revisado (a revisão viraria prova de si mesma). Rodar de novo
  recalcula tudo e devolve à planilha o que perdeu apoio. A sugestão original
  dos 467 corrigidos antes desta data se perdeu (`dep_novo` era sobrescrito).
- **Aprovação leva o destino VISTO** (`esperado` em `/curadoria/api/aceitar`):
  a conferência guarda até 200 itens no navegador; se a revisão trocou a
  sugestão no meio, o item volta em `mudaram` e **não** é aprovado. Pedido sem
  `esperado` (tela antiga aberta) ainda aprova o que está no banco — recarregue
  as curadorias abertas antes de aplicar uma revisão.

### A fila

```
livre(pronto=1) ──reservar──> reservado ──> concluido   (terminal)
                                  │      └─> falhou     (pilha à parte, não volta sozinho)
                                  │      └─> simulado   (não contou como feito)
                                  └──prazo vence──> livre
```

O agente pede um bloco (padrão 100, definido no painel); o servidor seleciona e
marca como dele **na mesma transação**. A reserva é um **prazo, não uma trava**:
vale 20 minutos e o agente renova a cada 3 enquanto roda. Se a máquina travar, os
itens voltam sozinhos. A varredura de vencidos roda preguiçosamente na próxima
reserva, então não há timer no servidor.

Se o bloco vier todo de retomada, ele é **completado** com itens novos até a
quantidade pedida. Sem isso, um operador com pendências que não fecham receberia
sempre os mesmos itens e nunca avançaria.

`simulado` existe porque uma rodada em modo simulação não grava nada no ERP:
marcá-la como concluído faria a rodada de verdade pular o produto. Também não
volta sozinha à fila, senão a simulação giraria nos mesmos itens — o painel tem
botão para devolvê-la.

### Painel de andamento (30/10/2026)

O topo do `/reclassificacao/` é um painel de ANDAMENTO, feito para dar sensação
de progresso a quem faz a curadoria (tarefa repetitiva). O console das máquinas
continua inteiro logo abaixo, em `#console` ("Console das máquinas" no
cabeçalho). Mockups: linha "Reclassificação: acompanhamento do lote" em
https://claude.ai/artifact/HfNZB6pLA9zPw8AS6GZqPX. **Só lê**: nada ali aprova,
reserva ou grava.

- **`FilaBanco.andamento(usuario)`** (+ `andamento()` de módulo): etapas (as
  sete somam os ativos; `simulado` conta como "confirmado na fila", `concluido`
  inclui ja_correto/pulado), `pct_gravado`, `pct_inicio_do_dia`,
  `proximo_marco`, `curadoria`, `gravacao`, `ritmo` (10 dias úteis),
  `dias_seguidos_com_avanco`, `hoje_melhor_do_lote`, `departamentos` (por
  destino; zerados à parte em `departamentos_concluidos`), `mais_perto`,
  `maquinas`, `ultimos_gravados`, `lote_concluido_em`. **`andamento_leve()`**:
  só etapas, %, fila e máquinas, por GROUP BY.
- **Só ATIVOS** (coluna `ativo`, regra `VENDA_DESDE`); o total geral aparece
  só como texto auxiliar. Por isso o ritmo antigo parece vazio: a curadoria de
  ago/set foi quase toda em itens que hoje são inativos.
- **Fuso**: `FUSO` = America/Sao_Paulo, com queda para UTC-3 fixo (o Python do
  Windows não traz `tzdata`; o Brasil não tem horário de verão desde 2019).
  Dia útil = segunda a sexta; atividade de fim de semana entra nos "hoje" e no
  acumulado, não vira barra.
- **Horários**: `concluido_em` já existia (preenchido por `concluir`, no
  servidor) e cobre todos os concluídos; `curado_em`/`curado_por` idem. Nova
  coluna **`curado_acao`** (`aceitou`|`corrigiu`, gravada em
  `_aplicar_curadoria`, comparando com o destino que estava sugerido, e em
  `recurar`): é ela que conta "destinos que você corrigiu". Só existe para
  decisões a partir de 30/10/2026 — antes, a sugestão era sobrescrita ao curar.
- **Contas**: média da curadoria = confirmados nos 7 últimos dias úteis
  INCLUINDO hoje ÷ 7 (hoje pela metade puxa para baixo: a estimativa erra para
  o lado seguro). Estimativa em dias úteis = faltam decidir ÷ média; média zero
  → `None` e a tela não mostra estimativa. Segundos por produto = mediana dos
  intervalos entre conclusões seguidas da MESMA máquina na última hora, sem os
  acima de 60 s (`INTERVALO_MAX_S`). Estimativa da fila = fila × s ÷ máquinas
  vivas. `mais_perto` = primeiro departamento com faltam > 0, a
  `TEMPO_DECISAO_S` (13 s) por decisão.
- **Frases condicionais (nunca afirmar o que não é verdade)**:
  "é o gargalo" só se a estimativa da curadoria (1 dia útil = 8 h) passa a da
  fila; "Tudo o que for confirmado agora é gravado ainda hoje" só com máquina
  viva e fila acabando antes das 22h; "Hoje é o melhor dia do lote" contra TODOS
  os dias, não só os 10 do gráfico; "N dias úteis seguidos com avanço" só com
  N ≥ 3 (hoje sem avanço ainda não quebra a sequência); "Os itens dela voltaram
  para a fila" só para máquina sem contato cuja reserva INTEIRA venceu; "Seria
  o primeiro departamento concluído do lote" só se nenhum está zerado. Sem
  nada confirmado, o ritmo vira uma frase com o botão da curadoria; lote 100%
  gravado troca o topo por "Lote concluído" com a data.
- **Rotas** (nomes `painel_*`/`cur_*`, nunca `api_*` — seção "As duas
  autenticações"): `GET /painel/api/andamento` (completo, com o pesado em cache
  de 60 s por usuário, `_andamento_com_cache`, e o rápido sempre fresco;
  `?parte=leve` = só o leve) e `GET /curadoria/api/resumo-sessao?desde=<epoch>`
  (`resumo_sessao`). A página já chega com os dados (`andamento_inicial`);
  depois, leve a cada 4 s e completo a cada 60 s. Custo medido: ~80 ms o
  completo, ~35 ms o leve.
- **Resumo ao sair da curadoria**: botão "Encerrar sessão" no cabeçalho da
  conferência. Início da sessão só em memória (recarregar = sessão nova). Sobe a
  fila local (`enviarAgora`), pede o resumo e abre o modal global; zero
  confirmações → volta direto ao painel. Conta pelo estado ATUAL do banco
  (`curado_por` = a pessoa, `pronto=1`), então `ja_curados` e desfeitos não
  entram. Sem `beforeunload`: só aparece quando a pessoa clica.
- **Filtros pela URL na conferência**: `?dep=<código>` e `?conf=<ALTA|...>`
  preenchem os filtros que a tela já tem ("Curar só Bebidas", "Ver os sem
  destino").

### O controle remoto do agente

O agente não tem tela, então o painel é o console. Mora tudo em colunas de
`operadores`:

- **`comando`** (`rodar` | `pausar` | `parar`) — o que o agente deve fazer.
- **parâmetros da rodada**: `bloco`, `so_ativos`, `simular`, `pular_certos`,
  `limiar` (similaridade mínima entre a descrição na tela do ERP e a da
  planilha).
- **telemetria devolvida**: `agente_estado`, `agente_msg`, `agente_feitos`,
  `agente_atual`, `agente_em`. `listar_operadores` deriva `vivo` (falou há menos
  de 90 s) e troca o estado por `sem contato` quando o agente sumiu — sem isso
  um programa fechado no meio da rodada ficaria "rodando" para sempre na tela.
- **`agente_log`** — o log que antes rolava na janela do programa. Aparado em
  `APARA_LOG` (400) linhas por operador.
- **`config.mapa_erp`** — o mapa dos campos do RADGe, guardado no servidor.
  Instalar uma máquina nova passa a ser aprovar o acesso; recalibrar depois de uma
  atualização do ERP é editar um campo no painel em vez de ir de PC em PC.
  Vazio = cada agente usa o `config.json` local (rede de segurança).

O painel atualiza sozinho a cada 4 s (`/painel/api/estado`).

### As duas autenticações

As páginas das pessoas (painel e curadoria) usam a guarda de sessão normal. A
API do agente **não pode** usar sessão de navegador: autentica por **token** no
cabeçalho `X-Token`. Por isso os endpoints dela começam com
`api_` e o prefixo `reclassificacao.api_` está em `PREFIXOS_PUBLICOS`
(`auth_routes.py`), isentando-os da guarda de sessão — eles têm guarda própria em
`_guarda_token`.

**Nunca ponha em `PREFIXOS_PUBLICOS` uma rota que não cheque credencial
própria.** O prefixo isenta da sessão; não substitui autenticação.

**Corolário que morde:** nenhum endpoint que não seja do agente pode se chamar
`api_*`. Um `api_curar` ficaria gravável sem login. Os da curadoria se chamam
`cur_*`, com `/api/` só no **caminho** (assim um fetch deslogado recebe 401 JSON
em vez de um redirecionamento para a tela de login).

**O nome do operador vem do token, nunca do corpo da requisição.** Se viesse do
corpo, qualquer um se diria outro e fecharia produto alheio — e `concluido` é
terminal, não tem desfazer.

**Desde 29/09/2026 o token é o da MÁQUINA** (pareamento, seção 18), e o
operador é a própria máquina: `_guarda_token` aceita o token de operador antigo
e, se não for um, o de máquina do `agente.db` (`_operador_da_maquina`), criando a
linha em `operadores` na primeira vez (`garantir_operador`, comando `parar` —
aprovar dá acesso, não põe ninguém para rodar). Não há mais *Gerar token* aqui;
o botão "Revogar token antigo" (só admin) sobrou para os tokens por operador.
Revogar a máquina em `/agente` corta os dois agentes dela.

### Contrato da API (consumido pelo agente)

Base: `http://<servidor>/reclassificacao`. Todas exigem `X-Token`, menos `ping`.

| Rota | Corpo / query | Devolve |
|---|---|---|
| `GET /api/ping` | — | `{ok, servidor, agora}` — sem token, serve para testar o endereço |
| `GET /api/config` | — | `{comando, bloco, so_ativos, simular, pular_certos, limiar, lease_s, batimento_s, mapa_erp}` |
| `POST /api/status` | `{estado, msg, feitos, atual, maquina, log[], pedir_parada?}` | o **mesmo corpo de `/api/config`** |
| `GET /api/estado` | — | resumo do lote (ver `resumo()`) |
| `GET /api/eventos` | `limite` | lista de eventos recentes |
| `GET /api/item` | `cod` | `{existe, meu, estado, operador}` |
| `GET /api/todos` | — | `{linhas, contagem}` para exportação |
| `POST /api/reservar` | `{quantidade, so_ativos, confiancas, maquina}` | `{itens, expira_em, retomado, novos}` |
| `POST /api/renovar` | — | `{reservados, expira_em}` |
| `POST /api/concluir` | `{cod, situacao, dep, sec, sub, detalhe}` | `{ok, estado}` ou `{ok:false, motivo}` |
| `POST /api/liberar` | `{cods}` (ou nulo = tudo) | `{liberados}` |

`/api/status` responder o mesmo que `/api/config` é de propósito: o agente faz
uma ida por produto para reportar **e** receber ordem nova. Duas chamadas
dobrariam a conversa num laço que roda a cada 3 segundos.

**`pedir_parada` é a única ordem que anda no sentido contrário** — do agente
para o painel. É o **ESC segurado** na máquina do operador: o servidor vira o
`comando` para `parar` e registra "parar (ESC segurado na maquina)". Sem isso a
tecla de pânico não pararia nada por mais de um segundo: o painel continuaria
dizendo `rodar` e o agente pegaria outro bloco na volta seguinte. Quem está na
frente do ERP vendo dar errado tem de poder parar.

`situacao` aceita `alterado`, `ja_correto`, `pulado` (viram `concluido`),
`simulado` e `erro` (vira `falhou`). Cada item devolvido em `reservar` tem
`cod, linha, produto, ativo, ano, dep_atual, sec_atual, sub_atual, dep_novo,
sec_novo, sub_novo, confianca, base` (mais `estado`, `pronto` e `curado_por`,
que a tela de curadoria usa e o agente ignora).

**Duas mudanças de semântica em `reservar`** (o agente foi reescrito junto):
`confiancas` **vazio agora significa TODAS** — o agente não escolhe mais nada,
quem filtra é o painel; e a seleção passou a exigir **`pronto=1`**.

**Mudar nome de campo, formato ou semântica aqui quebra o agente sem aviso**,
porque ele está noutro repositório e ninguém vai ver o erro até um operador
tentar trabalhar. Se precisar mudar, mude os dois lados na mesma sessão.

### O que não pode ser refatorado

1. **A reserva seleciona e marca na MESMA transação.** É isso, e só isso, que
   impede dois operadores de receberem o mesmo produto. Separar em "buscar
   livres" e depois "marcar" reabre a corrida que a fila existe para fechar.
2. **O lock serializa dentro de UM processo.** O waitress roda processo único
   com threads, então funciona. Se o sistema passar a vários processos worker,
   a atomicidade cai e a fila precisa de outra trava (advisory lock no SQLite,
   ou trocar por Postgres com `SELECT ... FOR UPDATE SKIP LOCKED`).
3. **`concluido` é terminal** e não tem botão de voltar no painel: reabrir um
   cadastro já editado é exatamente o que a fila existe para impedir. Só
   `falhou` e `simulado` voltam à fila. **Única exceção** (aprovada pelo
   usuário, 03/12/2026): a conferência com o ERP (`conferir_com_catalogo`,
   abaixo) manda para `falhou` o concluído que o ERP comprovadamente NÃO
   guardou — nunca direto para a fila; uma pessoa devolve.
4. **Só o dono da reserva fecha o item** (`concluir` recusa os demais).
5. **`reservar` só entrega `pronto=1`, e nada nasce `pronto`.** É o que garante
   que a rodada nunca grave um destino que ninguém olhou. Tirar esse filtro — ou
   voltar a liberar alguma faixa de confiança na importação — devolve ao agente
   uma decisão que é da pessoa. Foi pedido explicitamente que não fosse assim.
6. **A validação do trio mora no servidor.** Não confie no `<select>`.
7. **O `.db` fica atrás deste processo, nunca numa pasta de rede.** O travamento
   do SQLite depende de file locks pouco confiáveis sobre SMB e o modo WAL nem
   funciona em rede. Todo mundo fala HTTP com este processo, que é o único
   escritor.

### Conferência dos concluídos com o ERP (03/12/2026)

Achado ao cruzar o lote com o banco do ERP (seção 24): **43 dos 8.756
concluídos como `alterado` não estavam gravados no ERP** — Havaianas gravadas
`12/60/1473` seguiam em `8/60/1473` (só o departamento não pegou), pães
`17/57/7` em `17/12/7` (só a seção), alguns em `1/1/1` com a data de
"atualizado" do cadastro de 2024. Quase todos da máquina DESKTOP-KGCIB48,
31/10 e 03–04/11. **Causa provável:** `DriverProdutos.gravar` confere os
campos ANTES do Salvar e não relê o produto DEPOIS — um Salvar ignorado ou
desfeito pelo ERP passava como feito. O log da máquina daqueles dias já tinha
sido aparado (`APARA_LOG`).

`FilaBanco.conferir_com_catalogo` compara cada concluído `alterado` com a
classificação de HOJE no catálogo (lido do ERP a cada 30 min; o produto casa
por qualquer código de barras, Barra1–4). Diferente do gravado **e fora da
estrutura** → `falhou`, com o motivo no `detalhe` e evento
`conferencia_erp`; diferente mas VÁLIDO (alguém reclassificou depois, à mão) só
é contado. Só confere o que foi concluído antes da foto do catálogo (folga de
5 min) — a foto não viu o resto. Roda sozinha depois de cada leitura do
catálogo (`erp_sync.conferir_reclassificacao`, situação "conferencia" em
`/sistema/erp`) e no botão "Conferir concluídos com o ERP" do painel (prévia +
aplicar, `conf_previa`/`conf_aplicar`, em `ENDPOINTS_AGENTE`). Para regravar,
"devolver à fila" os falhados, como sempre.

### Produtos que ficaram fora do lote

`incluir_do_catalogo` (botão "Incluir produtos que ficaram fora do lote",
`inc_previa`/`inc_aplicar`, em `ENDPOINTS_AGENTE`) passou a contar, além da
venda, a **entrada de mercadoria em 2026** (`catalogo.ultima_entrada`, do
ERP), e a reconhecer o produto já no lote por **qualquer** código de barras
(`catalogo.produtos_para_reclassificacao`). Em 03/12/2026: 160 fora do lote
(43 com venda, 117 só com entrada; 82 deles no dep 3/35, que no ERP hoje se
chama "DESCONTINUADO"). Entram como sempre: `pronto=0`, REVISAR, sugestão do
motor de revisão.

### O que se perdeu junto com a janela (e por quê)

- **Marca.** O campo só existia para o operador digitar no painel de
  confirmação. Sem painel, o agente não encosta nele. Se voltar a ser preciso, o
  lugar é a curadoria — e aí `_aplicar_marca` no `app.py` antigo é a referência.
- **A tecla ESC** ficou de fora na primeira reescrita e **voltou em
  31/08/2026**: era a única parada que funciona com o ERP em primeiro plano, e é
  aí que ela importa — quando o robô está digitando e a tela mostra algo errado,
  achar e focar a janela do console para dar `Ctrl+C` custa segundos, com o
  pywinauto ainda disputando o foco. Precisa ser **segurada** (`ESC_SEGURAR_S`,
  0,6 s em 4 amostras), nunca tocada: o operador aperta ESC o tempo todo para
  fechar caixa do ERP, e um toque solto não pode derrubar um lote de 100. A
  leitura só vira amostragem quando a tecla já está pressionada, então o caso
  comum não custa nada.
- **Pausa pedindo socorro na recusa do ERP.** Antes o programa parava e mostrava
  a caixa ("O código do NCM não foi informado…", visto no 7898586613799).
  Agora o agente registra o produto como `erro` com o texto exato, **fecha a
  caixa** e segue — deixá-la aberta travaria o ERP para todos os produtos
  seguintes. Os falhados ficam na pilha à parte e o coordenador devolve à fila
  quando resolver a causa.
- **Escolher confiança na máquina.** Virou consequência do `pronto`.

O `mapear.py` (assistente que descobria onde ficam os campos) se perdeu na
queima e **não foi refeito**: o mapa calibrado sobreviveu no `config.mapa_erp`,
e recalibrar passa a ser tarefa do agente geral do ERP (`erp.inspecionar` /
`erp.campo_focado`, pedidos do painel).

**Semântica do mapa** (confirmada contra a inspeção real da tela Entradas):
`ordinal` = posição entre TODOS os controles da classe na ordem de enumeração do
Windows, invisíveis inclusive; `x`/`y` = um ponto DENTRO do controle, medido do
canto da janela principal; `ancora` = texto do contêiner/rótulo que identifica
o campo. Detalhes no docstring de `agente/erp.py`.

### Como testar

O módulo inteiro é testável sem o ERP — e foi. **Use sempre uma cópia do banco**
(o serviço da porta 80 está com o `dados/reclassificacao.db` aberto; dois
processos escrevendo nele é problema). Cópia consistente é pela API de backup do
SQLite, nunca `shutil.copy` — num banco em WAL isso deixa um `-wal` órfão e o
próximo open acusa `database disk image is malformed`:

```python
o = sqlite3.connect("file:dados/reclassificacao.db?mode=ro", uri=True)
d = sqlite3.connect(r"...\teste.db"); o.backup(d)
```

Depois aponte o módulo para ela **antes de importar o app** (o default de
`FilaBanco.__init__` é avaliado no import, então trocar `BANCO` não adianta):

```python
from scripts import reclassificacao as R
R._banco = R.FilaBanco(COPIA)
from app import app
```

Para as páginas, `test_client` com sessão fingida (`s['usuario']='teste'`). Para
o agente, o próprio `agente.reclassificacao.Agente` com um driver de mentira
(interface de `DriverProdutos`: `conectar`, `viva`, `limpar`, `buscar`, `gravar`)
e o app servido de verdade por `werkzeug.serving.make_server` numa porta local:

```python
from agente.reclassificacao import Agente
agente = Agente({"servidor_url": URL, "token": TOKEN},
                fabrica_driver=lambda mapa, log: DriverFake())
threading.Thread(target=agente.rodar, daemon=True).start()
```

Reescrita verificada assim (25/09/2026, cópia do banco): bloco de 12 com
produto inexistente, descrição divergente, já correto e recusa do ERP plantados
(cada um no estado certo); Pausar devolvendo o resto; ESC segurado virando
`parar` no painel; formulário que não esvazia parando tudo; token revogado
encerrando o agente. Contra o RADGe real (mesmo dia): todos os campos do mapa
localizados; 108 produtos em simulação (~4 s cada, descrição e classificação
batendo com a planilha); e **uma gravação real** (7891023565293, 1/1/1 ->
10/29/326) relida do ERP depois de salva. Duas armadilhas achadas ali: Delphi
minimizado esconde tudo (restaurar a `TApplication`), e a busca abre "Quer
Acessar o Produto?" — a ÚNICA caixa que leva Sim (`busca_responder_sim`).
`forcar_simulacao: true` no `config.json` da máquina impede gravar, diga o
painel o que disser — use na primeira rodada de uma instalação nova.

Verificado assim (29/08/2026, contra os 65.874 itens reais): a migração devolveu
os 38.504 ALTA à curadoria (`prontos=0`, 65.874 esperando, 27.412 deles ativos);
`reservar` devolvendo **zero** itens enquanto ninguém confirmou nada; o número do
botão "Confirmar todos os N" batendo com o que a ação faz nas três combinações de
filtro (ALTA+ativos: 71/71 · todas+ativos: 91/91 · todas+inativos: 185/185); o
agente voltando a receber trabalho assim que um destino é confirmado; o fluxo
da conferência ponta a ponta (3 aprovações seguidas → oferta de lote com 88
restantes → `Z` desfazendo a última, com `pronto` e `curado_em` voltando a nulo →
`L` aprovando os 88 → `Z` recusado com `tarde_demais` depois de o agente ter
reservado o produto); aceite em série de 38 produtos do mesmo destino num clique;
recusa do trio invertido
(`7/22/22` → "subseção 22 (Bovinos) pertence à seção 13"); agente ocioso
aparecendo **vivo** no painel; **Iniciar** no navegador fazendo 565 produtos
rodarem sem nenhuma interação na máquina; **Pausar** interrompendo o bloco e
devolvendo o resto à fila; log do agente chegando no painel; e fila e ERP
batendo (565 fechados = 565 escritos).

Anteriormente verificado e ainda válido: importação com a planilha real (65.876
linhas · 65.874 novos · 2 já existiam · 4.003 sem destino), blocos disjuntos,
recusa de conclusão por quem não é dono, token ausente/revogado devolvendo 401, e
**seis operadores simultâneos: 1.440 entregas, 1.440 produtos distintos, zero
duplicados, a 405 itens/s**.

Depois de testar, **limpe o resíduo**: item deixado em `concluido` por teste faz
a rodada de verdade pular aquele produto para sempre.

### Pendências e ideias

- **Auditoria no padrão da seção 6.** Os eventos usam epoch float e tabela
  própria (`eventos`), não a `auditoria` do sistema nem datas ISO. Funciona, mas
  destoa da convenção; vale alinhar se alguém for mexer ali.
- **Sem reatribuição dirigida** (passar o bloco de A para B). Hoje é liberar e
  deixar a fila redistribuir.
- **Curadoria sem reserva.** Dois curadores na mesma faixa se atrapalham (um vê
  "já decidido por outro"). Se virar incômodo, o caminho é um lease curto por
  bloco de curadoria, como o da fila de execução.
- **O volume da curadoria cresceu 4x** ao trazer os ALTA (27.412 ativos, não
  10.562). A ~1 s por produto são ~7,6 h de leitura, divisíveis entre pessoas —
  menos que as 22,8 h que o ERP gasta gravando de qualquer jeito, e em paralelo
  com elas. O gargalo continua sendo a máquina.
- **Sem "voltar" na conferência.** `Z` desfaz o último; não há navegação livre
  para trás. Se incomodar, o caminho é uma pilha de desfazer em vez de um slot.
- **A conferência não guarda onde parou.** Recarregar a página recomeça do topo
  da fila — o que, como a fila encolhe, não repete trabalho, mas perde a posição
  dentro de um destino grande.
- **A fila coordena a equipe, não a loja.** Ninguém enxerga o pessoal do balcão
  editando cadastro pelo ERP durante o expediente; num Delphi CRUD comum o
  último que salva vence, silenciosamente. Mitigação é rodar fora do horário.


## 11. Deploy (Windows + NSSM)

Roda como serviço Windows pelo **NSSM**, executando `server.py` (waitress,
porta 80).

- Serviço: `SistemaFerramentas`
- Application: `C:\Users\CADASTRO\AppData\Local\Programs\Python\Python313\python.exe`
- AppDirectory: `C:\dev\pythonprojects\sistema_ferramentas_refatorado`
- AppParameters: `server.py`

Comandos úteis:
```bat
nssm restart SistemaFerramentas
nssm get SistemaFerramentas Application      :: qual python o serviço usa
nssm get SistemaFerramentas AppParameters    :: qual arquivo executa
```

### Armadilha importante — pip no Python certo
O serviço usa um **python.exe específico**. Se você instalar dependências com um
`pip` qualquer do PATH, pode cair noutro interpretador e o serviço sobe sem o
pacote (e cai com "connection refused" no navegador, porque a porta nem abre).
Sempre instale com o python do serviço:
```bat
"C:\Users\CADASTRO\AppData\Local\Programs\Python\Python313\python.exe" -m pip install -r requirements.txt
```
Para diagnosticar uma queda, rode o app na mão com esse mesmo python e leia o
traceback:
```bat
cd C:\dev\pythonprojects\sistema_ferramentas_refatorado
"C:\...\Python313\python.exe" server.py
```
Opcional: registrar o stderr do serviço num arquivo
(`nssm set SistemaFerramentas AppStderr C:\...\erro.log`) para não perder o
motivo de futuras quedas.

### Firewall
Se outros dispositivos não acessarem, libere a porta no Windows Defender
Firewall (regra de entrada, TCP, porta 80 — ou 5000 em dev). O HTTPS precisa da
**443** também (prompt de administrador):
```bat
netsh advfirewall firewall add rule name="SistemaFerramentas HTTPS" dir=in action=allow protocol=TCP localport=443
```

---

## 12. Como adicionar um módulo novo (receita)

1. `scripts/<modulo>.py` — lógica + persistência (SQLite de preferência), sem Flask.
   **Dado de produto (nome, custo, venda, NCM, grupo) vem do catálogo**
   (seção 17) — não crie tabela própria de produtos nem peça outro arquivo.
2. `scripts/<modulo>_routes.py` — `Blueprint("<modulo>", __name__, url_prefix="/<modulo>")`
   com a página e as APIs.
3. Registrar em `app.py`: adicionar `("scripts.<modulo>_routes", "<modulo>_bp")`
   à lista `MODULOS` (registro tolerante — **não** importe o blueprint no topo).
4. `templates/<modulo>/index.html` — estender `base.html`, usar os componentes
   prontos e as CSS variables da paleta.
5. Adicionar o card no `templates/index.html` (no setor certo), com ícone SVG de
   linha e `data-nome` para a busca.
6. Se houver dependência nova, somar ao `requirements.txt`.
7. Seguir as **convenções de confiabilidade** da seção 6 (ISO, soft-delete,
   auditoria, `busy_timeout`) se o módulo gravar dado que importa. Para gravar o
   autor, leia `session.get("usuario")` na camada de rotas e passe adiante.
8. Testar de verdade antes de entregar: um `tests/test_<modulo>.py` com
   `tests.ambiente.montar()` (seção 22) e a suíte inteira passando. Se o módulo
   tem banco próprio, aponte o `BANCO` dele em `Ambiente._apontar`.

---

## 13. Login, backup e módulos de sistema

### Autenticação (`scripts/auth.py` + `auth_routes.py`)
- Usuários em `dados/sistema.db`; senhas com **PBKDF2-HMAC-SHA256** (stdlib, sem
  dependência externa). A `SECRET_KEY` do Flask fica em `dados/secret.key`
  (gerada uma vez; sessões sobrevivem a reinícios).
- A guarda global é instalada por `instalar_guarda(app)` no `app.py`. Endpoints
  públicos: `auth.login`, `auth.logout`, `auth.setup`, `static`. APIs deslogadas
  recebem `401 JSON`; páginas são redirecionadas para `/login`.
- Primeiro acesso: banco de usuários vazio → `/setup` cria o admin.
- **Papéis** (29/09/2026): `admin` e `usuario`. Migração de uma vez
  (`config.migracao_papeis` no `sistema.db`) deixou **só `danielcadastro`**
  (`auth.ADMIN_INICIAL`) como admin; conta nova nasce `usuario` e a tela não
  promove ninguém. Não dá para excluir o último admin.
- **Acesso ao agente** (`usuarios.acesso_agente`, o admin tem sempre): o admin
  marca por usuário em `/sistema/usuarios`. Sem ele: o `/agente` inteiro (menos a
  API da máquina), as ações do console da reclassificação (iniciar/pausar,
  parâmetros, devolver à fila, mapa) e "Incluir nas notas" do `/vencidos`. Ver a
  página da reclassificação e a curadoria continuam livres.
- **Onde se barra:** `ENDPOINTS_ADMIN`/`ENDPOINTS_AGENTE` + `_exigencia` em
  `auth_routes.py`, dentro da guarda global (403 JSON em `/api/`, página
  `sistema/sem_acesso.html` no resto). As permissões são lidas do banco a cada
  requisição (`permissoes_atuais`), então tirar o acesso vale na hora. Os
  templates recebem `perm` (`perm.admin`, `perm.agente`) para **esconder**
  botões — esconder é conforto; quem barra é a guarda. **Endpoint novo que
  manda o agente trabalhar tem de entrar em `ENDPOINTS_AGENTE`.**
- Só admin: criar/excluir usuário, **redefinir a senha de outra pessoa**
  (ícone de chave em `/sistema/usuarios`), mudar acesso ao agente,
  aprovar/recusar/revogar máquina e **restaurar backup**. Auditoria em
  `sistema.db.auditoria`.
- **Excluir usuário é soft-delete** (`excluido_em`/`excluido_por`): a conta não
  entra, some da lista e a **sessão aberta dela cai** na requisição seguinte
  (`permissoes` devolve `existe: False`). Criar de novo o mesmo nome reaproveita
  a linha, sem herdar o acesso ao agente.
- **Senha nova: mínimo 6** (`SENHA_MINIMA`). Senha antiga mais curta continua
  entrando — a regra vale ao criar/trocar.
- **Limite de tentativas** (em memória; reiniciar zera): 5 erros na mesma conta
  ou 20 no mesmo IP em 15 min → 5 min bloqueado, resposta 429. Acertar zera a
  conta, não o IP.
- **Pedido de outro site** (`origem_confiavel`, primeira coisa da guarda): POST/
  DELETE com `Origin` (ou `Referer`) de outro endereço → 403; `Origin: null`
  também. Sem os dois cabeçalhos passa (é o agente ou um programa, não um
  navegador). Cookie `SameSite=Lax` + `HttpOnly`. Upload limitado a 256 MB
  (413 JSON).
- Cada mutação de dado sensível grava o autor na auditoria via
  `session.get("usuario")` (ver `debitos_routes._usuario` / `vencidos_routes._usuario`).

### Backup (`scripts/backup.py` + `backup_routes.py`)
- Copia **todos os `.db` de `dados/`** com a **API de backup online do SQLite**
  (consistente com o banco em uso) para `backups/<banco>/<banco>_AAAA-MM-DD_HHMM.db`.
  Retenção padrão: 30 cópias por banco (`BACKUP_RETENCAO`).
  `RETENCAO_POR_BANCO` abre exceção por arquivo: o `catalogo.db` (~14 MB,
  reimportável em segundos) guarda **2** cópias em vez de 30.
- Um **agendador em thread daemon** (`iniciar_agendador`, chamado no `app.py`)
  faz backup ao subir e a cada `BACKUP_INTERVALO_HORAS` (padrão 24h).
- Destino configurável por `BACKUP_DIR` — **aponte para a pasta do Google Drive
  desktop** para que as cópias saiam do PC automaticamente.
- Restauração (`/sistema/backup`) salva o estado atual em `_pre_restauracao/`
  antes de sobrescrever, então também é reversível. **Só admin.**
- **Cada cópia passa por `PRAGMA quick_check`**; a com defeito vira
  `.defeito`, fica fora da retenção (não empurra uma boa para fora) e conta
  como falha.
- **Não-banco também vai**: `secret.key` e a CA do HTTPS (`tls/ca.crt` +
  `ca.key`) em `backups/_config/<carimbo>/`, 10 cópias. Sem a CA, cada aparelho
  teria de reinstalar o certificado.
- **Atraso avisa**: `saude()` (e `GET /sistema/backup/api/saude`) diz se a
  cópia mais nova passou de intervalo + 2 h ou se a última rodada falhou
  (`_ultimo.json` no destino). A faixa "pendente" do menu ganha o item
  "Backup atrasado" só nesse caso. A "última cópia" agora é a mais nova pela
  DATA (comparava o texto dd/mm e 31/10 ganhava de 03/11).

### Controle de vencidos (`scripts/vencidos.py` + `vencidos_routes.py`)
Persiste em `dados/vencidos.db`. Fluxo em **dois estágios + baixa**:
- **`avisos`** — aviso prévio (a seção deve avisar ≥30 dias antes; `DIAS_MINIMO`).
  Campos: produto, código de barras, quantidade, fornecedor, responsável (quem
  avisou), data de vencimento, custo, venda, valor promocional. Status derivado
  (no_prazo / vence_breve ≤30d / vencido / resolvido) + `no_prazo?` (antecedência
  ≥30d = a seção cumpriu a regra). Regra dos 30 dias **sinaliza, não bloqueia**.
- **`vencidos`** — o produto vencido no escritório. Ao registrar, o sistema
  **cruza pelo código de barras** com um aviso ativo (`buscar_aviso_ativo_por_barras`):
  se achar, `foi_avisado=1`, vincula (`aviso_id`) e **resolve** o aviso (sai da
  vigília). Campos de baixa: `baixa_status` (pendente|baixado), `baixa_tipo`
  (`perda`|`devolucao` — `TIPOS_BAIXA`), `baixa_ref`, `baixa_em/por`.
  **"Foi avisado?" no lançamento** (02/11/2026): o formulário de registro mostra
  o seletor, que acompanha a checagem do código até a pessoa clicar. Sem
  clique, a tela não manda `foi_avisado` e o servidor decide pelo aviso (assim
  um Registrar antes de a checagem voltar não marca errado). Marcado à mão,
  vale o que foi marcado, como na edição: **Sim sem aviso** = a seção avisou
  por fora (avisado, sem `aviso_id`); **Não com aviso** = não vincula nem
  resolve o aviso, que segue na vigília. A auditoria anota "(marcado no
  lançamento)".
- API: `checar-aviso` alimenta a **checagem ao vivo** no formulário (mostra ✓/✗
  enquanto se digita o código de barras e pré-preenche produto/fornecedor/custo). A
  mesma resposta traz o **catálogo de produtos** (seção 17), que preenche nome,
  custo e venda do que o aviso não informou.
  Rotas: `/api/aviso`, `/api/vencido`, `/api/checar-aviso`,
  `/api/vencido/<id>/baixa`, `/reabrir` (+ DELETEs).
- Tela `/vencidos`: painel (valor perdido, % avisado, baixas pendentes, críticos
  ≤7d, vencendo ≤30d) + abas **Vencidos / Avisos / Análise**. Segue as convenções
  (ISO, soft-delete, auditoria). A versão antiga (registro simples com `motivo`)
  foi substituída; o `vencidos.db` legado (vazio) é recriado no boot.
- **Urgência do aviso em faixas** (`_enriquecer_aviso`): vencido / crítico ≤7d /
  atenção 8–30d / programado 31–90d / antecipado >90d (`URGENCIA_LABEL`).
- **Editar aviso** (`editar_aviso` + `/api/aviso/<id>/editar`): só avisos não
  resolvidos; preserva `criado_em` (antecedência original). No cadastro, o campo
  código de barras alerta duplicidade (reusa `/api/checar-aviso`).
- **Risco de sobra** (`_riscos_para`): cruza avisos ativos com o `vendas.db` do
  módulo de relatórios (import protegido, consulta em LOTE, read-only) e estima
  `sobra = qtd − venda esperada`. Códigos no vendas.db podem ter zeros à
  esquerda — casa por `{cb, cb.zfill(14)}`. Falha do módulo de vendas não quebra.
  Três regras (corrigidas em 02/11/2026; antes a sobra saía ~40% maior):
  - **A venda conta desde o dia da quantidade, não desde hoje.** A quantidade é
    o estoque do lote NO DIA DO AVISO (confirmado pelo usuário). Coluna
    `avisos.quantidade_em`: nasce no registro e só anda quando `editar_aviso`
    MUDA a quantidade (`atualizado_em` anda com qualquer edição, não serve).
    Backfill pela auditoria (`_backfill_quantidade_em`).
  - **Avisos do mesmo código dividem a venda** (`_consumo_fifo`, dia a dia, o
    que vence antes vende primeiro). Os irmãos são lidos do banco, não da lista
    da tela — com filtro de mês/busca eles continuariam existindo na gôndola.
  - **Ritmo por dia coberto** (`_ritmo_venda`, `RISCO_MESES`=3): soma da venda
    ÷ dias do `relatorios.periodo` (`_dias_cobertos`). PDF de meio mês conta 15
    dias em vez de derrubar a média; mês sem o produto = venda zero.
  `risco` ganhou `desde`/`desde_fmt` e `lotes` (a tela e o PDF mostram).
- **Vínculo com quantidades**: `listar_vencidos` faz LEFT JOIN no aviso e expõe
  `vinculo` (avisadas × perdidas × aproveitadas) quando o vencido casou com aviso.
- **Ordenação das listas** (`listar_vencidos(ordem=...)` / `listar_avisos(ordem=...)`
  + `ORDENS_VENCIDOS` / `ORDENS_AVISOS`): o 1º nível é fixo — nos vencidos as
  **baixas pendentes ficam SEMPRE no topo** e nos avisos os **resolvidos vão
  SEMPRE para o fim**; o desempate dentro de cada grupo é escolhido nos
  seletores da tela (server-side, params independentes `?ordem=` p/ vencidos e
  `?ordem_avisos=` p/ avisos — o JS preserva um ao trocar o outro e usa
  `#aba-avisos` para reabrir a aba certa). Critérios: vencidos → `modificacao`
  (padrão), `data`, `valor`; avisos → `vencimento` (padrão, urgência),
  `modificacao`, `data`, `valor` (qtd × custo). A coluna `atualizado_em` existe
  nas DUAS tabelas (migração; backfill = `COALESCE(baixa_em|resolvido_em,
  criado_em)`) e é gravada em toda mutação — inclusive resolver/reabrir aviso
  via vencido. `_enriquecer_*` expõe `atualizado_fmt` e `editado` (só quando a
  última alteração ≠ registro e ≠ baixa/resolução — mostra "editado em" na
  sub-linha).
- **Relatório** (PDF de apresentação + Excel de trabalho): ver seção 16.
  `vencidos.py` só produz os dados — quem formata são os módulos de relatório.
- **Relatório de avisos de vencimento** (`montar_relatorio_avisos` +
  `gerar_pdf_avisos`/`gerar_excel_avisos`; `GET /vencidos/avisos/pdf` e
  `/avisos/excel`, `?dias=7|15|30|60|90|todos`, padrão 30): o controle da
  vigília, separado do relatório mensal. **Independe do mês da tela** — é
  ancorado em hoje. Só avisos ativos, uma parte por faixa de urgência (só as que
  cabem no horizonte). **O aviso que já venceu sem registro de vencido entra
  SEMPRE**, na parte 1, qualquer que seja o horizonte: é a falha do controle
  (ou vendeu e o aviso pede limpeza, ou está vencido na gôndola). Os KPIs "a
  vencer" e a sobra estimada **não somam** esses já vencidos — o que já venceu
  não se salva mais e tem conta própria. Excel: aba plana com a coluna "Faixa"
  + aba "Por fornecedor". Botões no topo da aba Avisos.
- **Inclusão na nota de vencido pelo agente do ERP** (botão "Incluir nas
  notas"): rodada por fornecedor que termina em baixa `devolucao` automática —
  ver seção 18, "Segundo cliente". Vencido `em_andamento` não pode ser editado,
  excluído nem baixado à mão.
- **Análise** (janela 6 meses): `ranking_reincidencia` (2+ ocorrências),
  `ranking_fornecedores` (perda por custo), `ranking_responsaveis` (antecedência
  média e % no prazo por responsável de seção).

---

## 14. Cadastro central de fornecedores (`/fornecedores`)

`scripts/fornecedores.py` + `fornecedores_routes.py` + `dados/fornecedores.db`.
É a **fonte da verdade** da entidade que débitos chama de "empresa" e vencidos
chama de "fornecedor". Página própria em `/fornecedores` (lista, editar,
juntar duplicados) e as APIs que alimentam o **seletor buscar-ou-cadastrar**
(`fornecedorPicker` no `base.html`, CSS `.fpick`).

- **`numero`** = código do fornecedor no RADGe (só dígitos, sem zero à
  esquerda, único entre os ativos). É por ele que o agente geral do ERP filtra
  as notas de entrada (`nf.abrir_ultima`).
- **Junção de duplicados** (`plano_mescla` valida sem gravar, `mesclar` grava;
  rotas `/api/mesclar` e `/api/mesclar/previa`): quem junta escolhe o nome que
  fica; sobrevive o registro com CNPJ (a chave de débitos não muda), e o CNPJ
  e o número do outro passam para ele. **CNPJs diferentes bloqueiam** (decisão
  do usuário: são empresas distintas em débitos); números diferentes também.
  Avisos/vencidos são repontados (`vencidos.transferir_fornecedor`) ANTES de
  encerrar o absorvido, para a operação poder ser repetida se cair no meio.
  O absorvido vira soft-delete com `mesclado_para`, e `criar` com o nome dele
  devolve o sobrevivente em vez de reativá-lo (senão o duplicado voltaria pelo
  seletor).

- `fornecedores(id PK, cnpj UNIQUE (pode ser NULL), nome, ...)` + auditoria,
  soft-delete. CNPJ armazenado **como digitado** (compatível com as chaves de
  débitos); duplicidade comparada **só pelos dígitos** (`_cnpj_digitos`).
- **Fornecedor sem CNPJ pode existir** (criado pelo vencidos só com nome). O
  CNPJ vira obrigatório só para entrar em débitos.
- **Invariante:** fornecedor com CNPJ ⇔ linha em `empresas` no debitos.db (as
  FKs de débitos apontam para `empresas`, que continua local; a sincronização é
  feita pela camada de rotas — `_garantir_empresa` em `fornecedores_routes.py`
  chama `debitos.adicionar_empresa` ao criar/definir CNPJ). Excluir empresa em
  débitos **não** exclui o fornecedor do cadastro central.
- **Semeadura** (uma vez por processo, idempotente, tolerante a falha): importa
  as `empresas` do debitos.db e os nomes distintos de fornecedor do vencidos.db
  (leituras read-only). Compara com TODAS as linhas (inclusive excluídas) para
  não ressuscitar fornecedor removido de propósito.
- **Vencidos**: `avisos`/`vencidos` ganharam `fornecedor_id` (migração +
  backfill por nome normalizado, uma vez por processo). O nome (`fornecedor`)
  segue **denormalizado** para exibição/rankings; o vencido sem seleção
  explícita **herda** o `fornecedor_id` do aviso casado por código de barras.
- APIs: `GET /api/buscar?q=` (nome ou dígitos de CNPJ) ·
  `POST /api/criar {nome, cnpj?}` · `POST /api/<id>/cnpj` · `POST /api/<id>/nome`
  · `POST /api/<id>/editar {nome, cnpj}` (troca de razão social e/ou CNPJ).
  Respostas `{"ok", "msg", "fornecedor"}` — em duplicata, `fornecedor` traz o
  existente (o picker seleciona ele).
- **Edição (razão social / CNPJ)**: botão de lápis na linha da empresa em
  `/debitos` abre o modal que chama `/api/<id>/editar`. A sincronização
  (`_sincronizar_empresa`/`_sincronizar_vencidos` em `fornecedores_routes.py`):
  CNPJ novo → `debitos.editar_empresa` **migra a chave** (empresas + debitos +
  pagamentos, com `PRAGMA foreign_keys=OFF` pontual, pois a FK não tem ON
  UPDATE CASCADE); nome novo → renomeia a empresa e propaga o nome
  denormalizado nos avisos/vencidos vinculados (`vencidos.renomear_fornecedor`).
  Duplicidade de CNPJ barrada pelos dígitos; reformatar o mesmo CNPJ é ok.
- A lista de empresas em `/debitos` mostra **todas as com CNPJ** (=`empresas`
  ativas); o modal "+ Nova empresa" usa o seletor (fornecedor existente sem
  CNPJ → pede o CNPJ; inexistente → cria com nome+CNPJ).

---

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

---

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

---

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

---

## 18. Agente geral do ERP (`/agente`)

`scripts/agente_erp.py` + `agente_erp_routes.py` + `templates/agente/index.html`
+ `dados/agente.db`, e na máquina `agente/geral.py` + `agente/entradas.py`.
Reescrito em 28/09/2026: o código original queimou com o HD em 24/09, mas o
`agente.db` sobreviveu no backup. O **esquema é o mesmo** (o módulo lê o banco
antigo sem migração) e o **mapa da tela Entradas** (`config.mapa_erp`) é o que
foi calibrado no RADGe real. O log e os resultados antigos que ficaram no banco
foram a especificação do que cada capacidade fazia.

**Diferença para a reclassificação:** lá é um lote de milhares de itens; aqui
são **pedidos avulsos** e curtos, com uma pessoa esperando o resultado na tela.
O agente pergunta (`/api/pegar`), executa um, devolve (`/api/concluir`).

### Pedidos
`pendente → executando → feito | erro`, além de `cancelado` (só enquanto
pendente) e `expirado`. **O prazo para ser pego é de 2 min** (`PRAZO_PEGAR_S`):
quem pede "abra a nota" quer agora, e um pedido que esperou uma máquina
desligada não pode disparar horas depois com a tela de outra pessoa na frente.
Pego e sem resposta em 5 min (`TETO_EXECUCAO_S`) vira `erro`. A varredura é
preguiçosa (em `pegar` e nas leituras do painel), sem timer.
- `pegar` seleciona e marca **na mesma transação**, sob o lock — como a reserva
  da reclassificação.
- Só entrega o que a máquina **declarou saber** (`capacidades` no `/api/status`)
  e respeita `maquina_alvo` (vazio = qualquer uma).
- Capacidade que **grava** no ERP (`CAPACIDADES[...]["grava"]`) exige
  `autorizado_por`. `nf.abrir_ultima` só lê e posiciona a tela.
- `criar_pedido(tipo, params, por, modulo=...)` é a porta para outros módulos
  (hoje, o vencidos) pedirem ao agente; `modulo` registra quem pediu.

### Máquinas e autenticação — pareamento (29/09/2026)
Token **por máquina** (não por pessoa), e **ninguém o gera nem o cola**:
1. o agente (geral ou reclassificação — `agente/pareamento.py`) sem token sorteia
   uma **chave** que fica só na máquina e chama `POST /agente/api/parear
   {maquina, chave, programa}` a cada 5 s;
2. o painel mostra "Máquinas pedindo acesso" com nome, **IP** e hora; o **admin**
   aprova (`aprovar_pareamento` → `criar_maquina`) ou recusa;
3. na volta seguinte o servidor entrega o token **uma vez** a quem tem a chave
   (`solicitar_pareamento`, tabela `pareamentos`, guarda só o **hash** da chave)
   e o agente grava `token_maquina` no `config.json`.
Regras: um pedido com o mesmo nome e chave diferente é **outro pedido**, lado a
lado na tela — nunca herda a aprovação do primeiro (é o que impede outro PC de
se dizer "CADASTRO-PC" e levar o token). Teto de 20 pendentes e validade de 7
dias, porque a rota é aberta. Os dois agentes da mesma máquina dividem a chave
e o token (`estado: entregue` = o outro já buscou; relê o arquivo). Revogar no
painel → 401 → o agente apaga o token e, aberto de novo, pede acesso outra vez.
`token_geral` (o nome antigo, gerado à mão) continua valendo. `config.json`
nem precisa existir: nasce com `servidor_url` = `http://192.168.0.52`.

`api_parear` está isenta até da guarda de token (como `api_ping`) — é por ela
que se consegue um. API do agente = endpoints `api_*` com guarda
por `X-Token`; `agente.api_` está em `PREFIXOS_PUBLICOS`. Os da tela se chamam
`painel_*`/`maquina_*`/`mapa_*` (a regra da seção 10-B vale aqui também).
`comando` da máquina: `ativo` | `pausado` (pausada não pega pedido).

### Contrato da API (consumido por `agente/geral.py`)
| Rota | Corpo | Devolve |
|---|---|---|
| `GET /agente/api/ping` | — | `{ok, servidor, agora}` (sem token) |
| `POST /agente/api/parear` | `{maquina, chave, programa}` | `{ok, estado: pendente\|aprovado\|entregue\|recusado\|lotado, token?}` (sem token) |
| `POST /agente/api/status` | `{estado, msg, versao, capacidades[], maquina, log[]}` | `{ok, comando, mapa_erp, pausa_s}` |
| `POST /agente/api/pegar` | `{capacidades[]}` | `{pedido: {id, tipo, params, criado_por, autorizado_por} \| null}` |
| `POST /agente/api/concluir` | `{id, ok, resultado, erro}` | `{ok}` ou `{ok:false, motivo}` |

### `nf.abrir_ultima {tipo, fornecedor}`
Abre na tela **Entradas** a nota **em aberto** mais recente (maior data de
entrada; empate, maior lançamento) daquele fornecedor e tipo de entrada
(**3 = nota de vencido**). `fornecedor` é o **código no RADGe** = `fornecedores.numero`
(seção 14); o painel preenche pelo seletor de fornecedor. Passos
(`agente/geral.py:nf_abrir_ultima`): confere o título → **Limpar conferido** →
filtro tipo + fornecedor (relido) → busca (F5) → Grade → varre as linhas →
escolhe → posiciona → Form → confere fornecedor/datas/lançamento. Resultado:
`{encontrada, tipo, fornecedor, fornecedor_nome, total, abertas, nota, conferencia,
linhas[], msg?}` — o mesmo formato do agente antigo.

Armadilhas (vistas no log antigo, agora tratadas):
- **Nada é digitado com nota carregada.** Os campos do filtro são os campos da
  nota: digitar neles com o formulário cheio edita a nota. Formulário que não
  esvazia no Limpar = `erro`, sem digitar nada.
- **↓ na última linha do cxGrid abre uma inclusão** ("linha sem número, data de
  hoje" — derrubou dois pedidos em 11/09). A varredura vai antes ao fim
  (Ctrl+End), guarda a última nota e desce só até ela; se mesmo assim cair numa
  inclusão, desfaz com ESC e falha.
- **Escopo = tela MDI ativa** (`erp.MDI_ATIVO`, via `WM_MDIGETACTIVE`): com
  Produtos aberta ao lado, "Limpar" existe nas duas telas.
- **ERP minimizado = nenhum controle é achado.** Com o Delphi minimizado todo
  controle fica invisível ("não achei o campo 'limpar'"); acontecia com quem
  pede a tarefa pelo navegador na mesma máquina (confirmado em 28/09/2026). O
  `conectar()` restaura, mas só roda uma vez: `DriverEntradas.conferir_tela`
  chama `trazer_para_frente()` **a cada pedido**, e o erro de campo não achado
  diz quando o ERP está minimizado.
- **Controle visível que não aparece: `achar` espera até `ESPERA_ACHAR_S` (3 s)**
  antes do erro, e o erro traz um diagnóstico (janela minimizada? tela ativa?
  quantos controles da classe visíveis?). Houve uma falha passageira no
  &Incluir logo depois de o ERP voltar do minimizado que não se reproduziu na
  inspeção. Testes de existência (Form/Grade) passam `espera=0`.
- **Botões de item: posição do mapa + texto EXATO como reserva**
  (`BOTOES_ITEM_TEXTO`: `&Incluir`, `Gravar`, `&Canc`; `texto_exato` no
  `_resolver`). Nunca o texto normalizado: "Incluir" sem & é o botão da NOTA.
- **Erro antes de digitar qualquer item sai com o prefixo `nada gravado:`**
  (`geral.NADA_GRAVADO`), e o `/vencidos` devolve os itens à rodada em vez de
  "conferir no ERP". Erro do ERP no meio da lista para a lista e devolve o
  resultado parcial; só a falha **depois do Gravar** vira "a conferir".
- **`janela_titulo_regex` sem `^` vale em qualquer ponto do título.** O
  pywinauto casa `title_re` a partir do início, e o mapa antigo traz só
  `RADGe` (o título começa com "Sistema de Gestão…"); `Janela._padrao_titulo`
  prefixa `.*`. Padrão com `^` (o da reclassificação) fica como está.
- **"Aberta" é lida pelo `WS_TABSTOP` do grupo Situação, não pelo check.** Os
  botões de opção DevExpress (`TcxDBRadioGroupButton`) devolvem **sempre 0** ao
  `BM_GETCHECK` — a 1ª versão da reescrita usou isso e deu toda nota como
  fechada (28/09/2026, fornecedor 15 com nota aberta). O Delphi liga a
  tabulação só no botão **marcado** de cada grupo; conferido em quatro grupos
  da tela (Situação, Cálculo Frete, Cálculo IPI, Tipo de Pagamento), exatamente
  um com o bit em cada. Regra: `1-Aberto` com o bit **e** `2-Fechado` sem ele;
  qualquer outra combinação é `erro` — chutar "fechada" foi o que escondeu as
  notas abertas. `aberta_por` no mapa troca o método (`fechar_nf`, `radio`).
- **Campos lidos na varredura são resolvidos com o Form à vista**
  (`_preparar_campos`, antes de abrir a grade): com a grade na frente o
  formulário fica escondido e um controle ainda não guardado não é achado — foi
  assim que o `valor` saiu vazio em todas as linhas.

### `nf.abrir_perda {dcpoa}` (agente v1.3, 08/10/2026)
A **nota de perda de vencidos é da loja**, sem fornecedor: acha-se pelo texto
do **DCPOA** (padrão `%perda%vencidos`, com curinga). É a MESMA função do
`nf.abrir_ultima` (`nf_abrir_ultima` com `dcpoa`): Limpar conferido → digita o
texto no DCPOA → **relê** (campo que não aceitou = erro antes do F5) → F5 →
Grade → varre → última **aberta** → Form → confere. Sem tipo e sem fornecedor,
e o fornecedor da nota não é comparado.
- O DCPOA é um `TDBEdit` logo abaixo de "Digitado por" e "Data/hora" no
  cabeçalho (x 88–208 / y 284–305), como os outros campos de filtro. Ainda não
  está no `config.mapa_erp`: o agente usa `entradas.CAMPOS_PADRAO`
  (`{class_name: TDBEdit, x: 148, y: 294}`) e **o mapa do servidor vence** se
  ganhar um `dcpoa`. **Armadilha:** a inspeção guardada no pedido #39 varre a
  janela principal inteira, com outras telas MDI abertas (Produtos, Entrada XML)
  — a 1a versão pegou dali um `TcxTextEdit` de outra tela ("0 de 0 TcxTextEdit
  visíveis" na Entradas). Inspecione só a `TfrmEntradas`.
- É capacidade **com nome próprio**, e não um parâmetro do `nf.abrir_ultima`, de
  propósito: um agente antigo ignoraria o parâmetro e cairia em "pedido sem
  fornecedor"; com nome próprio ele só não pega o pedido.

### `nf.criar_nota {tipo, fornecedor, meses[], estoque, modelo, modelo_setas, serie, dcpoa?, busca_dcpoa?, simular}` (agente v1.7, 05/11/2026; a v1.5 não achava o Modelo nem cancelava a nota, a v1.6 falhava com fornecedor sem nota nenhuma)
Cria a nota interna (tipo 3) quando não há nota aberta que sirva. **Grava**:
exige `autorizado_por`. Pedido do usuário: só com o consentimento da pessoa,
pelo botão "Criar a nota… no ERP" da rodada do `/vencidos`.
- **Que nota serve** (`vencidos_notas.meses_aceitos`): entrada no **mês
  corrente ou no anterior** — em novembro, nota de outubro ou de novembro
  (fecha-se outubro já em novembro). A nota aberta mais recente mais velha que
  isso vira a etapa `notavelha` na tela, com o Criar, e o `incluir` a
  **recusa** no servidor (`_nota_do_pedido`). Nota criada pelo agente sempre
  serve (`criada: true`).
- **Procura antes de criar, no mesmo pedido**: roda o `nf_abrir_ultima` e, com
  uma nota aberta de um dos `meses`, devolve essa (`criada: false,
  ja_existia: true`). É o que impede duas notas se um pedido for repetido.
- **Passos** (confirmados pelo usuário): Limpar → **Incluir da NOTA** (menu da
  esquerda, abaixo do Buscar; texto exato "Incluir", nunca o `&Incluir` dos
  itens) → Núm Lanc/NúmeroNF o ERP gera → **Tipo NF 3** + Enter → a caixa
  "Não foi encontrado nenhum CFOP com o código 3" leva **OK** (qualquer outra
  caixa para) → o cursor vai para **Estoque Origem = 1** → **Fornecedor** →
  **Modelo**: clique + 9×↓ + Enter, e o texto **tem de começar com "1B"**
  ("1B - NF Avulsa") → **Série = 1** → [DCPOA] → **Salvar** (abaixo do
  Cancelar). Caixa no Salvar = informação pendente: o texto vai no erro e a
  inclusão é **cancelada**. Simular = tudo igual e Cancelar no lugar do Salvar.
- **Troca**: fornecedor = `fornecedores.numero`. **Perda**: fornecedor
  **3100** (a loja) e DCPOA **"perda vencidos MM/AAAA"** (mês dos vencidos);
  procura pelo DCPOA `%perda%vencidos%` — o `%` do fim entrou em 05/11/2026
  para achar a nota com o mês no texto.
- **Campos** (medidos no RADGe em 05/11/2026; `CAMPOS_PADRAO` em
  `agente/entradas.py`, o mapa do servidor vence): Estoque Origem `TDBEdit`
  x 392/y 150 · Modelo `TwwDBComboBox` x 542/y 227 · Série `TDBEdit` x 677/y 227.
  Os rótulos da tela são `TLabel` (sem janela): achar "pelo rótulo" não
  funciona aqui. Botões da nota pelo texto exato (`BOTOES_NOTA_TEXTO`: Incluir,
  Cancelar, Salvar — não confundir com o "Salvar Nota" do meio da tela).
  "Em edição" = o Salvar da nota habilitado (conferido: na edição Incluir e
  Buscar desabilitam, Cancelar e Salvar habilitam).
- **O Cancelar da nota pergunta SEM "?"**: "Deseja Cancelar a Inclusão
  pendente" (`TfrmMensagens`) — leva Sim. A 1a versão exigia o "?" e
  respondia Não, deixando a nota em edição.
- **Fornecedor sem nota nenhuma**: a busca responde "Nenhum Registro foi
  Encontrado" e o agente nem abre a grade (`nf_abrir_ultima`). Antes ele lia
  a grade vazia, nenhum botão da Situação vinha marcado e `aberta()` acusava
  leitura impossível (pedidos #222-224). `ler_linha` também não pergunta mais
  a situação de linha sem número nem lançamento.
- Erro antes do Salvar sai com `nada gravado:`; erro depois do clique no
  Salvar diz para conferir a tela antes de pedir de novo (e o pedido repetido
  acha a nota, se ela foi criada).
- Testado com driver falso (`tests/test_criar_nota.py`) e **no RADGe real**
  (05/11/2026, fornecedor 3100, direto pelo `nf_criar_nota`, sem servidor):
  simulação preenchendo tudo e cancelando; criação de verdade (nota 4895,
  entrada 05/11/2026, aberta, Salvar sem pendência); e a segunda chamada
  achando a 4895 em vez de criar outra. **Ainda não testado**: a nota de
  perda (DCPOA) e o fluxo pela tela do `/vencidos` com o agente da máquina.

### `nf.incluir_itens {itens[{codigo, qtd, esperado}], simular, nota?, fornecedor?, tipo?}`
Inclui produtos na nota ABERTA carregada na tela (ou, com `fornecedor`, abre a
última nota dele antes — é o caminho que o `/vencidos` vai usar). **Grava**, então
exige `autorizado_por`: o painel manda `autorizar: true` e o servidor põe o
usuário da sessão (nunca vem do corpo); o agente confere de novo. Validado no
RADGe real em 28/09/2026.
- **Fluxo** (confirmado pelo usuário): Incluir → **F9** abre a
  `TfrmConsultaProdutos` com o campo focado → código de barras + Enter →
  quantidade em **`qtd_caixa`** (como veio, sem conversão) → Gravar. Simulação =
  tudo igual e **Canc** no lugar do Gravar. `forcar_simulacao` no `config.json`
  da máquina vence o pedido.
- **`esperado`** = código ERP + descrição, preenchido no servidor pelo catálogo
  (`catalogo.consultar`, só casamento exato; `_linha` devolve `codigo_interno`).
  O agente compara o código ERP da linha (sem zeros à esquerda) — é o que pega
  "a linha ficou com outro produto". Fora do catálogo, só aceita se a linha
  estava vazia e mudou, e marca "sem conferência pelo catálogo". O rótulo de
  descrição do RADGe não expõe texto; o resultado mostra a do catálogo.
- **Não cadastrado**: a caixa é a **`TfrmMensagens`** do RADGe (não a do
  Windows nem a do Delphi) e aparece **depois** que a busca fecha — o agente
  espera `espera_aviso_s` por ela, responde **Não**, registra
  "ERRO, produto nao cadastrado, pulado" e segue. `TfrmMensagens` está na lista
  padrão de `erp.Janela`.
- **Caixa modal trava a janela principal** (`is_enabled()` falso): clique vira
  `ElementNotEnabled` e `habilitado` mente. `_destravar` fecha caixas pendentes
  com Não/OK antes de Incluir/Gravar/Canc, ou para com mensagem clara.
- Quantidade relida e comparada como número pt-BR, 3 tentativas. Depois do
  Gravar a linha tem de esvaziar; se não esvaziar sem caixa, para a lista
  (estado incerto) mas devolve o que já foi gravado.
- **Fim da lista: sempre o Canc** do formulário de itens (pedido do usuário),
  com as caixas fechadas antes — com uma caixa aberta o clique era ignorado e o
  ERP ficava em modo de inclusão. Se não sair, o log diz "ATENCAO".
- **Os botões Grade/Form se alternam**: com o formulário à vista só o Grade
  existe (38 de 51 `TcxButton` visíveis), com a lista só o Form (26 de 51, e
  os botões de item somem). `DriverEntradas.vista()` diz qual está à frente, e
  **`abrir_form` confere que o Form apareceu** (até 3 cliques): o clique às
  vezes é ignorado, a leitura da nota funciona com a lista à frente e nada
  acusava — o `nf.incluir_itens` falhava no &Incluir (pedidos #84/#88/#90).
- **Botões de item ≠ botões da nota**: "Incluir"/"Cancelar" com texto em
  (9,190)/(9,215) são da NOTA; os de item são `&Incluir`, `Gravar`, `&Canc` na
  coluna x=90 (`item_incluir`/`item_gravar`/`item_cancelar` no mapa).
- Teto de execução proporcional: `max(300, 60 + 25 × itens)` (`teto_execucao`).

### Pendências
- As capacidades restantes do agente antigo: `nf.abrir {numero}`,
  `erp.inspecionar {limite}` e `erp.campo_focado {espera_s}` (calibração do mapa
  pelo painel). O log antigo no `agente.db` registra o comportamento esperado.
- Testar o `nf.abrir_perda` no RADGe real (o DCPOA saiu da inspeção, não de um
  clique no campo): primeira rodada de perda em **Simular**.

### Segundo cliente: a rodada do `/vencidos` (`scripts/vencidos_notas.py`)
Botão **"Incluir nas notas"** no `/vencidos`. Pedido do usuário (28/09/2026):
todos os vencidos com baixa pendente, **agrupados por fornecedor** (cada nota é
aberta uma vez), um fornecedor por vez:
`nf.abrir_ultima` tipo 3 → **a pessoa confere a nota na tela do ERP e a lista**
→ "Aprovar e incluir" → `nf.incluir_itens {itens, nota: lançamento}` autorizado
por ela → cada item **gravado** vira baixa `devolucao` com `baixa_ref = "Nota N"`
e `baixa_por` = quem autorizou. Os pedidos saem com `modulo="vencidos"`.
- **Rodada separada por mês** (pedido do usuário, 08/10/2026): o grupo é
  **fornecedor + mês de registro** (`criado_em`, o mesmo mês da tela e do
  relatório; `chave = "fid|AAAA-MM"`). O modal lista os meses com pendência e
  **nenhum vem marcado** — a pessoa escolhe os da rodada. `incluir` exige `mes`
  e só reserva vencidos dele. **A separação por mês é só da tela: a nota NÃO é
  travada por mês** (13/10/2026). Houve uma trava (`_meses_da_nota`) que
  recusava incluir numa nota que já tinha vencidos de outro mês; foi retirada a
  pedido do usuário porque impedia lançar um produto esquecido de um mês
  anterior na nota aberta de agora.
- **Troca/perda é por fornecedor** (quem decide é ele), guardada em
  `fornecedor_destino` e usada como padrão da próxima rodada.
- **Perda** (08/10/2026): a nota de perda de vencidos é **da loja**, então o
  grupo é **um por mês** com todos os fornecedores marcados como perda
  (`chave = "perda|AAAA-MM"`, `tipo: "perda"`, lista `fornecedores`), sem exigir
  o nº do RADGe. `abrir_nota_perda` → `nf.abrir_perda` → conferência →
  `incluir_perda(mes, pedido_abrir)` → item gravado vira baixa **`perda`**. Rotas
  `/vencidos/api/rodada-perda/abrir|criar|incluir` (hífen, para não disputar com
  `/rodada/<fid>/...`), em `ENDPOINTS_AGENTE`. O destino viaja junto da nota guardada (`nota_numero.destino`) e é
  ele que escolhe a baixa em `aplicar_resultado`. Troca e perda dividem o miolo
  `_reservar_e_enviar`.
- **Fornecedor sem `numero`** não abre nota: modal na própria tela grava o nº
  pela `/fornecedores/api/<id>/editar`. **Sem nota aberta do mês corrente ou do
  anterior** = a tela pergunta e oferece "Criar a nota… no ERP" (`nf.criar_nota`,
  rotas `/rodada/<fid>/criar` e `/rodada-perda/criar`, em `ENDPOINTS_AGENTE`).
- **Nunca incluir duas vezes** (duplicaria o item no ERP): colunas
  `nota_situacao`/`nota_pedido`/`nota_numero`/`nota_detalhe`/`nota_em` no
  vencido + `nota_pedido_itens` (posição no pedido → vencido; o resultado volta
  por posição). O acompanhamento do pedido devolve `ids` (o vencido de cada
  posição) e a tela casa o resultado **por id** — a ordem da lista na tela não é
  a do pedido (a perda sai agrupada por fornecedor). A reserva é um UPDATE condicional **antes** do pedido existir;
  `em_andamento` bloqueia editar, excluir, dar baixa e outra rodada.
  `aplicar_resultado` é idempotente (só mexe em quem ainda está em andamento).
- Situações: gravado → `incluido` + baixa · simulado → livre (sem baixa) ·
  pulado/falhou → pendente com o motivo na linha · "parei aqui" → `a_conferir` ·
  pedido `expirado`/`cancelado` (ninguém pegou) → livre · `erro` depois de pego →
  `a_conferir`. **`a_conferir` não volta sozinho**: a pessoa olha a nota e usa
  "Não entrou" (volta à rodada) ou "Dar baixa" (entrou).
- A rodada tem **Simular** e escolha da máquina (as que declaram
  `nf.incluir_itens`). Vencido sem código de barras aparece mas não é enviado.
- Testado com cópias de `vencidos.db`/`fornecedores.db`/`agente.db` e o agente
  respondendo por `pegar`/`concluir` (25 casos) — o ERP real ainda não.

### Como testar
Igual à reclassificação: **cópia** do `agente.db` pela API de backup do SQLite,
`ag._banco = ag.BancoAgente(COPIA)` **antes** de importar o app, servidor real
por `make_server`, e `AgenteGeral(cfg, fabrica_driver=...)` com um
`DriverEntradas` cujo `j` é um simulador da tela (grade com notas abertas e
fechadas, ↓ na última linha abrindo inclusão como o cxGrid).

---

## 19. Comando de voz (fase 1: vencidos para a nota)

Pedido do usuário (08/10/2026): dar por voz as ordens que já existem, começando
pelo "Incluir nas notas" do `/vencidos` (nota de vencido do fornecedor ou nota de
perda), **com as mesmas confirmações**. A voz é uma camada fina: nenhuma regra
de negócio nova, nenhuma rota nova — o roteiro chama as mesmas funções da tela
(`abrirNotaForn`, `incluirForn`), então valem todas as travas da seção 18
(reserva antes do pedido, "a conferir").

**Onde funciona: só no PC do ERP, por `http://localhost`.** O navegador só
libera o microfone em página segura (HTTPS ou localhost); por
`http://192.168.0.52` ele bloqueia. O botão aparece para quem tem acesso ao
agente (`perm.agente`) e fica esmaecido, explicando, fora de contexto seguro.
O reconhecimento é o do próprio Chrome/Edge (**precisa de internet**) e a fala é
a voz pt-BR do Windows. Se a internet virar problema, o caminho é o Vosk local
com vocabulário fechado (fase 2, com o agente escutando).

- **O agente se chama "Jardél"** (pedido do usuário, 09/10/2026) e só atende
  pelo nome: uma **ordem nova** só vale se a frase **começar** por ele ("Jardél,
  incluir os vencidos da Hotbel de setembro"); sem o nome é ignorada **em
  silêncio** (só uma linha no painel). Só o nome → "Pois não?". As respostas às
  perguntas que ele mesmo faz dentro da conversa (mês, fornecedor,
  confirmar/cancelar) **não** precisam do nome, mas aceitam. O "confirmar" solto
  depois de ele dizer "fico aguardando" é ordem nova: "Jardél, confirmar".
  `tirarNome` aceita as grafias do reconhecedor (`NOME_VARIANTES`: jardel,
  jardeu, gardel, "jar del"...) ou uma palavra parecida (≥ 0,8); em dois
  pedaços só a variante exata — aproximar ali fez "o Jardel saiu cedo" virar
  chamado. Nome no meio da frase não chama.
- **`base.html`**: botão de microfone no topo (ou **F2**), `window.Voz`
  (`falar`, `ouvir`, `perguntar`, `norm`, `mostrar`) e o painel da conversa.
  Ouve **uma frase por vez** (nunca microfone aberto). Se a página tem
  `window.vozHandler`, entrega a ela; senão, ordem com "vencido"/"perda" navega
  para `/vencidos?voz=alt1|alt2` e a página retoma.
- **`vencidos/index.html`** (`vozHandler`): fornecedor falado é casado **só com
  quem tem grupo de troca pendente** (no mês, se dito), por semelhança contra o
  núcleo do nome e o nome inteiro; empate → pergunta "X ou Y?"; não achou →
  pergunta "de qual fornecedor?" e desiste se não achar. "perda" → grupo da nota
  de perda. Mês por nome ("setembro", "mês passado"); com dois meses pendentes e
  nenhum dito, pergunta.
- **Confirmações:** antes de abrir, o sistema repete o que entendeu (abrir não
  grava). Depois de o agente abrir a nota, lê número/lançamento/entrada e pede
  para conferir no ERP. **Gravar exige a frase ser exatamente "confirmar"**
  (ou confirma/confirmo); "confirmar a nota", "sim" ou silêncio não gravam. Três
  tentativas e fica aguardando: um "confirmar" solto depois, pelo microfone,
  ainda vale (`_voz.aguardando`). "cancelar" = pular, nada incluído. Com voz, o
  `confirm()` da janela não se repete (`incluirForn(c, {voz: true})`).
- **"simular"/"gravar de verdade"** liga/desliga o Simular da rodada; "...
  simulando" no meio da ordem também liga.

### O foco volta ao navegador
Depois de **todo** pedido do agente geral (feito ou com erro), antes de entregar
o resultado, `AgenteGeral._voltar_foco` chama `erp.focar_navegador`: a janela
Chrome/Edge/Firefox cujo título tem **"Sistema de Ferramentas"** (por isso o
`<title>` do `base.html` acrescenta a marca em toda página), ou, sem ela, a de
navegador mais acima na pilha. Classe `Chrome_WidgetWin_1` sozinha não basta —
é a mesma do VS Code — então o título também precisa terminar em "Google
Chrome"/"Microsoft Edge"/... Nunca levanta exceção. `config.json` da máquina:
`voltar_foco_navegador: false` desliga, `navegador_titulo` troca a marca.
Agente v1.4.

### Testado (08/10/2026)
Roteiro do `/vencidos` em Node com voz roteirizada e tela falsa (12 casos:
caminho feliz, cancelar, "confirmar a nota"/"sim" não gravando e o "confirmar"
solto depois, pergunta de mês, desempate de nomes parecidos, perda simulando,
fornecedor sem nº, mês sem pendência, sem nota aberta, agente sem
`nf.abrir_perda`, fornecedor desconhecido); `_voltar_foco` antes do `concluir`
no sucesso e na falha. **Não testado com microfone e ERP reais.**
---

## 20. Perdas da loja (`/perdas`) e rebaixa de vencidos (`/vencidos/rebaixas`)

Pedido do usuário (03/11/2026), depois da revisão do sistema. Os dois seguem o
modelo da seção 1: **registrar aqui → marcar "lançado no ERP"**. Nenhum dos
dois mexe em estoque ou preço no RADGe.

### Perdas (`scripts/perdas.py` + `perdas_routes.py` + `templates/perdas/index.html`)
A quebra que NÃO é vencido: avaria, furto/desaparecido, consumo interno,
degustação, uso na produção, doação, outro (`MOTIVOS`). O vencido continua no
`/vencidos`. Persiste em `dados/perdas.db` (ISO, soft-delete, auditoria).
- **Bipou, preencheu**: com o código de barras, produto, custo, venda, código
  interno e departamento vêm do catálogo (`catalogo.consultar`, a regra dos
  zeros); o que a pessoa digitou vence. Fora do catálogo registra igual, sem
  departamento. Sem custo, a perda conta em quantidade mas não em R$ — e o
  painel diz quantas estão assim.
- Data não pode ser futura. Departamento gravado no registro (o do catálogo
  naquele dia).
- **ERP**: nasce `pendente`; "Marcar selecionadas como lançadas" exige a
  referência (nº da nota de perda / ajuste) e vale para várias de uma vez — o
  lançamento costuma ser uma nota só. Lançada não se exclui; desmarca antes.
  `GET /perdas/excel?mes=&lanc=pendente` = a lista para digitar no ERP (plana,
  autofiltro, total).
- **Painel do mês** (`painel`): total em R$ (custo), **perda em % da venda**
  (venda = `relatorios.total_geral` do mês no `vendas.db`), por motivo e por
  departamento. A venda por departamento liga `vendas.codigo` ao
  `catalogo.codigo_interno` (o código interno casa EXATO, inclusive os de
  balança como `6029`; não depende de código de barras). **Vencido baixado como
  `perda`** no `/vencidos` entra como mais um motivo (pela data da baixa), para
  o total ser a perda inteira; devolução (troca) não é perda e fica fora.
- Nenhum número de referência de mercado é mostrado — o sistema não inventa
  benchmark.

### Rebaixa (`scripts/vencidos_rebaixa.py`, tabela `rebaixas` no `vencidos.db`)
Fecha o ciclo da sobra estimada (`vencidos._riscos_para`):
- **Sugestões** = avisos ativos com risco médio/alto (sobra ≥ 20%), vencendo em
  1 dia ou mais, sem rebaixa em andamento; o que vence antes e o que mais sobra
  em R$ primeiro.
- **A sugestão é uma REGRA, escrita na tela** — não há dado de elasticidade e
  o sistema não finge prever: 30% (alto) / 15% (médio), +10 pontos faltando
  ≤ 7 dias, preço terminado em ,99 para baixo, **piso no custo** (a sugestão
  avisa quando o custo segurou o desconto; abaixo do custo só digitando).
- **Registrar** valida: preço abaixo da venda, fim antes do vencimento (padrão:
  véspera), um aviso só tem uma rebaixa em andamento. O preço também vai para
  `avisos.valor_promocional` (o campo que a tela e o relatório já mostram).
- Estados gravados: `a_lancar` → `lancada` (com referência) | `cancelada`.
  **`encerrada` é derivado**: aviso resolvido (virou vencido) ou fim passou.
  Cancelar limpa o `valor_promocional` se ainda for o da rebaixa; se já estava
  lançada, a mensagem manda voltar o preço no ERP.
- Encerrada com aviso resolvido mostra o resultado: N de M unidades venceram.

---

## 21. HTTPS na rede da loja (`scripts/certificado.py`, `/certificado`)

Por `http://` a senha viaja aberta no Wi-Fi e o navegador não libera microfone
(Jardél, seção 19) nem câmera. Sem domínio público, o sistema tem a **própria
CA**:
- `dados/tls/ca.crt` + `ca.key` — 10 anos, criada uma vez. **Nunca é trocada
  sozinha** (trocar obrigaria reinstalar em todo aparelho). Vai no backup
  (`_config/`), nunca no git.
- `dados/tls/servidor.crt` + `.key` — assinado pela CA, 800 dias (o iPhone
  recusa > 825), com os IPs e nomes da máquina + `localhost`/`127.0.0.1`.
  `garantir()` refaz sozinho ao subir quando falta, vence em < 60 dias ou o IP
  mudou; como a CA é a mesma, os aparelhos não percebem.
- `server.py` sobe o HTTPS na 443 com `cheroot`, numa thread, no MESMO processo
  do waitress (a fila depende de processo único). Falhou? Loga e o HTTP segue.
  `HTTPS_PORTA=0` desliga.
- `/certificado` (e `/certificado/ca.crt`) é **público** (`PUBLICOS` em
  `auth_routes`): a CA não é segredo e quem precisa dela ainda não confia no
  HTTPS. Mostra o passo a passo para Android, iPhone e Windows e a impressão
  digital SHA-256 para conferir. A chave nunca é servida (teste garante).
- O HTTP da porta 80 **continua**: os agentes falam por ele
  (`servidor_url = http://192.168.0.52`). PC não é redirecionado.
- **Celular é obrigado a instalar o certificado** (pedido do usuário,
  03/11/2026). Script no `<head>` do `base.html`: em celular (UA/`userAgentData`,
  inclusive iPadOS) aberto por `http://`, busca `https://<host>/certificado/ok`
  (`no-cors`, sem cache). **Falhou na hora** = o aparelho não confia → vai para
  `/certificado?voltar=<página>` (que mostra o aviso e "Já instalei, testar").
  **Deu certo** = confia → troca para a mesma página em `https://` (e em
  `/certificado`, para o `voltar`). **Sem resposta em 3 s** (443 bloqueada no
  firewall) não manda ninguém: não dá para distinguir de "não confia" e
  trancaria todos os celulares. Só liga com `HTTPS_PORTA_ATIVA` no
  `app.config`, que o `server.py` põe DEPOIS de abrir a porta (`prepare()`) e
  zera se o HTTPS parar — no `python app.py` nunca liga. `/certificado/ok` é
  pública; o `voltar` só aceita caminho interno (`/x`, nunca `//x`).
  Verificado com o Edge fingindo ser Android/iPhone: sem confiar → página do
  certificado (sem laço, inclusive no `/login`); confiando → mesma página em
  `https://`; PC → fica onde está.
- Verificado (03/11/2026): TLS validando contra a CA em `localhost`,
  `127.0.0.1` e `192.168.0.52`.

---

## 22. Testes automatizados (`tests/`)

`python -m unittest discover -s tests -t .` — stdlib, sem dependência nova,
~22 s, 89 testes (03/12/2026).
- **`tests/ambiente.py`** monta o app com TODOS os bancos numa pasta
  temporária (troca `BANCO`/`DADOS_DIR` de cada módulo, a `FilaBanco` e o
  `BancoAgente`, as pastas das placas, a do backup e a do certificado) ANTES de
  importar o `app`, e desliga o agendador de backup. **Nunca rode teste contra
  `dados/`.** Módulo novo com banco próprio entra em `_apontar`.
- `tests/dados_teste.py`: catálogo e um mês de vendas de mentira.
- Cobertura: login (senha mínima, soft-delete, sessão de excluído caindo,
  limite de tentativas, só-admin, pedido de outro site, 413, fail-closed num
  subprocesso), `db_util` (reentrância), débitos (100 × R$ 0,10 quitando sem
  centavo fantasma, excedente virando crédito, `valor_pago` = soma das
  alocações, estorno), calculadora (markup, margem sobre a venda,
  arredondamento), placas (4 codificações, duas gerações simultâneas sem
  mistura, `:` no nome, nome de PDF), backup (quick_check, `_config`, atraso,
  restauração re-preparando o esquema), certificado (CA estável, refeito com IP
  novo, assinatura, download sem chave), fila da reclassificação (nada
  `pronto` sem curadoria, blocos disjuntos sob concorrência, só o dono fecha),
  rebaixa (regra, piso, fluxo completo) e perdas (catálogo, validações, % da
  venda por departamento, vencido como perda, lançamento em lote) e todas as
  páginas abrindo.
- Os dados de débitos em produção foram conferidos (03/11/2026, só leitura):
  nenhum valor fora de 2 casas e `valor_pago`/`valor_alocado` batendo com as
  alocações — a soma com `ROUND(...,2)` no SQL e a tolerância `_EPS` já
  seguravam. Por isso a migração para centavos inteiros NÃO foi feita.

---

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

---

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
- **Agendador** (thread daemon, `iniciar_agendador` no `app.py`): catálogo a
  cada `ERP_SYNC_MINUTOS` (30); vendas e fornecedores 1x/dia depois das 4h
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

---

## 25. Estrutura merceológica editável (`/estrutura`)

Pedido do usuário (03/12/2026): a estrutura deixa de ser o JSON fixo e vira um
módulo onde se incluem, renomeiam, excluem e dividem departamentos, seções e
subseções; o que muda manda os produtos afetados para a reclassificação.

- **`scripts/estrutura.py`** + `dados/estrutura.db` (tabelas `nos`,
  `alteracoes`, `divisoes`; soft-delete, auditoria, ISO). Nasce semeado do
  `dados/estrutura_grupos.json`. `reclassificacao_estrutura.Estrutura` lê
  daqui (o JSON é a reserva) e é recarregada a cada alteração (`recarregar`).
  Os relatórios avulsos leem o banco em `mode=ro` (`relatorios/_base.py`).
- **O ERP não guarda a hierarquia** (conferido): `SubGrupo1/2/3` são listas
  soltas — `SubGrupo2.CODGRP1` e `SubGrupo3.CODGRP2` estão vazios. A árvore
  só existe aqui; o produto no ERP só guarda o código de cada nível. Daí:
  - o **código é a identidade** do nó (o que o agente digita): não se edita.
    Renomear muda só o nome; mudar de lugar = incluir + excluir;
  - código único por nível entre os ativos;
  - **nó cujo código não existe no ERP não serve de destino** (`no_erp = 0`):
    `validar` recusa ("ainda não está cadastrada no ERP") e o seletor da
    curadoria não o mostra. Conferido a cada leitura do catálogo
    (`erp_sync.conferir_estrutura`, situação "estrutura" em `/sistema/erp`),
    no botão "Conferir com o ERP" e ao incluir. `no_erp` NULL (ERP não
    configurado) vale; "Já está no ERP" (admin) marca à mão. Em 03/12/2026 a
    subseção **314 Áudio e Vídeo** (18 > 78) não existia no RADGe e era
    sugestão de 27 produtos — o módulo a marca "falta no ERP".
  - código sugerido para nó novo = o próximo livre AQUI e no ERP (o RADGe tem
    centenas de grupos antigos fora da estrutura; reaproveitar um gravaria o
    produto num grupo com outro nome lá). Digitar um código que o ERP já tem
    mostra o nome de lá.
- **Excluir** leva tudo abaixo do nó. **Dividir** (só subseção, 2 a 12): a
  subseção sai e N novas entram na mesma seção (`divisoes` guarda origem e
  filhos). Ambos chamam `FilaBanco.realocar(trios_que_saíram)`:
  - produto que está ali HOJE no ERP (catálogo) e fora do lote → entra
    (`sem_destino`, `pronto=0`, REVISAR);
  - item do lote com destino ali, em qualquer estado (inclusive `concluido`:
    o lugar em que foi gravado não existe mais) → perde o destino e volta à
    curadoria; quem está ali no ERP sem destino só ganha o motivo; quem já
    tem destino válido noutro lugar fica como está;
  - algum afetado `reservado` (o agente gravando) → **recusa tudo**, nada muda.
  A ordem está em `estrutura_routes._executar`: valida (divisão) → prévia da
  realocação → realoca (tira o destino ANTES, para nada ser reservado com
  destino que vai sumir) → altera a estrutura → marca `itens.divisao_id`.
- **Tela de distribuição** (`/reclassificacao/divisao/<id>`, link na
  `/estrutura`): os produtos da divisão com um botão por subseção nova (teclas
  1..N, ↑↓), marcar vários e aplicar. Cada escolha é curadoria comum
  (`/curadoria/api/curar`, `/corrigir` para trocar) — a validação do servidor
  segue valendo, inclusive a do ERP. Tudo distribuído → `concluida_em`.
- **Permissões:** ver é livre; `estrutura.painel_aplicar` e
  `painel_confirmar_erp` são de **admin** (`ENDPOINTS_ADMIN`). Toda alteração
  tem prévia (`painel_previa`, só lê) com a contagem e a lista dos afetados.
- **Árvore** (`/estrutura/`, card no setor Cadastro): por nó, produtos hoje no
  ERP (`catalogo.contagem_por_grupo`) e itens do lote a gravar com destino ali
  (`FilaBanco.contagem_por_destino`), "falta no ERP" / "nome diferente no ERP".
- **Testes:** `tests/test_estrutura.py` (cada teste volta à semente).

