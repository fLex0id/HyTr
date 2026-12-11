"""Canonical shell fragment composition; only approved component tokens render."""
from pathlib import Path
from config_templates import read_source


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


def assemble_gateway(root: Path, singbox: dict, client_version: str) -> str:
    version = singbox["version"]
    if version == "1.14.6":
        raise RuntimeError("legacy sing-box compatibility branch conflicts with approved version")
    gateway = read_source(root, "src/hytr/sh/gateway.sh.in")
    tokens = {
        "@SB_VERSION@": (version, 2),
        "@SB_AMD64_SHA256@": (singbox["assets"]["linux-x86_64"]["sha256"], 1),
        "@SB_ARM64_SHA256@": (singbox["assets"]["linux-aarch64"]["sha256"], 1),
        "@HYTR_CLIENT_VERSION@": (client_version, 2),
    }
    for token, (value, count) in tokens.items():
        if gateway.count(token) != count:
            raise ValueError(f"Unexpected gateway template token count: {token}")
        gateway = gateway.replace(token, value)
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
