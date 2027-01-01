"""Canonical shell fragment composition; only approved component tokens render."""
from pathlib import Path
from config_templates import read_source


def assemble_core(root: Path, components: dict) -> str:
    directory = root / "src/hytr/sh"
    ui = (directory / "ui.sh").read_text(encoding="utf-8")
    core = (directory / "core.sh.in").read_text(encoding="utf-8")
    tokens = {
        "@TT_TAG@": "v" + components["trusttunnel-server"]["runtime_version"],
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


def assemble_gateway(root: Path) -> str:
    gateway = read_source(root, "src/hytr/sh/gateway.sh.in")
    if not gateway.endswith("\n\n"):
        raise ValueError("Unexpected gateway fragment boundary")
    return gateway


def render_tokens(source: str, tokens: dict) -> str:
    """Render only explicit, uniquely counted template fields."""
    for token, (value, count) in tokens.items():
        if source.count(token) != count:
            raise ValueError(f"Unexpected token count: {token}")
        source = source.replace(token, value)
    return source
