"""Private Link telemetry and one read-only Telegram command consumer on VPS-2."""
import base64
import hashlib
import hmac
import json
import os
import re
import socket
import stat
import struct
import threading
import time
from pathlib import Path

PEER_IP = '10.77.0.1'
HUB_IP = '10.77.0.2'
HUB_PORT = 18745
HUB_IF = b'wg-hytr\0'
FRAME_LIMIT = 16384
MAX_PENDING = 64
COMMANDS = {'/start': 'menu', '/help': 'menu', '/vps1': 'vps1', '/vps2': 'vps2',
            '/link': 'link', '/status': 'status', '🖥 VPS-1': 'vps1', '🖥 VPS-2': 'vps2',
            '🔗 Межсерверное соединение': 'link', '📊 Общая сводка': 'status'}
KEYBOARD = {'keyboard': [[{'text': '🖥 VPS-1'}, {'text': '🖥 VPS-2'}],
                        [{'text': '🔗 Межсерверное соединение'}], [{'text': '📊 Общая сводка'}]],
            'resize_keyboard': True, 'is_persistent': True}
BOT_COMMANDS = [{'command': cmd, 'description': desc} for cmd, desc in (
    ('start', 'Меню HYTR'), ('vps1', 'Клиентский шлюз'), ('vps2', 'Зарубежный сервер'),
    ('link', 'Межсерверное соединение'), ('status', 'Общая сводка'))]


def link_key(path=Path('/etc/hytr-link/wg.conf')):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077:
            raise ValueError('unsafe Link credentials')
        raw = f.read(8193)
    vals = re.findall(rb'^PresharedKey\s*=\s*([A-Za-z0-9+/=]+)\s*$', raw, re.M)
    if len(raw) > 8192 or len(vals) != 1:
        raise ValueError('invalid Link credentials')
    key = base64.b64decode(vals[0], validate=True)
    if len(key) != 32:
        raise ValueError('invalid Link PSK')
    return hmac.digest(key, b'HYTR/PHM/central/v1', 'sha256')


def encode_frame(key, value):
    body = json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()
    if len(body) > FRAME_LIMIT - 32:
        raise ValueError('oversized telemetry')
    data = hmac.digest(key, body, 'sha256') + body
    return struct.pack('!I', len(data)) + data


def receive_exact(sock, count):
    data = bytearray()
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            raise ValueError('truncated telemetry')
        data.extend(chunk)
    return bytes(data)


def receive_frame(sock, key):
    n, = struct.unpack('!I', receive_exact(sock, 4))
    if not 33 <= n <= FRAME_LIMIT:
        raise ValueError('invalid frame size')
    value = receive_exact(sock, n)
    sig, body = value[:32], value[32:]
    if not hmac.compare_digest(sig, hmac.digest(key, body, 'sha256')):
        raise ValueError('invalid telemetry authentication')
    return json.loads(body)


# Restrict the wire schema to known measurements; no configuration, token,
# IP/user identities, client logs or arbitrary command strings are carried.
MEASURES = ('ingress', 'tt', 'cascade', 'hysteria', 'wg')
VALUES = ('ok', 'failed', 'stopped', 'degraded', 'uncertain')


def validate_snapshot(snap, now):
    if not isinstance(snap, dict) or set(snap) != {'at', 'period', 'measurements'}:
        raise ValueError('invalid snapshot')
    at, period, measurements = snap['at'], snap['period'], snap['measurements']
    if type(at) is not int or type(period) is not int or period not in (120, 300):
        raise ValueError('invalid snapshot time')
    if at < 0 or at > now + 120 or at and now - at > 2 * period + 120:
        raise ValueError('stale snapshot')
    if not isinstance(measurements, dict) or any(k not in MEASURES or v not in VALUES for k, v in measurements.items()):
        raise ValueError('invalid measurement')
    return snap


def accept_peer(hub, payload, now):
    if not isinstance(payload, dict) or set(payload) != {'schema', 'nonce', 'sent', 'snapshot', 'alert'} or payload['schema'] != 1:
        raise ValueError('invalid telemetry schema')
    if not isinstance(payload['nonce'], str) or not re.fullmatch(r'[a-f0-9]{32}', payload['nonce']):
        raise ValueError('invalid nonce')
    if type(payload['sent']) is not int or abs(now - payload['sent']) > 120:
        raise ValueError('expired telemetry')
    snap = validate_snapshot(payload['snapshot'], now)
    # No stale/replayed snapshot may refresh availability. A retry of the same
    # signed sample can still acknowledge a previously persisted notification.
    old = hub.get('peer', {})
    if payload['sent'] < old.get('sent', 0) or snap['at'] < old.get('snapshot', {}).get('at', 0):
        raise ValueError('out-of-order telemetry')
    fresh_sample = snap['at'] and snap['at'] > old.get('snapshot', {}).get('at', 0)
    ack = ''
    alert = payload['alert']
    if alert is not None:
        if not isinstance(alert, dict) or set(alert) != {'id', 'text'} or not isinstance(alert['text'], str) or not 1 <= len(alert['text']) <= 3000:
            raise ValueError('invalid alert')
        aid = hashlib.sha256(alert['text'].encode()).hexdigest()
        if alert['id'] != aid:
            raise ValueError('invalid alert identifier')
        seen = hub.setdefault('seen', [])
        pending = hub.setdefault('pending', [])
        if aid in seen:
            ack = aid
        elif len(pending) < MAX_PENDING:
            pending.append(alert['text'])
            seen.append(aid)
            del seen[:-256]
            ack = aid
    if fresh_sample or not old:
        hub['peer'] = {'received': now, 'sent': payload['sent'], 'snapshot': snap}
    return {'nonce': payload['nonce'], 'ack': ack}


def push_peer(snapshot, alert, *, now=None, key=None, connector=None):
    import secrets
    now = int(time.time()) if now is None else now
    nonce = secrets.token_hex(16)
    item = None if alert is None else {'id': hashlib.sha256(alert.encode()).hexdigest(), 'text': alert}
    try:
        key = link_key() if key is None else key
        if connector is None:
            def connector():
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                try:
                    s.settimeout(4)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, HUB_IF)
                    s.bind((PEER_IP, 0))
                    s.connect((HUB_IP, HUB_PORT))
                    return s
                except BaseException:
                    s.close()
                    raise
        with connector() as s:
            s.sendall(encode_frame(key, {'schema': 1, 'nonce': nonce, 'sent': now,
                                        'snapshot': snapshot, 'alert': item}))
            reply = receive_frame(s, key)
        if not isinstance(reply, dict) or reply.get('nonce') != nonce:
            return False, False
        return True, bool(item and reply.get('ack') == item['id'])
    except (OSError, ValueError, TypeError, KeyError):
        return False, False


def peer_listener(stop, load, save, lock, *, socket_factory=socket.socket):
    """Only listen on authenticated private WireGuard interface; retry if down."""
    while not stop.is_set():
        try:
            key = link_key()
            with socket_factory(socket.AF_INET, socket.SOCK_STREAM) as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, HUB_IF)
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.settimeout(1)
                listener.bind((HUB_IP, HUB_PORT))
                listener.listen(4)
                while not stop.is_set():
                    try:
                        conn, addr = listener.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        if addr[0] != PEER_IP:
                            continue
                        conn.settimeout(4)
                        try:
                            value = receive_frame(conn, key)
                            with lock:
                                state = load()
                                ack = accept_peer(state, value, int(time.time()))
                                save(state)  # persist before ack
                            conn.sendall(encode_frame(key, ack))
                        except (OSError, ValueError, TypeError, KeyError):
                            continue
        except (OSError, ValueError):
            stop.wait(10)


def command_for(update, chat, now):
    """The configured numerical private chat is both sender and destination."""
    if not re.fullmatch(r'[1-9][0-9]{4,19}', chat):
        return None
    if not isinstance(update, dict):
        return None
    msg = update.get('message')
    if not isinstance(msg, dict):
        return None
    sender, target = msg.get('from'), msg.get('chat')
    if not isinstance(sender, dict) or not isinstance(target, dict) or target.get('type') != 'private':
        return None
    if str(sender.get('id')) != chat or str(target.get('id')) != chat or sender.get('is_bot') is not False:
        return None
    ts, content = msg.get('date'), msg.get('text')
    if type(ts) is not int or not -30 <= now - ts <= 600 or not isinstance(content, str):
        return None
    return COMMANDS.get(content.strip())


def peer_fresh(hub, now):
    peer = hub.get('peer', {})
    s = peer.get('snapshot', {})
    period = s.get('period', 300)
    return (period in (120, 300) and s.get('at', 0) > 0 and
            0 <= now - peer.get('received', 0) <= 2 * period and
            -120 <= now - s['at'] <= 2 * period + 120)


def peer_event(hub, now):
    if not hub.get('peer', {}).get('snapshot', {}).get('at'):
        return None  # not yet enrolled; never report non-existing peer as outage
    fresh = peer_fresh(hub, now)
    if not fresh and not hub.get('peer_lost_since'):
        hub['peer_lost_since'] = hub['peer']['received']
        return '🔴 HYTR · Межсерверная связь\nVPS-1: нет свежей телеметрии. Причина не установлена.'
    if fresh and hub.get('peer_lost_since'):
        minutes = max(0, (now - hub.pop('peer_lost_since')) // 60)
        return f'🟢 HYTR · Межсерверная связь\nОбмен телеметрией восстановлен. Перерыв ≈ {minutes} мин.'
    return None
