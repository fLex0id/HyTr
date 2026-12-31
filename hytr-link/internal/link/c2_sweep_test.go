package link

import (
	"context"
	"net"
	"net/netip"
	"testing"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/metrics"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
)

// In-memory READY relay fixture: no network or data-plane bypass.
// Hold the writer idle to exercise expiry and shared budget exactly.
func c2ReadyFixture(t *testing.T) (*udpEngine, *association) {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)
	s := &Session{ctx: ctx, cancel: cancel, m: &metrics.M{}, role: "gateway"}
	u := newUDP(s)
	octx, stop := context.WithCancel(ctx)
	a := u.register(&operation{id: 1, udp: true, ctx: octx, cancel: stop}, &net.UDPConn{})
	a.client = netip.MustParseAddrPort("127.0.0.1:12345")
	a.relayTarget.writer = true
	<-u.sweepWake // initial association admission
	return u, a
}

func c2ReadyPacket() []byte {
	return append(wire.AppendAddr([]byte{0, 0, 0}, wire.Addr{
		IP: netip.MustParseAddr("198.18.0.1"), Port: 53,
	}), 1, 2, 3)
}

func TestC2ReadyRXWakeOnlyWhenEarlier(t *testing.T) {
	u, a := c2ReadyFixture(t)
	now := time.Now()
	u.sweepDeadline = now.Add(readyTTL - time.Millisecond)
	for i := 1; i <= queuePackets; i++ {
		u.completed(a, uint64(i), c2ReadyPacket(), now)
	}
	select {
	case <-u.sweepWake:
		t.Fatal("later READY deadlines woke an already scheduled sweep")
	default:
	}
	if len(u.rx.q) != queuePackets || u.rx.bytes != queuePackets*(len(c2ReadyPacket())-3) {
		t.Fatal("shared RX admission changed")
	}
	u.completed(a, uint64(queuePackets+1), c2ReadyPacket(), now)
	if metric(u, "udp_queue_full_rx") != 1 || len(u.rx.q) != queuePackets {
		t.Fatal("RX capacity changed")
	}
	u.expireLocked(now.Add(readyTTL - time.Nanosecond))
	if len(u.rx.q) != queuePackets {
		t.Fatal("premature expiry")
	}
	u.expireLocked(now.Add(readyTTL))
	if len(u.rx.q) != 0 || u.rx.bytes != 0 || metric(u, "udp_queue_expired") != queuePackets {
		t.Fatal("READY TTL or accounting changed")
	}

	u.sweepDeadline = now.Add(time.Second)
	u.completed(a, 100, c2ReadyPacket(), now)
	select {
	case <-u.sweepWake:
	default:
		t.Fatal("earlier READY deadline failed to wake sweep")
	}
	u.sweepDeadline = time.Time{}
	u.completed(a, 101, c2ReadyPacket(), now)
	select {
	case <-u.sweepWake:
	default:
		t.Fatal("no armed timer: missed wake")
	}
	u.closeAssoc(a)
	if len(u.rx.q) != 0 || u.rx.bytes != 0 {
		t.Fatal("association close leaked RX budget")
	}
}

func TestC2EarlierREADYDeadlineExpiresWithRunningSweeper(t *testing.T) {
	u, a := c2ReadyFixture(t)
	u.s.Spawn(u.sweepLoop)
	t.Cleanup(func() {
		u.s.cancel()
		done := make(chan struct{})
		go func() { u.s.wg.Wait(); close(done) }()
		select {
		case <-done:
		case <-time.After(5 * time.Second):
			t.Error("sweeper not stopped")
		}
	})
	// Wait for the long association-idle timer to be published.
	limit := time.Now().Add(time.Second)
	for {
		u.mu.Lock()
		armed := u.sweepDeadline
		if !armed.IsZero() {
			now := time.Now()
			if armed.Before(now.Add(time.Second)) {
				u.mu.Unlock()
				t.Fatal("unexpected initial deadline")
			}
			u.completed(a, 1, c2ReadyPacket(), now)
			u.mu.Unlock()
			break
		}
		u.mu.Unlock()
		if time.Now().After(limit) {
			t.Fatal("sweeper did not arm")
		}
		time.Sleep(time.Millisecond)
	}
	limit = time.Now().Add(2 * time.Second)
	for {
		u.mu.Lock()
		n := len(u.rx.q)
		u.mu.Unlock()
		if n == 0 {
			if metric(u, "udp_queue_expired") != 1 {
				t.Fatal("wrong terminal reason")
			}
			break
		}
		if time.Now().After(limit) {
			t.Fatal("missed earlier READY deadline")
		}
		time.Sleep(5 * time.Millisecond)
	}
}
