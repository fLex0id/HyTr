package transport

import (
	"context"
	"net"
	"net/netip"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
)

// Blackhole after handshake, not a synthetic application queue. Only component
// traffic, no SOCKS or user socket. Verify a pending library call really stalls.
func TestCloseReleasesBlockedIPv6Datagram(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	p := "000102030405060708090a0b0c0d0e0f"
	g, gk, e := identity.New("gateway", p, time.Now())
	if e != nil {
		t.Fatal(e)
	}
	x, xk, e := identity.New("exit", p, time.Now())
	if e != nil {
		t.Fatal(e)
	}
	gt, e := identity.TLS("gateway", p, g, gk, [][]byte{x})
	if e != nil {
		t.Fatal(e)
	}
	xt, e := identity.TLS("exit", p, x, xk, [][]byte{g})
	if e != nil {
		t.Fatal(e)
	}
	a, e := Bind(netip.MustParseAddrPort("[::1]:0"))
	if e != nil {
		t.Fatal(e)
	}
	defer Close(a)
	b, e := Bind(netip.MustParseAddrPort("[::1]:0"))
	if e != nil {
		t.Fatal(e)
	}
	defer Close(b)
	l, e := Listen(a, gt, nil)
	if e != nil {
		t.Fatal(e)
	}
	defer l.Close()
	ch := make(chan Session, 1)
	go func() { s, _ := l.Accept(ctx); ch <- s }()
	exit, e := Dial(ctx, b, a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(), xt)
	if e != nil {
		t.Fatal(e)
	}
	gate := <-ch
	if gate == nil {
		t.Fatal("handshake")
	}
	// Closing the peer's *UDP socket*, not sending an application close.
	// Peer session is subsequently cleaned up by its own transport.
	_ = a.Conn.Close()
	var started, completed atomic.Uint64
	done := make(chan error, 1)
	go func() {
		buf := make([]byte, 1112)
		for {
			started.Add(1)
			e := exit.Send(buf)
			if e != nil {
				done <- e
				return
			}
			completed.Add(1)
		}
	}()
	defer exit.Close(0)
	deadline := time.Now().Add(4 * time.Second)
	stalled := false
	for time.Now().Before(deadline) {
		x := started.Load()
		y := completed.Load()
		if x > y {
			time.Sleep(150 * time.Millisecond)
			if x == started.Load() && y == completed.Load() {
				stalled = true
				break
			}
		}
		select {
		case e := <-done:
			t.Fatalf("fixture did not reproduce a blocked SendDatagram: %v", e)
		default:
		}
		time.Sleep(10 * time.Millisecond)
	}
	if !stalled {
		t.Fatal("did not reproduce blocked SendDatagram")
	}
	now := time.Now()
	_ = exit.Close(0)
	select {
	case e := <-done:
		if e == nil {
			t.Fatal("unexpected success")
		}
		t.Logf("blocked send released in %v, accepted frames %d", time.Since(now), completed.Load())
	case <-time.After(5 * time.Second):
		t.Fatal("blocked SendDatagram not released in 5s")
	}
}
