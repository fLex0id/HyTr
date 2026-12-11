"""Canonical shell fragment composition; only approved component tokens render."""
from pathlib import Path


def assemble_core(root: Path, components: dict) -> str:
    directory = root / "src/hytr/sh"
    ui = (directory / "ui.sh").read_text(encoding="utf-8")
    core = (directory / "core.sh.in").read_text(encoding="utf-8")
    tokens = {
        "@TT_TAG@": components["trusttunnel-server"]["tag"],
        "@TTC_TAG@": components["trusttunnel-client"]["tag"],
        "@SB_TAG@": components["sing-box"]["tag"],
    }
    for token, value in tokens.items():
        if core.count(token) != 1:
            raise ValueError(f"Unexpected core template token count: {token}")
        core = core.replace(token, value, 1)
    if not ui.endswith("\n\n") or not core.endswith("\n\n"):
        raise ValueError("Unexpected canonical shell fragment boundary")
    return ui + core
