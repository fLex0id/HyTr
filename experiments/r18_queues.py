"""Original reverse UDP profile, with an independent unencapsulated capacity check."""
import contextlib
import json
import os
import time
import benchmark_quic_queues as q


def control():
    with contextlib.ExitStack() as stack:
        for n in (q.G, q.E):
            q.run("ip", "netns", "add", n)
            stack.callback(q.clean, n)
            q.go(n, "ip", "link", "set", "lo", "up")
        q.run("ip", "link", "add", "qg", "type", "veth", "peer", "name", "qe")
        for n, dev, ip in ((q.G, "qg", q.G6), (q.E, "qe", q.E6)):
            q.run("ip", "link", "set", dev, "netns", n)
            q.go(n, "ip", "link", "set", dev, "up")
            q.go(n, "ip", "-6", "addr", "add", ip + "/64", "dev", dev, "nodad")
            q.go(n, "tc", "qdisc", "replace", "dev", dev, "root", "netem",
                 "limit", "20000", "delay", "19.5ms", "rate", "1gbit")
        q.start(stack, "control", q.ns(q.E, "iperf3", "-s", "-1", "-B", q.E6), q.RESULT)
        time.sleep(.3)
        data = json.loads(q.read(q.G, "iperf3", "-6", "-c", q.E6, "-R", "-u",
                                 "-b", "550M", "-l", "1060", "-t", "5", "-O", "2", "-J"))
        recv = data["end"]["sum_received"]
        print("CONTROL", recv["bits_per_second"]/1e6, "Mbit/s", recv["lost_percent"], "% loss")
        return recv["bits_per_second"] >= 500e6


if __name__ == "__main__":
    assert os.geteuid() == 0 and os.environ["GITHUB_ACTIONS"] == "true"
    q.RESULT.mkdir(exist_ok=True)
    levels = (100, 230, 500) if control() else (100, 230)
    print("A=q2048-r1 B=official 2.14.1", levels)
    with (q.RESULT / "queues.jsonl").open("x") as out:
        for rate in levels:
            for i, order in enumerate(("AB", "BA", "AB"), 1):
                for variant in order:
                    row = q.measure(variant, rate, i)
                    for key in ("wg_before", "wg_after"):
                        row.pop(key)
                    print(json.dumps(row), file=out, flush=True)
