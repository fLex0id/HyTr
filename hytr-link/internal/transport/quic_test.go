package transport

import (
	"bytes"
	"context"
	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
	"io"
	"net"
	"net/netip"
	"testing"
	"time"
)

func TestOfficialQUICReverseAndPin(t *testing.T) {
	for _, addr := range []string{"127.0.0.1:0", "[::1]:0"} {
		t.Run(addr, func(t *testing.T) {
			for _, wrong := range []bool{false, true} {
				t.Run(map[bool]string{false: "authorized", true: "wrong_leaf"}[wrong], func(t *testing.T) {
					ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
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
					pin := x
					if wrong {
						pin, _, _ = identity.New("exit", p, time.Now())
					}
					gt, e := identity.TLS("gateway", p, g, gk, [][]byte{pin})
					if e != nil {
						t.Fatal(e)
					}
					xt, e := identity.TLS("exit", p, x, xk, [][]byte{g})
					if e != nil {
						t.Fatal(e)
					}
					a, e := Bind(netip.MustParseAddrPort(addr))
					if e != nil {
						t.Fatal(e)
					}
					defer Close(a)
					b, e := Bind(netip.MustParseAddrPort(addr))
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
					if wrong {
						if e == nil {
							defer exit.Close(0)
						}
						select {
						case s := <-ch:
							if s != nil {
								t.Fatal("unauthorized peer accepted")
							}
						case <-time.After(800 * time.Millisecond):
						}
						return
					}
					if e != nil {
						t.Fatal(e)
					}
					defer exit.Close(0)
					var gate Session
					select {
					case gate = <-ch:
					case <-ctx.Done():
						t.Fatal(ctx.Err())
					}
					if gate == nil {
						t.Fatal("no server session")
					}
					defer gate.Close(0)
					for _, pair := range [][2]Session{{exit, gate}, {gate, exit}} {
						s, e := pair[0].Open(ctx)
						if e != nil {
							t.Fatal(e)
						}
						s.SetWriteDeadline(time.Now().Add(time.Second))
						if _, e = s.Write([]byte("reverse")); e != nil {
							t.Fatal(e)
						}
						if e = s.CloseWrite(); e != nil {
							t.Fatal(e)
						}
						r, e := pair[1].Accept(ctx)
						if e != nil {
							t.Fatal(e)
						}
						r.SetReadDeadline(time.Now().Add(time.Second))
						got, e := io.ReadAll(r)
						if e != nil || string(got) != "reverse" {
							t.Fatal(string(got), e)
						}
						r.CloseWrite()
						r.Release()
						s.Release()
						msg := bytes.Repeat([]byte{0x5a}, 1112)
						if e = pair[0].Send(msg); e != nil {
							t.Fatal(e)
						}
						got, e = pair[1].Receive(ctx)
						if e != nil || !bytes.Equal(got, msg) {
							t.Fatal(len(got), e)
						}
						if e = pair[0].Send(append(msg, 0)); e != ErrMessageTooLarge {
							t.Fatal("size", e)
						}
					}
				})
			}
		})
	}
}
