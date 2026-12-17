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
from passive_health_telegram import credentials, deliver

ROOT = Path("/var/lib/tt/phm")
CONFIG = Path("/etc/tt/telegram.conf")
WATCHDOG = Path("/var/lib/tt/watchdog")
TIMER = "hytr-phm.timer"
MAX_QUEUE = 64
DAY = 86400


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
        if p.returncode or props.get("LoadState") != "loaded":
            return "unknown"
        active = props.get("ActiveState")
        if active == "active":
            return "active"
        if active == "failed":
            return "failed"
        if active == "inactive" and props.get("UnitFileState") in ("disabled", "masked"):
            return "maintenance"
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
        result["Клиентский вход IPv4"] = Window(local=ingress)
        result["Клиентский вход IPv6"] = Window(local=ingress)
        result["TrustTunnel (локально)"] = Window(local=tt)
        control = None
        if unit("tt-watchdog.timer") == "active" and tt == "active":
            control, previous = watchdog_control(now, previous, period)
        result["Исходящий путь через каскад"] = Window(local=tt, control_ok=control)
        result["Российский выход"] = Window()
        result["DNS напрямую"] = Window()
        result["DNS через туннель"] = Window()
    else:
        result["TrustTunnel (локально)"] = Window(local=unit("trusttunnel.service"))
        result["Зарубежный выход"] = Window()
        result["DNS зарубежного выхода"] = Window()
    if link:
        result["Межсерверный Hysteria2"] = Window(local=unit("hytr-transport.service"))
        result["WireGuard"] = Window(local=unit("wg-quick@wg-hytr.service"))
    return result, previous


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


STATUS_RU = {
    "UNKNOWN": "⚪ Недостаточно данных",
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


def report(role, data, now, heading="Сводка"):
    node = "VPS-1" if role == "gateway" else "VPS-2"
    lines = ["HYTR · Мониторинг сети", heading, node + " | " + utc(now)]
    for name, state in data["states"].items():
        local = LOCAL_RU.get(data.get("local", {}).get(name, "unknown"), "не установлено")
        period = state.get("window_period") or DEFAULT_PERIOD
        last = state.get("last_window") or 0
        fresh = 0 <= now - last <= period * 2
        status = STATUS_RU.get(state.get("status"), STATUS_RU["UNKNOWN"]) if fresh else STATUS_RU["UNKNOWN"]
        incident = state.get("incident", "")
        lines.append(f"{name}: {status} (служба: {local if fresh else 'нет свежих данных'})"
                     + (f"; незакрытый инцидент: {STATUS_RU.get(incident, incident)}" if incident else ""))
    lines += ["Активность пользователей: недостаточно данных (нет подтверждённого источника)",
              "Состояние второго узла: недостаточно данных (нет обмена телеметрией)",
              "Telegram: " + delivery_ru(data.get("last_delivery", "UNKNOWN")),
              "Причина сетевых ошибок не установлена. Автодействия: нет."]
    if data.get("dropped", 0):
        lines.append("Событий вытеснено из очереди: " + str(data["dropped"]))
    return "\n".join(lines)


def enqueue(data, message):
    if len(data["queue"]) >= MAX_QUEUE:
        data["queue"].pop(0)
        data["dropped"] = data.get("dropped", 0) + 1
    data["queue"].append(message)


def flush(role, data, now):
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


def tick(role, link, period, data, now):
    end = now // period * period
    if end <= 0 or end == data.get("last_tick", 0):
        return
    if end < data.get("last_tick", 0):
        # Clock rollback: retain incidents but discard evidence continuity.
        data["states"] = {name: asdict(replace(State(**state), candidate="UNKNOWN",
            streak=0, last_window=None, window_period=None, status="UNKNOWN"))
            for name, state in data["states"].items()}
        data["last_control"] = 0
        data["retry_at"] = 0
        data["last_daily"] = now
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
    if events:
        enqueue(data, report(role, data, now, "; ".join(events)))
    if now - data.get("last_daily", 0) >= DAY:
        if not events:
            enqueue(data, report(role, data, now))
        data["last_daily"] = now
    save_state(data)
    flush(role, data, now)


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
        if not CONFIG.exists():
            return 0
        token, chat = credentials(CONFIG)
        message = sys.stdin.read(4001)
        return 0 if deliver(token, chat, message, role=role)[0] else 1
    os.umask(0o077)
    private_root()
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
        elif action == "setup":
            configure(data)
            enqueue(data, report(role, data, now, "Мониторинг настроен"))
            save_state(data)
            flush(role, data, now)
            print("Настройки сохранены. Telegram: " + delivery_ru(data["last_delivery"]))
        elif action == "validate":
            credentials(CONFIG)
        elif action in ("status", "report"):
            print(report(role, data, now))
            print("Очередь:", len(data["queue"]))
            if data.get("last_tick"):
                print("Последний цикл:", utc(data["last_tick"]))
            if action == "report":
                enqueue(data, report(role, data, now, "Ручной отчёт"))
                save_state(data)
                flush(role, data, now)
        elif action == "test":
            enqueue(data, "HYTR · Тест доставки | " + utc(now))
            save_state(data)
            flush(role, data, now)
            print("Telegram: " + delivery_ru(data["last_delivery"]))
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
