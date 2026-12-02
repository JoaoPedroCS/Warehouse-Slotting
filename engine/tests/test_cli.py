"""Testes da CLI simplificada (`--galpao`, `--layout`, `--dados`, `--modelo`, `--listar`)."""
import json
from pathlib import Path

import pytest

from picking import cli, grafo
from tests.helpers import carregar_fixture, gerar_dados


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """Mini workspace espelhando `synthetic/orders/` e `warehouses/demo/{skus.csv, layouts/base/layout.json}`."""
    dados_dir = tmp_path / "synthetic" / "orders"
    galpao_dir = tmp_path / "warehouses" / "demo"
    layout_dir = galpao_dir / "layouts" / "base"
    layout_dir.mkdir(parents=True)
    dados_dir.mkdir(parents=True)

    gerar_dados(tmp_path / "_tmp", n_pedidos=1100, n_skus=60, semente=7, nome_pedidos="teste.csv")
    (tmp_path / "_tmp" / "skus.csv").replace(galpao_dir / "skus.csv")
    (tmp_path / "_tmp" / "teste.csv").replace(dados_dir / "teste.csv")
    (layout_dir / "layout.json").write_text(grafo.canonico(carregar_fixture("anel")), encoding="utf-8")
    return tmp_path


def test_cli_roda_por_galpao_layout_dados_modelo(workspace, capsys):
    codigo = cli.main(
        ["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "guloso", "--iteracoes", "0"],
        raiz_projeto=workspace,
    )
    assert codigo == 0, capsys.readouterr().err
    saida_dir = workspace / "warehouses" / "demo" / "layouts" / "base" / "results" / "teste_guloso"
    assert (saida_dir / "enderecamento.csv").is_file()
    assert (saida_dir / "metricas.json").is_file()
    metricas = json.loads((saida_dir / "metricas.json").read_text(encoding="utf-8"))
    assert metricas["parametros"]["modelo"] == "guloso"
    assert metricas["parametros"]["iteracoes"] == 0


def test_cli_dois_modelos_nao_sobrescrevem_resultados(workspace):
    assert cli.main(
        ["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "guloso"],
        raiz_projeto=workspace,
    ) == 0
    assert cli.main(
        ["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "busca_local", "--iteracoes", "10"],
        raiz_projeto=workspace,
    ) == 0
    resultados = workspace / "warehouses" / "demo" / "layouts" / "base" / "results"
    m_guloso = json.loads((resultados / "teste_guloso" / "metricas.json").read_text(encoding="utf-8"))
    m_local = json.loads((resultados / "teste_busca_local" / "metricas.json").read_text(encoding="utf-8"))
    assert m_guloso["parametros"]["modelo"] == "guloso"
    assert m_local["parametros"]["modelo"] == "busca_local"
    assert m_local["parametros"]["iteracoes"] == 10


def test_cli_galpao_inexistente_lista_disponiveis(workspace, capsys):
    codigo = cli.main(["--galpao", "nao_existe", "--layout", "base"], raiz_projeto=workspace)
    err = capsys.readouterr().err
    assert codigo == 1
    assert "nao_existe" in err and "demo" in err


def test_cli_layout_inexistente_lista_disponiveis(workspace, capsys):
    codigo = cli.main(["--galpao", "demo", "--layout", "nao_existe"], raiz_projeto=workspace)
    err = capsys.readouterr().err
    assert codigo == 1
    assert "nao_existe" in err and "base" in err


def test_cli_sem_skus_csv_falha_com_caminho_esperado(workspace, capsys):
    (workspace / "warehouses" / "demo" / "skus.csv").unlink()
    codigo = cli.main(["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "guloso"],
                      raiz_projeto=workspace)
    err = capsys.readouterr().err
    assert codigo == 1
    assert "skus.csv" in err


def test_cli_override_skus_e_saida(workspace, tmp_path):
    skus_alt = tmp_path / "meus_skus.csv"
    skus_alt.write_bytes((workspace / "warehouses" / "demo" / "skus.csv").read_bytes())
    (workspace / "warehouses" / "demo" / "skus.csv").unlink()
    destino = tmp_path / "saida_custom"

    codigo = cli.main(
        ["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "guloso",
         "--skus", str(skus_alt), "--saida", str(destino)],
        raiz_projeto=workspace,
    )
    assert codigo == 0
    assert (destino / "enderecamento.csv").is_file()
    assert (destino / "metricas.json").is_file()


def test_cli_modelo_inexistente_lista_opcoes(workspace, capsys):
    codigo = cli.main(
        ["--galpao", "demo", "--layout", "base", "--dados", "teste", "--modelo", "errado"],
        raiz_projeto=workspace,
    )
    err = capsys.readouterr().err
    assert codigo == 1
    assert "errado" in err and "busca_local" in err and "guloso" in err


def test_cli_listar_imprime_galpoes_dados_modelos(workspace, capsys):
    codigo = cli.main(["--listar"], raiz_projeto=workspace)
    out = capsys.readouterr().out
    assert codigo == 0
    for esperado in ("demo", "base", "teste", "busca_local", "guloso"):
        assert esperado in out


def test_cli_validar_layout_valido_texto_e_json(capsys):
    valido = grafo.RAIZ_PROJETO / "warehouses" / "default" / "layouts" / "small" / "layout.json"
    assert cli.main(["--validar", str(valido)]) == 0
    out_txt = capsys.readouterr().out
    assert "válido:" in out_txt

    assert cli.main(["--validar", str(valido), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["valido"] is True
    assert payload["erros"] == []


def test_cli_validar_layout_invalido_retorna_json_estruturado(capsys):
    invalido = grafo.RAIZ_MOTOR / "schema" / "fixtures" / "invalid" / "id_duplicado.json"
    assert cli.main(["--validar", str(invalido), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["valido"] is False
    assert any(e["codigo"] == "id.duplicate" and e["ponteiro"] == "/nodes/2/id" for e in payload["erros"])


def test_cli_validar_arquivo_inexistente_falha(tmp_path, capsys):
    ausente = tmp_path / "nao_existe.json"
    assert cli.main(["--validar", str(ausente), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["valido"] is False
    assert payload["erros"][0]["codigo"] == "io.error"


def test_cli_minimo_pedidos_permite_amostra_pequena(tmp_path, capsys):
    gerar_dados(tmp_path, n_pedidos=40, n_skus=20, semente=9)
    layout = tmp_path / "anel.json"
    layout.write_text(grafo.canonico(carregar_fixture("anel")), encoding="utf-8")
    saida_dir = tmp_path / "out"

    # Sem --minimo-pedidos, falha com <= 1000 pedidos
    assert cli.main([
        "--grafo", str(layout),
        "--skus", str(tmp_path / "skus.csv"),
        "--pedidos", str(tmp_path / "pedidos.csv"),
        "--saida", str(saida_dir),
    ]) == 1
    assert "1000" in capsys.readouterr().err

    # Com --minimo-pedidos 10, roda com sucesso
    assert cli.main([
        "--grafo", str(layout),
        "--skus", str(tmp_path / "skus.csv"),
        "--pedidos", str(tmp_path / "pedidos.csv"),
        "--saida", str(saida_dir),
        "--minimo-pedidos", "10",
        "--iteracoes", "10",
    ]) == 0
    assert (saida_dir / "metricas.json").is_file()
