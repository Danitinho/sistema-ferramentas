> Seção 10-B do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
