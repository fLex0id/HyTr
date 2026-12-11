# C — canonical architecture and existing module contracts

Scope: read-only architectural audit of runtime revision e9960e10215880f34e407f1f3854a787ad6bd60d, after C1–C7 source migration. This document does not modify the runtime or assert completion of the final integration CI.

## Source and build boundaries

The authoritative HYTR source is now composed by hytr/build.py from src/hytr/sh, src/hytr/py, the existing independent HYTR modules under hytr/, config/ templates, the approved component registry/lock and the pinned GPG key. No legacy TT/HYT assembler, global text overlays or legacy runtime sources are build inputs. The isolated canonical-only test proves that boundary. Existing TT/HYT editions remain in the repository unchanged. The retained directory layout is intentional: it avoids disruptive renames of edition-specific sources, tests and entry points while replacing the inherited build chain. The standalone runtime retains the original Bash and embedded Python payloads, installed paths, file modes, configuration schema and CLI.

The 22 static configuration fragments under config/ are inserted at build time through an explicit map. Dynamic JSON/TOML construction and conditional rules remain in the original Python/shell renderers: they are algorithms, not static configuration. No separate templates are required on the VPS. The release packaging workflow still packages the approved installer, separate uninstaller and verified component artifacts; the packaging redesign belongs to E.

## Existing lifecycle contract

| Boundary | Existing API / contract | Responsibility |
|---|---|---|
| Settings | conf_load, cf, conf_set, settings_transaction | Validated key/value settings and atomic replacement; settings rollback through the caller's apply function |
| Configuration transaction | apply_manifest(stage, manifest, health), apply_actions | Stage files; manifest records relative file, destination, mode, owner and service action separated by pipes; snapshot previous state, apply changed files/actions, run health callback, restore on failure |
| Server | srv_stage, srv_apply, srv_health, srv_preflight_ports | Render validated server configuration and service files; stage/apply with existing health callback; server certificate, local port and decoy checks |
| Gateway | gw_stage, gw_apply, gw_reconcile, gw_health | Stage application config, validate sing-box and certificates, apply manifest, reconcile guard and services; preserve existing optional tunnel semantics |
| Transport selection | role_apply, hytr_is_link, hytr_link_get | Explicit role/mode dispatch and existing metadata schema, without dynamic plugin discovery |
| Private link | hytr_link_preflight, hytr_link_prepare, hytr_link_apply, hytr_link_check | Validate capabilities, address/port/ownership conflicts, pairing metadata; apply existing configuration, service and firewall lifecycle; verify owned services and guard |
| Link update | hytr_link_binary, hytr_link_upgrade_apply, hytr_client_prepare | Existing approved patched artifact verification, application and recovery behavior; manager unification is D |
| Cleanup | tools/hytr-uninstall.sh | Existing ownership-aware service, configuration, interface and firewall removal; protect unrelated management services |
| TP integration / certificates | hytr/traefik.sh, hytr/server_certificates.sh, src/hytr/sh/certificates.sh | Preserve ownership, existing certificate-source and renewal boundaries, and port-sharing contract |

The minimal extension boundary is the role/transport dispatcher plus a transport-local capability check, configuration renderer, apply/health/update/cleanup adapter and declared owned resources. The current link owns its metadata/config, WireGuard interface and config, hytr-link-guard and hytr-transport services/drop-in, and link firewall state. New transport support must preserve explicit selection, no silent fallback, the existing application-layer contract, and ownership-aware removal. No transport-specific build-time text surgery should be introduced.

## Limits retained deliberately

The installed Bash namespace remains shared, as in 0.3.6. Core has existing TT/WG constants and apply_actions has explicit legacy action adapters (nginx, wg, sysctl); gateway/link orchestration still has intentional knowledge of the current transport. This is canonical source separation and a documented lifecycle interface, **not** a claim that arbitrary transports already work without integration changes or that the runtime is a generic plugin framework. Rewriting these algorithms merely for abstraction would change the frozen runtime and is excluded from C. When implementing D, use the transaction boundary once for approved components; do not create a second runtime/update path. Transport-independent acquisition and compatibility decisions belong to the approved lock and the manager, not to an arbitrary transport-specific download fallback.

No new language/runtime/dependency, background service, user-facing change, or change to approved component versions has been introduced by this audit. Actual functional evidence remains in C1-GATE through C7-GATE and the final full CI on the exact runtime revision. The independent physical lab remains F scope.
