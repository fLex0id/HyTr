# HYTR build-time configuration templates

These fragments are included by the explicitly declared map in
hytr/config_templates.py. They are source files, not installable configuration
files: shell variables, command substitutions and shell escaping are retained
literally and evaluated at exactly the original runtime sites. printf templates
preserve the original format strings and arguments. Dynamic JSON/TOML
construction, validation, conditional rule generation and pairing remain in
their canonical Python or shell renderer functions, without redesign.
No templates are installed separately or contain generated secrets.
