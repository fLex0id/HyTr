package link

import (
	"context"
	"crypto/subtle"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"io"
	"net"
	"net/netip"
	"sync"
	"time"
)

type SOCKS struct {
	l           *net.TCPListener
	secret      []byte
	first, last uint16
	current     func() *Session
	sem         chan struct{}
	mu          sync.Mutex
	relays      map[uint16]bool
	next        uint16
	ctx         context.Context
	wg          sync.WaitGroup
}

func ListenSOCKS(ctx context.Context, port, first, last uint16, secret []byte, current func() *Session) (*SOCKS, error) {
	l, e := net.ListenTCP("tcp4", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: int(port)})
	if e != nil {
		return nil, e
	}
	return &SOCKS{l: l, secret: append([]byte(nil), secret...), first: first, last: last, current: current, sem: make(chan struct{}, 64), relays: map[uint16]bool{}, next: first, ctx: ctx}, nil
}
func (x *SOCKS) Addr() net.Addr { return x.l.Addr() }
func (x *SOCKS) Run() {
	stop := context.AfterFunc(x.ctx, func() { x.l.Close() })
	defer stop()
	defer x.wg.Wait()
	for {
		c, e := x.l.AcceptTCP()
		if e != nil {
			return
		}
		select {
		case x.sem <- struct{}{}:
		default:
			c.Close()
			continue
		}
		x.wg.Add(1)
		go func() { defer x.wg.Done(); x.handle(c) }()
	}
}
func reply(c io.Writer, code wire.Code, bound wire.Addr) error {
	if code != wire.OK {
		bound = wire.Addr{IP: netip.IPv4Unspecified()}
	}
	b := wire.AppendAddr([]byte{5, wire.REP(code), 0}, bound)
	return wire.WriteFull(c, b)
}
func greeting(c *net.TCPConn, secret []byte) (byte, wire.Addr, error) {
	var h [4]byte
	if _, e := io.ReadFull(c, h[:2]); e != nil || h[0] != 5 || h[1] == 0 {
		return 0, wire.Addr{}, wire.ErrInvalid
	}
	var methods [255]byte
	n := int(h[1])
	if _, e := io.ReadFull(c, methods[:n]); e != nil {
		return 0, wire.Addr{}, e
	}
	ok := false
	for _, v := range methods[:n] {
		ok = ok || v == 2
	}
	if !ok {
		wire.WriteFull(c, []byte{5, 255})
		return 0, wire.Addr{}, wire.ErrInvalid
	}
	if e := wire.WriteFull(c, []byte{5, 2}); e != nil {
		return 0, wire.Addr{}, e
	}
	if _, e := io.ReadFull(c, h[:2]); e != nil || h[0] != 1 || h[1] == 0 {
		return 0, wire.Addr{}, wire.ErrInvalid
	}
	var username, password [255]byte
	ul := int(h[1])
	if _, e := io.ReadFull(c, username[:ul]); e != nil {
		return 0, wire.Addr{}, e
	}
	if _, e := io.ReadFull(c, h[:1]); e != nil {
		return 0, wire.Addr{}, e
	}
	pl := int(h[0])
	if _, e := io.ReadFull(c, password[:pl]); e != nil {
		return 0, wire.Addr{}, e
	}
	if subtle.ConstantTimeCompare(username[:ul], []byte("hytr-link"))&subtle.ConstantTimeCompare(password[:pl], secret) != 1 {
		wire.WriteFull(c, []byte{1, 1})
		return 0, wire.Addr{}, errors.New("SOCKS auth")
	}
	if e := wire.WriteFull(c, []byte{1, 0}); e != nil {
		return 0, wire.Addr{}, e
	}
	if _, e := io.ReadFull(c, h[:3]); e != nil || h[0] != 5 || h[2] != 0 {
		return 0, wire.Addr{}, wire.ErrInvalid
	}
	cmd := h[1]
	if cmd != 1 && cmd != 3 {
		reply(c, wire.Unsupported, wire.Addr{})
		return 0, wire.Addr{}, wire.ErrInvalid
	}
	a, e := wire.ReadAddr(c, cmd == 3)
	if e != nil {
		reply(c, wire.BadAddress, wire.Addr{})
		return 0, wire.Addr{}, e
	}
	return cmd, a, nil
}
func (x *SOCKS) relay() (*net.UDPConn, func(), error) {
	for i := 0; i <= int(x.last)-int(x.first); i++ {
		x.mu.Lock()
		p := x.next
		if x.next == x.last {
			x.next = x.first
		} else {
			x.next++
		}
		if x.relays[p] {
			x.mu.Unlock()
			continue
		}
		x.relays[p] = true
		x.mu.Unlock()
		release := func() { x.mu.Lock(); delete(x.relays, p); x.mu.Unlock() }
		c, e := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: int(p)})
		if e != nil {
			release()
			continue
		}
		if e = c.SetReadBuffer(64 << 10); e != nil {
			c.Close()
			release()
			return nil, nil, e
		}
		if e = c.SetWriteBuffer(64 << 10); e != nil {
			c.Close()
			release()
			return nil, nil, e
		}
		return c, release, nil
	}
	return nil, nil, errors.New("relay limit")
}
func (x *SOCKS) handle(c *net.TCPConn) {
	ownsConn := true
	defer func() {
		if ownsConn {
			c.Close()
		}
	}()
	stop := context.AfterFunc(x.ctx, func() { c.Close() })
	defer stop()
	held := true
	defer func() {
		if held {
			<-x.sem
		}
	}()
	c.SetDeadline(time.Now().Add(5 * time.Second))
	cmd, a, e := greeting(c, x.secret)
	if e != nil {
		return
	}
	// Handshake cancellation may close normally; after a valid TCP CONNECT,
	// listener cancellation must not race pipe cancellation with a clean FIN.
	// Keep UDP association-control socket behavior unchanged.
	if cmd == 1 {
		stop()
		stopTCP := context.AfterFunc(x.ctx, func() { abortTCP(c) })
		defer stopTCP()
	}
	s := x.current()
	if s == nil || !s.Ready() {
		reply(c, wire.NotReady, wire.Addr{})
		return
	}
	o, code := s.reserve(0, cmd == 3)
	if code != wire.OK {
		reply(c, code, wire.Addr{})
		return
	}
	// Track the admitted client handler in the generation, not merely listener.
	transfer := s.Spawn(func() {
		defer s.release(o)
		defer c.Close()
		cancel := context.AfterFunc(o.ctx, func() {
			if cmd == 1 {
				abortTCP(c)
			} else {
				c.Close()
			}
		})
		defer cancel()
		c.SetDeadline(time.Now().Add(12 * time.Second))
		if cmd == 1 {
			st, r, b := s.openRemote(o, &a)
			if r != wire.OK {
				s.m.Inc("tcp_open_fail")
				reply(c, r, wire.Addr{})
				return
			}
			if e := reply(c, wire.OK, b); e != nil {
				st.Reset(wire.IO)
				return
			}
			s.m.Inc("tcp_open_ok")
			s.pipe(o, c, st)
			return
		}
		u, release, e := x.relay()
		if e != nil {
			reply(c, wire.Limit, wire.Addr{})
			return
		}
		defer release()
		defer u.Close()
		st, r, _ := s.openRemote(o, nil)
		if r != wire.OK {
			reply(c, r, wire.Addr{})
			return
		}
		s.gatewayUDP(o, st, c, u)
	})
	if !transfer {
		s.release(o)
		reply(c, wire.NotReady, wire.Addr{})
		return
	}
	// After CONNECT the session worker (including its abort callback) is the
	// sole owner. The listener must not race it with a normal close when the
	// operation context is canceled. UDP control socket behavior is unchanged.
	if cmd == 1 {
		ownsConn = false
	}
	// Transfer ownership: the session worker now owns the socket. Wait until it
	// closes, rather than closing it at handshake return. The handshake slot is free.
	<-x.sem
	held = false
	<-o.ctx.Done()
}
