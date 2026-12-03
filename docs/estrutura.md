> Seção 25 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
