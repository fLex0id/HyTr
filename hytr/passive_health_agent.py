"""Read-only PHM runtime. Python standard library plus existing HYTR tools."""
import fcntl
import getpass
import os
import re
import subprocess
import stat
import json
import sys
import tempfile
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from passive_health import DEFAULT_PERIOD, SUPPORTED_PERIODS, State, Window, advance
from passive_health_telegram import credentials, deliver, probe, api_request
from passive_health_central import (push_peer, peer_listener, peer_fresh, peer_event,
    command_for, KEYBOARD, BOT_COMMANDS, MAX_PENDING, link_key)
import hashlib
import threading

ROOT = Path("/var/lib/tt/phm")
CONFIG = Path("/etc/tt/telegram.conf")
WATCHDOG = Path("/var/lib/tt/watchdog")
TIMER = "hytr-phm.timer"
MAX_QUEUE = 64
DAY = 86400
REFERENCE_PERIODS = (0, 900, 1800, 3600)


def atomic(path, content):
    fd, name = tempfile.mkstemp(prefix=".phm-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        fd = os.open(str(path.parent), os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def private_root():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    st = ROOT.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077:
        raise ValueError("unsafe PHM state directory")


def load_state():
    path = ROOT / "state.json"
    if not path.exists():
        return dict(schema=1, states={}, queue=[], dropped=0, last_daily=0,
                    retry_at=0, last_control=0, last_tick=0, last_delivery="UNKNOWN")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("states"), dict) or not isinstance(data.get("queue"), list):
        raise ValueError("invalid PHM state")
    return data


def save_state(data):
    atomic(ROOT / "state.json", json.dumps(data, ensure_ascii=False) + "\n")


def unit(name):
    try:
        p = subprocess.run(["systemctl", "show", "-p", "LoadState", "-p", "ActiveState",
                            "-p", "UnitFileState", name], capture_output=True,
                           text=True, timeout=4, check=False)
        props = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
        if props.get("LoadState") == "not-found":
            return "failed"
        if p.returncode or props.get("LoadState") != "loaded":
            return "unknown"
        active = props.get("ActiveState")
        if active == "active":
            return "active"
        if active == "failed":
            return "failed"
        if active == "inactive":
            return "maintenance" if props.get("UnitFileState") in ("disabled", "masked") else "failed"
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def watchdog_control(now, previous, period, read_path=WATCHDOG):
    """Use exactly one fresh existing observation; absence is not failure."""
    try:
        before = read_path.stat()
        value = read_path.read_text(encoding="ascii").strip()
        after = read_path.stat()
        if (before.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size
                or before.st_ino != after.st_ino):
            return None, previous
        stamp = after.st_mtime_ns
        age = now - stamp / 1e9
        if stamp <= previous or not 0 <= age <= min(period, 150):
            return None, previous
        if not re.fullmatch(r"[0-9]{1,9} [0-9]{1,12}", value):
            return None, previous
        failures, since = map(int, value.split())
        if (failures == 0) != (since == 0):
            return None, previous
        return failures == 0, stamp
    except (OSError, UnicodeError, ValueError):
        return None, previous


def observations(role, link, now, previous, period):
    # Local service states are not evidence of remote reachability.
    result = {}
    if role == "gateway":
        ingress = unit("sing-box.service")
        tt = unit("trusttunnel-client.service")
        result["Клиентский вход (служба)"] = Window(local=ingress, local_only=True)
        result["TrustTunnel (локально)"] = Window(local=tt, local_only=True)
        control = None
        if unit("tt-watchdog.timer") == "active" and tt == "active":
            control, previous = watchdog_control(now, previous, period)
        result["Исходящий путь через каскад"] = Window(
            local="active" if tt == "active" else "unknown", control_ok=control)
    else:
        result["TrustTunnel (локально)"] = Window(local=unit("trusttunnel.service"), local_only=True)
    if link:
        result["Межсерверный Hysteria2 (служба)"] = Window(local=unit("hytr-transport.service"), local_only=True)
        result["WireGuard (служба)"] = Window(local=unit("wg-quick@wg-hytr.service"), local_only=True)
    return result, previous


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


STATUS_RU = {
    "UNKNOWN": "⚪ Недостаточно данных",
    "LOCAL_OK": "🟢 Локальная служба работает",
    "IDLE": "⚪ Нет пользовательской активности",
    "HEALTHY": "🟢 Работает штатно",
    "REACHABLE": "🟢 Путь доступен (активность не установлена)",
    "DEGRADED": "🟠 Деградация",
    "FILTERING_SUSPECTED": "🟠 Возможна внешняя фильтрация",
    "LOCAL_FAILURE": "🔴 Локальный отказ",
    "MAINTENANCE": "⚪ Обслуживание",
    "RECOVERED": "🟢 Восстановлено",
}
LOCAL_RU = {
    "active": "запущена", "failed": "ошибка",
    "maintenance": "штатно остановлена", "unknown": "не установлено",
}


def delivery_ru(value):
    if value.startswith("OK "):
        return "доставлено " + value[3:]
    return {"UNKNOWN": "нет данных", "PENDING": "ожидает доставки",
            "CONFIG_ERROR": "ошибка настройки"}.get(value, "нет данных")


def reference_ru(data, now):
    ref = data.get("reference", {})
    at, period = ref.get("at", 0), data.get("reference_period", 0)
    if not period:
        return "отдельная проверка выключена"
    if not at or not 0 <= now - at <= period * 2:
        return "нет свежих данных"
    labels = {"ok": "API отвечает", "api_error": "API отвечает, ошибка бота",
              "no_response": "нет подтверждённого ответа", "unknown": "нет данных"}
    return labels.get(ref.get("outcome"), "нет данных") + " (" + utc(at) + ")"


MEASUREMENT_NAMES = {
    "Клиентский вход (служба)": "ingress", "TrustTunnel (локально)": "tt",
    "Исходящий путь через каскад": "cascade", "Межсерверный Hysteria2 (служба)": "hysteria",
    "WireGuard (служба)": "wg",
}
LABELS = {"ingress": "Hysteria2 (sing-box)", "tt": "TrustTunnel", "cascade": "Выход через каскад",
          "hysteria": "Межсерверный Hysteria2", "wg": "WireGuard"}
SYMBOL = {"ok": "🟢", "failed": "🔴", "stopped": "⚪", "degraded": "🟠", "uncertain": "🟠"}
TEXT = {"ok": "работает", "failed": "служба не работает", "stopped": "штатно остановлена",
        "degraded": "проверка не прошла", "uncertain": "состояние не подтверждено"}


def snapshot(data, now, period=DEFAULT_PERIOD):
    out = {}
    for name, state in data.get("states", {}).items():
        key = MEASUREMENT_NAMES.get(name)
        last = state.get("last_window") or 0
        p = state.get("window_period") or DEFAULT_PERIOD
        if not key or not last or not 0 <= now - last <= 2 * p:
            continue
        candidate = state.get("candidate", "UNKNOWN")
        local = data.get("local", {}).get(name)
        if key == "cascade":
            v = {"REACHABLE": "ok", "HEALTHY": "ok", "DEGRADED": "degraded"}.get(candidate)
            if v is None and state.get("incident"):
                v = "uncertain"
        else:
            v = {"active": "ok", "failed": "failed", "maintenance": "stopped"}.get(local)
            if v is None and state.get("incident"):
                v = "uncertain"
        if v:
            out[key] = v
    tick_at = data.get("last_tick", 0)
    if not 0 <= now - tick_at <= 2 * period:
        tick_at, out = 0, {}
    return {"at": tick_at, "period": period, "measurements": out}


def short_time(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%d.%m %H:%M UTC")


def node_report(role, snap, *, link_only=False):
    node = "VPS-1" if role == "gateway" else "VPS-2"
    lines = ["🖥 HYTR · " + node]
    if not snap.get("at"):
        return "\n".join(lines + ["🟠 Нет свежих данных"])
    m = snap.get("measurements", {})
    keys = ("hysteria", "wg") if link_only else ("ingress", "tt", "cascade", "hysteria", "wg")
    for key in keys:
        if key not in m:
            continue
        value = m[key]
        label = "TrustTunnelClient" if key == "tt" and role == "gateway" else LABELS[key]
        description = "доступен (watchdog)" if key == "cascade" and value == "ok" else TEXT[value]
        lines.append(f"{SYMBOL[value]} {label}: {description}")
    if len(lines) == 1:
        lines.append("🟠 Нет подтверждённых измерений")
    lines.append("Наблюдение: " + short_time(snap["at"]))
    return "\n".join(lines)


def report(role, data, now, heading="Сводка", period=DEFAULT_PERIOD):
    lines = [node_report(role, snapshot(data, now, period))]
    if heading != "Сводка":
        lines.insert(0, heading)
    if role == "server" and data.get("reference_period") and data.get("reference", {}).get("at"):
        text = reference_ru(data, now)
        if text != "нет свежих данных":
            lines.append("Telegram: " + text)
    if data.get("queue"):
        lines.append("Ожидает отправки: " + str(len(data["queue"])))
    if data.get("dropped", 0):
        lines.append("Вытеснено событий: " + str(data["dropped"]))
    return "\n".join(lines)


def load_hub():
    path = ROOT / "hub.json"
    if not path.exists():
        return {"pending": [], "seen": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("invalid hub state")
    return data


def save_hub(data):
    atomic(ROOT / "hub.json", json.dumps(data, ensure_ascii=False) + "\n")


def central_report(command, data, hub, now, period, link):
    local = snapshot(data, now, period)
    peer = hub.get("peer", {}).get("snapshot", {}) if peer_fresh(hub, now) else {}
    if command == "vps1":
        return node_report("gateway", peer) if link else "VPS-1: центральная телеметрия доступна в режимах Link."
    if command == "vps2":
        return report("server", data, now, period=period)
    if command == "link":
        if not link:
            return "🔗 HYTR · Direct TrustTunnel\nПриватного межсерверного канала WireGuard нет."
        lines = ["🔗 HYTR · Межсерверное соединение"]
        for key in ("hysteria", "wg"):
            states = [peer.get("measurements", {}).get(key), local.get("measurements", {}).get(key)]
            if any(states):
                lines.append(LABELS[key] + ": " + " / ".join(SYMBOL[v] if v else "—" for v in states) + " (VPS-1 / VPS-2)")
        if peer:
            lines.append("🟢 Обмен телеметрией: подтверждён " + short_time(hub["peer"]["received"]))
            v = peer.get("measurements", {}).get("cascade")
            if v:
                lines.append(SYMBOL[v] + " Выход через каскад: " + ("доступен (watchdog)" if v == "ok" else TEXT[v]))
        else:
            lines.append("🟠 VPS-1: нет свежей телеметрии")
        return "\n".join(lines)
    if command == "status":
        pieces = ["📊 HYTR · Общая сводка", central_report("vps1", data, hub, now, period, link),
                  central_report("vps2", data, hub, now, period, link)]
        if link and peer:
            pieces.append("🟢 Межсерверный обмен подтверждён")
        return "\n\n".join(pieces)
    return "HYTR · Мониторинг\nВыбери необходимый отчёт."


def enqueue(data, message):
    if len(data["queue"]) >= MAX_QUEUE:
        data["queue"].pop(0)
        data["dropped"] = data.get("dropped", 0) + 1
    data["queue"].append(message)


def flush(role, data, now):
    if role != "server":
        return
    if not data["queue"] or now < data.get("retry_at", 0):
        return
    try:
        token, chat = credentials(CONFIG)
    except (OSError, ValueError):
        data["last_delivery"] = "CONFIG_ERROR"
        data["retry_at"] = now + 900
        save_state(data)
        return
    # One report per cycle: no bursts after an outage.
    ok, delay = deliver(token, chat, data["queue"][0], role=role)
    if ok:
        data["queue"].pop(0)
        data["last_delivery"] = "OK " + utc(now)
        data["retry_at"] = 0
    else:
        data["last_delivery"] = "PENDING"
        data["retry_at"] = now + max(900, delay or 0)
    save_state(data)


def reference_tick(role, data, now):
    if role != "server":
        return
    period = data.get("reference_period", 0)
    if period not in REFERENCE_PERIODS or not period:
        return
    if now < data.get("retry_at", 0) or now < data.get("reference_retry_at", 0):
        return
    if now - data.get("reference", {}).get("at", 0) < period:
        return
    # Reports/queued notifications already generate traffic; do not add a probe
    # in the same cycle. No reference probe without explicit opt-in.
    if data["queue"]:
        return
    try:
        token, _ = credentials(CONFIG)
        outcome, delay = probe(token, role=role)
    except (OSError, ValueError):
        outcome, delay = "unknown", None
    data["reference"] = {"at": now, "outcome": outcome}
    if delay:
        data["reference_retry_at"] = now + delay
        data["retry_at"] = max(data.get("retry_at", 0), now + delay)


def gateway_sync(data, period, now, link):
    if not link:
        return
    if now < data.get("peer_retry_at", 0):
        return
    ok, ack = push_peer(snapshot(data, now, period), data["queue"][0] if data["queue"] else None, now=now)
    data["peer_retry_at"] = 0 if ok else now + period
    if ack:
        data["queue"].pop(0)
    data["last_peer_sync"] = now if ok else data.get("last_peer_sync", 0)
    save_state(data)


def tick(role, link, period, data, now):
    end = now // period * period
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        boot = ""
    rebooted = bool(boot and data.get("boot_id") and boot != data["boot_id"])
    if end <= 0 or (end == data.get("last_tick", 0) and not rebooted):
        return
    if end < data.get("last_tick", 0) or rebooted:
        # Clock rollback: retain incidents but discard evidence continuity.
        data["states"] = {name: asdict(replace(State(**state), candidate="UNKNOWN",
            streak=0, last_window=None, window_period=None, status="UNKNOWN"))
            for name, state in data["states"].items()}
        data["last_control"] = 0
        data["peer_retry_at"] = 0
        data["reference"] = {}
        data["reference_retry_at"] = 0
        data["retry_at"] = 0
        if not rebooted:
            data["last_daily"] = now
    data["boot_id"] = boot
    windows, stamp = observations(role, link, now, data.get("last_control", 0), period)
    events = []
    states = {}
    for name, window in windows.items():
        old = State(**data["states"].get(name, {}))
        change = advance(old, window, end, period)
        states[name] = asdict(change.state)
        if change.event:
            events.append(name + ": " + STATUS_RU[change.event])
    data["states"] = states
    data["local"] = {name: w.local for name, w in windows.items()}
    data["last_control"] = stamp
    data["last_tick"] = end
    if events and (role == "server" or link):
        enqueue(data, report(role, data, now, "; ".join(events), period))
    if role == "server" and now - data.get("last_daily", 0) >= DAY:
        if not events:
            enqueue(data, central_report("status", data, load_hub(), now, period, link))
        data["last_daily"] = now
    save_state(data)
    if role == "gateway":
        gateway_sync(data, period, now, link)


def hub_main(link, period):
    # Single getUpdates consumer on VPS-2, independent of the local sampler.
    with (ROOT / "hub.lock").open("a") as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        lock, stop = threading.Lock(), threading.Event()
        worker = None
        if link:
            worker = threading.Thread(target=peer_listener, args=(stop, load_hub, save_hub, lock), daemon=True)
            worker.start()
        try:
            while True:
                now = int(time.time())
                try:
                    token, chat = credentials(CONFIG)
                except (OSError, ValueError):
                    stop.wait(15)
                    continue
                fingerprint = hashlib.sha256((token + "\n" + chat).encode()).hexdigest()
                with lock:
                    hub = load_hub()
                    if hub.get("bot") != fingerprint:
                        if hub.get("bot"):
                            hub["pending"], hub["seen"] = [], []
                        hub.update(bot=fingerprint, offset=0, commands_set=False, menu_sent=False, api_retry_at=0)
                    pending = hub.setdefault("pending", [])
                    if link and len(pending) < MAX_PENDING:
                        event = peer_event(hub, now)
                        if event:
                            pending.append(event)
                    save_hub(hub)
                    retry_at = hub.get("api_retry_at", 0)
                    alert = pending[0] if pending else None
                if now < retry_at:
                    stop.wait(min(10, retry_at - now))
                    continue
                # Drain one receiver alert and one local queued report at most per cycle.
                if alert:
                    sent, delay = deliver(token, chat, alert, role="server")
                    with lock:
                        hub = load_hub()
                        if sent and hub.get("pending", []) and hub["pending"][0] == alert:
                            hub["pending"].pop(0)
                        elif not sent:
                            hub["api_retry_at"] = now + max(900, delay or 0)
                        save_hub(hub)
                    if not sent:
                        continue
                with (ROOT / "lock").open("a") as local_lock:
                    try:
                        fcntl.flock(local_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        data = load_state()
                    else:
                        data = load_state()
                        # Read credential settings again within the sampler lock.
                        if credentials(CONFIG) == (token, chat):
                            if data["queue"]:
                                flush("server", data, now)
                            else:
                                reference_tick("server", data, now)
                                save_state(data)
                if data.get("retry_at", 0) > now:
                    with lock:
                        hub = load_hub()
                        hub["api_retry_at"] = max(hub.get("api_retry_at", 0), data["retry_at"])
                        save_hub(hub)
                    continue
                if not re.fullmatch(r"[1-9][0-9]{4,19}", chat):
                    # Channel/group notifications remain possible; interactive
                    # commands require a single numeric private user/chat ID.
                    stop.wait(10)
                    continue
                with lock:
                    hub = load_hub()
                    commands_set, offset, menu_sent = hub.get("commands_set"), hub.get("offset", 0), hub.get("menu_sent")
                if not commands_set:
                    outcome, delay, _ = api_request(token, "setMyCommands", role="server", body={"commands": json.dumps(BOT_COMMANDS, ensure_ascii=False)})
                    with lock:
                        hub = load_hub()
                        if outcome == "ok":
                            hub["commands_set"] = True
                            commands_set = True
                        elif delay:
                            hub["api_retry_at"] = now + delay
                        save_hub(hub)
                    if delay:
                        continue
                if commands_set and not menu_sent:
                    outcome, delay, _ = api_request(token, "sendMessage", role="server", body={
                        "chat_id": chat, "text": "HYTR · Мониторинг\nВыбери необходимый отчёт.",
                        "reply_markup": json.dumps(KEYBOARD, ensure_ascii=False)})
                    with lock:
                        hub = load_hub()
                        if outcome == "ok":
                            hub["menu_sent"] = True
                        elif delay:
                            hub["api_retry_at"] = now + delay
                        save_hub(hub)
                    if delay:
                        continue
                outcome, delay, updates = api_request(token, "getUpdates", role="server", body={
                    "timeout": 20, "limit": 10, "offset": offset, "allowed_updates": '["message"]'})
                if outcome != "ok" or not isinstance(updates, list):
                    with lock:
                        hub = load_hub()
                        hub["api_retry_at"] = int(time.time()) + max(15, delay or 0)
                        save_hub(hub)
                    continue
                for update in updates:
                    if not isinstance(update, dict) or type(update.get("update_id")) is not int:
                        continue
                    uid = update["update_id"]
                    if uid < offset:
                        continue
                    current = int(time.time())
                    cmd = command_for(update, chat, current)
                    if cmd:
                        # Never reply to a stale recipient after reconfiguration.
                        if credentials(CONFIG) != (token, chat):
                            break
                        with lock:
                            hub = load_hub()
                        msg = central_report(cmd, load_state(), hub, current, period, link)
                        outcome, delay, _ = api_request(token, "sendMessage", role="server", body={
                            "chat_id": chat, "text": msg, "reply_markup": json.dumps(KEYBOARD, ensure_ascii=False)})
                        if outcome != "ok":
                            with lock:
                                hub = load_hub()
                                hub["api_retry_at"] = current + max(15, delay or 0)
                                save_hub(hub)
                            break  # do not advance offset before successful delivery
                    offset = uid + 1
                    with lock:
                        hub = load_hub()
                        hub["offset"] = offset
                        save_hub(hub)
                # In case the API/proxy returns immediately with no updates, avoid spin.
                stop.wait(1)
        finally:
            stop.set()
            if worker:
                worker.join(timeout=5)


def configure(data):
    if not sys.stdin.isatty():
        raise ValueError("interactive terminal required")
    print("HYTR: ID получателя (личный ID, -100... или @канал).")
    chat = input("ID получателя: ").strip()
    token = getpass.getpass("Токен бота (@BotFather): ").strip()
    if not re.fullmatch(r"(?:-?[0-9]{5,}|@[A-Za-z0-9_]{5,32})", chat):
        raise ValueError("некорректный ID получателя")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", token):
        raise ValueError("некорректный токен бота")
    try:
        old = credentials(CONFIG)
    except (OSError, ValueError):
        old = None
    if old != (token, chat):
        # Never deliver historical events to a changed recipient.
        data["dropped"] = data.get("dropped", 0) + len(data["queue"])
        data["queue"] = []
        data["retry_at"] = 0
        data["last_daily"] = 0
        data["last_delivery"] = "UNKNOWN"
        data["reference"] = {}
        data["reference_retry_at"] = 0
        save_state(data)
        atomic(CONFIG, "TOKEN=" + token + "\nCHAT=" + chat + "\n")


def agent_main(argv):
    if len(argv) != 4:
        raise ValueError("invalid PHM invocation")
    role, mode, period_str, action = argv
    period = int(period_str)
    if role not in ("gateway", "server") or period not in SUPPORTED_PERIODS:
        raise ValueError("invalid PHM role or interval")
    link = mode in ("reverse-hy2", "direct-hy2")
    if action == "legacy-send":
        # The old watchdog never talks to Telegram from VPS-1 in central mode.
        return 0
    os.umask(0o077)
    private_root()
    if action == "validate":
        if role == "server":
            credentials(CONFIG)
        elif link:
            link_key()
        return 0
    if action == "hub":
        if role != "server":
            raise ValueError("hub belongs to VPS-2")
        return hub_main(link, period)
    with (ROOT / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if action == "tick":
                return 0
            print("PHM занят; повторите команду.", file=sys.stderr)
            return 1
        data = load_state()
        now = int(time.time())
        if action == "tick":
            tick(role, link, period, data, now)
        elif action.startswith("reference:"):
            value = int(action.split(":", 1)[1])
            if value not in REFERENCE_PERIODS:
                raise ValueError("invalid reference interval")
            if role != "server":
                print("Внешний контроль Telegram настраивается только на VPS-2.")
                return 0
            data["reference_period"] = value
            data["reference"] = {}
            data["reference_retry_at"] = 0
            save_state(data)
            print("Внешний контроль: " + (str(value // 60) + " мин" if value else "выключен"))
        elif action == "setup":
            if role == "server":
                configure(data)
            elif link:
                link_key()
            else:
                print("Direct TrustTunnel: только локальный мониторинг на VPS-1.")
            if not data["states"]:
                windows, _ = observations(role, link, now, 0, period)
                data["states"] = {name: asdict(State()) for name in windows}
            data["last_daily"] = now if role == "server" else 0
            save_state(data)
            print("Настройки сохранены. Telegram работает только через VPS-2.")
        elif action in ("status", "report"):
            print(report(role, data, now, period=period))
            print("Очередь:", len(data["queue"]))
            if data.get("last_tick"):
                print("Последний цикл:", utc(data["last_tick"]))
            if action == "report":
                if role == "gateway" and not link:
                    print("Direct TrustTunnel: отчёт доступен локально.")
                    return 0
                enqueue(data, report(role, data, now, "Ручной отчёт", period))
                save_state(data)
                if role == "gateway":
                    gateway_sync(data, period, now, link)
        elif action == "test":
            if role == "gateway" and not link:
                print("Direct TrustTunnel: центральная телеметрия не подключена.")
                return 1
            enqueue(data, "HYTR · Тест доставки " + ("VPS-1 → VPS-2" if role == "gateway" else "VPS-2 → Telegram") + " | " + utc(now))
            save_state(data)
            if role == "gateway":
                gateway_sync(data, period, now, link)
            print("Тест поставлен в очередь центра мониторинга.")
            if data["queue"]:
                print("Сообщения в очереди:", len(data["queue"]))
        else:
            raise ValueError("unknown PHM action")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(agent_main(sys.argv[1:]))
    except (OSError, ValueError, TypeError, KeyError, EOFError) as exc:
        # Never print raw exceptions containing credential contents.
        print("PHM: ошибка операции (" + type(exc).__name__ + ")", file=sys.stderr)
        sys.exit(1)
