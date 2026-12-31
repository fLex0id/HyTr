package link

import (
	"bytes"
	"context"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/policy"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"net"
	"net/netip"
	"sync"
	"syscall"
	"time"
)

const (
	queuePackets    = 64
	queueBytes      = 512 << 10
	readyTTL        = 250 * time.Millisecond
	targetTTL       = 10 * time.Second
	assocIdle       = 300 * time.Second
	assemblyTTL     = 2 * time.Second
	assemblyPackets = 128
	assemblyBytes   = 4 << 20
)

type assembly struct {
	buf      []byte
	mask     uint64
	total    int
	deadline time.Time
}
type association struct {
	o            *operation
	relay        *net.UDPConn
	client       netip.AddrPort
	relayTarget  *target
	targets      map[wire.Addr]*target
	seq          uint64
	seen         *wire.Window
	completeHigh uint64
	partial      map[uint64]*assembly
	last         time.Time
}
type target struct {
	a                     *association
	key                   wire.Addr
	ctx                   context.Context
	cancel                context.CancelFunc
	conn                  *net.UDPConn
	ready, closed, writer bool
	deadline, last        time.Time
	wake                  chan struct{}
	remote                netip.AddrPort
}
type packet struct {
	a      *association
	t      *target
	seq    uint64
	data   []byte // TX logical; RX includes 3B SOCKS headroom.
	off    int
	index  int
	end    time.Time
	flight bool
}

func (p *packet) size() int {
	if p.t != nil {
		return len(p.data) - 3
	}
	return len(p.data)
}

type pool struct {
	q     []*packet
	bytes int
}

func (p *pool) can(n int) bool { return len(p.q) < queuePackets && p.bytes+n <= queueBytes }
func (p *pool) add(x *packet)  { p.q = append(p.q, x); p.bytes += x.size() }
func (p *pool) remove(x *packet) bool {
	for i, y := range p.q {
		if x == y {
			p.bytes -= x.size()
			copy(p.q[i:], p.q[i+1:])
			p.q[len(p.q)-1] = nil
			p.q = p.q[:len(p.q)-1]
			return true
		}
	}
	return false
}

type udpEngine struct {
	s                                  *Session
	mu                                 sync.Mutex
	assocs                             map[uint64]*association
	tx, rx                             pool
	txWake, sweepWake                  chan struct{}
	lastTX                             uint64
	pending, pendingBytes, targetCount int
	sendSince                          time.Time
	// Earliest deadline published by the sweeper under mu. A READY Gateway
	// RX admission only needs a new scan if it advances that deadline.
	sweepDeadline time.Time
}

func newUDP(s *Session) *udpEngine {
	return &udpEngine{s: s, assocs: map[uint64]*association{}, txWake: make(chan struct{}, 1), sweepWake: make(chan struct{}, 1)}
}
func signal(c chan struct{}) {
	select {
	case c <- struct{}{}:
	default:
	}
}
func (u *udpEngine) gauge() {
	m := u.s.m
	m.Set("queue_packets", uint64(len(u.tx.q)+len(u.rx.q)))
	m.Set("queue_bytes", uint64(u.tx.bytes+u.rx.bytes))
	m.Max("queue_peak_packets", uint64(len(u.tx.q)+len(u.rx.q)))
	m.Set("reassembly_bytes", uint64(u.pendingBytes))
	m.Set("udp_target_active", uint64(u.targetCount))
}
func (u *udpEngine) live(a *association) bool { return a.o.ctx.Err() == nil && u.assocs[a.o.id] == a }
func (u *udpEngine) register(o *operation, relay *net.UDPConn) *association {
	u.mu.Lock()
	defer u.mu.Unlock()
	a := &association{o: o, relay: relay, targets: map[wire.Addr]*target{}, seen: wire.NewWindow(16384), partial: map[uint64]*assembly{}, last: time.Now()}
	if o.ctx.Err() != nil {
		return nil
	}
	if relay != nil {
		ctx, cancel := context.WithCancel(o.ctx)
		a.relayTarget = &target{a: a, ctx: ctx, cancel: cancel, conn: relay, ready: true, wake: make(chan struct{}, 1), last: time.Now()}
	}
	u.assocs[o.id] = a
	signal(u.sweepWake)
	return a
}
func (u *udpEngine) dropPartial(a *association, seq uint64) {
	r := a.partial[seq]
	if r == nil {
		return
	}
	delete(a.partial, seq)
	u.pending--
	u.pendingBytes -= r.total
}
func (u *udpEngine) closeTarget(t *target, reason string) {
	if t.closed {
		return
	}
	t.closed = true
	t.cancel()
	if t != t.a.relayTarget && t.a.targets[t.key] == t {
		delete(t.a.targets, t.key)
		u.targetCount--
	}
	for i := len(u.rx.q) - 1; i >= 0; i-- {
		p := u.rx.q[i]
		if p.t == t && !p.flight {
			u.rx.remove(p)
			u.s.m.Inc(reason)
		}
	}
	u.gauge()
	signal(u.sweepWake)
}
func (u *udpEngine) closeAssocLocked(a *association) {
	if u.assocs[a.o.id] != a {
		return
	}
	delete(u.assocs, a.o.id)
	a.o.cancel()
	if a.relayTarget != nil {
		u.closeTarget(a.relayTarget, "udp_close_drop")
	}
	for _, t := range a.targets {
		u.closeTarget(t, "udp_close_drop")
	}
	for i := len(u.tx.q) - 1; i >= 0; i-- {
		p := u.tx.q[i]
		if p.a == a && !p.flight {
			u.tx.remove(p)
			u.s.m.Inc("udp_close_drop")
			if p.index > 0 {
				u.s.m.Inc("udp_fragment_partial")
			}
		}
	}
	for seq := range a.partial {
		u.dropPartial(a, seq)
		u.s.m.Inc("udp_close_drop")
	}
	u.gauge()
}
func (u *udpEngine) closeAssoc(a *association) { u.mu.Lock(); u.closeAssocLocked(a); u.mu.Unlock() }
func (u *udpEngine) closeAll() {
	u.mu.Lock()
	for _, a := range u.assocs {
		u.closeAssocLocked(a)
	}
	u.mu.Unlock()
}
func addrSize(a wire.Addr) int {
	if a.IP.Is4() {
		return 7
	}
	if a.IP.Is6() {
		return 19
	}
	return 4 + len(a.Domain)
}
func (u *udpEngine) enqueueTX(a *association, addr wire.Addr, b []byte) {
	u.mu.Lock()
	defer u.mu.Unlock()
	if !u.live(a) {
		return
	}
	if len(b) > wire.MaxUserUDP {
		u.s.m.Inc("udp_bad_packet")
		return
	}
	now := time.Now()
	a.last = now
	u.s.m.Inc("udp_user_tx_packets")
	u.s.m.Add("udp_user_tx_bytes", uint64(len(b)))
	if a.seq == ^uint64(0) {
		u.closeAssocLocked(a)
		return
	}
	a.seq++
	n := addrSize(addr) + len(b)
	if !u.tx.can(n) {
		u.s.m.Inc("udp_queue_full_tx")
		return
	}
	logical := make([]byte, 0, n)
	logical = wire.AppendAddr(logical, addr)
	logical = append(logical, b...)
	u.tx.add(&packet{a: a, seq: a.seq, data: logical, end: now.Add(readyTTL)})
	u.gauge()
	signal(u.txWake)
	signal(u.sweepWake)
}
func (u *udpEngine) pickTX() *packet {
	var after, first *packet
	for _, p := range u.tx.q {
		if p.flight || !u.live(p.a) {
			continue
		}
		id := p.a.o.id
		if first == nil || id < first.a.o.id {
			first = p
		}
		if id > u.lastTX && (after == nil || id < after.a.o.id) {
			after = p
		}
	}
	if after != nil {
		return after
	}
	return first
}
func (u *udpEngine) sendLoop() {
	var scratch [wire.MaxMessage]byte
	for {
		if u.s.ctx.Err() != nil {
			return
		}
		u.mu.Lock()
		p := u.pickTX()
		if p != nil && !time.Now().Before(p.end) {
			u.tx.remove(p)
			u.s.m.Inc("udp_queue_expired")
			if p.index > 0 {
				u.s.m.Inc("udp_fragment_partial")
			}
			u.gauge()
			u.mu.Unlock()
			continue
		}
		if p == nil {
			u.mu.Unlock()
			select {
			case <-u.s.ctx.Done():
				return
			case <-u.txWake:
				continue
			}
		}
		p.flight = true
		u.lastTX = p.a.o.id
		u.sendSince = time.Now()
		signal(u.sweepWake)
		idx := p.index
		u.mu.Unlock()
		b, x := wire.MakeFragment(scratch[:], p.a.o.id, p.seq, p.data, idx)
		start := time.Now()
		if x == nil {
			x = u.s.t.Send(b)
		}
		dur := time.Since(start)
		if dur >= time.Millisecond {
			u.s.m.Inc("udp_send_stall")
			u.s.m.Add("udp_send_stall_us", uint64(dur.Microseconds()))
		}
		u.mu.Lock()
		p.flight = false
		u.sendSince = time.Time{}
		if x == nil {
			p.index++
			u.s.m.Inc("udp_fragment_tx")
		}
		done := p.index == wire.Fragments(len(p.data))
		if done || x != nil || !u.live(p.a) || !time.Now().Before(p.end) {
			u.tx.remove(p)
			if !done {
				if p.index > 0 {
					u.s.m.Inc("udp_fragment_partial")
				}
				switch {
				case x != nil:
					u.s.m.Inc("udp_transport_error")
				case !u.live(p.a):
					u.s.m.Inc("udp_close_drop")
				default:
					u.s.m.Inc("udp_queue_expired")
				}
			}
		}
		u.gauge()
		u.mu.Unlock()
		if x != nil {
			if errors.Is(x, transport.ErrMessageTooLarge) {
				u.s.fail(wire.Incompatible)
			} else {
				u.s.fail(wire.IO)
			}
			return
		}
	}
}
func (u *udpEngine) receiveLoop() {
	for {
		b, x := u.s.t.Receive(u.s.ctx)
		if x != nil {
			if u.s.ctx.Err() == nil {
				u.s.fail(wire.IO)
			}
			return
		}
		u.s.m.Inc("udp_fragment_rx")
		f, x := wire.ParseFragment(b)
		if x != nil {
			u.s.m.Inc("udp_bad_packet")
			continue
		}
		u.mu.Lock()
		u.fragment(f, b)
		u.mu.Unlock()
	}
}

// Called only within the drain loop / UDP mutex. No DNS or socket operation.
func (u *udpEngine) fragment(f wire.Frag, raw []byte) {
	a := u.assocs[f.Assoc]
	if a == nil || !u.live(a) {
		u.s.m.Inc("udp_unknown_assoc")
		return
	}
	if a.seen.Old(f.Seq) {
		u.s.m.Inc("udp_late")
		return
	}
	if a.seen.Seen(f.Seq) {
		if wire.Fragments(f.Total) == 1 {
			u.s.m.Inc("udp_duplicate")
		} else {
			u.s.m.Inc("udp_fragment_dup")
		}
		return
	}
	if f.Seq > a.seen.High() {
		a.seen.Advance(f.Seq)
		for seq := range a.partial {
			if a.seen.Old(seq) {
				u.dropPartial(a, seq)
				u.s.m.Inc("udp_reassembly_expired")
			}
		}
	}
	now := time.Now()
	r := a.partial[f.Seq]
	// Singleton takes ownership of the library receive buffer. Bytes 21..23
	// become SOCKS headroom after the fragment metadata is consumed.
	if r == nil && wire.Fragments(f.Total) == 1 {
		a.seen.Mark(f.Seq)
		u.completed(a, f.Seq, raw[21:], now)
		return
	}
	if r == nil {
		if u.pending >= assemblyPackets || u.pendingBytes+f.Total > assemblyBytes {
			a.seen.Mark(f.Seq)
			u.s.m.Inc("udp_reassembly_limit")
			return
		}
		r = &assembly{buf: make([]byte, 3+f.Total), total: f.Total, deadline: now.Add(assemblyTTL)}
		a.partial[f.Seq] = r
		u.pending++
		u.pendingBytes += f.Total
		signal(u.sweepWake)
	}
	if !now.Before(r.deadline) {
		u.dropPartial(a, f.Seq)
		a.seen.Mark(f.Seq)
		u.s.m.Inc("udp_reassembly_expired")
		u.gauge()
		return
	}
	if r.total != f.Total {
		u.dropPartial(a, f.Seq)
		a.seen.Mark(f.Seq)
		u.s.m.Inc("udp_reassembly_conflict")
		u.gauge()
		return
	}
	at := 3 + f.Index*wire.ChunkSize
	mask := uint64(1) << f.Index
	if r.mask&mask != 0 {
		if !bytes.Equal(r.buf[at:at+len(f.Data)], f.Data) {
			u.dropPartial(a, f.Seq)
			a.seen.Mark(f.Seq)
			u.s.m.Inc("udp_reassembly_conflict")
		} else {
			u.s.m.Inc("udp_fragment_dup")
		}
		u.gauge()
		return
	}
	copy(r.buf[at:], f.Data)
	r.mask |= mask
	if r.mask == (uint64(1)<<wire.Fragments(r.total))-1 {
		buf := r.buf
		u.dropPartial(a, f.Seq)
		a.seen.Mark(f.Seq)
		u.completed(a, f.Seq, buf, now)
	}
	u.gauge()
}
func (u *udpEngine) parked(t *target) bool { return t != nil && !t.ready && !t.closed }
func (u *udpEngine) makeRoom(n int, ready bool) bool {
	if u.rx.can(n) {
		return true
	}
	if !ready {
		return false
	}
	// Evaluate the minimum newest parked victims before mutating anything.
	count, space := len(u.rx.q), u.rx.bytes
	var victims []*packet
	for i := len(u.rx.q) - 1; i >= 0 && (count >= queuePackets || space+n > queueBytes); i-- {
		p := u.rx.q[i]
		if !p.flight && u.parked(p.t) {
			victims = append(victims, p)
			count--
			space -= p.size()
		}
	}
	if count >= queuePackets || space+n > queueBytes {
		return false
	}
	for _, p := range victims {
		u.rx.remove(p)
		u.s.m.Inc("udp_queue_full_rx")
		if p.t.key.Domain != "" {
			u.s.m.Inc("udp_dns_evicted")
		}
	}
	for _, p := range victims {
		t := p.t
		if t.closed {
			continue
		}
		any := false
		for _, p2 := range u.rx.q {
			if p2.t == t {
				any = true
				break
			}
		}
		if !any {
			u.closeTarget(t, "udp_close_drop")
		}
	}
	return true
}
func (u *udpEngine) completed(a *association, seq uint64, buf []byte, now time.Time) {
	addr, n, x := wire.ParseAddr(buf[3:], false)
	if x != nil || len(buf)-3-n > wire.MaxUserUDP || (a.relay != nil && !addr.Numeric()) {
		u.s.m.Inc("udp_bad_packet")
		return
	}
	if seq < a.completeHigh {
		u.s.m.Inc("udp_reordered")
	} else {
		a.completeHigh = seq
	}
	a.last = now
	var t *target
	newTarget := false
	if a.relay != nil {
		if !a.client.IsValid() {
			u.s.m.Inc("udp_unknown_assoc")
			return
		}
		t = a.relayTarget
	} else {
		t = a.targets[addr]
		if t == nil {
			if len(a.targets) >= 16 || u.targetCount >= 1024 {
				u.s.m.Inc("udp_limit_drop")
				return
			}
			// No DNS job starts if admission fails. Numeric opens are also pending.
			if !u.rx.can(len(buf) - 3) {
				u.s.m.Inc("udp_queue_full_rx")
				return
			}
			if !u.s.eg.Reserve() {
				u.s.m.Inc("udp_limit_drop")
				return
			}
			ctx, cancel := context.WithCancel(a.o.ctx)
			t = &target{a: a, key: addr, ctx: ctx, cancel: cancel, deadline: now.Add(targetTTL), last: now, wake: make(chan struct{}, 1)}
			a.targets[addr] = t
			u.targetCount++
			newTarget = true
		}
	}
	if t.closed || !u.makeRoom(len(buf)-3, t.ready) {
		u.s.m.Inc("udp_queue_full_rx")
		if newTarget {
			u.s.eg.Release()
			u.closeTarget(t, "udp_close_drop")
		}
		return
	}
	p := &packet{a: a, t: t, seq: seq, data: buf, off: n, end: t.deadline}
	if t.ready {
		p.end = now.Add(readyTTL)
	} else if addr.Domain != "" {
		u.s.m.Inc("udp_dns_deferred")
	}
	u.rx.add(p)
	u.gauge()
	if a.relay != nil && t.ready {
		// READY relay admissions have monotonically later expiry. Do not
		// wake the sweeper merely to rescan deadlines it already covers.
		// No queue capacity, TTL or writer behavior changes.
		u.notifyReadyRX(p.end)
	} else {
		signal(u.sweepWake)
	}
	if newTarget {
		if !u.s.Spawn(func() { u.openTarget(t) }) {
			u.s.eg.Release()
			u.closeTarget(t, "udp_close_drop")
		}
	} else if t.ready {
		u.wakeWriter(t)
	}
}
func (u *udpEngine) wakeWriter(t *target) {
	if !t.writer {
		t.writer = true
		if !u.s.Spawn(func() { u.writeLoop(t) }) {
			t.writer = false
			return
		}
	}
	signal(t.wake)
}
func (u *udpEngine) openTarget(t *target) {
	ctx, stop := context.WithDeadline(t.ctx, t.deadline)
	c, x := u.s.eg.DialReserved(ctx, "udp", t.key)
	stop()
	u.s.eg.Release()
	u.mu.Lock()
	if t.closed || !u.live(t.a) || t.ctx.Err() != nil {
		u.mu.Unlock()
		if c != nil {
			c.Close()
		}
		return
	}
	if x != nil {
		u.s.m.Inc("udp_target_fail")
		reason := "udp_socket_error"
		switch {
		case errors.Is(x, policy.ErrPolicy):
			reason = "udp_policy_drop"
		case errors.Is(x, policy.ErrLimit):
			reason = "udp_limit_drop"
		case errors.Is(x, context.DeadlineExceeded):
			if t.key.Domain != "" {
				reason = "udp_dns_timeout"
			} else {
				reason = "udp_socket_timeout"
			}
		case errors.Is(x, policy.ErrDNS):
			reason = "udp_dns_failed"
			u.s.m.Inc("resolver_fail")
		}
		u.closeTarget(t, reason)
		u.mu.Unlock()
		return
	}
	conn, ok := c.(*net.UDPConn)
	if !ok {
		u.closeTarget(t, "udp_socket_error")
		u.mu.Unlock()
		if c != nil {
			c.Close()
		}
		return
	}
	remote, x := netip.ParseAddrPort(conn.RemoteAddr().String())
	if x != nil || !time.Now().Before(t.deadline) {
		u.closeTarget(t, "udp_socket_timeout")
		u.mu.Unlock()
		conn.Close()
		return
	}
	t.conn = conn
	t.remote = remote
	t.ready = true
	t.last = time.Now()
	context.AfterFunc(t.ctx, func() { conn.Close() })
	u.s.m.Inc("udp_target_open")
	for _, p := range u.rx.q {
		if p.t == t {
			p.end = t.last.Add(readyTTL)
			if t.key.Domain != "" {
				u.s.m.Inc("udp_dns_released")
			}
		}
	}
	if !u.s.Spawn(func() { u.readTarget(t) }) {
		u.closeTarget(t, "udp_close_drop")
		u.mu.Unlock()
		return
	}
	u.wakeWriter(t)
	signal(u.sweepWake)
	u.mu.Unlock()
}
func (u *udpEngine) readTarget(t *target) {
	var scratch [65535]byte
	a := wire.Addr{IP: t.remote.Addr().Unmap(), Port: t.remote.Port()}
	for {
		n, _, flags, _, x := t.conn.ReadMsgUDPAddrPort(scratch[:], nil)
		if x != nil {
			u.mu.Lock()
			if !t.closed && t.ctx.Err() == nil {
				u.s.m.Inc("udp_socket_error")
				u.closeTarget(t, "udp_socket_error")
			}
			u.mu.Unlock()
			return
		}
		if flags&syscall.MSG_TRUNC != 0 || n > wire.MaxUserUDP {
			u.s.m.Inc("udp_local_truncated")
			continue
		}
		u.mu.Lock()
		if t.closed {
			u.mu.Unlock()
			return
		}
		t.last = time.Now()
		u.mu.Unlock()
		u.enqueueTX(t.a, a, scratch[:n])
	}
}
func (u *udpEngine) readRelay(a *association) {
	var scratch [65535]byte
	for {
		n, _, flags, src, e := a.relay.ReadMsgUDPAddrPort(scratch[:], nil)
		if e != nil {
			a.o.cancel()
			return
		}
		if flags&syscall.MSG_TRUNC != 0 {
			u.s.m.Inc("udp_local_truncated")
			continue
		}
		if n < 4 || scratch[0] != 0 || scratch[1] != 0 || scratch[2] != 0 || src.Addr() != netip.MustParseAddr("127.0.0.1") {
			u.s.m.Inc("udp_bad_packet")
			continue
		}
		addr, off, e := wire.ParseAddr(scratch[3:n], false)
		if e != nil || n-3-off > wire.MaxUserUDP {
			u.s.m.Inc("udp_bad_packet")
			continue
		}
		u.mu.Lock()
		if !u.live(a) {
			u.mu.Unlock()
			return
		}
		if !a.client.IsValid() {
			a.client = src
		}
		allowed := a.client == src
		u.mu.Unlock()
		if !allowed {
			u.s.m.Inc("udp_policy_drop")
			continue
		}
		u.enqueueTX(a, addr, scratch[3+off:n])
	}
}
func (u *udpEngine) writeLoop(t *target) {
	for {
		u.mu.Lock()
		if t.closed || !u.live(t.a) {
			u.mu.Unlock()
			return
		}
		var p *packet
		for _, q := range u.rx.q {
			if q.t == t && !q.flight {
				p = q
				break
			}
		}
		if p == nil {
			u.mu.Unlock()
			select {
			case <-t.ctx.Done():
				return
			case <-t.wake:
				continue
			}
		}
		if !time.Now().Before(p.end) {
			u.rx.remove(p)
			u.s.m.Inc("udp_queue_expired")
			u.gauge()
			u.mu.Unlock()
			continue
		}
		p.flight = true
		client := t.a.client
		relay := t.a.relay != nil
		u.mu.Unlock()
		t.conn.SetWriteDeadline(p.end)
		var n int
		var e error
		data := p.data[3+p.off:]
		if relay {
			clear(p.data[:3])
			n, e = t.conn.WriteToUDPAddrPort(p.data, client)
			if e == nil && n != len(p.data) {
				e = errors.New("short UDP write")
			}
		} else {
			n, e = t.conn.Write(data)
			if e == nil && n != len(data) {
				e = errors.New("short UDP write")
			}
		}
		u.mu.Lock()
		p.flight = false
		u.rx.remove(p)
		if e == nil {
			u.s.m.Inc("udp_user_rx_packets")
			u.s.m.Add("udp_user_rx_bytes", uint64(len(data)))
			t.last = time.Now()
		} else {
			var ne net.Error
			if t.closed || t.ctx.Err() != nil {
				u.s.m.Inc("udp_close_drop")
			} else if errors.As(e, &ne) && ne.Timeout() {
				u.s.m.Inc("udp_socket_timeout")
			} else {
				u.s.m.Inc("udp_socket_error")
				if !relay {
					u.closeTarget(t, "udp_socket_error")
				}
			}
		}
		u.gauge()
		u.mu.Unlock()
	}
}
func (u *udpEngine) expireLocked(now time.Time) {
	for _, a := range u.assocs {
		if !u.live(a) || now.Sub(a.last) >= assocIdle {
			u.closeAssocLocked(a)
			continue
		}
		for seq, r := range a.partial {
			if !now.Before(r.deadline) {
				u.dropPartial(a, seq)
				a.seen.Mark(seq)
				u.s.m.Inc("udp_reassembly_expired")
			}
		}
		for _, t := range a.targets {
			if !t.ready && !now.Before(t.deadline) {
				reason := "udp_socket_timeout"
				if t.key.Domain != "" {
					reason = "udp_dns_timeout"
				}
				u.closeTarget(t, reason)
				continue
			}
			if t.ready && now.Sub(t.last) >= assocIdle {
				u.closeTarget(t, "udp_close_drop")
			}
		}
	}
	for _, pool := range []*pool{&u.tx, &u.rx} {
		for i := len(pool.q) - 1; i >= 0; i-- {
			p := pool.q[i]
			if !p.flight && (p.t == nil || p.t.ready) && !now.Before(p.end) {
				pool.remove(p)
				u.s.m.Inc("udp_queue_expired")
				if p.t == nil && p.index > 0 {
					u.s.m.Inc("udp_fragment_partial")
				}
			}
		}
	}
	if !u.sendSince.IsZero() && now.Sub(u.sendSince) >= 30*time.Second {
		u.s.fail(wire.Deadline)
	}
	u.gauge()
}
func (u *udpEngine) nextDeadline() time.Time {
	var d time.Time
	take := func(x time.Time) {
		if !x.IsZero() && (d.IsZero() || x.Before(d)) {
			d = x
		}
	}
	for _, a := range u.assocs {
		take(a.last.Add(assocIdle))
		for _, r := range a.partial {
			take(r.deadline)
		}
		for _, t := range a.targets {
			if t.ready {
				take(t.last.Add(assocIdle))
			} else {
				take(t.deadline)
			}
		}
	}
	for _, p := range u.tx.q {
		if !p.flight {
			take(p.end)
		}
	}
	for _, p := range u.rx.q {
		if !p.flight && p.t.ready {
			take(p.end)
		}
	}
	if !u.sendSince.IsZero() {
		take(u.sendSince.Add(30 * time.Second))
	}
	return d
}
// Caller holds mu. If no timer is armed, or the new READY deadline is
// earlier, the existing one-slot wake channel reliably requests a rescan.
// A stale earlier timer can fire harmlessly; never postpone expiry.
func (u *udpEngine) notifyReadyRX(deadline time.Time) {
	if u.sweepDeadline.IsZero() || deadline.Before(u.sweepDeadline) {
		signal(u.sweepWake)
	}
}

func (u *udpEngine) sweepLoop() {
	timer := time.NewTimer(time.Hour)
	defer timer.Stop()
	timer.Stop()
	for {
		u.mu.Lock()
		u.expireLocked(time.Now())
		d := u.nextDeadline()
		u.sweepDeadline = d
		u.mu.Unlock()
		var tick <-chan time.Time
		if !d.IsZero() {
			timer.Reset(max(0, time.Until(d)))
			tick = timer.C
		}
		select {
		case <-u.s.ctx.Done():
			return
		case <-u.sweepWake:
			if tick != nil {
				timer.Stop()
			}
		case <-tick:
		}
	}
}
func (s *Session) exitUDP(o *operation, st transport.Stream) {
	a := s.udp.register(o, nil)
	if a == nil {
		st.Reset(wire.Canceled)
		return
	}
	defer s.udp.closeAssoc(a)
	stop := context.AfterFunc(o.ctx, func() { st.Reset(wire.Canceled) })
	defer stop()
	st.SetWriteDeadline(time.Now().Add(5 * time.Second))
	if e := wire.Write(st, wire.Result, wire.ResultBody(o.id, wire.OK, nil)); e != nil {
		st.Reset(wire.IO)
		return
	}
	st.SetReadDeadline(time.Time{})
	st.SetWriteDeadline(time.Time{})
	var b [1]byte
	_, _ = st.Read(b[:])
	st.Reset(wire.Normal)
}
func (s *Session) gatewayUDP(o *operation, st transport.Stream, c *net.TCPConn, u *net.UDPConn) {
	a := s.udp.register(o, u)
	if a == nil {
		st.Reset(wire.Canceled)
		reply(c, wire.NotReady, wire.Addr{})
		return
	}
	defer s.udp.closeAssoc(a)
	bound := u.LocalAddr().(*net.UDPAddr).AddrPort()
	if e := reply(c, wire.OK, wire.Addr{IP: bound.Addr().Unmap(), Port: bound.Port()}); e != nil {
		st.Reset(wire.IO)
		return
	}
	c.SetDeadline(time.Time{})
	stop := context.AfterFunc(o.ctx, func() { u.Close(); c.Close(); st.Reset(wire.Canceled) })
	defer stop()
	if !s.Spawn(func() { s.udp.readRelay(a) }) {
		st.Reset(wire.Canceled)
		return
	}
	done := make(chan struct{}, 2)
	go func() { var b [1]byte; _, _ = c.Read(b[:]); done <- struct{}{} }()
	go func() { var b [1]byte; _, _ = st.Read(b[:]); done <- struct{}{} }()
	<-done
	o.cancel()
	u.Close()
	c.Close()
	st.Reset(wire.Normal)
	<-done
}
