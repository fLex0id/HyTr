package link

import (
	"bytes"
	"context"
	"net/netip"
	"testing"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/metrics"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
)

// In-memory fixture: no sockets, user traffic, or production guard bypass.
func fixture(t *testing.T) (*udpEngine, *association) {
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)
	s := &Session{ctx: ctx, cancel: cancel, m: &metrics.M{}, role: "exit"}
	u := newUDP(s)
	octx, ocancel := context.WithCancel(ctx)
	a := u.register(&operation{id: 1, udp: true, ctx: octx, cancel: ocancel}, nil)
	return u, a
}
func fixtureTarget(u *udpEngine, a *association, k wire.Addr, ready bool) *target {
	ctx, cancel := context.WithCancel(a.o.ctx)
	t := &target{a: a, key: k, ctx: ctx, cancel: cancel, ready: ready, writer: true, wake: make(chan struct{}, 1), deadline: time.Now().Add(targetTTL), last: time.Now()}
	a.targets[k] = t
	u.targetCount++
	return t
}
func metric(u *udpEngine, k string) uint64 { return u.s.m.Snapshot()[k].(uint64) }
func feed(t *testing.T, u *udpEngine, logical []byte, seq uint64, index int) {
	raw, e := wire.MakeFragment(make([]byte, 0, wire.MaxMessage), 1, seq, logical, index)
	if e != nil {
		t.Fatal(e)
	}
	f, e := wire.ParseFragment(raw)
	if e != nil {
		t.Fatal(e)
	}
	u.fragment(f, raw)
}
func TestReassemblyReorderDuplicateAndExpiry(t *testing.T) {
	u, a := fixture(t)
	k := wire.Addr{IP: netip.MustParseAddr("8.8.8.8"), Port: 53}
	fixtureTarget(u, a, k, true)
	b := append(wire.AppendAddr(nil, k), bytes.Repeat([]byte{0x71}, 4096)...)
	feed(t, u, b, 2, 0)
	feed(t, u, b, 2, 0)
	feed(t, u, b, 2, 3)
	feed(t, u, b, 2, 2)
	feed(t, u, b, 2, 1)
	if len(u.rx.q) != 1 || !bytes.Equal(u.rx.q[0].data[3:], b) || u.pending != 0 {
		t.Fatal("reassembly")
	}
	small := append(wire.AppendAddr(nil, k), 1)
	feed(t, u, small, 1, 0)
	feed(t, u, small, 1, 0)
	if len(u.rx.q) != 2 || metric(u, "udp_reordered") != 1 || metric(u, "udp_duplicate") != 1 || metric(u, "udp_fragment_dup") != 1 {
		t.Fatal(u.s.m.Snapshot())
	}
	feed(t, u, b, 3, 0)
	u.expireLocked(time.Now().Add(assemblyTTL + time.Millisecond))
	if u.pending != 0 || metric(u, "udp_reassembly_expired") != 1 {
		t.Fatal("expiry")
	}
	feed(t, u, b, 3, 1)
	if u.pending != 0 {
		t.Fatal("expired seq reallocated")
	}
}
func TestSharedQueueNoPerAssociationCapAndParkedEviction(t *testing.T) {
	u, a := fixture(t)
	k := wire.Addr{Domain: "example.invalid", Port: 53}
	p := fixtureTarget(u, a, k, false)
	r := wire.Addr{IP: netip.MustParseAddr("8.8.8.8"), Port: 53}
	fixtureTarget(u, a, r, true)
	parked := make([]byte, 0)
	parked = append(wire.AppendAddr(parked, k), 1, 2)
	ready := append(wire.AppendAddr(nil, r), 3, 4)
	for i := 1; i <= 32; i++ {
		feed(t, u, parked, uint64(i), 0)
	}
	if len(u.rx.q) != 32 || metric(u, "udp_dns_deferred") != 32 {
		t.Fatal("premature DNS drop")
	}
	feed(t, u, ready, 33, 0)
	if len(u.rx.q) != 33 || metric(u, "udp_dns_evicted") != 0 {
		t.Fatal("eviction before pressure")
	}
	for i := 34; i <= 64; i++ {
		feed(t, u, parked, uint64(i), 0)
	}
	feed(t, u, ready, 65, 0)
	if len(u.rx.q) != 64 || metric(u, "udp_dns_evicted") != 1 || metric(u, "udp_queue_full_rx") != 1 || p.closed {
		t.Fatal("eviction", u.s.m.Snapshot())
	}
	for _, q := range u.rx.q {
		if q.seq == 64 {
			t.Fatal("newest parked not evicted")
		}
	}
	feed(t, u, parked, 66, 0)
	if len(u.rx.q) != 64 || metric(u, "udp_queue_full_rx") != 2 {
		t.Fatal("overload")
	}
	u.closeAssocLocked(a)
	if len(u.rx.q) != 0 || u.rx.bytes != 0 || u.targetCount != 0 {
		t.Fatal("release")
	}
}
func TestTXSharedLimits(t *testing.T) {
	u, a := fixture(t)
	k := wire.Addr{IP: netip.MustParseAddr("8.8.8.8"), Port: 53}
	for i := 0; i < 65; i++ {
		u.enqueueTX(a, k, []byte{1})
	}
	if len(u.tx.q) != 64 || metric(u, "udp_queue_full_tx") != 1 || a.seq != 65 {
		t.Fatal("packet cap")
	}
	u.closeAssoc(a)
	if len(u.tx.q) != 0 || u.tx.bytes != 0 {
		t.Fatal("release")
	}
}
