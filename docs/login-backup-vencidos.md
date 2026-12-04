> Seção 13 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

## 13. Login, backup e módulos de sistema

### Autenticação (`scripts/auth.py` + `auth_routes.py`)
- Usuários em `dados/sistema.db`; senhas com **PBKDF2-HMAC-SHA256** (stdlib, sem
  dependência externa). A `SECRET_KEY` do Flask fica em `dados/secret.key`
  (gerada uma vez; sessões sobrevivem a reinícios).
- A guarda global é instalada por `instalar_guarda(app)` no `app.py`. Endpoints
  públicos: `auth.login`, `auth.logout`, `auth.setup`, `static`. APIs deslogadas
  recebem `401 JSON`; páginas são redirecionadas para `/login`.
- Primeiro acesso: banco de usuários vazio → `/setup` cria o admin.
- **Papéis** (29/09/2026): `admin` e `usuario` (+ `painel`, abaixo). Migração de uma vez
  (`config.migracao_papeis` no `sistema.db`) deixou **só `danielcadastro`**
  (`auth.ADMIN_INICIAL`) como admin; conta nova nasce `usuario` e a tela não
  promove ninguém. Não dá para excluir o último admin.
- **Só o painel de vendas** (papel `painel`, 04/12/2026): para a TV da
  gerência ou o dono olhando do celular. O admin escolhe o "Tipo de acesso" ao
  criar a conta (a tela cria `usuario` ou `painel`, nunca `admin`). Na guarda,
  logo depois de conferir que a conta existe: tudo que não é
  `painel_vendas.*` (`PERMITIDOS_SO_PAINEL`) vira **redirecionamento para
  `/painel-vendas/`** (página, inclusive 404) ou **403 JSON** (API/JSON). O
  login ignora o `next` e cai no painel. Login, logout, estáticos, fontes e o
  `/certificado` continuam (são públicos). `permissoes` devolve `painel`
  (admin ou papel painel: pode ver o painel) e `so_painel`; `agente` é sempre
  False para ele (e `definir_acesso_agente` recusa). Na barra: sem o menu de
  setores, o chip do nome não é link e a marca leva ao painel. O endereço para
  entregar é `http://<servidor>/painel-vendas/`. Trocar o tipo de uma conta =
  excluir e criar de novo.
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

### Identificação da loja (`scripts/marca.py`, rotas em `auth_routes.py`)
- `/sistema/loja` (página) e `/sistema/loja/salvar` (POST JSON): **só admin**
  (`ENDPOINTS_ADMIN`). Até 60 caracteres, espaços repetidos são juntados, a
  troca vai para a `auditoria` (`entidade='config'`, "antes -> depois").
- O `/setup` pede o nome da loja (opcional) junto com o administrador.
- O nome fica em memória por processo; `backup.restaurar` chama
  `marca.esquecer()` (o `sistema.db` restaurado pode ter outro nome).
- Detalhe da marca: `docs/design-system.md`, "Marca".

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
