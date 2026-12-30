// Test-only workload binary. Not imported by cmd/hytr-link.
// One sender, explicit scheduled IDs, actual API completion and receive events.
// Compile with the same locked module and toolchain as HYTR-Link.
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"math"
	"net"
	"net/netip"
	"os"
	"path/filepath"
	"sync"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
 quic "github.com/quic-go/quic-go"
 "github.com/quic-go/quic-go/qlog"
)

type options struct {
	mode, role, action, local, peer, origin, socks, secret, keys, out string
	flows, size                                                       int
	pps                                                               float64
	pacing                                                            string
	start                                                             int64
	warm, marked, drain                                               int
	seed                                                              uint64
}

func must(e error) {
	if e != nil {
		panic(e)
	}
}
func read(p string) []byte       { b, e := os.ReadFile(p); must(e); return b }
func ap(s string) netip.AddrPort { return netip.MustParseAddrPort(s) }
func udp(s string) *net.UDPConn {
	a := ap(s)
	f := "udp4"
	if a.Addr().Is6() {
		f = "udp6"
	}
	c, e := net.ListenUDP(f, net.UDPAddrFromAddrPort(a))
	must(e)
	// Existing relay/origin request, no sysctl tuning or privileged buffer force.
	must(c.SetReadBuffer(64 << 10))
	must(c.SetWriteBuffer(64 << 10))
	return c
}

type edge interface {
	Send(flow int, b []byte) error
	Receive(ctx context.Context) (int, []byte, error)
	Close()
}
type event struct { // stable little endian 32B record: ns, sequence, flow, fragment, phase, result, bytes, reserved
	ns, seq       uint64
	flow          uint32
	idx           uint16
	phase, result byte
	n             uint32
}
type logFile struct {
	w *bufio.Writer
	f *os.File
}

func openLog(p string) *logFile {
	f, e := os.Create(p)
	must(e)
	return &logFile{bufio.NewWriterSize(f, 64<<10), f}
}
func (l *logFile) put(t event) {
	var b [32]byte
	binary.LittleEndian.PutUint64(b[:], t.ns)
	binary.LittleEndian.PutUint64(b[8:], t.seq)
	binary.LittleEndian.PutUint32(b[16:], t.flow)
	binary.LittleEndian.PutUint16(b[20:], t.idx)
	b[22] = t.phase
	b[23] = t.result
	binary.LittleEndian.PutUint32(b[24:], t.n)
	_, e := l.w.Write(b[:])
	must(e)
}
func (l *logFile) close() { must(l.w.Flush()); must(l.f.Sync()); must(l.f.Close()) }

type sockets struct {
	c       []*net.UDPConn
	control []net.Conn
	remote  []netip.AddrPort
	origin  netip.AddrPort
	socks   bool
	recv    chan packet
	closed  chan struct{}
	wg      sync.WaitGroup
}
type packet struct {
	flow int
	data []byte
}

func (s *sockets) start() {
	s.recv = make(chan packet)
	s.closed = make(chan struct{})
	for i, c := range s.c {
		s.wg.Add(1)
		go func(i int, c *net.UDPConn) {
			defer s.wg.Done()
			b := make([]byte, 65536)
			for {
				n, _, flags, from, e := c.ReadMsgUDPAddrPort(b, nil)
				if e != nil {
					return
				}
				if flags&0x20 != 0 {
					continue
				}
				if from != s.remote[i] {
					continue
				}
				v := b[:n]
				if s.socks {
					if len(v) < 4 || v[0] != 0 || v[1] != 0 || v[2] != 0 {
						continue
					}
					a, k, e := wire.ParseAddr(v[3:], false)
					if e != nil || !a.Numeric() || a.IP.Unmap() != s.origin.Addr().Unmap() || a.Port != s.origin.Port()+uint16(i) {
						continue
					}
					v = v[3+k:]
				}
				// Synchronous handoff; no additional datagram queue to hide receive pressure.
				p := packet{i, append([]byte(nil), v...)}
				select {
				case s.recv <- p:
				case <-s.closed:
					return
				}
			}
		}(i, c)
	}
}
func (s *sockets) Send(flow int, b []byte) error {
	if s.socks {
		a := wire.Addr{IP: s.origin.Addr(), Port: s.origin.Port() + uint16(flow)}
		b = append(wire.AppendAddr([]byte{0, 0, 0}, a), b...)
	}
	_, e := s.c[flow].WriteToUDPAddrPort(b, s.remote[flow])
	return e
}
func (s *sockets) Receive(ctx context.Context) (int, []byte, error) {
	select {
	case p := <-s.recv:
		return p.flow, p.data, nil
	case <-ctx.Done():
		return 0, nil, ctx.Err()
	}
}
func (s *sockets) Close() {
	close(s.closed)
	for _, c := range s.c {
		c.Close()
	}
	for _, c := range s.control {
		c.Close()
	}
	s.wg.Wait()
}

type quicEdge struct {
	s     *quic.Conn
	close func()
}

func (q *quicEdge) Send(_ int, b []byte) error { return q.s.SendDatagram(b) }
func (q *quicEdge) Receive(ctx context.Context) (int, []byte, error) {
	b, e := q.s.ReceiveDatagram(ctx)
	return -1, b, e
}
func (q *quicEdge) Close() { q.s.CloseWithError(0, ""); q.close() }
func qEdge(o options) edge {
	p := "000102030405060708090a0b0c0d0e0f"
	peer := "exit"
	if o.role == "exit" {
		peer = "gateway"
	}
	tc, e := identity.TLS(o.role, p, read(filepath.Join(o.keys, o.role, "cert.pem")), read(filepath.Join(o.keys, o.role, "key.pem")), [][]byte{read(filepath.Join(o.keys, peer, "cert.pem"))})
	must(e)
	tr, e := transport.Bind(ap(o.local))
	must(e)
	ctx, can := context.WithTimeout(context.Background(), 12*time.Second)
	defer can()
	cfg := transport.QUICConfig(o.role)
 if os.Getenv("QLOGDIR") != "" { cfg.Tracer = qlog.DefaultConnectionTracer }
 if o.role == "gateway" {
  tr.VerifySourceAddress = func(net.Addr) bool { return true }
		l, e := tr.Listen(tc, cfg)
		must(e)
		s, e := l.Accept(ctx)
		must(e)
		return &quicEdge{s, func() { l.Close(); transport.Close(tr) }}
	}
	s, e := tr.Dial(ctx, net.UDPAddrFromAddrPort(ap(o.peer)), tc, cfg)
	must(e)
	return &quicEdge{s, func() { transport.Close(tr) }}
}
func rawEdge(o options) edge {
	s := &sockets{}
	for i := 0; i < o.flows; i++ {
		a := ap(o.local)
		b := ap(o.peer)
		s.c = append(s.c, udp(netip.AddrPortFrom(a.Addr(), a.Port()+uint16(i)).String()))
		s.remote = append(s.remote, netip.AddrPortFrom(b.Addr(), b.Port()+uint16(i)))
	}
	s.start()
	return s
}
func full(c net.Conn, b []byte)  { _, e := io.ReadFull(c, b); must(e) }
func write(c net.Conn, b []byte) { must(wire.WriteFull(c, b)) }
func connectSocks(addr, password string) (net.Conn, netip.AddrPort) {
	c, e := net.DialTimeout("tcp", addr, 5*time.Second)
	must(e)
	must(c.SetDeadline(time.Now().Add(12 * time.Second)))
	method := byte(0)
	if password != "" {
		method = 2
	}
	write(c, []byte{5, 1, method})
	r := make([]byte, 2)
	full(c, r)
	if r[0] != 5 || r[1] != method {
		panic("SOCKS auth method")
	}
	if method == 2 {
		x := append([]byte{1, 9}, []byte("hytr-link")...)
		x = append(x, byte(len(password)))
		x = append(x, []byte(password)...)
		write(c, x)
		full(c, r)
		if r[1] != 0 {
			panic("SOCKS auth")
		}
	}
	write(c, []byte{5, 3, 0, 1, 0, 0, 0, 0, 0, 0})
	h := make([]byte, 3)
	full(c, h)
	if h[0] != 5 || h[1] != 0 || h[2] != 0 {
		panic(fmt.Sprintf("UDP ASSOCIATE response %x", h))
	}
	a, e := wire.ReadAddr(c, true)
	must(e)
	if !a.Numeric() || a.Port == 0 {
		panic("bad relay")
	}
	ip := a.IP.Unmap()
	if ip.IsUnspecified() {
		ip = ap(addr).Addr()
	}
	if !ip.IsLoopback() {
		panic("nonloopback relay")
	}
	must(c.SetDeadline(time.Time{}))
	return c, netip.AddrPortFrom(ip, a.Port)
}
func clientEdge(o options) edge {
	s := &sockets{socks: true, origin: ap(o.origin)}
	pw := ""
	if o.secret != "" {
		pw = string(read(o.secret))
	}
	for i := 0; i < o.flows; i++ {
		c, a := connectSocks(o.socks, pw)
		s.control = append(s.control, c)
		s.remote = append(s.remote, a)
		s.c = append(s.c, udp("127.0.0.1:0"))
	}
	// Establish every target before the common start. Registration is outside
	// marked traffic. Origin also verifies source and echoes a registration ACK.
	for i, c := range s.c {
		must(c.SetReadDeadline(time.Now().Add(10 * time.Second)))
		must(s.Send(i, []byte("HYTR-LAB-REGISTER")))
		buf := make([]byte, 128)
		n, from, e := c.ReadFromUDPAddrPort(buf)
		must(e)
		if from != s.remote[i] || n < 4 {
			panic("register response")
		}
		a, k, e := wire.ParseAddr(buf[3:n], false)
		must(e)
		if !a.Numeric() || a.IP != s.origin.Addr() || a.Port != s.origin.Port()+uint16(i) || string(buf[3+k:n]) != "HYTR-LAB-ACK" {
			panic("bad register ACK")
		}
		must(c.SetReadDeadline(time.Time{}))
	}
	s.start()
	return s
}
func originEdge(o options) edge {
	base := ap(o.origin)
	s := &sockets{}
	for i := 0; i < o.flows; i++ {
		s.c = append(s.c, udp(netip.AddrPortFrom(base.Addr(), base.Port()+uint16(i)).String()))
		s.remote = append(s.remote, netip.AddrPort{})
	}
	for i, c := range s.c {
		must(c.SetReadDeadline(time.Now().Add(20 * time.Second)))
		buf := make([]byte, 128)
		n, from, e := c.ReadFromUDPAddrPort(buf)
		must(e)
		if string(buf[:n]) != "HYTR-LAB-REGISTER" || from.Addr() != ap(o.peer).Addr() {
			panic(fmt.Sprintf("unexpected origin source %s", from))
		}
		s.remote[i] = from
		_, e = c.WriteToUDPAddrPort([]byte("HYTR-LAB-ACK"), from)
		must(e)
		must(c.SetReadDeadline(time.Time{}))
	}
	s.start()
	return s
}
func phase(o options, seq uint64) byte {
	if seq <= uint64(math.Floor(o.pps*float64(o.warm))) {
		return 0
	}
	return 1
}
func payload(o options, seq uint64, flow int) []byte {
	b := make([]byte, o.size)
	copy(b, "HL2!")
	binary.BigEndian.PutUint64(b[4:], seq)
	binary.BigEndian.PutUint32(b[12:], uint32(flow))
	binary.BigEndian.PutUint64(b[16:], o.seed)
	for i := 24; i < len(b); i++ {
		b[i] = byte(seq + uint64(i)*17 + o.seed + uint64(flow))
	}
	return b
}
func valid(o options, b []byte) (uint64, int, bool) {
	if len(b) != o.size || string(b[:4]) != "HL2!" || binary.BigEndian.Uint64(b[16:]) != o.seed {
		return 0, 0, false
	}
	q := binary.BigEndian.Uint64(b[4:])
	f := int(binary.BigEndian.Uint32(b[12:]))
	if f < 0 || f >= o.flows || f != int((q-1)%uint64(o.flows)) || q == 0 || q > uint64(math.Floor(o.pps*float64(o.warm+o.marked))) {
		return q, f, false
	}
	for i := 24; i < len(b); i++ {
		if b[i] != byte(q+uint64(i)*17+o.seed+uint64(f)) {
			return q, f, false
		}
	}
	return q, f, true
}
func offset(o options, i uint64) time.Duration {
	s := float64(i) / o.pps
	if o.pacing == "burst" {
		cycle := math.Floor(s / .004)
		s = cycle*.004 + (s-cycle*.004)/2
	}
	if o.pacing == "batch" {
		s = float64(i/uint64(o.flows)) * .04
	}
	return time.Duration(s * float64(time.Second))
}
func waitUntil(t time.Time) {
	for {
		d := time.Until(t)
		if d <= 0 {
			return
		}
		if d > 300*time.Microsecond {
			time.Sleep(d - 150*time.Microsecond)
		}
	}
}
func main() {
	var o options
	flag.StringVar(&o.mode, "mode", "raw", "raw, outer, quic, client, origin")
	flag.StringVar(&o.role, "role", "", "gateway or exit")
	flag.StringVar(&o.action, "action", "", "send or receive")
	flag.StringVar(&o.local, "local", "", "local AddrPort")
	flag.StringVar(&o.peer, "peer", "", "peer AddrPort (origin checks actual source IP)")
	flag.StringVar(&o.origin, "origin", "", "origin base AddrPort")
	flag.StringVar(&o.socks, "socks", "", "SOCKS endpoint")
	flag.StringVar(&o.secret, "secret", "", "secret file")
	flag.StringVar(&o.keys, "keys", "", "test credential directory")
	flag.StringVar(&o.out, "out", "", "output directory")
	flag.IntVar(&o.flows, "flows", 1, "flow count")
	flag.IntVar(&o.size, "size", 1060, "logical user bytes")
	flag.Float64Var(&o.pps, "pps", 100, "logical user PPS")
	flag.StringVar(&o.pacing, "pacing", "steady", "steady/burst/batch")
	flag.Int64Var(&o.start, "start", 0, "common start Unix nanoseconds")
	flag.IntVar(&o.warm, "warm", 5, "warmup seconds")
	flag.IntVar(&o.marked, "marked", 15, "measured seconds")
	flag.IntVar(&o.drain, "drain", 10, "drain seconds")
	flag.Uint64Var(&o.seed, "seed", 20261230, "seed")
	flag.Parse()
	if o.size < 24 || o.size > 65507 || o.flows < 1 || o.flows > 64 || o.pps <= 0 || o.start == 0 || o.out == "" || o.marked < 1 || o.warm < 0 || o.drain < 1 || o.pps*float64(o.warm+o.marked) > 2e6 {
		panic("invalid fixture parameters")
	}
	var e edge
	switch o.mode {
	case "quic":
		e = qEdge(o)
	case "raw", "outer":
		e = rawEdge(o)
	case "client":
		e = clientEdge(o)
	case "origin":
		e = originEdge(o)
	default:
		panic("mode")
	}
	defer e.Close()
	start := time.Unix(0, o.start)
	if time.Now().After(start) {
		panic("late setup")
	}
	log := openLog(filepath.Join(o.out, o.action+".bin"))
	defer log.close()
	until := start.Add(time.Duration(o.warm+o.marked+o.drain) * time.Second)
	fragmented := o.mode == "quic" || o.mode == "outer"
	count := uint64(math.Floor(o.pps * float64(o.warm+o.marked)))
	if o.action == "send" {
		for i := uint64(0); i < count; i++ {
			due := start.Add(offset(o, i))
			waitUntil(due)
			seq := i + 1
			flow := int(i % uint64(o.flows))
			b := payload(o, seq, flow)
			// Do not catch up an expired sending interval or turn queue stalls into a new burst.
			if time.Since(due) > 2*time.Millisecond || time.Now().After(start.Add(time.Duration(o.warm+o.marked) * time.Second)) {
				log.put(event{uint64(time.Now().UnixNano()), seq, uint32(flow), 0, phase(o, seq), 2, 0})
				continue
			}
			frames := [][]byte{b}
			if fragmented {
				logical := wire.AppendAddr(nil, wire.Addr{IP: ap(o.origin).Addr(), Port: ap(o.origin).Port() + uint16(flow)})
				logical = append(logical, b...)
				frames = nil
				for n := 0; n < wire.Fragments(len(logical)); n++ {
					f, err := wire.MakeFragment(make([]byte, wire.MaxMessage), uint64(flow+1), seq, logical, n)
					must(err)
					frames = append(frames, f)
				}
			}
			for j, f := range frames {
				before := time.Now()
				err := e.Send(flow, f)
				res := byte(0)
				if err != nil {
					res = 1
				}
				log.put(event{uint64(before.UnixNano()), seq, uint32(flow), uint16(j), phase(o, seq), res, uint32(len(f))})
				log.put(event{uint64(time.Now().UnixNano()), seq, uint32(flow), uint16(j), phase(o, seq), res + 4, uint32(len(f))})
			}
		}
		waitUntil(until.Add(200 * time.Millisecond))
	} else if o.action == "receive" {
		ctx, cancel := context.WithDeadline(context.Background(), until)
		defer cancel()
		for {
			flow, b, err := e.Receive(ctx)
			if err != nil {
				if ctx.Err() != nil {
					break
				}
				panic(err)
			}
			now := uint64(time.Now().UnixNano())
			if fragmented {
				f, x := wire.ParseFragment(b)
				if x != nil || f.Assoc > uint64(o.flows) || (flow >= 0 && uint64(flow+1) != f.Assoc) {
					log.put(event{now, 0, 0, 0, 0, 3, uint32(len(b))})
					continue
				}
				r := byte(0)
				if f.Seq > count || f.Assoc != uint64((f.Seq-1)%uint64(o.flows))+1 {
					r = 3
				} else {
					logical := wire.AppendAddr(nil, wire.Addr{IP: ap(o.origin).Addr(), Port: ap(o.origin).Port() + uint16(f.Assoc-1)})
					logical = append(logical, payload(o, f.Seq, int(f.Assoc-1))...)
					expected, x := wire.MakeFragment(make([]byte, wire.MaxMessage), f.Assoc, f.Seq, logical, f.Index)
					if x != nil || !bytes.Equal(expected, b) {
						r = 3
					}
				}
				log.put(event{now, f.Seq, uint32(f.Assoc - 1), uint16(f.Index), phase(o, f.Seq), r, uint32(len(b))})
			} else {
				q, f, ok := valid(o, b)
				r := byte(0)
				if !ok || f != flow {
					r = 3
				}
				log.put(event{now, q, uint32(f), 0, phase(o, q), r, uint32(len(b))})
			}
		}
	} else {
		panic("action")
	}
	// Never print secrets or per-packet data. Raw events remain on disk.
	b, _ := json.Marshal(map[string]any{"mode": o.mode, "action": o.action, "planned": count, "start_ns": o.start, "size": o.size, "flows": o.flows, "pps": o.pps, "seed": o.seed, "pacing": o.pacing})
	fmt.Println(string(b))
}
