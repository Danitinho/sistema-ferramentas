"""
scripts/marca.py
================
A marca do produto (Lastro) e a identificação da loja cliente.

  • PRODUTO/VERSAO/SLOGAN são fixos: é o nome com que o sistema é vendido.
  • O nome da loja é configuração (tabela `config` do dados/sistema.db, chave
    `loja_nome`): aparece ao lado da marca na barra, no login e nos PDFs. É ele
    que deixa o mesmo código servir a outra loja sem mexer em nada.

O nome antigo ("Sistema de Ferramentas") continua em dois lugares de propósito
— ver docs/design-system.md, "Marca": o nome da CA do HTTPS (trocar gera uma CA
nova e todo celular teria de instalar o certificado de novo) e, durante a
transição, o agente do ERP, que procura a janela pelo título.

Camada de lógica: NÃO importa Flask.
"""
import threading

from scripts import auth

PRODUTO = "Lastro"
VERSAO  = "1.0"
SLOGAN  = "O escritório do mercado, com tudo comprovado."

LOJA_MAX = 60
_CHAVE_LOJA = "loja_nome"

# A barra lê o nome da loja em TODA página: guarda em memória e só volta ao
# banco depois de salvar (ou se o banco mudar, como nos testes e na restauração).
_cache = {}
_lock = threading.Lock()


def nome_loja():
    """Nome da loja cliente, ou '' se ainda não foi informado."""
    banco = auth.BANCO
    with _lock:
        if banco in _cache:
            return _cache[banco]
    conn = auth._conn()
    try:
        r = conn.execute("SELECT valor FROM config WHERE chave=?", (_CHAVE_LOJA,)).fetchone()
    finally:
        conn.close()
    nome = (r["valor"] if r else "") or ""
    with _lock:
        _cache[banco] = nome
    return nome


def esquecer():
    """Descarta o nome guardado em memória (restauração do backup)."""
    with _lock:
        _cache.clear()


def salvar_loja(nome, por=None):
    """Grava o nome da loja. Devolve (ok, mensagem)."""
    nome = " ".join((nome or "").split())
    if not nome:
        return False, "Informe o nome da loja."
    if len(nome) > LOJA_MAX:
        return False, f"Use até {LOJA_MAX} caracteres."
    conn = auth._conn()
    try:
        antes = conn.execute("SELECT valor FROM config WHERE chave=?",
                             (_CHAVE_LOJA,)).fetchone()
        conn.execute("INSERT INTO config (chave, valor) VALUES (?, ?)"
                     " ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                     (_CHAVE_LOJA, nome))
        auth._auditar(conn, por, "config", _CHAVE_LOJA, "alterar",
                      f"{(antes['valor'] if antes else '') or '(vazio)'} -> {nome}")
        conn.commit()
    finally:
        conn.close()
    esquecer()
    return True, "Nome da loja salvo."


def assinatura():
    """'Lastro · Supermercado X' — rodapé e carimbo dos relatórios."""
    try:
        loja = nome_loja()
    except Exception:          # banco fora: o relatório sai assim mesmo
        loja = ""
    return f"{PRODUTO} · {loja}" if loja else PRODUTO


def contexto():
    """O que os templates recebem como `marca`."""
    try:
        loja = nome_loja()
    except Exception:
        loja = ""
    return {"produto": PRODUTO, "versao": VERSAO, "slogan": SLOGAN, "loja": loja}
