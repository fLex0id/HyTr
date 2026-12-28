#!/usr/bin/python3
# Only inside disposable CI containers with no Internet route.
import json, os, re, shutil, sys
from pathlib import Path
args = sys.argv[1:]
url = args[-1]
if url.startswith("https://github.com/") and "-o" in args:
    raw = Path("/usr/local/sbin/hytr").read_text()
    version = re.search(r"^SELF_VERSION=(.*)$", raw, re.M)[1]
    sources = json.loads((Path("/ci") / version / "sources.json").read_text())
    if url not in sources:
        sys.exit(22)
    shutil.copyfile(Path("/ci") / sources[url], args[args.index("-o")+1])
    sys.exit(0)
if url == "https://api.ipify.org" and "-x" in args:
    # Preserve the real SOCKS request and require a working end-to-end path.
    args[-1] = "http://93.184.216.34:18081/marker"
os.execv("/usr/bin/curl", ["curl", *args])
