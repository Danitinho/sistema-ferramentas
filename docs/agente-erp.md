> Seção 18 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
