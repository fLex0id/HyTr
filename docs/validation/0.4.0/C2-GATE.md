# C2 — canonical complete Python payload (OPEN)

Input gate: C1 PASS at `cca31d6f461ee95cf488eb8af47618b3550bae66`. Scope: transfer remaining generated tt.py functions into canonical HYTR source fragments; retain shared namespace, definition order, paths, errors and CLI, no optimization and no runtime/import dependency on checkout. C1 ingress remains canonical at hytr/ingress.py; other fragments live in src/hytr/py to avoid breaking legacy src/py/tt.py and HYT. This is build-time source composition, not a second runtime or new Python package dependency.

| Fragment | Scope | Exact baseline Git blob |
|---|---|---|
| common.py | common helpers, paths, settings, TOML | 2e79874ec4090736a4bae247730695d34b7a8a36 |
| server.py | TrustTunnel server rendering, credentials, site, key | aac28dc8c8c5750c6b5f0fd10b080518d9e8c03e |
| gateway.py | routing configuration, endpoints, DNS and sing-box rendering | d479fde087edd3f695181a99b51f12c87af76ef8 |
| wireguard.py | existing peer and UDP helper functions | 41cb8295bdb5133ed3af8e0a98c9c782ef0a8358 |
| render.py | render dispatcher | 0b155ac0378fbe8b64592f5d1fbe6ec3ab47b69f |
| cli.py | command table and entry point | ca9220a5712bcc26ea804a583ede124f35b84e41 |

All six blobs were reconstructed from exact current source transformations and verified against fragments extracted from the approved 0.3.6 installer with known SHA256. Local deterministic concatenation with the C1 ingress module yielded exactly 1,509 lines, 59 functions, Python payload SHA256 `b475f4fc3dff256001b0e7983479abecb338b5baf290ad77fb3b6c1ba1921042`; compile PASS. The inherited Python heredoc is now discarded before shell overlays and replaced with canonical composition; eight Python substitutions removed from build.py, one from install_overlay.py, one from traefik_overlay.py, and the C1 whole-ingress replacement is gone. Transitional HYT shell assembly remains until later stages.

## Substage gate, defined before tests

C2 is a source-only transfer, so require a clean build, exact entire installer cmp against published 0.3.6 and exact approved lock, full frozen CLI/renderer (11+51) and 66 PTY comparisons, comparator negative check, main preflight (includes original HYT regressions, TP integration and static checks). Source-only substage equivalence is evaluated using identical runtime bytes and unchanged component/fixture inputs of the completed C1 8/8 native and network suite. The existing full integration pipeline continues to run; any observed failure is investigated, never counted as PASS. The **global C gate** still requires a full candidate 8/8 and real Direct/Link matrix at final C revision, not merely a fast check. No reduction of original tests; focused comparisons are added to existing PTY CI so they need not wait behind network tests on each small source-only transfer. If exact byte or lock equivalence fails, do not advance under the source-only criterion. No new runtime or network semantics.
