# CLAUDE.md — Lastro (antigo Sistema de Ferramentas)

Guia de contexto para desenvolvimento assistido (Claude Code). Descreve a
arquitetura, convenções e armadilhas reais deste projeto. Leia antes de editar.

---

## 1. Visão geral

> **Nome do produto: Lastro** (04/12/2026). O sistema está sendo preparado
> para venda (primeiro cliente: a própria loja). A marca, o nome da loja
> cliente (configurável, `scripts/marca.py`) e o que NÃO pode ser renomeado
> (título lido pelo agente, nome da CA do HTTPS, serviço NSSM, pasta) estão em
> `docs/design-system.md`, "Marca". Proposta aprovada:
> https://claude.ai/artifact/TjQfMYYXRoowPWMjor7Q7e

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
  **rebaixa de vencidos**, **perdas da loja** (seção 20) e **cotação de
  compra** (seção 27).
- **Loja:** lote e vencimento.
- **Financeiro:** débitos, pagamentos e alocações (acompanhamento de quitação
  NF-a-NF, com as notas de vencido e bonificação achadas no ERP para
  conferir), o **painel de vendas** ao vivo (seção 28, só admin) e o
  **protocolo semanal** das notas de entrada com as parcelas (seção 29).
- **Sistema:** login/usuários, backup/restauração, o certificado do HTTPS e a
  identificação da loja (nome na barra e nos PDFs, só admin).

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
├── docs/                  # detalhe de cada módulo (tabela na seção 4-A)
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
│   ├── erp_sync.py            # ERP -> catalogo.db / vendas.db / compras.db / nº de fornecedor
│   ├── erp_routes.py          # Blueprint /sistema/erp (situação + sincronizar agora)
│   ├── estrutura.py / estrutura_routes.py  # estrutura merceológica editável (seção 25)
│   ├── cotacao.py / cotacao_routes.py  # cotação de compra (seção 27)
│   ├── compras.py             # histórico de compras (espelho das notas do ERP)
│   ├── painel_vendas.py / painel_vendas_routes.py  # painel de vendas ao vivo (seção 28)
│   ├── marca.py               # marca Lastro + nome da loja cliente (config do sistema.db)
│   ├── protocolo.py / protocolo_pdf.py / protocolo_routes.py  # protocolo semanal (seção 29)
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
    ("scripts.cotacao_routes",    "cotacao_bp"),      # /cotacao (seção 27)
    ("scripts.painel_vendas_routes", "painel_vendas_bp"),  # /painel-vendas (seção 28)
    ("scripts.protocolo_routes",  "protocolo_bp"),    # /protocolo (seção 29)
]
```
Ao adicionar um módulo novo, some uma entrada aqui — **não** volte a importar o
blueprint no topo do arquivo. As rotas de `cadastro/*` (calculadora) e `loja/*`
ainda estão diretas no `app.py`; ao evoluí-las, considere movê-las para
blueprints próprios.

---

## 4-A. Onde está cada assunto

O detalhe de cada módulo mora em `docs/` (o CLAUDE.md passava de 170 mil
caracteres). **Antes de mexer num módulo, leia o arquivo dele.** As
referências "seção N" espalhadas pelo texto seguem esta tabela:

| Seção | Assunto | Arquivo |
|---|---|---|
| 5 | Menu, calculadora, placas de oferta, **débitos** (modelo, vendedor, período, relatório do fechamento) | `docs/modulos-e-rotas.md` |
| 7 | Relatórios de venda / Curva ABC | `docs/relatorios-vendas.md` |
| 8 | Design system, tokens, componentes, padrões das telas, como conferir uma tela | `docs/design-system.md` |
| 10-B | Reclassificação merceológica (curadoria, fila, contrato da API do agente) | `docs/reclassificacao.md` |
| 13 | Login/papéis/permissões, backup, **controle de vencidos** | `docs/login-backup-vencidos.md` |
| 14 | Cadastro central de fornecedores | `docs/fornecedores.md` |
| 15 | Módulo Fiscal (removido) | `docs/fiscal-removido.md` |
| 16 | Relatórios em PDF e Excel (vencidos e débitos) | `docs/relatorios-pdf-excel.md` |
| 17 | Catálogo de produtos | `docs/catalogo.md` |
| 18 | Agente geral do ERP (pedidos, pareamento, `nf.*`, rodada do /vencidos) | `docs/agente-erp.md` |
| 19 | Comando de voz (Jardél) | `docs/comando-de-voz.md` |
| 20 | Perdas da loja e rebaixa de vencidos | `docs/perdas-e-rebaixa.md` |
| 21 | HTTPS / CA da loja | `docs/https.md` |
| 23 | Relatórios avulsos (`relatorios/`) | `docs/relatorios-avulsos.md` |
| 24 | Leitura do SQL Server do ERP | `docs/erp-sql.md` |
| 25 | Estrutura merceológica editável | `docs/estrutura.md` |
| 27 | Cotação de compra + histórico de compras do ERP | `docs/cotacao.md` |
| 28 | Painel de vendas ao vivo (cupons do caixa do ERP, só admin) | `docs/painel-vendas.md` |
| 29 | Protocolo semanal (notas da semana + parcelas, PDF/Excel) | `docs/protocolo.md` |

Ao documentar algo novo: o detalhe vai no `docs/` do módulo; aqui só entra o
que vale para o projeto inteiro (e uma linha na tabela, se for módulo novo).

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
| Usuários + SECRET_KEY + nome da loja (`config.loja_nome`) | `dados/sistema.db` + `dados/secret.key` | SQLite + arquivo |
| Layouts de placa  | `assets/layouts/*.json`       | JSON |
| Relatórios venda (lido do SQL do ERP) | `dados/relatorios/vendas.db`  | SQLite |
| Conexão com o banco do ERP (tem a senha) | `dados/erp_sql.json` | JSON (fora do git e do backup) |
| Situação da sincronização com o ERP | `dados/erp_sync.json` | JSON |
| Reclassificação merceológica | `dados/reclassificacao.db` | SQLite |
| Agente geral do ERP (máquinas, pedidos, log, mapa) | `dados/agente.db` | SQLite |
| Estrutura merceológica (editável, seção 25) | `dados/estrutura.db` | SQLite |
| Cotações de compra (seção 27) | `dados/cotacao.db` | SQLite |
| Histórico de compras (espelho das notas do ERP) | `dados/compras.db` | SQLite |
| Cupons do caixa para o painel de vendas (espelho do ERP) | `dados/painel_vendas.db` | SQLite |
| Protocolos semanais (notas protocoladas, observações, parcelas corrigidas) | `dados/protocolo.db` | SQLite |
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

## 22. Testes automatizados (`tests/`)

`python -m unittest discover -s tests -t .` — stdlib, sem dependência nova,
~31 s, 162 testes (04/12/2026).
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
  rebaixa (regra, piso, fluxo completo), notas do ERP para Débitos (o que
  entra, sugestões de mês/vendedor, abate pelo período) e perdas (catálogo, validações, % da
  venda por departamento, vencido como perda, lançamento em lote), cotação
  (custo efetivo, lance substituído, motivo fora do menor, fechar/reabrir,
  acordo em débitos, histórico de compras do ERP) e todas as páginas abrindo.
- Os dados de débitos em produção foram conferidos (03/11/2026, só leitura):
  nenhum valor fora de 2 casas e `valor_pago`/`valor_alocado` batendo com as
  alocações — a soma com `ROUND(...,2)` no SQL e a tolerância `_EPS` já
  seguravam. Por isso a migração para centavos inteiros NÃO foi feita.

---

## 26. Regras que mordem (resumo — o porquê está no `docs/`)

- **Marca** (`docs/design-system.md`, "Marca"): "Lastro" em todo `<title>`
  (o agente acha a janela por ele); não renomeie a CA do HTTPS; nome da loja
  só por `marca.nome_loja()`/`marca.assinatura()`, nunca escrito no código.
- **Frontend** (`docs/design-system.md`): só variáveis CSS, nunca hex cravado;
  conferir os dois temas; ícones SVG inline e fontes de `assets/fonts/` —
  nada de CDN/Google Fonts; `intervaloVisivel` em vez de `setInterval`; número
  na tela com vírgula (`brl`, `num_br`); produção guarda template em cache
  (`nssm restart` depois de mexer). `print()` em `scripts/*.py`: só ASCII.
- **Autenticação** (`docs/login-backup-vencidos.md`, `docs/reclassificacao.md`):
  nunca ponha em `PREFIXOS_PUBLICOS` rota sem credencial própria; endpoint que
  não é do agente **nunca** se chama `api_*` (use `painel_*`/`cur_*`); endpoint
  que manda o agente trabalhar entra em `ENDPOINTS_AGENTE`, só-admin em
  `ENDPOINTS_ADMIN`; nunca libere o endpoint `assets` inteiro. O papel
  `painel` só alcança `painel_vendas.*` (`PERMITIDOS_SO_PAINEL`): se o painel
  passar a depender de outra rota, ela entra ali.
- **Reclassificação** (`docs/reclassificacao.md`): o contrato da API é
  consumido pelo agente — mude os dois lados juntos; a reserva seleciona e
  marca na MESMA transação; `concluido` é terminal; nada nasce `pronto`; a
  validação do trio é no servidor (os códigos se repetem entre níveis).
- **Agente do ERP** (`docs/agente-erp.md`): capacidade que grava exige
  `autorizado_por` (do usuário da sessão, nunca do corpo); `pegar` seleciona e
  marca na mesma transação.
- **Não alterar** a extração de `scripts/curva_abc.py`; **não "corrigir"** a
  rota `/debitos/api/debito/rebaxa`.
- **Dado de produto vem do catálogo** (`docs/catalogo.md`): busca EXATA (zero à
  esquerda separa cadastros); TXT do ERP com `split('|')`, nunca `csv.reader`.
- **Banco do ERP** (`docs/erp-sql.md`): só leitura, só por `scripts/erp_sql.py`;
  venda = `PrecoVenda` da tabela 1; nada de varrer `ItensOrcamento`/`NFEItens`
  em horário de loja.
- **Relatórios** (`docs/relatorios-pdf-excel.md`): regra de negócio só no
  `montar_relatorio`; mexer em `relatorio_pdf.py` mexe em todos.
- **Notas do ERP em Débitos** (`docs/modulos-e-rotas.md`): nada vira débito
  ou bonificação sem uma pessoa registrar; vencido = tipo 3 com `FECHADO = 2`,
  bonificação = 1910/2910; só a partir da data de corte (só admin muda).
- **Protocolo semanal** (`docs/protocolo.md`): só nota FECHADA; nota já num
  protocolo não entra em outro (a não ser adiada); confirmado não muda.
- **Painel de vendas** (`docs/painel-vendas.md`): venda = `Fechado = 2` e
  `CodTipoVenda = 1`, valor = `TotalOrc − Desconto`; o ERP só é lido por DIA
  (pela `Data`), e hoje só enquanto alguém está com o painel aberto. Produto é
  por HORA de propósito (comparação "até o mesmo horário").
- **Dados**: nunca teste nem suba o app contra `dados/`; cópia de banco pela
  API de backup do SQLite, nunca `shutil.copy`.
