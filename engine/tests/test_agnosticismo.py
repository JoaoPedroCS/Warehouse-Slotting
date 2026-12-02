"""Verificações permanentes de privacidade e origem sintética dos dados.

Três garantias independentes sem armazenar nenhum termo confidencial no repositório:
1. Reprodutibilidade sintética byte a byte (`warehouses/default/skus.csv` e `synthetic/orders/default.csv`
   batem exatamente com `synthetic/gerar.py` em `seed=1`).
2. Guarda de identificadores externos em arquivos rastreados e em `visual/dist/` (e-mails corporativos,
   domínios `.com.br`, CNPJ e CPF).
3. Verificação opcional por blocklist privada fora do Git (`PICKING_BLOCKLIST_PATH` ou
   `.privacy-blocklist.local`, ambos ignorados no `.gitignore`).
"""
import hashlib
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from tests.conftest import RAIZ_PROJETO

if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from synthetic import gerar  # noqa: E402

_RE_SIMPLES = re.compile(r"[a-z0-9]+")
_RE_COMPOSTO = re.compile(r"[a-z0-9]+(?:[_&.-][a-z0-9]+)+")
_RE_EMAIL = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_RE_DOMINIO_BR = re.compile(r"\b[a-zA-Z0-9-]+\.com\.br\b", re.IGNORECASE)
_RE_CNPJ = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")

_EMAILS_PERMITIDOS = frozenset({"example.com", "example.org", "example.net"})
_EXTENSOES_BUILD = {".js", ".mjs", ".cjs", ".css", ".html", ".svg", ".json", ".map"}
_ARQUIVOS_IGNORADOS_VARREDURA = frozenset({"engine/uv.lock", "visual/package-lock.json"})
_BLOCKLIST_LOCAL = RAIZ_PROJETO / ".privacy-blocklist.local"


def normalizar(texto: str) -> str:
    decomp = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in decomp if not unicodedata.combining(ch)).lower()


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def carregar_blocklist(caminhos: list[Path] | None = None) -> tuple[frozenset[str], frozenset[str]]:
    """Lê termos (texto claro ou `sha256:<hex>`) de arquivos privados fora do Git."""
    if caminhos is None:
        caminhos = []
        env = os.environ.get("PICKING_BLOCKLIST_PATH", "").strip()
        if env:
            caminhos.append(Path(env))
        if _BLOCKLIST_LOCAL.is_file():
            caminhos.append(_BLOCKLIST_LOCAL)

    termos: set[str] = set()
    hashes: set[str] = set()
    for caminho in caminhos:
        if not caminho.is_file():
            continue
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            item = linha.strip()
            if not item or item.startswith("#"):
                continue
            if item.lower().startswith("sha256:"):
                digest = item.split(":", 1)[1].strip().lower()
                if re.fullmatch(r"[0-9a-f]{64}", digest):
                    hashes.add(digest)
            else:
                norm = normalizar(item)
                if norm:
                    termos.add(norm)
                    hashes.add(_sha256(norm))
    return frozenset(termos), frozenset(hashes)


def encontrar_violacoes_blocklist(
    texto: str,
    termos: frozenset[str],
    hashes: frozenset[str],
) -> set[str]:
    if not termos and not hashes:
        return set()
    norm = normalizar(texto)
    violados: set[str] = set()
    for termo in termos:
        if termo in norm:
            violados.add(_sha256(termo)[:12])
    if hashes:
        simples = _RE_SIMPLES.findall(norm)
        candidatos = set(simples)
        candidatos.update(_RE_COMPOSTO.findall(norm))
        for i in range(len(simples) - 1):
            candidatos.add(f"{simples[i]} {simples[i + 1]}")
        for i in range(len(simples) - 2):
            candidatos.add(f"{simples[i]} {simples[i + 1]} {simples[i + 2]}")
        for cand in candidatos:
            digest = _sha256(cand)
            if digest in hashes:
                violados.add(digest[:12])
    return violados


def encontrar_identificadores_externos(texto: str) -> list[str]:
    achados: list[str] = []
    for email in _RE_EMAIL.findall(texto):
        dominio = email.rsplit("@", 1)[1].lower()
        if dominio not in _EMAILS_PERMITIDOS:
            achados.append(f"email:{email}")
    for dom in _RE_DOMINIO_BR.findall(texto):
        achados.append(f"dominio:{dom.lower()}")
    for cnpj in _RE_CNPJ.findall(texto):
        achados.append(f"cnpj:{cnpj}")
    for cpf in _RE_CPF.findall(texto):
        achados.append(f"cpf:{cpf}")
    return sorted(set(achados))


def _arquivos_rastreados(raiz: Path) -> list[Path]:
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=raiz,
        capture_output=True,
        check=True,
    )
    saidas = []
    for rel in proc.stdout.decode("utf-8").split("\0"):
        if not rel or rel.startswith(".claude/") or "/.claude/" in rel:
            continue
        caminho = raiz / rel
        if caminho.is_file():
            saidas.append(caminho)
    return saidas


def _arquivos_build(raiz: Path) -> list[Path]:
    dist_dir = raiz / "visual" / "dist"
    if not dist_dir.is_dir():
        return []
    return [p for p in sorted(dist_dir.rglob("*")) if p.is_file() and p.suffix.lower() in _EXTENSOES_BUILD]


def test_dados_versionados_sao_100_por_cento_sinteticos_seed_1(tmp_path):
    """Prova determinística: os CSVs versionados batem byte a byte com o gerador sintético (seed=1)."""
    skus_gerado = tmp_path / "skus.csv"
    pedidos_gerado = tmp_path / "default.csv"
    gerar.gerar(gerar.Configuracao(seed=1, saida_skus=skus_gerado, saida_pedidos=pedidos_gerado))

    skus_repo = RAIZ_PROJETO / "warehouses" / "default" / "skus.csv"
    pedidos_repo = RAIZ_PROJETO / "synthetic" / "orders" / "default.csv"

    assert hashlib.sha256(skus_repo.read_bytes()).hexdigest() == hashlib.sha256(skus_gerado.read_bytes()).hexdigest()
    assert hashlib.sha256(pedidos_repo.read_bytes()).hexdigest() == hashlib.sha256(pedidos_gerado.read_bytes()).hexdigest()


def test_detector_de_identificadores_e_blocklist_privada(tmp_path):
    assert encontrar_identificadores_externos("texto limpo 12345 usuario@example.com") == []
    assert encontrar_identificadores_externos("contato: pessoa@empresa.com") == ["email:pessoa@empresa.com"]
    assert encontrar_identificadores_externos("site exemplo-ficticio.com.br") == ["dominio:exemplo-ficticio.com.br"]
    assert encontrar_identificadores_externos("cnpj 12.345.678/0001-90") == ["cnpj:12.345.678/0001-90"]
    assert encontrar_identificadores_externos("cpf 123.456.789-01") == ["cpf:123.456.789-01"]

    arquivo_bl = tmp_path / "privada.blocklist"
    arquivo_bl.write_text(
        "# comentário ignorado\n"
        "marca-ficticia-teste\n"
        f"sha256:{_sha256('duas palavras ficticias')}\n",
        encoding="utf-8",
    )
    termos, hashes = carregar_blocklist([arquivo_bl])
    assert encontrar_violacoes_blocklist("texto completamente limpo", termos, hashes) == set()
    assert encontrar_violacoes_blocklist("uso de MARCA-FICTÍCIA-TESTE aqui", termos, hashes)
    assert encontrar_violacoes_blocklist("termo em hash: duas palavras fictícias", termos, hashes)


def test_nenhum_arquivo_rastreado_ou_build_tem_identificadores_externos():
    achados: list[str] = []
    alvos = [
        (p.relative_to(RAIZ_PROJETO).as_posix(), p)
        for p in _arquivos_rastreados(RAIZ_PROJETO)
        if p.relative_to(RAIZ_PROJETO).as_posix() not in _ARQUIVOS_IGNORADOS_VARREDURA
    ] + [
        (p.relative_to(RAIZ_PROJETO).as_posix(), p)
        for p in _arquivos_build(RAIZ_PROJETO)
    ]
    for rel, arquivo in alvos:
        if rel == "engine/tests/test_agnosticismo.py" or rel == "visual/test/privacidade.test.ts":
            continue
        try:
            conteudo = arquivo.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        viol = encontrar_identificadores_externos(conteudo)
        if viol:
            achados.append(f"{rel}: {viol}")
    assert achados == [], "identificadores externos encontrados:\n" + "\n".join(achados)


def test_blocklist_privada_quando_presente_nao_encontra_vazamentos():
    termos, hashes = carregar_blocklist()
    if not termos and not hashes:
        return
    achados: list[str] = []
    alvos = _arquivos_rastreados(RAIZ_PROJETO) + _arquivos_build(RAIZ_PROJETO)
    for arquivo in alvos:
        rel = arquivo.relative_to(RAIZ_PROJETO).as_posix()
        viol = encontrar_violacoes_blocklist(rel, termos, hashes)
        try:
            conteudo = arquivo.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            conteudo = ""
        viol |= encontrar_violacoes_blocklist(conteudo, termos, hashes)
        if viol:
            achados.append(f"{rel}: [{', '.join(sorted(viol))}]")
    assert achados == [], "termos da blocklist privada encontrados:\n" + "\n".join(achados)
