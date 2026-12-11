#!/usr/bin/env python3
"""Patch the pinned NativeLibsCommon Conan recipe, only for the HYTR r2 build."""
from pathlib import Path
import subprocess
import sys

UPSTREAM = "9d05accbe1f22764350fd5dcd6726244be0b2b96"
OLD = "    init_routing_table();\n\n    m_monitor_event.reset(event_new("
NEW = "    init_routing_table();\n    m_if_name = get_default_interface();\n\n    m_monitor_event.reset(event_new("

def main():
    root = Path(sys.argv[1]).resolve()
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if actual != UPSTREAM:
        raise SystemExit("Unexpected NativeLibsCommon revision: " + actual)
    source = root / "common/network_monitor.cpp"
    if source.read_text().count(OLD) != 1:
        raise SystemExit("Network monitor source context mismatch")
    recipe = root / "conanfile.py"
    text = recipe.read_text()
    anchor = "        git.checkout(ref)\n"
    if text.count(anchor) != 1:
        raise SystemExit("NativeLibsCommon recipe context mismatch")
    # Conan clones source during package build, so changing only the working
    # tree here would not affect the resulting library. Patch the actual clone.
    injection = (
        "        git.checkout(" + repr(UPSTREAM) + ")\n"
        "        from pathlib import Path\n"
        "        path = Path(self.source_folder) / 'common/network_monitor.cpp'\n"
        "        text = path.read_text(encoding='utf-8')\n"
        "        old = " + repr(OLD) + "\n"
        "        new = " + repr(NEW) + "\n"
        "        if text.count(old) != 1:\n"
        "            raise RuntimeError('HYTR Linux network monitor patch context mismatch')\n"
        "        path.write_text(text.replace(old, new, 1), encoding='utf-8')\n"
        "        self.output.info('HYTR r2: initialized Linux network snapshot before watcher')\n"
    )
    recipe.write_text(text.replace(anchor, injection, 1), encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "diff", "--check"], check=True)

if __name__ == "__main__":
    main()
