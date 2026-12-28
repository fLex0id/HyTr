"""End-to-end A/B. The load generator and A always use 1.14.8."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time
import tempfile
import r18_link as controls
from r18_link import lab, node, G, E, baseline_sha

h2 = None
PORT = 18085


def prepare(d, ctx, bins):
    controls.prepare(d, ctx, bins)
    image = ctx / "Dockerfile"
    image.write_text(image.read_text().replace("iputils-ping &&", "iputils-ping iperf3 &&"))


def client(cfg):
    cfg["inbounds"].append(dict(type="direct", tag="iperf", listen="127.0.0.1",
                                listen_port=PORT, override_address=lab.ORIGIN, override_port=PORT))


# Time DNS on the client, excluding docker exec startup. Unique names, cold cache.
PROBES = r"""
import json, socket, struct, time, sys
prefix = sys.argv[1]
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(8)
s.connect(('127.0.0.1',1054))
dns, rtt = [], []
for i in range(40):
    name = f'{prefix}-{i}.rolling-ci.test'
    q = struct.pack('!HHHHHH',i,256,1,0,0,0)
    q += b''.join(bytes([len(x)]) + x.encode() for x in name.split('.')) + b'\x00\x00\x01\x00\x01'
    t = time.monotonic_ns()
    s.send(q)
    result = s.recv(4096)
    dns.append((time.monotonic_ns()-t)/1e6)
    assert result[:2] == q[:2] and result[3]&15 == 0 and socket.inet_aton('203.0.113.42') in result
s.close()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(8)
s.connect(('127.0.0.1',1054))
for i in range(40):
    t = time.monotonic_ns()
    s.send(b'udp-ci')
    assert s.recv(64) == b'udp-ci'
    rtt.append((time.monotonic_ns()-t)/1e6)
print(json.dumps(dict(dns_ms=dns,rtt_ms=rtt)))
"""


def processes():
    # Match the systemd MainPID in each PID namespace to the host PID.
    found = {}
    for n, units in [(G, ["sing-box", "trusttunnel-client", "hytr-transport"]),
                     (E, ["trusttunnel", "hytr-transport"])]:
        wanted = {node(n, "systemctl", "show", unit, "-p", "MainPID", "--value").stdout.strip().decode():unit
                  for unit in units}
        for entry in lab.run("docker","top",n,"-eo","pid").stdout.splitlines()[1:]:
            p = Path("/proc")/entry.decode().strip()
            try:
                line = next(s for s in (p/"status").read_text().splitlines() if s.startswith("NSpid:"))
            except FileNotFoundError:
                continue
            pid = line.split()[-1]
            if pid in wanted:
                found[n + "/" + wanted[pid]] = p
    assert len(found) == 5, found
    return found


def sample(paths):
    data = {}
    for name,p in paths.items():
        fields = (p/"stat").read_text().rsplit(")",1)[1].split()
        data[name] = (int(fields[11])+int(fields[12]), int(fields[21])*os.sysconf("SC_PAGE_SIZE")/2**20)
    return data


def stream(rate, proto, seconds=15, during=None):
    args = ["iperf3","-c","127.0.0.1","-p",str(PORT),"-R","-t",str(seconds),"-O","2","-b",f"{rate}M","-J"]
    if proto == "udp":
        args += ["-u","-l","1060"]
    paths = processes()
    before = sample(paths)
    t = time.monotonic()
    peak = 0
    with tempfile.TemporaryFile() as output, sp.Popen(["docker","exec",G,*args],stdout=output,stderr=sp.STDOUT) as proc:
        while proc.poll() is None:
            if during and time.monotonic()-t >= seconds/2:
                during()
                during = None
            if time.monotonic()-t > seconds+45:
                proc.kill()
                raise RuntimeError("iperf timeout")
            peak = max(peak,sum(v[1] for v in sample(paths).values()))
            time.sleep(.25)
        output.seek(0)
        raw = output.read()
        if proc.returncode:
            raise RuntimeError(raw[-800:])
    after = sample(paths)
    duration = time.monotonic()-t
    cpu = {k:round((after[k][0]-before[k][0])*100/os.sysconf("SC_CLK_TCK")/duration,3) for k in paths}
    end = json.loads(raw)["end"]
    recv = end["sum_received"]
    row = dict(rx_mbps=recv["bits_per_second"]/1e6, tx_mbps=end["sum_sent"]["bits_per_second"]/1e6,
               cpu=cpu, cpu_pct=sum(cpu.values()), rss_mib=round(peak,3), seconds=recv["seconds"])
    assert recv["bytes"] > 0 and recv["seconds"] >= seconds-1 and during is None
    if proto == "udp":
        row.update(loss_pct=recv["lost_percent"], packets=recv["packets"], lost=recv["lost_packets"])
    print(proto, row, flush=True)
    return row


def exercise(d, origin, bins):
    factor = sys.argv[3]
    assert factor in ("SB", "HY")
    node(G,"nft","-f","-",data=controls.AUDIT)
    lab.traffic("A before alternating measurements", origin)
    for n in (G,E):
        print(n,node(n,"wg","--version").stdout.decode())
    server = sp.Popen(["ip","netns","exec",lab.O,"iperf3","-s","-B",lab.ORIGIN,"-p",str(PORT)],
                      stdout=sp.DEVNULL)
    current = "A"
    try:
        with Path(sys.argv[4]).open("x") as output:
            for rate in (100,230):
                for pair, order in enumerate(("AB","BA","AB"),1):
                    for label in order:
                        variant = "A" if label == "A" else factor
                        print("PAIR",factor,rate,pair,variant,flush=True)
                        if variant != current:
                            controls.switch(bins, factor, variant)
                            current = variant
                            lab.wait_for(lab.probe)
                        prefix = f'r18-{time.monotonic_ns()}'
                        probe = node(G,"python3","-c",PROBES,prefix,timeout=110)
                        values = json.loads(probe.stdout)
                        audit = [x for x in (origin/"doh.log").read_text().splitlines() if prefix in x]
                        assert sorted(audit) == sorted(f"93.184.216.35 {prefix}-{i}.rolling-ci.test A" for i in range(40))
                        row = dict(factor=factor,variant=variant,rate=rate,pair=pair,**values)
                        for proto in ("tcp","udp"):
                            row[proto] = stream(rate,proto)
                        controls.audit()
                        print(json.dumps(row),file=output,flush=True)
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    lab.main(sys.modules[__name__])
