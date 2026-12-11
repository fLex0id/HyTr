# Canonical HYTR source composition

The standalone installer is built directly by `python3 hytr/build.py`.
The original TT/HYT sources and `hyt/build.py` remain for their own edition,
but are not HYTR build inputs. All runtime functions and the order of shell
and Python declarations were transferred from the approved 0.3.6 with
exact byte-comparison checks; see docs/validation/0.4.0/C1-GATE.md through
C6-GATE.md. Existing project MIT license and original attribution retained.

- `src/hytr/py/`: common, server, gateway, WireGuard/UDP, render and CLI
  fragments; `hytr/ingress.py` is the canonical ingress fragment.
  `hytr/python_payload.py` concatenates them into the same installed tt.py.
- `src/hytr/sh/`: UI, core, server, gateway, orchestration, certificates,
  menu. The .in templates use explicit component tokens, not text overlays.
- `hytr/`: existing installation UI, masked input, certificate, Traefik,
  performance, routing, link shell/Python modules; link.sh.in is rendered
  with approved version tokens. All original runtime paths remain.
- `components.toml` / `components.lock.json`: approved component source
  of truth. No component updates or runtime transaction redesign in C.

Source assembly preserves definition order, whitespace and standalone
execution. Do not edit the generated dist/hytr.sh. C6 removes legacy
text transformations and the legacy assembler dependency; separate
configuration/service template extraction and final C acceptance remain.

Static configuration and service templates now live under config/; see config/README.md. They are expanded before final canonical assembly, without changing runtime rendering or installation.
