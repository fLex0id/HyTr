package link

import (
	"context"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/policy"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"io"
	"net"
	"net/netip"
	"time"
)

type streamWriter interface {
	io.Writer
	SetWriteDeadline(time.Time) error
}
type streamReader interface {
	io.Reader
	SetReadDeadline(time.Time) error
}

const tcpIdle = 604800 * time.Second

func pump(dst streamWriter, src streamReader, add func(uint64)) error {
	var b [16 << 10]byte
	for {
		src.SetReadDeadline(time.Now().Add(tcpIdle))
		n, x := src.Read(b[:])
		if n > 0 {
			left := b[:n]
			for len(left) > 0 {
				dst.SetWriteDeadline(time.Now().Add(60 * time.Second))
				w, e := dst.Write(left)
				if w < 0 || w > len(left) {
					return io.ErrShortWrite
				}
				if w > 0 {
					add(uint64(w))
					left = left[w:]
				}
				if e != nil {
					return e
				}
				if w == 0 {
					return io.ErrShortWrite
				}
			}
		}
		if x != nil {
			return x
		}
		if n == 0 {
			continue
		}
	}
}
// Abort a local TCP half-pair on a non-EOF operation failure. Close alone
// can send a clean FIN on Linux (even when the peer lost data). SO_LINGER=0
// delivers a TCP reset instead. Normal half-close never calls this helper.
func abortTCP(c *net.TCPConn) {
	_ = c.SetLinger(0)
	_ = c.Close()
}

func (s *Session) pipe(o *operation, c *net.TCPConn, st transport.Stream) {
	// Both halves have independent completion. A stream send-side context is
	// deliberately NOT used as the operation lifetime.
	st.SetReadDeadline(time.Time{})
	st.SetWriteDeadline(time.Time{})
	c.SetDeadline(time.Time{})
	stop := context.AfterFunc(o.ctx, func() { abortTCP(c); st.Reset(wire.Canceled) })
	defer stop()
	defer c.Close()
	type result struct{ err error }
	done := make(chan result, 2)
	go func() {
		e := pump(st, c, func(n uint64) { s.m.Add("tcp_user_tx_bytes", n) })
		if errors.Is(e, io.EOF) {
			e = st.CloseWrite()
		}
		done <- result{e}
	}()
	go func() {
		e := pump(c, st, func(n uint64) { s.m.Add("tcp_user_rx_bytes", n) })
		if errors.Is(e, io.EOF) {
			e = c.CloseWrite()
		}
		done <- result{e}
	}()
	a := <-done
	if a.err != nil {
		abortTCP(c)
		st.Reset(wire.IO)
		s.m.Inc("tcp_reset")
	}
	b := <-done
	if b.err != nil && a.err == nil {
		abortTCP(c)
		st.Reset(wire.IO)
		s.m.Inc("tcp_reset")
	}
}
func failOp(st transport.Stream, id uint64, code wire.Code) {
	st.SetWriteDeadline(time.Now().Add(1 * time.Second))
	_ = wire.Write(st, wire.Result, wire.ResultBody(id, code, nil))
	_ = st.CloseWrite()
	st.SetReadDeadline(time.Now().Add(time.Second))
	var b [1]byte
	_, _ = st.Read(b[:])
	st.Reset(wire.Normal)
}
func (s *Session) acceptOperations() {
	for {
		st, e := s.t.Accept(s.ctx)
		if e != nil {
			if s.ctx.Err() == nil {
				s.fail(wire.IO)
			}
			return
		}
		if !s.Spawn(func() { s.handleOperation(st) }) {
			st.Reset(wire.Canceled)
			st.Release()
			return
		}
	}
}
func (s *Session) handleOperation(st transport.Stream) {
	defer st.Release()
	st.Priority(3, true)
	st.SetReadDeadline(time.Now().Add(5 * time.Second))
	t, b, e := wire.Read(st)
	if e != nil || (t != wire.TCPOpen && t != wire.UDPOpen) {
		s.m.Inc("proto_errors")
		st.Reset(wire.ProtocolError)
		return
	}
	id := wire.U64(b)
	var a wire.Addr
	if t == wire.TCPOpen {
		var n int
		a, n, e = wire.ParseAddr(b[8:], false)
		if e != nil || n != len(b)-8 {
			st.Reset(wire.ProtocolError)
			return
		}
	}
	o, code := s.reserve(id, t == wire.UDPOpen)
	if code != wire.OK {
		failOp(st, id, code)
		return
	}
	defer s.release(o)
	if t == wire.UDPOpen {
		s.exitUDP(o, st)
		return
	}
	if !s.eg.Reserve() {
		s.m.Inc("tcp_open_fail")
		failOp(st, id, wire.Limit)
		return
	}
	ctx, cancel := context.WithTimeout(o.ctx, 10*time.Second)
	conn, e := s.eg.DialReserved(ctx, "tcp", a)
	cancel()
	s.eg.Release()
	if e != nil {
		s.m.Inc("tcp_open_fail")
		failOp(st, id, policy.Code(e))
		return
	}
	c, ok := conn.(*net.TCPConn)
	if !ok {
		conn.Close()
		st.Reset(wire.ProtocolError)
		return
	}
	defer c.Close()
	local, e := netip.ParseAddrPort(c.LocalAddr().String())
	if e != nil || o.ctx.Err() != nil {
		c.Close()
		failOp(st, id, wire.NotReady)
		return
	}
	st.SetWriteDeadline(time.Now().Add(5 * time.Second))
	bound := wire.Addr{IP: local.Addr().Unmap(), Port: local.Port()}
	if e = wire.Write(st, wire.Result, wire.ResultBody(id, wire.OK, &bound)); e != nil {
		st.Reset(wire.IO)
		return
	}
	s.m.Inc("tcp_open_ok")
	s.pipe(o, c, st)
}
func (s *Session) openRemote(o *operation, a *wire.Addr) (transport.Stream, wire.Code, wire.Addr) {
	ctx, cancel := context.WithTimeout(o.ctx, 12*time.Second)
	defer cancel()
	st, e := s.t.Open(ctx)
	if e != nil {
		return nil, wire.Timeout, wire.Addr{}
	}
	st.Priority(3, true)
	d, _ := ctx.Deadline()
	st.SetReadDeadline(d)
	st.SetWriteDeadline(d)
	t := wire.UDPOpen
	if a != nil {
		t = wire.TCPOpen
	}
	if e = wire.Write(st, t, wire.OpenBody(o.id, a)); e != nil {
		st.Reset(wire.IO)
		return nil, wire.General, wire.Addr{}
	}
	k, b, e := wire.Read(st)
	if e != nil || k != wire.Result {
		st.Reset(wire.ProtocolError)
		return nil, wire.General, wire.Addr{}
	}
	code, bound, e := wire.ParseResult(b, o.id, a != nil)
	if e != nil {
		st.Reset(wire.ProtocolError)
		return nil, wire.General, wire.Addr{}
	}
	if code != wire.OK {
		st.CloseWrite()
		st.Reset(wire.Normal)
		return nil, code, wire.Addr{}
	}
	if o.ctx.Err() != nil {
		st.Reset(wire.Canceled)
		return nil, wire.NotReady, wire.Addr{}
	}
	st.SetReadDeadline(time.Time{})
	st.SetWriteDeadline(time.Time{})
	return st, wire.OK, bound
}
