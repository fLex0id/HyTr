# Upstream TCP half-close reproducer (external blocker, C1 accepted)

**Draft materials only; no upstream issue submitted.** This does not depend on
HYTR, HYTR-Link, WireGuard, TrustTunnel, or deployment equipment. Use an isolated
Linux VM/runner, official releases, Python 3, OpenSSL and iproute2.

Pinned tested binaries, Linux AMD64:
- sing-box 1.14.12: `e65b2468a3da341e2e12f0497014d3ce8456d512483f512f4e629721e61ebe0c`.
- Hysteria2 2.14.1: `365d2ad2c8c3c5318930ed85f9ed2c204154af4159da327d44253f66fc200115`.

Download the binaries from their official release pages, check SHA-256, chmod
0700, and run (from a path readable by root):
```bash
sudo unshare --net bash -c 'ip link set lo up; python3 "$1" "$2" "$3"' -- \
  "$PWD/repro-half-close.py" "$PWD/sing-box" "$PWD/hysteria"
```
The three runs use a direct TCP control, sing-box client/server and Hysteria2
client/server. Only loopback is available; ephemeral encrypted credentials
are created and discarded. There is no public network or proxy. The script
prints JSON including byte counts, SHA-256, terminal states and errors. It
does not treat a failed half-close as a failed setup; incomplete negotiation
raises an error. For broader 4 cross-pair / 3-scenario evidence, see C1.

## Draft report (send to each relevant project with its corresponding result)

Title: TCP half-close truncates origin response when SOCKS client uses shutdown(SHUT_WR)

Expected: client writes exactly 4 MiB, sends FIN on its local TCP write
direction, continues reading. Origin reads the request until EOF, then
writes 4 MiB. Both hashes match and opposite direction remains readable.
Normal FIN is not an abort of the opposite direction.

Observed in C1 (2026-12-31): direct TCP passed all three scenarios. With
sing-box 1.14.12 on both sides, the origin got all 4 MiB in reply-after-EOF,
but client received 0 bytes and clean EOF; origin write failed EPIPE.
The same result was observed with Hysteria2 2.14.1 as both endpoints and
with both crossed pairs. The full-duplex and early FIN scenarios also failed.
The C1 reproducer and two exact runs, with SHA-256 of every transfer:
[raw evidence](https://github.com/fLex0id/HyTr/tree/90406c4e3a03f9df2031ef063ca2e264666b3ad2/hytr-link/evidence/stage2/c1).

sing-box build: revision 68c269c0f816ab3740a29f8531ba544e56694506,
sing-quic bde8d2c8158b, SagerNet quic-go v0.61.0-sing-box-mod.16.
Relevant code:
- [ConnectionManager.finishConnectionCopy](https://github.com/SagerNet/sing-box/blob/68c269c0f816ab3740a29f8531ba544e56694506/route/conn.go#L312)
- [Hysteria2 clientConn](https://github.com/SagerNet/sing-quic/blob/bde8d2c8158b/hysteria2/client.go#L810):
  Close triggers CancelRead and Stream.Close; a separate CloseWrite is absent.
- [Hysteria2 serverConn](https://github.com/SagerNet/sing-quic/blob/bde8d2c8158b/hysteria2/service.go).

Hysteria2 CLI:
- [SOCKS5 handleTCP](https://github.com/HyNetworks/hysteria/blob/app/v2.14.1/app/internal/socks5/server.go#L140-L160)
- [server copyTwoWay](https://github.com/HyNetworks/hysteria/blob/app/v2.14.1/core/server/copy.go)
  waits for the first copy result and closes the TCP/stream pair.

The request is to preserve independent FIN/half-close and genuine resets,
not to silently discard errors. C1 did not modify any of these components.
No claim that issue #4780 (idle half-closed retention) fixes premature close.
