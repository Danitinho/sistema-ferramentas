> Seção 21 do CLAUDE.md, movida para cá para o CLAUDE.md caber no limite de contexto.
> "Seção N" no texto = ver a tabela "Onde está cada assunto" no CLAUDE.md.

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
