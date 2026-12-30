# Historical laboratories

R18 runs manually on the [stage 1 revision](https://github.com/fLex0id/HyTr/tree/5456962e3afb738f19b915f972656f110d24bb0c). Use that revision for the original A/B fixtures and queue experiments. The current rolling update check accepts only the pinned release and the candidate built from source.

## Experimental QUIC queues

Not a release, not installed by HYTR, no main changes. Compare same-source Hysteria 2.14.0 baseline to q2048, with the exact dependency from go.mod. Two queue constants only. Native x86_64 benchmark, cross-built arm64 (not runtime-tested). Real IPv6 reverse HY2 + WireGuard using existing renderer, no obfuscation for the initial controlled experiment; nominal 39 ms RTT, 1 Gbit/s, three alternating A/B trials at each of 100/230/500 Mbit/s, UDP payload 1060, MTU 1120. Record goodput, loss, jitter, RTT p95, CPU/RSS and kernel UDP errors. No production VPS touched. CI environment cannot replicate production CPU scheduling or network. End-to-end loss is not directly attributable to the queue without tracing. Do not deploy experimental binaries before review.
