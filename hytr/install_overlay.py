"""HYTR-only installation UI and foreign certificate overlay; HYT sources stay intact."""
import re

def apply(s):
    def rep(old,new):
        nonlocal s
        if s.count(old)!=1:
            raise RuntimeError("HYTR install overlay mismatch: "+old[:100])
        s=s.replace(old,new,1)
    # HYTR-only A/AAAA checks; keep the shared TT/HYT sources unchanged.
    # Keep public function names used by existing regression fixtures.
    s,n=re.subn(r"(?ms)^hy_welcome\(\) \{\n.*?^\}", "hy_welcome() { hytr_welcome \"$@\"; }", s)
    assert n==1
    rep('      choose r "Роль VPS" server "server|TrustTunnel сервер за рубежом|устанавливается первым" "gateway|Hysteria2 шлюз|устанавливается вторым" "exit|Выход|"',
        '      choose r "Роль этого VPS" server "server|VPS-2 — зарубежный сервер TrustTunnel|первый этап Direct TrustTunnel" "gateway|VPS-1 — шлюз Hysteria2|после получения ключа с VPS-2" "exit|Выход|"')
    rep('    install) if [[ $(role) == server ]]; then srv_install; else gw_install; fi ;;',
        '    install) hytr_event INFO "Роль: $(role); режим: $(cf LINK_MODE direct-tt)"\n      if [[ $(role) == server ]]; then srv_install; else gw_install; fi\n      local install_rc=$?\n      if (( install_rc == 0 )); then hytr_install_memo; fi\n      return "$install_rc" ;;')
    rep('  if [[ $cmd == menu ]]; then\n    [[ $(cf EDITION) == hytr ]]', '  if [[ $cmd == install ]]; then hytr_install_start; fi\n  if [[ $cmd == menu ]]; then\n    [[ $(cf EDITION) == hytr ]]')
    rep('    logs) tail -n 60 "$LOG" ;;','    logs) if [[ $r == install ]]; then hytr_install_log_latest; else tail -n 60 "$LOG"; fi ;;')
    rep('    hy_welcome\n    pkg_install python3 ca-certificates', '    hy_welcome "$r"\n    pkg_install python3 ca-certificates')
    rep('    hytr_link_pkgs && hytr_link_apply || die "Link setup failed; retry install or use transport repair"',
        '    section "Проверка межсерверного транспорта"\n    if [[ ${HYTR_LINK_PREPARED:-0} != 1 ]] || ! hytr_link_check; then\n      hytr_link_pkgs && hytr_link_apply >>"$LOG" 2>&1 || die "Транспорт не готов; повторите install или hytr transport repair"\n    fi\n    ok "Межсерверные службы готовы"')
    rep('    yesno "Вернуться к выбору сертификата?" y || die', '    hytr_event ERROR "TLS Hysteria2: источник не прошёл проверку"\n    yesno "Вернуться к выбору сертификата?" y || die')
    # Only the server certificate paths are extended. Application ingress and
    # every transport, firewall guard, endpoint pin, and client binary stay intact.
    # Restore certificate source metadata if the inherited transactional service apply fails.
    # Export both link formats for every user, including arbitrary user names.
    rep('Private link: 10.77.0.2:$(cf LINK_TT_PORT); TLS hostname remains unchanged.', 'Приватный канал: 10.77.0.2:$(cf LINK_TT_PORT); имя TLS сохранено.')
    rep('  # Повторный install сохраняет ранее выбранные настройки.', '  ok "sing-box: $(sb_version)"\n  if hytr_is_link; then ok "TrustTunnelClient: проверенная сборка HYTR 1.3.0-r2"; else ok "TrustTunnelClient: штатный компонент"; fi\n  # Повторный install сохраняет ранее выбранные настройки.')
    rep("      IFS= read -r -s -n 65536 -p \"$(ui_prompt 'Ключ подключения TrustTunnel')\" key || return 1\n      echo", "      hytr_read_masked key \"$(ui_prompt 'Ключ подключения TrustTunnel')\" 65536 || return 1")
    rep("ask_secret pass \"Пароль TrustTunnel (не отображается)\"", "ask_secret pass \"Пароль TrustTunnel (маскируется)\"")
    return s
