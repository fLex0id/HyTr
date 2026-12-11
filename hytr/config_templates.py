"""Include explicitly declared configuration fragments at build time.

Template contents retain the original shell/Python escaping. Runtime variable
expansion, printf arguments and renderer algorithms remain in their modules.
"""
from pathlib import Path

TEMPLATES = {
    "src/hytr/py/server.py": [
        [
            "@CFG_TT_VPN@\n",
            "config/trusttunnel/vpn.toml.in",
            "verbatim"
        ]
    ],
    "src/hytr/sh/server.sh": [
        [
            "@CFG_NGINX@\n",
            "config/nginx/nginx.conf.in",
            "verbatim"
        ],
        [
            "@CFG_TT_SERVICE@\n",
            "config/systemd/trusttunnel.service.in",
            "verbatim"
        ],
        [
            "@CFG_TT_CERT_SERVICE@",
            "config/systemd/tt-cert.service.in",
            "printf"
        ],
        [
            "@CFG_TT_CERT_TIMER@",
            "config/systemd/tt-cert.timer.in",
            "printf"
        ]
    ],
    "src/hytr/sh/main.sh.in": [
        [
            "@CFG_TT_CLIENT_SERVICE@\n",
            "config/systemd/trusttunnel-client.service.in",
            "verbatim"
        ],
        [
            "@CFG_SINGBOX_SERVICE@\n",
            "config/systemd/sing-box.service.in",
            "verbatim"
        ],
        [
            "@CFG_INGRESS_GUARD@\n",
            "config/nftables/hytr-guard.nft.in",
            "verbatim"
        ],
        [
            "@CFG_TT_WATCHDOG_SERVICE@",
            "config/systemd/tt-watchdog.service.in",
            "printf"
        ],
        [
            "@CFG_TT_WATCHDOG_TIMER@",
            "config/systemd/tt-watchdog.timer.in",
            "printf"
        ],
        [
            "@CFG_TT_RU_SERVICE@",
            "config/systemd/tt-ru.service.in",
            "printf"
        ],
        [
            "@CFG_TT_RU_TIMER@",
            "config/systemd/tt-ru.timer.in",
            "printf"
        ],
        [
            "@CFG_HYTR_CERT_SERVICE@",
            "config/systemd/hytr-cert.service.in",
            "printf"
        ],
        [
            "@CFG_HYTR_CERT_TIMER@",
            "config/systemd/hytr-cert.timer.in",
            "printf"
        ]
    ],
    "src/hytr/sh/gateway.sh.in": [
        [
            "@CFG_TT_GUARD@\n",
            "config/nftables/tt-guard.nft.in",
            "verbatim"
        ]
    ],
    "hytr/link.sh.in": [
        [
            "@CFG_LINK_GUARD_SERVICE@\n",
            "config/systemd/hytr-link-guard.service.in",
            "verbatim"
        ],
        [
            "@CFG_WG_DROPIN@\n",
            "config/systemd/wg-quick@wg-hytr.service.d/10-hytr.conf.in",
            "verbatim"
        ],
        [
            "@CFG_LINK_SERVICE@\n",
            "config/systemd/hytr-transport.service.in",
            "verbatim"
        ]
    ],
    "hytr/performance.sh": [
        [
            "@CFG_PING_RULES@\n",
            "config/nftables/hytr-ping.nft.in",
            "verbatim"
        ],
        [
            "@CFG_PING_SERVICE@\n",
            "config/systemd/hytr-ping-guard.service.in",
            "verbatim"
        ]
    ],
    "hytr/routing.sh": [
        [
            "@CFG_EGRESS_DENY@\n",
            "config/nftables/egress-deny.nft.in",
            "verbatim"
        ],
        [
            "@CFG_EGRESS_SNAT@\n",
            "config/nftables/egress-snat.nft.in",
            "verbatim"
        ]
    ]
}

def read_source(root: Path, relative: str) -> str:
    source = (root / relative).read_text(encoding="utf-8")
    for marker, template, mode in TEMPLATES.get(relative, ()):
        if source.count(marker) != 1:
            raise ValueError(f"Unexpected configuration marker count: {relative}: {marker!r}")
        body = (root / template).read_text(encoding="utf-8")
        if not body.endswith("\n"):
            raise ValueError(f"Missing template final newline: {template}")
        if mode == "printf":
            if "'" in body or "\\" in body:
                raise ValueError(f"Unexpected printf template escaping: {template}")
            body = body.replace("\n", r"\n")
        elif mode != "verbatim":
            raise ValueError(f"Unknown template mode: {mode}")
        source = source.replace(marker, body, 1)
    return source
