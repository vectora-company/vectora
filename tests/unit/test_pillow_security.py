"""Regressão da divisão inteira do Pillow em processo isolado."""

import subprocess
import sys

import pytest


@pytest.mark.xfail(
    strict=True,
    reason=(
        "CVE-2026-137940: Pillow 13.0.0 é a última release do PyPI; "
        "remover o xfail ao atualizar para 13.1.0 ou posterior"
    ),
)
def test_integer_image_math_handles_minimum_divided_by_negative_one() -> None:
    # Uma regressão nativa pode encerrar o processo com SIGFPE.
    program = """
from PIL import Image, ImageMath
left = Image.new('I', (1, 1), -2147483648)
right = Image.new('I', (1, 1), -1)
for operation, expected in [(lambda x: x['a'] / x['b'], -2147483648),
                            (lambda x: x['a'] % x['b'], 0)]:
    result = ImageMath.lambda_eval(operation, a=left, b=right)
    assert result.getpixel((0, 0)) == expected
"""
    subprocess.run(  # noqa: S603 - executável e programa fixos do teste
        [sys.executable, "-c", program], check=True, timeout=30
    )
