> Seção 14 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
