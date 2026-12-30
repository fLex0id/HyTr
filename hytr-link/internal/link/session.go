package link

import (
	"bytes"
	"context"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/metrics"
	"github.com/fLex0id/HyTr/hytr-link/internal/phm"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"log"
	"net"
	"sync"
	"sync/atomic"
	"time"
)

type Egress interface {
	Ready() (bool, byte)
	Reserve() bool
	Release()
	DialReserved(context.Context, string, wire.Addr) (net.Conn, error)
}
type operation struct {
	id     uint64
	udp    bool
	ctx    context.Context
	cancel context.CancelFunc
}
type control struct {
	t byte
	b []byte
}
type Session struct {
	role           string
	pair           [16]byte
	caps           uint32
	t              transport.Session
	ctl            transport.Stream
	eg             Egress
	m              *metrics.M
	ctx            context.Context
	cancel         context.CancelFunc
	code           atomic.Uint64
	mu             sync.Mutex
	ready          bool
	ops            map[uint64]*operation
	next           uint64
	udpCount       int
	seen           *wire.Window
	life           sync.Mutex
	closing        bool
	wg             sync.WaitGroup
	done           chan struct{}
	ctlMu          sync.Mutex
	small          []control
	phmOut         *control
	wake           chan struct{}
	hbMu           sync.Mutex
	nonce, pending uint64
	sent           time.Time
	phmMu          sync.Mutex
	pendingReport  *phm.Report
	ack            chan []byte
	hubBusy        bool
	udp            *udpEngine
}

var ErrIncompatible = errors.New("incompatible protocol/capability")

func NewSession(parent context.Context, role string, pair [16]byte, caps uint32, t transport.Session, eg Egress, m *metrics.M) (*Session, error) {
	ctx, cancel := context.WithCancel(parent)
	s := &Session{role: role, pair: pair, caps: caps, t: t, eg: eg, m: m, ctx: ctx, cancel: cancel, ops: map[uint64]*operation{}, seen: wire.NewWindow(65536), wake: make(chan struct{}, 1), done: make(chan struct{})}
	nego, stop := context.WithTimeout(ctx, 5*time.Second)
	defer stop()
	var x error
	if role == "gateway" {
		s.ctl, x = t.Accept(nego)
	} else {
		s.ctl, x = t.Open(nego)
	}
	if x != nil {
		cancel()
		return nil, x
	}
	s.ctl.Priority(0, false)
	deadline, _ := nego.Deadline()
	s.ctl.SetReadDeadline(deadline)
	s.ctl.SetWriteDeadline(deadline)
	if role == "gateway" {
		x = s.negotiateGateway()
	} else {
		x = s.negotiateExit()
	}
	if x != nil {
		s.ctl.Reset(wire.ProtocolError)
		s.ctl.Release()
		cancel()
		return nil, x
	}
	s.ctl.SetReadDeadline(time.Time{})
	s.ctl.SetWriteDeadline(time.Time{})
	s.udp = newUDP(s)
	return s, nil
}
func (s *Session) negotiateGateway() error {
	t, b, x := wire.Read(s.ctl)
	if x != nil {
		return x
	}
	if t != wire.Hello || !bytes.Equal(b[:16], s.pair[:]) || wire.U16(b[16:]) > 1 || wire.U16(b[16:]) == 0 || wire.U16(b[18:]) < 1 || wire.U16(b[16:]) > wire.U16(b[18:]) || wire.U32(b[20:])&3 != s.caps {
		return ErrIncompatible
	}
	if x = wire.Write(s.ctl, wire.Select, wire.SelectBody(s.pair, s.caps)); x != nil {
		return x
	}
	t, b, x = wire.Read(s.ctl)
	if x != nil {
		return x
	}
	if t != wire.Ready || !wire.ValidState(b) {
		return ErrIncompatible
	}
	s.ready = b[0] == 1
	return nil
}
func (s *Session) negotiateExit() error {
	if s.eg == nil {
		return ErrIncompatible
	}
	if x := wire.Write(s.ctl, wire.Hello, wire.HelloBody(s.pair, s.caps)); x != nil {
		return x
	}
	t, b, x := wire.Read(s.ctl)
	if x != nil {
		return x
	}
	if t != wire.Select || !bytes.Equal(b[:16], s.pair[:]) || wire.U16(b[16:]) != 1 || wire.U16(b[18:]) < 1 || wire.U16(b[20:]) != 1 || wire.U32(b[22:])&3 != s.caps || wire.U32(b[26:]) != s.caps {
		return ErrIncompatible
	}
	ready, reason := s.eg.Ready()
	s.ready = ready
	return wire.Write(s.ctl, wire.Ready, wire.State(ready, reason))
}
func (s *Session) Spawn(f func()) bool {
	s.life.Lock()
	defer s.life.Unlock()
	if s.closing || s.ctx.Err() != nil {
		return false
	}
	s.wg.Add(1)
	go func() { defer s.wg.Done(); f() }()
	return true
}
func (s *Session) Run() {
	s.m.Inc("session_established")
	s.Spawn(s.controlRead)
	s.Spawn(s.controlWrite)
	s.Spawn(s.heartbeat)
	s.Spawn(s.udp.sendLoop)
	s.Spawn(s.udp.receiveLoop)
	s.Spawn(s.udp.sweepLoop)
	if s.role == "exit" {
		s.Spawn(s.acceptOperations)
	}
	select {
	case <-s.ctx.Done():
	case <-s.t.Context().Done():
		s.fail(wire.IO)
	}
	s.life.Lock()
	s.closing = true
	s.life.Unlock()
	s.mu.Lock()
	s.ready = false
	for _, o := range s.ops {
		o.cancel()
	}
	s.mu.Unlock()
	s.cancel()
	s.udp.closeAll()
	_ = s.t.Close(s.code.Load())
	s.ctl.Release()
	joined := make(chan struct{})
	go func() { s.wg.Wait(); close(joined) }()
	select {
	case <-joined:
	case <-time.After(5 * time.Second):
		log.Print("HYTR-Link: generation failed to release in 5s")
		<-joined
	}
	s.m.Inc("session_closed")
	close(s.done)
}
func (s *Session) fail(code uint64)      { s.code.CompareAndSwap(0, code); s.cancel() }
func (s *Session) Stop()                 { s.enqueue(wire.GoingAway, []byte{0}); s.fail(wire.Shutdown) }
func (s *Session) Done() <-chan struct{} { return s.done }
func (s *Session) Ready() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.ready && s.ctx.Err() == nil
}
func (s *Session) Peer() transport.Peer { return s.t.Peer() }
func (s *Session) setReady(v bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ready == v {
		return
	}
	s.ready = v
	if !v {
		s.m.Inc("egress_unready")
		for _, o := range s.ops {
			o.cancel()
		}
	}
}
func (s *Session) reserve(id uint64, udp bool) (*operation, wire.Code) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.role == "exit" && (id == 0 || !s.seen.Mark(id)) {
		return nil, wire.General
	}
	if s.ctx.Err() != nil || !s.ready {
		return nil, wire.NotReady
	}
	if len(s.ops) >= 768 || (udp && s.udpCount >= 512) {
		return nil, wire.Limit
	}
	if s.role == "gateway" {
		if s.next == ^uint64(0) {
			s.fail(wire.ProtocolError)
			return nil, wire.General
		}
		s.next++
		id = s.next
	}
	ctx, cancel := context.WithCancel(s.ctx)
	o := &operation{id: id, udp: udp, ctx: ctx, cancel: cancel}
	s.ops[id] = o
	if udp {
		s.udpCount++
		s.m.Set("udp_assoc_active", uint64(s.udpCount))
		s.m.Inc("udp_assoc_open")
	} else {
		s.m.Set("tcp_active", uint64(len(s.ops)-s.udpCount))
	}
	return o, wire.OK
}
func (s *Session) release(o *operation) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ops[o.id] != o {
		return
	}
	delete(s.ops, o.id)
	o.cancel()
	if o.udp {
		s.udpCount--
		s.m.Set("udp_assoc_active", uint64(s.udpCount))
		s.m.Inc("udp_assoc_closed")
	} else {
		s.m.Set("tcp_active", uint64(len(s.ops)-s.udpCount))
	}
}
func (s *Session) enqueue(t byte, b []byte) bool {
	s.ctlMu.Lock()
	defer s.ctlMu.Unlock()
	if s.ctx.Err() != nil {
		return false
	}
	c := control{t, b}
	if t == wire.PHMReport || t == wire.PHMAck {
		if s.phmOut != nil {
			s.fail(wire.ProtocolError)
			return false
		}
		s.phmOut = &c
	} else {
		if len(s.small) >= 8 {
			s.fail(wire.Busy)
			return false
		}
		s.small = append(s.small, c)
	}
	select {
	case s.wake <- struct{}{}:
	default:
	}
	return true
}
func (s *Session) nextControl() (control, bool) {
	s.ctlMu.Lock()
	defer s.ctlMu.Unlock()
	if len(s.small) > 0 {
		idx := 0
		for i, c := range s.small {
			if c.t == wire.Pong || c.t == wire.ExitState {
				idx = i
				break
			}
		}
		c := s.small[idx]
		copy(s.small[idx:], s.small[idx+1:])
		s.small[len(s.small)-1] = control{}
		s.small = s.small[:len(s.small)-1]
		return c, true
	}
	if s.phmOut != nil {
		c := *s.phmOut
		s.phmOut = nil
		return c, true
	}
	return control{}, false
}
func (s *Session) controlWrite() {
	for {
		if s.ctx.Err() != nil {
			return
		}
		c, ok := s.nextControl()
		if !ok {
			select {
			case <-s.ctx.Done():
				return
			case <-s.wake:
				continue
			}
		}
		s.ctl.SetWriteDeadline(time.Now().Add(5 * time.Second))
		if x := wire.Write(s.ctl, c.t, c.b); x != nil {
			s.fail(wire.IO)
			return
		}
		s.ctl.SetWriteDeadline(time.Time{})
	}
}
func (s *Session) controlRead() {
	for {
		t, b, x := wire.Read(s.ctl)
		if x != nil {
			s.fail(wire.IO)
			return
		}
		switch t {
		case wire.Ping:
			if wire.U64(b) == 0 {
				s.fail(wire.ProtocolError)
				return
			}
			s.enqueue(wire.Pong, b)
		case wire.Pong:
			s.hbMu.Lock()
			if s.pending != 0 && wire.U64(b) == s.pending {
				s.m.Set("rtt_control_ms", uint64(time.Since(s.sent).Milliseconds()))
				s.pending = 0
			}
			s.hbMu.Unlock()
		case wire.ExitState:
			if s.role != "gateway" || !wire.ValidState(b) {
				s.fail(wire.ProtocolError)
				return
			}
			s.setReady(b[0] == 1)
		case wire.GoingAway:
			if b[0] > 3 {
				s.fail(wire.ProtocolError)
			} else {
				s.fail(wire.Shutdown)
			}
			return
		case wire.PHMReport:
			if s.role != "exit" || s.caps&wire.CapPHM == 0 {
				s.fail(wire.ProtocolError)
				return
			}
			s.receivePHM(b)
		case wire.PHMAck:
			if s.role != "gateway" || s.caps&wire.CapPHM == 0 {
				s.fail(wire.ProtocolError)
				return
			}
			s.receiveAck(b)
		default:
			s.m.Inc("proto_errors")
			s.fail(wire.ProtocolError)
			return
		}
	}
}
func (s *Session) heartbeat() {
	ticks := time.NewTicker(10 * time.Second)
	defer ticks.Stop()
	expiry := time.NewTimer(max(0, time.Until(s.t.Peer().Expires)))
	defer expiry.Stop()
	deadline := time.NewTimer(time.Hour)
	deadline.Stop()
	defer deadline.Stop()
	// Timer of the outstanding PING, independent of UDP processing.
	for {
		select {
		case <-s.ctx.Done():
			return
		case <-expiry.C:
			s.fail(wire.Auth)
			return
		case <-deadline.C:
			s.hbMu.Lock()
			expired := s.pending != 0 && time.Since(s.sent) >= 10*time.Second
			s.hbMu.Unlock()
			if expired {
				s.m.Inc("control_timeout")
				s.fail(wire.Deadline)
				return
			}
		case <-ticks.C:
			if !time.Now().Before(s.t.Peer().Expires) {
				s.fail(wire.Auth)
				return
			}
			if s.role == "exit" {
				ready, reason := s.eg.Ready()
				if s.Ready() != ready {
					s.setReady(ready)
					s.enqueue(wire.ExitState, wire.State(ready, reason))
				}
			}
			s.hbMu.Lock()
			if s.pending != 0 {
				expired := time.Since(s.sent) >= 10*time.Second
				s.hbMu.Unlock()
				if expired {
					s.m.Inc("control_timeout")
					s.fail(wire.Deadline)
					return
				}
				continue
			}
			if s.nonce == ^uint64(0) {
				s.hbMu.Unlock()
				s.fail(wire.ProtocolError)
				return
			}
			s.nonce++
			s.pending = s.nonce
			s.sent = time.Now()
			b := make([]byte, 8)
			wire.Put64(b, s.nonce)
			deadline.Reset(10 * time.Second)
			s.hbMu.Unlock()
			s.enqueue(wire.Ping, b)
		}
	}
}
func (s *Session) receivePHM(b []byte) {
	r, x := phm.ReportFrom(b, time.Now())
	if x != nil {
		s.m.Inc("phm_fail")
		s.fail(wire.ProtocolError)
		return
	}
	s.phmMu.Lock()
	if s.hubBusy {
		s.phmMu.Unlock()
		s.enqueue(wire.PHMAck, phm.Failure(r, 2))
		return
	}
	s.hubBusy = true
	s.phmMu.Unlock()
	if !s.Spawn(func() {
		ctx, c := context.WithTimeout(s.ctx, 8*time.Second)
		defer c()
		a, x := phm.Hub(ctx, b, r)
		if x != nil {
			s.m.Inc("phm_fail")
			a = phm.Failure(r, 2)
		}
		s.enqueue(wire.PHMAck, a)
		s.phmMu.Lock()
		s.hubBusy = false
		s.phmMu.Unlock()
	}) {
		s.phmMu.Lock()
		s.hubBusy = false
		s.phmMu.Unlock()
	}
}
func (s *Session) receiveAck(b []byte) {
	s.phmMu.Lock()
	defer s.phmMu.Unlock()
	if s.pendingReport == nil {
		return
	}
	if _, x := phm.AckFrom(b, *s.pendingReport); x != nil {
		s.m.Inc("phm_fail")
		return
	}
	select {
	case s.ack <- b:
	default:
	}
}
func (s *Session) Report(ctx context.Context, b []byte) ([]byte, error) {
	r, x := phm.ReportFrom(b, time.Now())
	if x != nil {
		return nil, x
	}
	if s.role != "gateway" || s.caps&wire.CapPHM == 0 {
		return phm.Failure(r, 3), nil
	}
	s.phmMu.Lock()
	if s.pendingReport != nil {
		s.phmMu.Unlock()
		return phm.Failure(r, 2), nil
	}
	s.pendingReport = &r
	s.ack = make(chan []byte, 1)
	a := s.ack
	s.phmMu.Unlock()
	defer func() { s.phmMu.Lock(); s.pendingReport = nil; s.ack = nil; s.phmMu.Unlock() }()
	if !s.enqueue(wire.PHMReport, b) {
		return phm.Failure(r, 2), nil
	}
	s.m.Inc("phm_sent")
	select {
	case b := <-a:
		s.m.Inc("phm_ack")
		return b, nil
	case <-ctx.Done():
	case <-s.ctx.Done():
	}
	s.m.Inc("phm_fail")
	return phm.Failure(r, 2), nil
}
