COMMANDS = {
    "deny-cidrs": lambda _: print("\n".join(read_cidrs(DENY_LIST))),
    'hy': hy_cmd,
    "render": render, "creds": creds_cmd, "key-encode": key_encode, "decoy": decoy, "decoy-owned": lambda args: 0 if len(args) == 4 and decoy_owned(*args) else 1, "users": users_table,
    "ep": ep_cmd, "sets": wanted_sets, "sets-init": init_sources, "rule-count": rule_count,
    "domain-normalize": domain_normalize, "domain-change": domain_change, "domain-replace": domain_replace, "guard-targets": guard_targets, "next-ip": next_ip, "clients": clients_table, "udp-test": udp_test,
}


def main(argv):
    if len(argv) < 2 or argv[1] not in COMMANDS:
        die("команды: " + ", ".join(sorted(COMMANDS)))
    return COMMANDS[argv[1]](argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
