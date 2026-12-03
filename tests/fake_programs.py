"""Programas falsos em Python, executáveis mesmo com espaço no caminho."""

from __future__ import annotations

import shlex
import sys


def python_shebang() -> str:
    """Cabeçalho que executa o resto do arquivo com o Python dos testes.

    Um ``#!`` não aceita caminho com espaço. O ``sh`` lê a linha do ``exec``, e
    para o Python ela é uma string sem efeito."""
    return f"#!/bin/sh\n''''exec {shlex.quote(sys.executable)} \"$0\" \"$@\"\n' '''\n"
