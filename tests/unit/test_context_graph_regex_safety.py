"""Arquivos hostis não travam nem escapam da extração do grafo."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from backend.memory.context_graph.extract import (
    ExtractionResult,
    extract_astro,
    extract_dart,
    extract_svelte,
)


@pytest.mark.timeout(10)
@pytest.mark.parametrize("aspas", ['"""', "'''"])
def test_texto_dart_sem_fim_nao_trava_a_extracao(tmp_path: Path, aspas: str) -> None:
    arquivo = tmp_path / "hostil.dart"
    arquivo.write_text(aspas + "\\" * 64, encoding="utf-8")

    assert extract_dart(arquivo)["nodes"]


def test_comentarios_dart_saem_e_textos_ficam(tmp_path: Path) -> None:
    arquivo = tmp_path / "ok.dart"
    arquivo.write_text(
        "// class Comentada {}\n"
        "const a = '''duas\nlinhas \\' com aspas''';\n"
        "/* class Bloco {} */\n"
        "class Real {}\n",
        encoding="utf-8",
    )

    rotulos = {str(no["label"]) for no in extract_dart(arquivo)["nodes"]}

    assert "Real" in rotulos
    assert not rotulos & {"Comentada", "Bloco"}


@pytest.mark.parametrize(
    ("extrair", "nome"), [(extract_svelte, "a.svelte"), (extract_astro, "a.astro")]
)
@pytest.mark.parametrize("fecho", ["</script>", "</script\t\n bar>", "</SCRIPT >"])
def test_fechamento_de_script_com_atributos_e_reconhecido(
    tmp_path: Path,
    extrair: Callable[[Path], ExtractionResult],
    nome: str,
    fecho: str,
) -> None:
    arquivo = tmp_path / nome
    arquivo.write_text(
        f"<script>\nimport x from './dentro'\n{fecho}\n<p>texto</p>\n",
        encoding="utf-8",
    )

    alvos = " ".join(str(aresta["target"]) for aresta in extrair(arquivo)["edges"])

    assert "dentro" in alvos
