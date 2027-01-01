#!/usr/bin/env python3
"""Compose the standalone HYTR installer from canonical source modules."""
from pathlib import Path
import hashlib
import base64
import re
import subprocess
import sys

from config_templates import read_source
from python_payload import assemble as assemble_python
from shell_payload import assemble_core, assemble_gateway, render_tokens

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "build"))
from component_registry import load, legacy_bindings, resolve


def read(path):
    return read_source(ROOT, path)


def heredoc(name, code, tag):
    if tag in code.splitlines():
        raise ValueError(f"Reserved heredoc delimiter in {name}")
    return f"{name}() {{\n  cat <<'{tag}'\n{code.rstrip()}\n{tag}\n}}\n"


def main():
    lock = load(ROOT)
    components = legacy_bindings(lock)
    version = read("hytr/VERSION").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid HYTR version")
    lock_bytes = (ROOT / "components.lock.json").read_bytes()
    py = assemble_python(ROOT)
    code = read("hytr/link.py").rstrip()
    compile(py, "tt.py", "exec")
    compile(code, "link.py", "exec")
    phm_runtime = read("hytr/passive_health_agent.py")
    phm_runtime = re.sub(r"^from passive_health_central import \([^)]*\)\n", "", phm_runtime, flags=re.M)
    phm_runtime = "\n".join(line for line in phm_runtime.splitlines()
                            if not line.startswith(("from passive_health import ", "from passive_health_telegram import ")))
    phm_code = "\n\n".join((read("hytr/passive_health.py"), read("hytr/passive_health_telegram.py"), read("hytr/passive_health_central.py"), phm_runtime))
    compile(phm_code, "hytr-phm.py", "exec")
    # Shared B1 verification code, exact canonical lock and existing GPG key.
    # No tomllib or checkout dependency at runtime.
    component_code = (
        read("build/component_common.py") + "\n"
        + "EMBEDDED_LOCK = " + repr(base64.b64encode(lock_bytes).decode("ascii")) + "\n"
        + "EMBEDDED_LOCK_SHA256 = " + repr(hashlib.sha256(lock_bytes).hexdigest()) + "\n"
        + "EMBEDDED_GPG_KEY = " + repr(base64.b64encode(
            (ROOT / "src/keys/adguard-trusttunnel.asc").read_bytes()).decode("ascii")) + "\n\n"
        + read("hytr/component_transaction.py") + "\n\n"
        + read("hytr/component_adapter.py") + "\n\n"
        + read("hytr/component_runtime.py")
    )
    compile(component_code, "hytr-components.py", "exec")
    client = components["hytr-client"]
    hashes = {
        arch: resolve(lock, "hytr-client", arch)[1]["sha256"]
        for arch in ("x86_64", "aarch64")
    }
    hy_hashes = {
        arch: resolve(lock, "hysteria2", arch)[1]["sha256"]
        for arch in ("amd64", "arm64")
    }
    header = (
        "#!/usr/bin/env bash\n"
        "# hytr: standalone Hysteria2 + TrustTunnel\n"
        "set -uo pipefail\n"
        "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"
        "umask 022\n"
        f"SELF_VERSION={version}\n"
        f"HYTR_TT_BUILD={components['trusttunnel-server']['version']}\n"
        f"HYTR_TT_HASH_X86_64={resolve(lock, 'trusttunnel-server', 'amd64')[1]['sha256']}\n"
        f"HYTR_TT_HASH_AARCH64={resolve(lock, 'trusttunnel-server', 'arm64')[1]['sha256']}\n"
        f"HYTR_SB_HASH_X86_64={resolve(lock, 'sing-box', 'amd64')[1]['executable_sha256']}\n"
        f"HYTR_SB_HASH_AARCH64={resolve(lock, 'sing-box', 'arm64')[1]['executable_sha256']}\n"
        f"HYTR_TTC_HASH_X86_64={hashes['x86_64']}\n"
        f"HYTR_TTC_HASH_AARCH64={hashes['aarch64']}\n"
        "HYTR_RELEASE_REPO=fLex0id/hytr\n"
        f"HYTR_HY_HASH_AMD64={hy_hashes['amd64']}\n"
        f"HYTR_HY_HASH_ARM64={hy_hashes['arm64']}\n"
        f"PY_SHA={hashlib.sha256(py.encode()).hexdigest()[:16]}\n"
    )
    orchestration = render_tokens(read("src/hytr/sh/main.sh.in"), {
        "@HYTR_CLIENT_VERSION@": (client["version"], 1),
    })
    link_template = render_tokens(read("hytr/link.sh.in"), {
        "@HYTR_CLIENT_VERSION@": (client["version"], 1),
    })
    link = "\n".join(read("hytr/" + name) for name in (
        "install_ui.sh", "secret_input.sh", "server_certificates.sh",
        "traefik.sh", "performance.sh", "routing.sh",
    )) + "\n" + link_template
    s = "".join((
        header, assemble_core(ROOT, components),
        read("src/hytr/sh/server.sh"),
        assemble_gateway(ROOT),
        orchestration, read("src/hytr/sh/certificates.sh"),
        read("src/hytr/sh/menu.sh"),
        heredoc("py_source", py, "HYTR_PY_EOF"), "\n",
        link, "\n", heredoc("hytr_link_python", code, "HYTR_LINK_PY_EOF"),
        "\n", read("hytr/component_inspect.sh"), "\n",
        heredoc("hytr_component_python", component_code, "HYTR_COMPONENT_PY_EOF"),
        "\n", read("hytr/passive_health.sh"), "\n",
        heredoc("hytr_phm_python", phm_code, "HYTR_PHM_EOF"),
        heredoc("hytr_uninstall_source", read("tools/hytr-uninstall.sh"), "HYTR_UNINSTALL_EOF"),
        'main "$@"\n',
    ))
    if re.search(r"@[A-Z][A-Z0-9_]+@", s):
        raise ValueError("Unresolved canonical source token")
    p = ROOT / "dist/hytr.sh"
    p.parent.mkdir(exist_ok=True)
    p.write_text(s, encoding="utf-8")
    p.chmod(0o755)
    subprocess.run(["bash", "-n", str(p)], check=True)
    (p.parent / "components.lock.json").write_bytes(lock_bytes)
    (p.parent / "components.lock.json.sha256").write_text(
        hashlib.sha256(lock_bytes).hexdigest() + "  components.lock.json\n",
        encoding="utf-8",
    )
    print("HYTR built:", p, hashlib.sha256(p.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
