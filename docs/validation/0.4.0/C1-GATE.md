# C1 — canonical Python ingress module

Input B1 checkpoint: cd2f523946c44a98a788ff12836fd8350aab0bea.
Scope: canonical HYTR Python ingress, user database, URI/profile rendering,
IPv4/IPv6 family selection, Hysteria2 configuration generation, deeplink
parsing. All exact runtime functions are retained; no design or dependency
change. Eight substitutions removed from hytr/build.py and two from
traefik_overlay.py. A single exact full-module replacement remains at the
transitional HYT assembler boundary; subsequent C stages eliminate this
boundary, not introduce duplicate runtime paths.

The new source blob f122a7d351d7919cfd3544058920901a1ce8b8a6 was compared against
the module extracted locally from the approved 0.3.6 installer (verified
SHA256 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff).
Exact module SHA256: 574982e6544ead48311b599f9c44fbb1598028cb41b4c4f06b03f91a8b19a102.
HYT and TT source files untouched; approved component registry and lock
unchanged. No release.

Gate: full candidate CI (including cmp of published installer against
dist/hytr.sh, CLI, configuration contracts, Direct and Link), menu PTY
characterization, original HYT regressions. C1 is not PASS until actual CI
results are recorded. No subsequent C migration before C1 gate.
