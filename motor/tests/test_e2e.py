"""Ponta a ponta Python <-> TypeScript sobre o galpão padrão: o veredito e a forma canônica são os mesmos."""
import hashlib
import json
import subprocess

from picking import grafo
from tests.conftest import RAIZ_PROJETO

LAYOUT = RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "corredores" / "layout.json"
VITRINE = LAYOUT.with_name("vitrine.json")


def _rodar_node(codigo_js: str) -> str:
    proc = subprocess.run(["node", "--input-type=module", "-e", codigo_js], cwd=RAIZ_PROJETO,
                          capture_output=True, text=True, check=True)
    return proc.stdout


def test_e2e_validador_typescript_concorda_com_o_python_sobre_corredores():
    script = f"""
import {{ readFileSync }} from "node:fs";
import {{ canonico, ler, validar }} from "./visual/src/grafo.ts";
const bruto = readFileSync({json.dumps(str(LAYOUT))});
const {{ documento, erros }} = ler(bruto);
const todos = erros.length ? erros : validar(documento);
console.log(JSON.stringify({{ erros: todos.map((e) => [e.codigo, e.caminho]), canonico: canonico(documento) }}));
"""
    saida_ts = json.loads(_rodar_node(script))
    documento, erros_py = grafo.ler(LAYOUT.read_bytes())
    assert saida_ts["erros"] == [] and (erros_py or grafo.validar(documento)) == []
    assert saida_ts["canonico"] == grafo.canonico(documento) == LAYOUT.read_text(encoding="utf-8")


def test_e2e_vitrine_aponta_para_o_layout_canonico():
    vitrine = json.loads(VITRINE.read_text(encoding="utf-8"))
    assert vitrine["layout"]["sha256"] == hashlib.sha256(LAYOUT.read_bytes()).hexdigest()
