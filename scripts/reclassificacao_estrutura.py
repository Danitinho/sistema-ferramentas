# -*- coding: utf-8 -*-
"""
scripts/reclassificacao_estrutura.py
Estrutura merceológica válida: departamento > seção > subseção.

Por que isto precisa existir DO LADO DO SERVIDOR: os códigos se repetem entre
os três níveis com significados diferentes — o 22 é a seção "Cervejas" e também
a subseção "Bovinos"; o 28 é seção "Casa Geral" e subseção "Alimentos Naturais";
6, 7 e 9 colidem entre departamento e seção. Um trio na ordem errada produz um
cadastro que o ERP aceita sem reclamar e que está semanticamente errado.

Quem grava é a API, não o `<select>` do navegador. A tela ajuda o curador a
escolher certo; esta classe é quem **impede** o errado de entrar.

Desde 03/12/2026 a estrutura é EDITÁVEL e mora em `dados/estrutura.db`
(`scripts/estrutura.py`, tela /estrutura). O `dados/estrutura_grupos.json`
virou a semente daquele banco e a reserva daqui: se o banco não abrir, a
validação segue com o JSON. Se nenhum dos dois existir, `validar` reprova tudo
com mensagem clara — melhor recusar a curadoria do que aceitar trio não
verificado.

Nó cujo código ainda não existe no ERP (`estrutura.no_erp = 0`) não serve de
destino: o agente digitaria no RADGe um código que ele não conhece.
"""
from __future__ import annotations

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQ_PADRAO = RAIZ / "dados" / "estrutura_grupos.json"


class Estrutura:
    def __init__(self, caminho: Path | str | None = None):
        self.caminho = Path(caminho) if caminho else None
        self.erro = ""
        self.departamentos: dict[str, str] = {}
        self.secoes: dict[str, dict] = {}
        self.subsecoes: dict[str, dict] = {}
        self.sem_erp: set = set()          # {(nivel, codigo)} que faltam no ERP
        self.origem = ""
        if self.caminho is None:
            try:
                from scripts import estrutura as banco
                d = banco.ativos()
                if d["subsecoes"]:
                    self.departamentos = d["departamentos"]
                    self.secoes = d["secoes"]
                    self.subsecoes = d["subsecoes"]
                    self.sem_erp = d["sem_erp"]
                    self.origem = "estrutura.db"
                    return
            except Exception as e:  # noqa: BLE001 — cai para o JSON
                self.erro = f"não consegui ler a estrutura do banco: {e}"
            self.caminho = ARQ_PADRAO
        try:
            dados = json.loads(self.caminho.read_text(encoding="utf-8"))
            self.departamentos = {str(k): v for k, v in dados["departamentos"].items()}
            self.secoes = {str(k): v for k, v in dados["secoes"].items()}
            self.subsecoes = {str(k): v for k, v in dados["subsecoes"].items()}
            self.origem = self.caminho.name
        except Exception as e:  # noqa: BLE001
            self.erro = f"não consegui ler {self.caminho.name}: {e}"

    @property
    def carregada(self) -> bool:
        return bool(self.subsecoes)

    # ── consultas ────────────────────────────────────────────────────────────
    def nome_dep(self, cod: str) -> str:
        return self.departamentos.get(str(cod), "")

    def nome_sec(self, cod: str) -> str:
        return self.secoes.get(str(cod), {}).get("nome", "")

    def nome_sub(self, cod: str) -> str:
        return self.subsecoes.get(str(cod), {}).get("nome", "")

    def lista_departamentos(self) -> list[dict]:
        return [{"cod": c, "nome": n}
                for c, n in sorted(self.departamentos.items(), key=lambda x: x[1])]

    def arvore(self) -> list[dict]:
        """Departamentos > seções > subseções, para montar os seletores da tela.

        Vai inteira para o navegador de uma vez (8 · 35 · 114 = alguns KB): sem
        isso cada troca de departamento seria uma ida ao servidor no meio da
        curadoria, que é justamente o trabalho que precisa ser rápido.
        """
        saida = []
        for dep in self.lista_departamentos():
            secoes = []
            for cs, vs in sorted(self.secoes.items(), key=lambda x: x[1]["nome"]):
                if str(vs["dep"]) != dep["cod"]:
                    continue
                subs = [{"cod": cu, "nome": vu["nome"]}
                        for cu, vu in sorted(self.subsecoes.items(),
                                             key=lambda x: x[1]["nome"])
                        if str(vu["sec"]) == cs and (3, cu) not in self.sem_erp]
                secoes.append({"cod": cs, "nome": vs["nome"], "subsecoes": subs})
            saida.append({**dep, "secoes": secoes})
        return saida

    # ── validação ────────────────────────────────────────────────────────────
    def validar(self, dep: str, sec: str, sub: str) -> tuple[bool, str]:
        """Confere se o trio existe E se a hierarquia bate. Retorna (ok, motivo)."""
        if not self.carregada:
            return False, (self.erro or "estrutura merceológica não carregada")
        dep, sec, sub = str(dep).strip(), str(sec).strip(), str(sub).strip()

        if dep not in self.departamentos:
            return False, f"departamento {dep} não existe na estrutura"
        if sec not in self.secoes:
            return False, f"seção {sec} não existe na estrutura"
        if sub not in self.subsecoes:
            return False, f"subseção {sub} não existe na estrutura"

        sec_esperada = str(self.subsecoes[sub]["sec"])
        if sec_esperada != sec:
            return False, (
                f"subseção {sub} ({self.nome_sub(sub)}) pertence à seção "
                f"{sec_esperada} ({self.nome_sec(sec_esperada)}), não à {sec}")
        dep_esperado = str(self.secoes[sec]["dep"])
        if dep_esperado != dep:
            return False, (
                f"seção {sec} ({self.nome_sec(sec)}) pertence ao departamento "
                f"{dep_esperado} ({self.nome_dep(dep_esperado)}), não ao {dep}")
        for nivel, cod, nome in ((1, dep, self.nome_dep(dep)), (2, sec, self.nome_sec(sec)),
                                 (3, sub, self.nome_sub(sub))):
            if (nivel, cod) in self.sem_erp:
                return False, (f"{('departamento', 'seção', 'subseção')[nivel - 1]} {cod} "
                               f"({nome}) ainda não está cadastrada no ERP — cadastre no "
                               "RADGe antes de usar como destino")
        return True, ""

    def completar(self, sub: str) -> tuple[str, str, str] | None:
        """Dada a subseção, devolve o trio correto. A subseção determina tudo."""
        sub = str(sub).strip()
        if sub not in self.subsecoes:
            return None
        sec = str(self.subsecoes[sub]["sec"])
        dep = str(self.secoes[sec]["dep"])
        return dep, sec, sub

    def descrever(self, dep: str, sec: str, sub: str) -> str:
        return (f"{dep} {self.nome_dep(dep)} > {sec} {self.nome_sec(sec)} > "
                f"{sub} {self.nome_sub(sub)}")

    def rotulo_curto(self, dep: str, sec: str, sub: str) -> str:
        """Só os nomes, para caber na linha da lista de curadoria."""
        partes = [self.nome_dep(dep), self.nome_sec(sec), self.nome_sub(sub)]
        return " › ".join(p for p in partes if p)


# Uma instância por processo, refeita por `recarregar()` a cada alteração da
# estrutura (scripts/estrutura.py chama). A árvore é lida a cada carregamento
# da tela de curadoria.
_estrutura: Estrutura | None = None


def estrutura() -> Estrutura:
    global _estrutura
    if _estrutura is None:
        _estrutura = Estrutura()
    return _estrutura


def recarregar() -> Estrutura:
    """Depois de alterar a estrutura, sem reiniciar o serviço."""
    global _estrutura
    _estrutura = Estrutura()
    return _estrutura
