package link

import (
	"context"
	"net"
	"net/netip"
	"testing"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
	"github.com/fLex0id/HyTr/hytr-link/internal/metrics"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
)

// No data-plane test or production bypass: the fixture cannot open user sockets.
type noDataEgress struct{ ready bool }

func (e noDataEgress) Ready() (bool, byte) {
	if e.ready {
		return true, 0
	}
	return false, 2
}
func (noDataEgress) Reserve() bool { return false }
func (noDataEgress) Release()      { panic("no fixture egress") }
func (noDataEgress) DialReserved(context.Context, string, wire.Addr) (net.Conn, error) {
	panic("no fixture egress")
}

func TestApplicationNegotiationAndShutdown(t *testing.T) {
	for _, addr := range []string{"127.0.0.1:0", "[::1]:0"} {
		t.Run(addr, func(t *testing.T) {
			for _, ready := range []bool{false, true} {
				name := "not_ready"
				if ready {
					name = "ready"
				}
				t.Run(name, func(t *testing.T) {
					ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
					defer cancel()
					var pair [16]byte
					for i := range pair {
						pair[i] = byte(i)
					}
					pairHex := "000102030405060708090a0b0c0d0e0f"
					g, gk, e := identity.New("gateway", pairHex, time.Now())
					if e != nil {
						t.Fatal(e)
					}
					x, xk, e := identity.New("exit", pairHex, time.Now())
					if e != nil {
						t.Fatal(e)
					}
					gt, e := identity.TLS("gateway", pairHex, g, gk, [][]byte{x})
					if e != nil {
						t.Fatal(e)
					}
					xt, e := identity.TLS("exit", pairHex, x, xk, [][]byte{g})
					if e != nil {
						t.Fatal(e)
					}
					a, e := transport.Bind(netip.MustParseAddrPort(addr))
					if e != nil {
						t.Fatal(e)
					}
					defer transport.Close(a)
					b, e := transport.Bind(netip.MustParseAddrPort(addr))
					if e != nil {
						t.Fatal(e)
					}
					defer transport.Close(b)
					l, e := transport.Listen(a, gt, nil)
					if e != nil {
						t.Fatal(e)
					}
					defer l.Close()
					type negotiated struct {
						s *Session
						e error
					}
					ch := make(chan negotiated, 1)
					go func() {
						tr, e := l.Accept(ctx)
						if e != nil {
							ch <- negotiated{nil, e}
							return
						}
						s, e := NewSession(ctx, "gateway", pair, 1, tr, nil, &metrics.M{})
						ch <- negotiated{s, e}
					}()
					tr, e := transport.Dial(ctx, b, a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(), xt)
					if e != nil {
						t.Fatal(e)
					}
					exit, e := NewSession(ctx, "exit", pair, 1, tr, noDataEgress{ready}, &metrics.M{})
					if e != nil {
						t.Fatal(e)
					}
					got := <-ch
					if got.e != nil {
						t.Fatal(got.e)
					}
					gateway := got.s
					if exit.Ready() != ready || gateway.Ready() != ready {
						t.Fatal("admission mismatch")
					}
					go gateway.Run()
					go exit.Run()
					gateway.Stop()
					for _, s := range []*Session{gateway, exit} {
						select {
						case <-s.Done():
						case <-time.After(5 * time.Second):
							t.Fatal("did not release generation")
						}
					}
				})
			}
		})
	}
}
