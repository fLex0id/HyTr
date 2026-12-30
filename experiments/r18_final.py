"""One-off stage 3 comparison. Reuse the rolling topology and stage 1 instruments."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time
import r18_path as path
from r18_link import lab, G, E, node, AUDIT, audit


class Series:
    client = staticmethod(path.client)

    def __init__(self, cache, out):
        self.cache, self.out = cache, out
        self.prepared = None

    def kits(self, root, candidate):
        if self.prepared is None:
            for name in ('baseline.sh', 'candidate.sh'):
                shutil.copyfile(root/name, self.cache/name)
            self.prepared = lab.assets.kits(self.cache, candidate)
        for version in self.prepared:
            shutil.copytree(self.cache/version, root/version, copy_function=os.link)
        return self.prepared

    def exercise(self, origin):
        node(G, 'nft', '-f', '-', data=AUDIT)
        lab.traffic(self.label, origin)
        server = sp.Popen(['ip','netns','exec',lab.O,'iperf3','-s','-B',lab.ORIGIN,'-p',str(path.PORT)],
                          stdout=sp.DEVNULL)
        try:
            row = dict(variant=self.label, rate=self.rate, pair=self.pair)
            def probes():
                prefix = f'r18-{time.monotonic_ns()}'
                result = json.loads(node(G,'python3','-c',path.PROBES,prefix,timeout=110).stdout)
                audit_log = (origin/'doh.log').read_text().splitlines()
                assert sorted(x for x in audit_log if prefix in x) == sorted(
                    f'93.184.216.35 {prefix}-{i}.rolling-ci.test A' for i in range(40))
                for k, v in result.items():
                    row.setdefault(k, []).extend(v)
            if self.seconds == 15:
                probes()
            before = path.processes()
            for proto in ('tcp','udp'):
                print('BEGIN',self.label,self.rate,self.pair,proto,self.seconds,flush=True)
                row[proto] = path.stream(self.rate, proto, self.seconds, probes if self.seconds > 15 else None)
                audit()
            assert before == path.processes(), 'service PID changed during load'
            print('R18-ROW',json.dumps(row),flush=True)
            print(json.dumps(row), file=self.out, flush=True)
        finally:
            server.terminate()
            server.wait(timeout=10)

    def run(self, label, rate, pair, seconds):
        self.label, self.rate, self.pair, self.seconds = label, rate, pair, seconds
        # Identical runner, image and settings. Each side bootstraps its own
        # installer and accepted generation. No files replaced between variants.
        lab.main(self)


if __name__ == '__main__':
    target = Path(os.environ['R18_OUTPUT'])
    with tempfile.TemporaryDirectory() as tmp, target.open('x') as out:
        series = Series(Path(tmp), out)
        if os.environ['R18_JOB'] == 'endurance':
            series.run('B', 200, 1, 900)
        else:
            assert os.environ['R18_JOB'] == 'compare'
            for rate in (100,230):
                for pair, order in enumerate(('AB','BA','AB'),1):
                    for label in order:
                        series.run(label,rate,pair,15)
