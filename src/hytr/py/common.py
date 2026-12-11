#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tt.py — генераторы конфигураций и служебные операции для tt (сервер и шлюз TrustTunnel).

Все настройки берутся из /etc/tt/tt.conf (единственный источник правды). Генераторы ничего
не меняют в системе: они пишут файлы в указанный каталог, а bash-часть (tt apply) сравнивает,
проверяет и атомарно подменяет рабочие конфиги с откатом при сбое.

Совместимо с Python 3.9+ (Rocky Linux 9) и без сторонних модулей.
"""
import base64
import hashlib
import html
import ipaddress
import json
import os
import random
import re
import secrets
import shutil
import socket
import string
import struct
import sys
import tempfile
import time
import zlib
from urllib.parse import urlsplit

ETC = os.environ.get("TT_ETC", "/etc/tt")
CONF = os.path.join(ETC, "tt.conf")
TT_DIR = "/opt/trusttunnel"
TTC_DIR = "/opt/trusttunnel_client"
RULES_DIR = "/var/lib/tt/rulesets"
RULE_SOURCES = os.path.join(ETC, "ru-sets.conf")
EP_FILE = os.path.join(ETC, "endpoint.json")
PIN_FILE = os.path.join(ETC, "endpoint.ip")
PEERS_DIR = os.path.join(ETC, "peers")
EXC_DIRECT = os.path.join(ETC, "ru-direct.list")
EXC_PROXY = os.path.join(ETC, "ru-proxy.list")
DENY_LIST = os.path.join(ETC, "deny.list")
TEST_PORT = 18080
SOCKS_PORT = 1080
METRICS_PORT = 1987
DECOY_PORT = 8008          # входит в http_port_t (SELinux на Rocky)
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


# ── общее ─────────────────────────────────────────────────────────────────────
def die(msg, code=1):
    sys.stderr.write("Ошибка: %s\n" % msg)
    sys.exit(code)


def warn(msg):
    sys.stderr.write("Предупреждение: %s\n" % msg)


def load_conf(path=CONF):
    """KEY="value" построчно; кавычки и экранирование — как пишет tt (без подстановок shell)."""
    conf = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                conf[k.strip()] = v
    except OSError:
        pass
    return conf


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def is_ip(text):
    try:
        ipaddress.ip_address(str(text).strip("[]"))
        return True
    except ValueError:
        return False


def write_file(path, text, mode=0o644):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tt.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def toml_val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(toml_val(x) for x in v) + "]"
    die("неподдерживаемое значение: %r" % (v,))


def toml_loads(text):
    """TOML: стандартный tomllib (3.11+) либо упрощённый разбор для экспорта TrustTunnel
    (ключ = строка / многострочная строка / число / true|false / массив строк, таблицы [x])."""
    try:
        import tomllib  # noqa: WPS433
        return tomllib.loads(text)
    except ImportError:
        pass
    data, cur = {}, None
    cur = data
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            name = line.strip("[]").strip()
            cur = data.setdefault(name, {})
            continue
        if "=" not in line:
            raise ValueError("строка %d: ожидалось ключ = значение" % i)
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if v.startswith('"""') or v.startswith("'''"):
            q = v[:3]
            body = v[3:]
            if body.startswith("\n"):
                body = body[1:]
            buf = []
            if q in body:
                cur[k] = body.split(q, 1)[0]
                continue
            if body:
                buf.append(body)
            while i < len(lines):
                ln = lines[i]
                i += 1
                if q in ln:
                    buf.append(ln.split(q, 1)[0])
                    break
                buf.append(ln)
            cur[k] = "\n".join(buf)
            continue
        if v.startswith('"'):
            end = 1
            while end < len(v):
                if v[end] == "\\":
                    end += 2
                    continue
                if v[end] == '"':
                    break
                end += 1
            cur[k] = json.loads(v[: end + 1])
        elif v.startswith("'"):
            cur[k] = v[1: v.index("'", 1)]
        elif v.startswith("["):
            body = v.split("#", 1)[0].strip()
            cur[k] = json.loads(body.replace("'", '"')) if body != "[]" else []
        else:
            v = v.split("#", 1)[0].strip()
            if v in ("true", "false"):
                cur[k] = v == "true"
            elif re.fullmatch(r"[+-]?\d+", v):
                cur[k] = int(v)
            else:
                cur[k] = v
    return data


def human(n):
    n = float(n)
    for u in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024:
            return ("%.0f %s" if u == "Б" else "%.1f %s") % (n, u)
        n /= 1024.0
    return "%.1f ПБ" % n


def colors():
    e = os.environ
    return e.get("C_OK", ""), e.get("C_DIM", ""), e.get("C_0", "")


