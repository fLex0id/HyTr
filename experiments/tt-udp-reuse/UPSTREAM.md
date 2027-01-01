# Reuse the direct UDP multiplexer receive buffer

**Draft for TrustTunnel upstream; not submitted.** This is a standalone
source fix based on TrustTunnel Server v1.3.1
(`113cdc89559b9d2698e1477b3d0af89e95c0b7cf`), not a change to the
HTTP/2 flow-control algorithm, socket sizes, protocol or libc.

## Problem

The direct forwarding path in
[`MultiplexerSource::read_pending_socket`](https://github.com/TrustTunnel/TrustTunnel/blob/113cdc89559b9d2698e1477b3d0af89e95c0b7cf/lib/src/udp_forwarder.rs#L99-L125)
allocates a `Vec::with_capacity(MAX_UDP_PAYLOAD_SIZE)` on every
receive attempt (65,508 bytes), including attempts returning
`WouldBlock`. It transfers that oversized allocation into an owned
`Bytes` even for small datagrams. In the static musl Linux build,
a sustained stream of small UDP datagrams was observed to induce
almost one 65,536-byte mmap/munmap pair per packet.

A controlled comparison used the same source revision, Rust 1.95.0,
Zig 0.15.2, Cargo.lock and x86_64-unknown-linux-musl target; only the
receive buffer change differed. The test was direct TrustTunnel
Client 1.3.0 / Server 1.3.1 over HTTP/2 + TLS on a laboratory LAN
(no WireGuard, Hysteria2, or additional server cascade). UDP payload
1060 bytes, reverse iperf3 3.18, 200 Mbit/s, 1 ms pacing, 2 s warm-up,
15 s measurement. In the direct UDP control the receiver sustained
200 Mbit/s. In the matched unpatched/patched musl pair:

| | Unpatched | Patched |
|---|---:|---:|
| Useful UDP throughput (two valid runs), Mbit/s | 49.73 / 52.43 | 199.25 / 199.42 |
| Datagram losses, % | 74.85 / 73.71 | 0.374 / 0.283 |
| 65,536-byte mmap calls, separate traced run | 399,817 | 1 |
| 65,536-byte munmap calls, separate traced run | 399,817 | 0 |

The syscall trace is separate from the credited throughput runs;
the traced patched run is not used as a throughput result.
The official signed endpoint ELF independently showed 401,306
matching pairs. These observations identify the receive allocation
cycle as a proven bottleneck in this configuration, not as the only
possible UDP loss mechanism in all configurations. The complete
end-to-end multi-component HYTR path still had residual loss; this
patch is not proposed as a fix for all UDP performance issues.

Evidence: [controlled source comparison](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01/raw/source-patch-a1.json),
[build provenance](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01/raw/source-build-info.txt),
[stock trace](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01/raw/A1-200-stock-allocator-profile/allocator-counters.txt),
[A trace](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01/raw/A1-200-built-a-allocator-profile/allocator-counters.txt),
[B trace](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01/raw/A1-200-built-b-allocator-profile/allocator-counters.txt).

## Minimal fix

Keep a lazily allocated `Vec<u8>` in `MultiplexerSource`, clear
its logical length before each receive and reserve the original
capacity. Copy only the received payload into an independently
owned `Bytes`. The mutable receive buffer belongs exclusively to
the source, not its shared socket map or sink. No lock is held for
receiving, reserving, or copying; the existing socket/error handling
and returned metadata remain unchanged. No `unsafe`, new dependency,
pool, queue, retry or protocol change.

The pinned Tokio implementation advances the BufMut length by
the actual received count; `Bytes::copy_from_slice` makes an
independent copy. Empty datagrams remain valid datagrams. The existing
receive ceiling (65,508 bytes) is smaller than the physical IPv6 UDP
maximum (65,527 without extension headers); this change deliberately
does not modify that pre-existing limitation.

Trade-off: each source that has attempted a receive retains up to
the original receive allocation (nominal 65,508 bytes) until source
drop, even if its UDP associations later become idle/expire.
This is one buffer per direct UDP multiplexer, not per destination or
packet. The allocation is lazy. At 1,024 warm multiplexers, reserved
payload capacity is 63.9727 MiB before allocator overhead; actual
RSS depends on pages touched. The additional copy is limited to the
actual received payload. No claim is made that this is zero-copy.

## Reproduction / review

```bash
git clone https://github.com/TrustTunnel/TrustTunnel.git
cd TrustTunnel
git checkout --detach 113cdc89559b9d2698e1477b3d0af89e95c0b7cf
git apply --check /path/to/udp-reuse-receive-buffer.patch
git apply /path/to/udp-reuse-receive-buffer.patch
cargo test --locked --workspace
```

The minimal patch is [udp-reuse-receive-buffer.patch](udp-reuse-receive-buffer.patch).
The separate regression fixtures exercise real connected UDP sockets,
including empty / 1-byte / ordinary / maximum supported IPv4+IPv6
datagrams, alternating lengths, retention of prior returned payloads,
interleaved associations, a cancelled read, non-blocking receive,
socket teardown and a bounded multi-multiplexer memory observation.
They can be appended to `lib/src/udp_forwarder.rs` in a disposable
test checkout; the production patch does not contain test-only tools.

The original reproduction command (after establishing a local SOCKS
test route with the official client and the isolated origin) was:

```bash
iperf3 -c 127.0.0.1 -p 18085 -R -u -l 1060 -b 200M \
  --pacing-timer 1000 -O 2 -t 15 --window 208K -J
```

No HTTP/2 credit-wait patch or libc change is included. This proposal
is for the upstream review of the receive allocation defect only.

### Independent regression evidence

The full pinned upstream workspace suite completed 364 tests successfully
with zero failures; the explicit multiplexer-memory test is excluded from
that suite and executed separately. On the native x86_64 musl test build,
the four common real-socket tests passed on A and B, and the B-specific
ownership/WouldBlock/error-cleanup test passed. Both builds reproduced
the existing 65,508-byte IPv6 receive ceiling. The 1,024-multiplexer test
confirmed FD release and release of the working allocation on source drop.
See the acceptance report and evidence index for exact job IDs and memory
measurements.

### Current upstream branch

As of 2027-01-02 (Moscow time), upstream master
[`fadeef9653575f9ca2127c76524a68e0ab782c96`](https://github.com/TrustTunnel/TrustTunnel/commit/fadeef9653575f9ca2127c76524a68e0ab782c96)
still allocates the same full receive buffer in the read path. Its
multiplexer structure has changed, so the 1.3.1 patch does not apply
verbatim. A separate [rebased source-only patch](udp-reuse-receive-buffer-upstream-master.patch)
was mechanically prepared for that exact revision and passes
`git apply --check` and `git diff --check` against the pinned file.
It makes the same three changes and leaves all newer fields untouched.
The master variant is **not built or regression-tested here**;
request the usual upstream CI before merging. All measured numbers
and static deployment candidates refer only to v1.3.1.

The same regression set also passed on native aarch64 musl: four
common tests for A and B, the ownership case for B, and the separate
memory test for both variants. The full static v1.3.1 endpoint built
twice byte-for-byte identically on each architecture. Measured memory
for 1,024 warm multiplexers on AMD64 and ARM64 showed approximately
4.72 MiB resident growth after one byte per multiplexer and 64.25 MiB
after one maximum IPv4 datagram per multiplexer relative to the cold
connected state; dropping sources releases the bulk of memory.
No production deployment or submission has been performed.
