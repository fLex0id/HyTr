#!/usr/bin/env python3
"""Diagnostic-only build variants, never part of release workflow."""
import os
from pathlib import Path
p = Path('src/hytr/py/gateway.py')
s = p.read_text()
v = os.environ['HYTR_DNS_EXPERIMENT']
assert v in ('same-pool','separate-pool','fresh-http')
if v == 'separate-pool':
    needle = '    if retry_doh:\n        remote_dns_rule({})'
    assert s.count(needle) == 1
    s = s.replace(needle, '    if retry_doh:\n        servers.append(dict(servers[0], tag="dns-remote-retry"))\n        remote_dns_rule({})')
    needle = 'action="route", server="dns-remote", timeout="7s"'
    assert s.count(needle) == 1
    s = s.replace(needle, 'action="route", server="dns-remote-retry", timeout="7s"')
elif v == 'fresh-http':
    needle = '    dns_rules, rule_sets = [], []'
    assert s.count(needle) == 1
    s = s.replace(needle, '    servers[0]["headers"] = {"Connection": "close"}\n' + needle)
p.write_text(s)
print('DIAGNOSTIC build variant', v)
