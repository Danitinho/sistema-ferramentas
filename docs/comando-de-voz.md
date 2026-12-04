> Seção 19 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
Chrome/Edge/Firefox cujo título tem **"Lastro"** ou o nome antigo **"Sistema
de Ferramentas"** (desde a v1.8, 04/12/2026; por isso o `<title>` do
`base.html` acrescenta a marca em toda página), ou, sem ela, a de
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
