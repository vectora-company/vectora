"""Valida o carregamento e o bloqueio de dependências de skills."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.mcp.types.skill import Skill
from backend.mcp.skills import skills, skills_lock


@pytest.fixture(autouse=True)
def _isolated_skills_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        skills,
        "_skills_dir",
        lambda user_id, scope="user", target=None: tmp_path / user_id,
    )
    skills._versions.clear()


def test_frontmatter_rejeita_tipos_campos_desconhecidos_e_csv() -> None:
    with pytest.raises(ValueError, match="name deve ser uma string"):
        skills._parse_frontmatter(
            "---\nname: 42\ndescription: ok\nversion: 1.0.0\n---\n"
        )
    with pytest.raises(ValueError, match="campo desconhecido"):
        skills._parse_frontmatter(
            "---\nname: n\ndescription: d\nversion: 1.0.0\nextra: x\n---\n"
        )
    with pytest.raises(ValueError, match="requires_skills"):
        skills._parse_frontmatter(
            "---\nname: n\ndescription: d\nversion: 1.0.0\nrequires_skills: base:^1.0.0\n---\n"
        )
    with pytest.raises(ValueError, match="duplicada"):
        skills._parse_frontmatter(
            "---\nname: n\nname: n2\ndescription: d\nversion: 1.0.0\n---\n"
        )


def test_lock_entry_rejeita_dependencias_com_ids_normalizados_duplicados(
    tmp_path: Path,
) -> None:
    root = tmp_path / "skill"
    root.mkdir()
    (root / "SKILL.md").write_text(
        "---\nname: n\ndescription: d\nversion: 1.0.0\n"
        "requires_skills:\n  base: '^1.0.0'\n  ' base ': '^2.0.0'\n---\n",
        encoding="utf-8",
    )
    skill = Skill(
        id="n",
        name="n",
        description="d",
        source="local",
        path=str(root),
        installed_at="2026-01-01T00:00:00+00:00",
        installed_by="u1",
    )
    with pytest.raises(ValueError, match="dependência duplicada"):
        skills._skill_lock_entry(skill)


@pytest.mark.parametrize(
    "requires_skills",
    [
        "requires_skills:\n  ' ': '^1.0.0'",
        "requires_skills:\n  - id: ' '\n    version: '^1.0.0'",
    ],
)
def test_lock_entry_rejeita_dependencia_vazia_apos_normalizacao(
    tmp_path: Path, requires_skills: str
) -> None:
    root = tmp_path / "skill"
    root.mkdir()
    (root / "SKILL.md").write_text(
        f"---\nname: n\ndescription: d\nversion: 1.0.0\n{requires_skills}\n---\n",
        encoding="utf-8",
    )
    skill = Skill(
        id="n",
        name="n",
        description="d",
        source="local",
        path=str(root),
        installed_at="2026-01-01T00:00:00+00:00",
        installed_by="u1",
    )

    with pytest.raises(ValueError, match="requires_skills inválido"):
        skills._skill_lock_entry(skill)


@pytest.mark.parametrize(
    ("version", "constraint"),
    [
        ('" 1.0.0"', None),
        ('"1.0.0 "', None),
        ('"1.0.0"', '"^ 1.0.0"'),
        ('"1.0.0"', '"~ 1.0.0"'),
    ],
)
def test_lock_entry_rejeita_espacos_em_versoes_e_constraints(
    tmp_path: Path, version: str, constraint: str | None
) -> None:
    root = tmp_path / "skill"
    root.mkdir()
    requirement = f"requires_skills:\n  base: {constraint}\n" if constraint else ""
    (root / "SKILL.md").write_text(
        f"---\nname: n\ndescription: d\nversion: {version}\n{requirement}---\n",
        encoding="utf-8",
    )
    skill = Skill(
        id="n",
        name="n",
        description="d",
        source="local",
        path=str(root),
        installed_at="2026-01-01T00:00:00+00:00",
        installed_by="u1",
    )

    entry = skills._skill_lock_entry(skill)
    with pytest.raises(ValueError):
        skills_lock.resolve_dependencies(skills._candidates({"n": entry}))


def test_runtime_skill_install_uses_session_scoped_memory(tmp_path: Path) -> None:
    source = tmp_path / "runtime-skill"
    source.mkdir()
    (source / "SKILL.md").write_text(
        "---\nname: Runtime\ndescription: Session only\nversion: 1.0.0\n---\n",
        encoding="utf-8",
    )

    installed = skills.install_skill(
        "u1", str(source), "runtime", "run-1", confirm_unverified=True
    )

    assert installed.id == "runtime"
    assert skills.list_skills("u1", "runtime", "run-1")[0].id == "runtime"
    assert skills.list_skills("u1", "runtime", "run-2") == []
