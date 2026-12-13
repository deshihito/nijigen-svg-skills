"""Integrity tests for skill structure (skill-forge gates)."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "ai-image-to-svg"
SCRIPTS_DIR = SKILL_DIR / "scripts"


def test_skill_yaml_and_md_exist_and_valid():
    skill_md = SKILL_DIR / "SKILL.md"
    skill_yaml = SKILL_DIR / "skill.yaml"
    assert skill_md.is_file()
    assert skill_yaml.is_file()

    yaml_text = skill_yaml.read_text(encoding="utf-8")
    meta = {}
    for line in yaml_text.splitlines():
        if ":" in line and not line.startswith((" ", "#")):
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip().strip('"').strip("'")

    assert meta.get("name") == "ai_image_to_svg"
    assert meta.get("title")
    assert meta.get("category")
    desc = meta.get("description", "")
    assert 0 < len(desc) <= 1024

    body = skill_md.read_text(encoding="utf-8")
    lines = body.splitlines()
    assert len(lines) <= 500
    assert "## Finding more capabilities" in body

    for ref in sorted(set(re.findall(r"references/([A-Za-z0-9._-]+\.md)", body))):
        assert (SKILL_DIR / "references" / ref).is_file(), f"missing reference: {ref}"


def test_all_cli_scripts_show_help():
    scripts = sorted(p for p in SCRIPTS_DIR.glob("*.py") if not p.name.startswith("_"))
    assert len(scripts) == 9
    for script in scripts:
        proc = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{script.name} --help failed: {proc.stderr}"
