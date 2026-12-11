# D2b managed metadata audit — 2026-12-12

Scope: fc4897ba45ffd91e364c35aeab789cf4e589294a, exact lock and installer already verified. Not a new architecture or a D2 acceptance.

| Path / owner | Creation in canonical source | Required contract / finding |
|---|---|---|
| /opt/trusttunnel/trusttunnel_endpoint, /opt/trusttunnel_client/trusttunnel_client | core.sh.in bin_install, install -m 0755 then rename | root-owned regular singly linked, no special/group/other write; explicit target 0755 root:root |
| Official .sig | bin_install install -m 0644 | explicit 0644, signature copy return not currently checked; D3 replaces legacy install path |
| Official VERSION | bin_install echo > VERSION, header umask 022 | implicit mode, possible inherited default ACL or existing file; target 0644. Exact current failure not yet known |
| /opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r2 | link.sh.in hytr_client_prepare install -m 0755 then rename | explicit 0755; same role manifest and safe ancestors required |
| /usr/local/bin/sing-box | gateway.sh.in sb_install install -m 0755 then rename | explicit 0755 |
| /usr/local/bin/hytr-hysteria | link.sh.in hytr_link_binary mktemp and install -m 755 then rename | explicit 0755 |
| /opt/trusttunnel, /opt/trusttunnel_client, /var/lib/tt | install -d -m 755 | expected root-owned no group/other write; default ACL can remain; existing ownership not explicitly set in legacy shell |
| /opt, /usr/local, /usr/local/bin, other ancestors | OS, not HYTR | strict root-owned no group/other write; reject, never auto-chmod on a VPS |
| /run/hytr.lock | existing shell exec 9> file, global umask 022 | expected safe regular root-owned single link, same inode on fd9; legacy opens before adapter verifies; D3 review safe lock creation, no second lock |
| /etc/tt/tt.conf and installed manager | conf_set chmod 600, install -m755 | adapter verifies root-owned regular protected config and manager identity; not component replacements |
| component-staging, component-transactions, g-* | private mkdir 0700, protected ancestor checks | 0700; safe path and no symlink, all snapshots/journal 0600 |
| staged binary, signature, VERSION | B1 prepare chmod 755, fc4897b signature/version explicit 0600 | private staging, hashes reverified; no unsafe installed file normalization |
| systemd units | existing render/apply_manifest, fixed expected FragmentPath and ExecStart | not binary replacements; D3 review unit install and bootstrap state |

Local Linux controlled experiment (root, temporary directories only): umask 022 without ACL => VERSION 0644; default ACL user::rwx/group::rwx/other::rwx => echo/Path.write_text VERSION 0666; install -m0644 => 0644. Second experiment reproduces exact legacy install commands beneath an inherited default ACL: managed directory 0755, endpoint 0755, signature 0644, VERSION 0666; create temporary VERSION with mktemp, explicit root:root/0644, rename => 0644. This demonstrates a real compatibility defect class but does not establish the historical CI predicate. No production modification. Explicit ownership/modes for owned file creation and safe path validation belong to the unified D3 path; if actual Direct diagnostic confirms VERSION, fix narrowly in D2 to get existing installed Direct acceptance (and retain test).

Independent targeted diagnostic workflow checks out fc4897b exactly, binds installer and lock, prints all fixed path metadata including POSIX ACLs before/after runner-only ancestor correction, then runs the actual Direct installation and transaction with the same scripts. It does not re-run the full network matrix, does not cancel 48887905644 or 48889461456, and cannot substitute for full D2 acceptance. Remove or disable one-off diagnostic workflow after cause resolved. No new VPS dependency.

Confirmed 48891159781 actual diagnostic: VERSION mode0666 from inherited default ACL; exact manager refusal. Correct new file creation atomically, not existing live chmod; ACL regression added. See D2-GATE for full evidence.

### Mode-change ACL compatibility

Local Linux reproduction with extended named ACL: existing mode0700 has ACL_MASK=0; fchmod0755 then reapply exact ACL restores mode0700. This reproduces the incompatibility behind the suspected staged mismatch; earlier CI lacks exact field diagnostic. 9f86035 adjusts only mode-representing POSIX ACL fields on intentional mode changes, prevents previously masked group-class permissions becoming effective, preserves non-ACL xattrs and exact original ACL for rollback. New test and exact real fixture pending full acceptance. Historical unsafe VERSION migration is D3 scope; authorized regeneration only after independently authenticated executable provenance and path validation; no automatic third-party directory chmod.
