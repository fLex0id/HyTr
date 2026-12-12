"""Acquire immutable historical fixtures only, never production install candidates."""
import pathlib, sys, tempfile, types, shutil
root = pathlib.Path(__file__).resolve().parents[1]
m = types.ModuleType("hytr_legacy_ci")
m.__file__ = str(root / "dist/hytr.sh")
payload = pathlib.Path(m.__file__).read_text().split("cat <<'HYTR_COMPONENT_PY_EOF'\n", 1)[1].split("\nHYTR_COMPONENT_PY_EOF\n", 1)[0]
exec(compile(payload,m.__file__,"exec"),m.__dict__)
bins = pathlib.Path(sys.argv[1]).resolve()
arch = m.platform_of(m.platform.machine())
suffix = "x86_64" if arch == "linux-x86_64" else "aarch64"
asset = "trusttunnel_client-hytr-1.3.0-r1-" + suffix
client = bins / "trusttunnel_client-r1"
m.acquire("https://github.com/fLex0id/HyTr/releases/download/hytr-client-v1.3.0-r1/" + asset,m.LEGACY_CLIENT_SHA[arch],client)
client.chmod(0o755)
with tempfile.TemporaryDirectory() as td:
    work = pathlib.Path(td)
    filename = "sing-box-1.14.6-linux-" + ("amd64" if arch == "linux-x86_64" else "arm64") + ".tar.gz"
    archive = work / filename
    m.acquire("https://github.com/SagerNet/sing-box/releases/download/v1.14.6/" + filename,m.LEGACY_SB_SHA[arch],archive)
    out = work / "out"; out.mkdir()
    m.extract_selected(archive,out,["sing-box"])
    shutil.copyfile(out / "sing-box",bins / "sing-box-old")
    (bins / "sing-box-old").chmod(0o755)
print("PASS immutable historical r1 and sing-box 1.14.6 fixture acquisition")
