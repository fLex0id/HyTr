#!/usr/bin/env python3
"""Telegram delivery for PHM, using the existing HYTR credential format."""
import json
import re
import stat
import subprocess
from pathlib import Path
from urllib.parse import urlencode


def credentials(path=Path("/etc/tt/telegram.conf")):
    # Parent /etc/tt is already a root-owned 0700 HYTR directory.
    import os
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as file:
        st = os.fstat(file.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077:
            raise ValueError("unsafe Telegram credential file")
        raw = file.read(4097)
    if len(raw) > 4096:
        raise ValueError("oversized Telegram credential file")
    values = {}
    for line in raw.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("TOKEN", "CHAT"):
            if key in values:
                raise ValueError("duplicate Telegram credential")
            values[key] = value
    token, chat = values.get("TOKEN", ""), values.get("CHAT", "")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", token):
        raise ValueError("invalid Telegram token")
    if not re.fullmatch(r"(?:-?[0-9]{5,}|@[A-Za-z0-9_]{5,32})", chat):
        raise ValueError("invalid Telegram chat")
    return token, chat


GATEWAY_PROXY = "socks5h://127.0.0.1:1080"


def api_request(token, method, *, role, body=None, runner=subprocess.run):
    """Distinguish a valid Bot API error from absence of a verified response."""
    if role not in ("gateway", "server"):
        raise ValueError("unsupported HYTR role")
    if method not in ("getMe", "sendMessage", "getUpdates", "setMyCommands") or (method in ("getUpdates", "setMyCommands") and role != "server"):
        raise ValueError("unsupported Bot API method")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", token):
        raise ValueError("invalid Telegram token")
    proxy = GATEWAY_PROXY if role == "gateway" else ""
    config = ('url = "https://api.telegram.org/bot%s/%s"\n') % (token, method)
    if body is not None:
        config += 'data = "%s"\n' % urlencode(body)
    cmd = ["curl", "-q", "--silent", "--proto", "=https",
           "--connect-timeout", "5", "--max-time", "27" if method == "getUpdates" else "12",
           "--max-filesize", "65536", "--proxy", proxy, "--noproxy", "",
           "--config", "-"]
    try:
        proc = runner(cmd, input=config, text=True, capture_output=True,
                      timeout=30 if method == "getUpdates" else 15, check=False)
        if proc.returncode:
            return "no_response", None, None
        response = json.loads(proc.stdout)
        if not isinstance(response, dict):
            return "no_response", None, None
        if response.get("ok") is True:
            return "ok", None, response.get("result")
        if response.get("ok") is not False or type(response.get("error_code")) is not int:
            return "no_response", None, None
        parameters = response.get("parameters", {})
        delay = parameters.get("retry_after") if isinstance(parameters, dict) else None
        return "api_error", delay if type(delay) is int and delay > 0 else None, None
    except (OSError, ValueError, subprocess.SubprocessError):
        return "no_response", None, None


def request(token, method, *, role, body=None, runner=subprocess.run):
    outcome, delay, _ = api_request(token, method, role=role, body=body, runner=runner)
    return outcome, delay

def deliver(token, chat, message, *, role, runner=subprocess.run):
    if not re.fullmatch(r"(?:-?[0-9]{5,}|@[A-Za-z0-9_]{5,32})", chat):
        raise ValueError("invalid Telegram chat")
    if not 1 <= len(message) <= 4000:
        raise ValueError("invalid Telegram message length")
    outcome, delay = request(token, "sendMessage", role=role,
                              body={"chat_id": chat, "text": message}, runner=runner)
    return outcome == "ok", delay


def probe(token, *, role, runner=subprocess.run):
    return request(token, "getMe", role=role, runner=runner)
