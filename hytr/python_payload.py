"""Assemble HYTR's canonical Python runtime in its original definition order.

The fragments share one runtime namespace deliberately: no imports from the
development tree and no change to the standalone installed tt.py contract.
"""
from pathlib import Path
from config_templates import read_source

PARTS = ("common", "server", "gateway", "wireguard", "render")


def assemble(root: Path) -> str:
    directory = root / "src/hytr/py"

    def read(path):
        content = read_source(root, path.relative_to(root).as_posix())
        if not content.endswith("\n"):
            raise ValueError(f"Missing final newline: {path}")
        return content

    code = "".join(read(directory / (name + ".py")) for name in PARTS)
    code += read(root / "hytr/ingress.py") + "\n\n"
    code += read(directory / "cli.py")
    compile(code, "tt.py", "exec")
    if "HYTR_PY_EOF" in code.splitlines():
        raise ValueError("Python payload contains the reserved heredoc delimiter")
    return code
