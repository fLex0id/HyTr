# ══ CLI ══════════════════════════════════════════════════════════════════════
def render(args):
    if len(args) < 2:
        die("render server|client|singbox|wg КАТАЛОГ")
    what, out = args[0], args[1]
    if what == "server":
        render_server(out)
    elif what == "client":
        render_client(out)
    elif what == "singbox":
        c = config_overrides(load_conf(), args[2:])
        write_file(os.path.join(out, "config.json"), json.dumps(build_singbox(c), indent=2, ensure_ascii=False) + "\n", 0o640)
    elif what == "wg":
        render_wg(out)
    else:
        die("render: неизвестная цель %s" % what)
    return 0


