"""Exercise the published installer in an unprivileged synthetic environment."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from compare_cli import BASE, ENV, capture, terminal, expected_r08_cli

HERE = Path(__file__).resolve().parent
MODES = ("direct-tt", "direct-hy2", "reverse-hy2")
MENU_FIXTURE = """
source <(sed '$d' "$1")
CONF=$2
conf_load
# Model only installation completeness and an inactive service manager.
hy_installed() { [[ $phase == complete ]]; }
phase=$4
systemctl() { return 3; }
BIN=/bin/false
"$3"
"""


def command(args, env, *, ok=True):
    p = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=15)
    if ok and p.returncode:
        raise RuntimeError(f"{args[-2:]} exited {p.returncode}: {p.stderr}")
    return [p.returncode, p.stdout, p.stderr]


def snapshot(installer, root, version):
    module = root / "render.py"
    module.write_text(command(["bash", "-c", 'source <(sed \'$d\' "$1"); py_source',
                               "fixture", installer], ENV)[1])
    # Only the read-only interface inventory of the JSON renderer is simulated.
    ip = root / "ip"
    ip.write_text("#!/bin/sh\n" + """test "$*" = "-j address show" || exit 64
echo '[{"addr_info":[{"family":"inet","local":"192.0.2.44"}]}]'
""")
    ip.chmod(0o700)
    env = dict(ENV, TT_ETC=str(root), TT_SB_VERSION="1.14.8", PATH=f"{root}:{ENV['PATH']}")
    (root/"hy-users.json").write_text(json.dumps({"obfs": "a"*64, "users": {"fixture": "b"*64}}))
    (root/"dummy-cert").write_text("CERT-FIXTURE")
    (root/"dummy-key").write_text("KEY-FIXTURE")
    conf = root / "tt.conf"
    endpoint = root / "endpoint.json"
    files = root / "out"
    files.mkdir()
    data = {"hostname": "vpn.example.test", "username": "fixture",
            "password": "fixture-only", "addresses": ["192.0.2.7:8443"],
            "upstream_protocol": "http2"}
    def render(*args, ok=True):
        return command(["python3", "-I", module, *args], env, ok=ok)
    results = {}
    cli = capture(installer)
    # Normalize only the version token at the documented banner/CLI positions.
    for key, value in cli.items():
        if isinstance(value, list):
            cli[key][1] = value[1].replace("hytr " + version + "\n", "hytr <VERSION>\n", 1
                ).replace("hytr " + version + " ·", "hytr <VERSION> ·", 1)
        else:
            cli[key] = value.replace("HYTR " + version, "HYTR <VERSION>", 1)
    results["cli"] = cli
    if command(["bash", installer, "version"], ENV)[1] != "hytr " + version + "\n":
        raise RuntimeError("unexpected installer version")
    for role in ("server", "gateway"):
        for mode in MODES:
            conf.write_text(f'EDITION="hytr"\nROLE="{role}"\nLINK_MODE="{mode}"\n'
                            'LINK_TT_PORT="8443"\nPORT="8443"\nDOMAIN="vpn.example.test"\n')
            with conf.open("a") as stream:
                stream.write(f'HY_CERT="{root}/dummy-cert"\nHY_KEY="{root}/dummy-key"\n')
            for menu in ("hy_menu", "hy_cert_menu", "hytr_network_menu", "hytr_transport_menu"):
                phases = ("complete", "incomplete") if menu == "hy_menu" else ("complete",)
                for phase in phases:
                    text = terminal(installer, "dumb", 80, MENU_FIXTURE,
                                    (conf, menu, phase), b"0\n")
                    results[f"{role}/{mode}/{menu}/{phase}"] = text.replace(
                        version + " · " + role, "<VERSION> · " + role, 1)
            endpoint.write_text(json.dumps(data))
            pin = root / "endpoint.ip"
            if role == "gateway":
                results[f"{mode}/ep-pin"] = render("ep", "pin")
                first_pin = pin.read_bytes()
                if mode != "direct-tt":
                    endpoint.write_text(json.dumps(dict(data, addresses=["192.0.2.7:8444"])))
                    rejection = render("ep", "pin", ok=False)
                    if rejection[0] == 0 or pin.read_bytes() != first_pin:
                        raise AssertionError("mismatch must preserve the last valid pin")
                    results[f"{mode}/bad-port"] = rejection
                    endpoint.write_text(json.dumps(data))
            render("render", "server" if role == "server" else "client", files)
            if role == "gateway":
                render("render", "singbox", files)
            for path in sorted(files.iterdir()):
                results[f"{role}/{mode}/{path.name}"] = {
                    "mode": oct(path.stat().st_mode & 0o7777), "text": path.read_text().replace(str(root) + "/", "<FIXTURE>/")}
                path.unlink()
    return results


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--version", default="0.3.6", help="expected candidate version")
    p.add_argument("--save-reference", type=Path)
    args = p.parse_args()
    if os.geteuid() == 0:
        p.error("run the fixture suite as an unprivileged user")
    if hashlib.sha256(args.baseline.read_bytes()).hexdigest() != BASE:
        p.error("incorrect reference installer")
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        reference = encoded(snapshot(args.baseline.resolve(), Path(a), "0.3.6"))
        candidate = encoded(snapshot(args.candidate.resolve(), Path(b), args.version))
    if args.save_reference:
        args.save_reference.write_text(reference)
    expected_candidate = reference
    if args.version in ("0.4.1", "0.4.2", "0.4.4", "0.4.5", "0.4.6", "0.4.7", "0.4.8"):
        expected_data = json.loads(reference)
        expected_data["cli"] = expected_r08_cli(expected_data["cli"], args.version)
        for key, value in list(expected_data.items()):
            if "/hy_menu/" not in key:
                continue
            role, _, _, phase = key.split("/")
            number = 5 if phase == "incomplete" else (26 if role == "gateway" else 19)
            anchor = "     0  Выход"
            if value.count(anchor) != 1:
                raise ValueError("R08 menu anchor mismatch: " + key)
            line = f"    {number:2d}  {'Обслуживание и удаление':30}\r\n"
            value = value.replace(anchor, line + anchor, 1)
            if args.version in ("0.4.5", "0.4.6", "0.4.7", "0.4.8") and phase == "complete":
                if role == "gateway":
                    old = f"    22  {'Уведомления Telegram':30}"
                    if value.count(old) != 1:
                        raise ValueError("PHM gateway anchor mismatch")
                    value = value.replace(old, f"    22  {'Мониторинг и Telegram':30}", 1)
                else:
                    value = value.replace(anchor, f"    20  {'Мониторинг и Telegram':30}\r\n" + anchor, 1)
            expected_data[key] = value
        if args.version in ("0.4.6", "0.4.7", "0.4.8"):
            # Approved DNS reliability change only: the frozen fixture uses
            # 1.14.8 and RU_DIRECT off. Keep the 0.3.6 reference immutable.
            # Construct the exact permitted delta from the frozen baseline,
            # never normalize or discard candidate DNS configuration.
            retry_rules = [
                {"action": "evaluate", "server": "dns-remote", "timeout": "3s"},
                {"match_response": True, "action": "respond"},
                {"action": "route", "server": "dns-remote", "timeout": "7s"},
            ]
            for mode in MODES:
                key = f"gateway/{mode}/config.json"
                record = expected_data[key]
                config = json.loads(record["text"])
                dns = config["dns"]
                if "rules" in dns or dns["final"] != "dns-remote":
                    raise ValueError("unexpected frozen DNS contract: " + key)
                if json.dumps(config, ensure_ascii=False, indent=2) + "\n" != record["text"]:
                    raise ValueError("unexpected frozen renderer format: " + key)
                remote = [server for server in dns["servers"] if server["tag"] == "dns-remote"]
                if len(remote) != 1 or remote[0].get("detour") != "proxy" or "headers" in remote[0]:
                    raise ValueError("unexpected frozen remote DNS transport: " + key)
                remote[0]["headers"] = {"Connection": "close"}
                dns["rules"] = retry_rules
                record["text"] = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        expected_candidate = encoded(expected_data)
    for label, expected, actual in (
        ("frozen reference", (HERE/"0.3.6"/"contracts.json").read_text(), reference),
        ("candidate", expected_candidate, candidate),
    ):
        if expected != actual:
            print("".join(difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                               fromfile="expected", tofile=label)))
            raise SystemExit(1)
    print(f"PASS {len(json.loads(reference))} CLI, menu, renderer and pinning records")
