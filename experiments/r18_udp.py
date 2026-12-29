"""One disposable 100 Mbit/s diagnostic. Isolated ELF selection, never an update."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time

import r18_path as path
from r18_link import lab, G, E, node, AUDIT, audit

OLD, NEW = '0.4.6', '0.4.7'
ORDER = 'ASBHHBSA'  # 2x2, then mirror. S: sing-box only, H: HY2 only.
PORT = path.PORT


def udp(net):
    rows = (net/'snmp').read_text().splitlines()
    ix = next(i for i, line in enumerate(rows) if line.startswith('Udp:'))
    d = dict(zip(rows[ix].split()[1:], map(int, rows[ix+1].split()[1:])))
    for row in (net/'snmp6').read_text().splitlines():
        if row.startswith('Udp6'):
            key, val = row.split()
            d[key] = int(val)
    return d


def devices(net):
    return {k.strip(): list(map(int, v.split())) for k, v in
            (line.split(':', 1) for line in (net/'dev').read_text().splitlines()[2:])}


def sockets(net):
    for table in ('udp', 'udp6'):
        for row in (net/table).read_text().splitlines()[1:]:
            a = row.split()
            yield a[9], int(a[1].split(':')[1], 16), int(a[2].split(':')[1], 16), \
                int(a[4].split(':')[1], 16), int(a[-1])


def owned(proc):
    result = set()
    for fd in (proc/'fd').iterdir():
        try:
            link = os.readlink(fd)
        except FileNotFoundError:
            continue
        if link.startswith('socket:['):
            result.add(link[8:-1])
    return result


def threads(proc):
    stats = {}
    for task in (proc/'task').iterdir():
        try:
            stats[task.name] = list(map(int, (task/'schedstat').read_text().split()[:2]))
        except (OSError, ValueError):
            continue
    return stats


def host():
    cpu = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    pressure = Path('/proc/pressure/cpu')
    return dict(cpu=cpu, pressure=pressure.read_text() if pressure.exists() else None)


def measure(paths, server):
    exit_proc = paths[E+'/trusttunnel']
    nets = {'origin': Path('/proc')/str(server.pid)/'net',
            'exit': exit_proc/'net', 'gw': paths[G+'/sing-box']/'net'}
    ns = ['nsenter', '-t', exit_proc.name, '-n']
    samples, queue = [], {}

    def snapshot():
        start = time.monotonic()
        metrics = lab.run(*ns, 'curl', '-q', '--noproxy', '*', '-fsS', '--max-time', '2',
                          'http://127.0.0.1:1987/metrics').stdout.decode()
        traffic = {k: float(v) for k, v in (l.split()[:2] for l in metrics.splitlines()
                   if l.startswith(('outbound_traffic_bytes{', 'inbound_traffic_bytes{')))}
        counters = {name: udp(net) for name, net in nets.items()}
        samples.append(dict(time=start, span=time.monotonic()-start, traffic=traffic,
                            udp=counters, dev={name: devices(net) for name, net in nets.items()},
                            host=host(), cpu=path.sample(paths), sched={k: threads(p) for k,p in paths.items()},
                            tt_drops={k: v['drops'] for k,v in queue.items()
                                      if v['tt'] and v['peer'] == PORT}))

    def observe():
        # Restrict the attribution to the TT PID and the actual origin's UDP port.
        tt = owned(exit_proc)
        for side in ('exit', 'gw'):
            for ino, local, peer, rxq, drops in sockets(nets[side]):
                key = side + '/' + ino
                item = queue.setdefault(key, dict(local=local, peer=peer, first=drops if not samples else 0,
                                                  peak=0, drops=0, tt=False))
                item['peak'] = max(item['peak'], rxq)
                item['drops'] = max(item['drops'], drops)
                if side == 'exit' and ino in tt:
                    item['tt'] = True

    observe()
    snapshot()
    args = ['docker', 'exec', G, 'iperf3', '-c', '127.0.0.1', '-p', str(PORT),
            '-R', '-t', '15', '-O', '2', '-b', '100M', '-u', '-l', '1060', '-J']
    begin = time.monotonic()
    with tempfile.TemporaryFile() as output, sp.Popen(args, stdout=output, stderr=sp.STDOUT) as p:
        while p.poll() is None:
            elapsed = time.monotonic() - begin
            if elapsed > 60:
                p.kill()
                raise RuntimeError('iperf timeout')
            observe()
            if len(samples) <= 2 and elapsed >= (3 if len(samples) == 1 else 15):
                snapshot()
            time.sleep(.25)
        output.seek(0)
        raw = output.read()
    observe()
    snapshot()
    if p.returncode:
        raise RuntimeError(raw[-800:])
    parsed = json.loads(raw)
    end = parsed['end']
    assert end['sum_received']['seconds'] >= 14 and end['sum_received']['bytes'] > 0
    return dict(samples=samples, sockets=queue, iperf=end,
                intervals=[i['sum'] for i in parsed['intervals']], ticks=os.sysconf('SC_CLK_TCK'))


class Diagnostic:
    label = 'A'
    client = staticmethod(path.client)

    def kits(self, root, candidate):
        assert candidate == NEW
        self.inputs = lab.assets.kits(root, candidate)
        return self.inputs

    def select(self, variant):
        # Same role settings, TT, OS, generator and service restarts in every cell.
        sb = NEW if variant in 'SB' else OLD
        hy = NEW if variant in 'HB' else OLD
        targets = [(G, 'hytr-transport', hy, 'hysteria2/hytr-hysteria'),
                   (E, 'hytr-transport', hy, 'hysteria2/hytr-hysteria'),
                   (G, 'sing-box', sb, 'sing-box/sing-box')]
        for n, unit, _, _ in reversed(targets):
            node(n, 'systemctl', 'stop', unit)
        for n, unit, version, binary in targets:
            node(n, 'install', '-m', '755', '/ci/'+version+'/'+binary,
                 '/usr/local/bin/'+Path(binary).name)
            node(n, 'systemctl', 'start', unit)
        expected = {n+'/'+unit: self.inputs[v][1][unit] for n, unit, v, _ in targets}
        for n, unit in ((G,'trusttunnel-client'), (E,'trusttunnel')):
            expected[n+'/'+unit] = self.inputs[OLD][1][unit]
        return expected

    def exercise(self, origin):
        node(G, 'nft', '-f', '-', data=AUDIT)
        lab.traffic('initial pair', origin)
        cmd = ['ip','netns','exec',lab.O,'iperf3','-s','-B',lab.ORIGIN,'-p',str(PORT)]
        with open(os.environ['R18_OUTPUT'], 'x') as out, sp.Popen(cmd, stdout=sp.DEVNULL) as server:
            try:
                for index, variant in enumerate(ORDER, 1):
                    print('BEGIN diagnostic', index, variant, flush=True)
                    expected = self.select(variant)
                    lab.traffic(variant, origin)
                    paths = path.processes()
                    actual = {}
                    for k, proc in paths.items():
                        with (proc/'exe').open('rb') as binary:
                            actual[k] = hashlib.file_digest(binary, 'sha256').hexdigest()
                    assert actual == expected, actual
                    report = measure(paths, server)
                    assert paths == path.processes()
                    audit()
                    result = dict(index=index, variant=variant, sha256=actual, **report)
                    print(json.dumps(result), file=out, flush=True)
                    print('UDP', index, variant, report['iperf']['sum_received'],
                          'socket drops', [(k,v) for k,v in report['sockets'].items()
                                           if v['drops'] > v['first']], flush=True)
            finally:
                server.terminate()


if __name__ == '__main__':
    lab.main(Diagnostic())
