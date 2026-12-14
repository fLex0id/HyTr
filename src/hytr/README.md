# Canonical HYTR 0.4.0 source

Build the standalone installer with `python3 hytr/build.py`; generated `dist/hytr.sh` is never an independent source. The registry/lock selects immutable approved components. Configuration templates live under `config/`; `hytr/` contains supporting modules and assembly. `src/hytr/sh/` and `src/hytr/py/` contain canonical runtime functions. Legacy TT/HYT sources remain for their own edition and regression checks, not as HYTR build inputs.

See [architecture](../../docs/validation/0.4.0/C-ARCHITECTURE.md), [current validation](../../docs/VALIDATION.md) and [historical C gate records](https://github.com/fLex0id/HyTr/tree/d907ebe7cd160e8c513544f34f05ecea2c9f8a05/docs/validation/0.4.0).
