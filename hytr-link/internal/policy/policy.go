// Package policy owns Exit-only literal-address checks and purpose-bound sockets.
// The independent root-managed nft guard is a mandatory second boundary.
package policy

import (
	"context"
	"errors"
	"fmt"
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"net"
	"net/netip"
	"os"
	"strings"
	"sync"
	"syscall"
	"time"
)

var ErrPolicy = errors.New("destination policy")
var ErrLimit = errors.New("resource limit")
var ErrDNS = errors.New("origin resolution failed")
var errCollision = errors.New("reserved socket port")
var builtin = []string{"0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4", "240.0.0.0/4", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8", "fec0::/10"}

func Builtin() []string { return append([]string(nil), builtin...) }

type Engine struct {
	c         *config.Config
	deny      []netip.Prefix
	infra     map[netip.Addr]bool
	resolvers map[netip.Addr]bool
	source    netip.Addr
	jobs, dns chan struct{}
	mu        sync.Mutex
	ports     map[uint16]bool
	cursor    uint16
	resolver  *net.Resolver
}

func New(c *config.Config) (*Engine, error) {
	if c.Role != "exit" {
		return nil, ErrPolicy
	}
	e := &Engine{c: c, infra: map[netip.Addr]bool{}, resolvers: map[netip.Addr]bool{}, jobs: make(chan struct{}, 128), dns: make(chan struct{}, 64), ports: map[uint16]bool{}, cursor: c.DNSFirst}
	for _, v := range append(Builtin(), c.Deny...) {
		p, x := netip.ParsePrefix(v)
		if x != nil {
			return nil, x
		}
		e.deny = append(e.deny, p)
	}
	for _, v := range c.Infra {
		p, x := netip.ParseAddr(v)
		if x != nil {
			return nil, x
		}
		e.infra[p.Unmap()] = true
	}
	local, x := c.Local.Addr()
	if x != nil {
		return nil, x
	}
	peer, x := c.Peer.Addr()
	if x != nil {
		return nil, x
	}
	e.infra[local.Addr()] = true
	e.infra[peer.Addr()] = true
	if c.EgressIP != "" {
		e.source, x = netip.ParseAddr(c.EgressIP)
		if x != nil {
			return nil, x
		}
	}
	for _, v := range c.Resolvers {
		p, x := netip.ParseAddr(v)
		if x != nil {
			return nil, x
		}
		e.resolvers[p.Unmap()] = true
	}
	e.resolver = &net.Resolver{PreferGo: true, Dial: e.resolverDial}
	return e, nil
}
func LocalAddresses() (map[netip.Addr]bool, error) {
	a, e := net.InterfaceAddrs()
	if e != nil {
		return nil, e
	}
	m := map[netip.Addr]bool{}
	for _, v := range a {
		p, e := netip.ParsePrefix(v.String())
		if e == nil {
			m[p.Addr().Unmap().WithZone("")] = true
		}
	}
	return m, nil
}
func (e *Engine) family(ip netip.Addr) bool {
	if e.source.IsValid() {
		return e.source.Is4() == ip.Is4()
	}
	return ip.Is4() || e.c.IPv6
}
func (e *Engine) Allowed(ip netip.Addr) bool {
	ip = ip.Unmap()
	if !ip.IsValid() || ip.Zone() != "" || !ip.IsGlobalUnicast() || !e.family(ip) || e.infra[ip] {
		return false
	}
	for _, p := range e.deny {
		if p.Contains(ip) {
			return false
		}
	}
	local, x := LocalAddresses()
	return x == nil && !local[ip]
}
func (e *Engine) Ready() (bool, byte) {
	local, x := LocalAddresses()
	if x != nil {
		return false, 2
	}
	addr, x := e.c.Local.Addr()
	if x != nil || !local[addr.Addr()] || (e.source.IsValid() && !local[e.source]) {
		return false, 2
	}
	if x = e.CheckResolver(); x != nil {
		return false, 3
	}
	return true, 0
}

// The pure-Go resolver consults its standard OS files; the hook refuses any
// unexpected DNS endpoint. Exotic NSS or stale nameservers are a preflight failure.
func (e *Engine) CheckResolver() error {
	b, x := os.ReadFile("/etc/resolv.conf")
	if x != nil {
		return x
	}
	found := map[netip.Addr]bool{}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(strings.SplitN(l, "#", 2)[0])
		if len(f) > 1 && f[0] == "nameserver" {
			ip, x := netip.ParseAddr(f[1])
			if x != nil || !e.resolvers[ip.Unmap()] {
				return ErrDNS
			}
			found[ip.Unmap()] = true
		}
	}
	if len(found) != len(e.resolvers) {
		return ErrDNS
	}
	if b, x = os.ReadFile("/etc/nsswitch.conf"); x == nil {
		for _, l := range strings.Split(string(b), "\n") {
			f := strings.Fields(strings.SplitN(l, "#", 2)[0])
			if len(f) > 0 && f[0] == "hosts:" {
				if strings.Join(f[1:], " ") != "files dns" && strings.Join(f[1:], " ") != "dns files" {
					return errors.New("unsupported hosts NSS")
				}
			}
		}
	}
	for ip := range e.resolvers {
		if !e.resolverAllowed(ip) {
			return ErrDNS
		}
	}
	return nil
}
func (e *Engine) resolverAllowed(ip netip.Addr) bool {
	if !e.resolvers[ip] || !e.family(ip) {
		return false
	}
	if !e.source.IsValid() && ip.IsLoopback() {
		// Linux 127/8 is routed to loopback even when a stub such as
		// 127.0.0.53 is not an individually assigned interface address.
		// The independent guard requires local fib/oif and loopback source.
		return true
	}
	return e.Allowed(ip)
}
func (e *Engine) Reserve() bool {
	select {
	case e.jobs <- struct{}{}:
		return true
	default:
		return false
	}
}
func (e *Engine) Release() { <-e.jobs }
func (e *Engine) Resolve(ctx context.Context, a wire.Addr) ([]netip.Addr, error) {
	if a.Numeric() {
		ip := a.IP.Unmap()
		if !e.Allowed(ip) {
			return nil, ErrPolicy
		}
		return []netip.Addr{ip}, nil
	}
	select {
	case e.dns <- struct{}{}:
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	defer func() { <-e.dns }()
	family := "ip"
	if e.source.IsValid() {
		if e.source.Is4() {
			family = "ip4"
		} else {
			family = "ip6"
		}
	} else if !e.c.IPv6 {
		family = "ip4"
	}
	ips, x := e.resolver.LookupNetIP(ctx, family, a.Domain)
	if x != nil {
		return nil, fmt.Errorf("%w: %w", ErrDNS, x)
	}
	out := make([]netip.Addr, 0, 8)
	for _, ip := range ips {
		p := ip.Unmap()
		if e.Allowed(p) {
			out = append(out, p)
			if len(out) >= 8 {
				break
			}
		}
	}
	if len(out) == 0 {
		if len(ips) > 0 {
			return nil, ErrPolicy
		}
		return nil, ErrDNS
	}
	return out, nil
}
func sockAddr(ip netip.Addr, ipv4 bool, port uint16) syscall.Sockaddr {
	if ipv4 {
		a := &syscall.SockaddrInet4{Port: int(port)}
		if ip.IsValid() {
			a.Addr = ip.As4()
		}
		return a
	}
	a := &syscall.SockaddrInet6{Port: int(port)}
	if ip.IsValid() {
		a.Addr = ip.As16()
	}
	return a
}
func portOf(a syscall.Sockaddr) int {
	switch b := a.(type) {
	case *syscall.SockaddrInet4:
		return b.Port
	case *syscall.SockaddrInet6:
		return b.Port
	}
	return 0
}
func (e *Engine) reserved(p int) bool {
	return p == int(e.c.Local.Port) || p >= int(e.c.DNSFirst) && p <= int(e.c.DNSLast)
}
func (e *Engine) literal(ctx context.Context, network string, ip netip.Addr, port, localPort uint16, dns bool) (net.Conn, error) {
	if port == 0 || (!dns && !e.Allowed(ip)) || (dns && (!e.resolverAllowed(ip) || port != 53)) {
		return nil, ErrPolicy
	}
	if e.source.IsValid() {
		a, x := LocalAddresses()
		if x != nil || !a[e.source] {
			return nil, ErrPolicy
		}
	}
	ipv4 := ip.Is4()
	family := "6"
	if ipv4 {
		family = "4"
	}
	d := net.Dialer{Control: func(_, _ string, raw syscall.RawConn) error {
		var err error
		x := raw.Control(func(fd uintptr) {
			if err = syscall.Bind(int(fd), sockAddr(e.source, ipv4, localPort)); err != nil {
				return
			}
			a, x := syscall.Getsockname(int(fd))
			if x != nil {
				err = x
				return
			}
			p := portOf(a)
			if p == 0 || (!dns && e.reserved(p)) || (dns && p != int(localPort)) {
				err = errCollision
				return
			}
		})
		if x != nil {
			return x
		}
		return err
	}}
	c, x := d.DialContext(ctx, network+family, netip.AddrPortFrom(ip, port).String())
	if x != nil {
		return nil, x
	}
	local, remote := c.LocalAddr().String(), c.RemoteAddr().String()
	la, x1 := netip.ParseAddrPort(local)
	ra, x2 := netip.ParseAddrPort(remote)
	if x1 != nil || x2 != nil || ra.Addr().Unmap() != ip || ra.Port() != port || (!dns && e.reserved(int(la.Port()))) || (dns && la.Port() != localPort) || (e.source.IsValid() && la.Addr().Unmap() != e.source) || (!dns && !e.Allowed(ip)) {
		c.Close()
		return nil, ErrPolicy
	}
	if u, ok := c.(*net.UDPConn); ok && !dns {
		if x = u.SetReadBuffer(64 << 10); x != nil {
			u.Close()
			return nil, x
		}
		if x = u.SetWriteBuffer(64 << 10); x != nil {
			u.Close()
			return nil, x
		}
	}
	return c, nil
}

// The caller reserves a job before starting, and releases it after return.
func (e *Engine) DialReserved(ctx context.Context, network string, a wire.Addr) (net.Conn, error) {
	ips, x := e.Resolve(ctx, a)
	if x != nil {
		return nil, x
	}
	var last error
	for _, ip := range ips {
		for i := 0; i < 4; i++ {
			c, err := e.literal(ctx, network, ip, a.Port, 0, false)
			if err == nil {
				return c, nil
			}
			last = err
			if !errors.Is(err, errCollision) {
				break
			}
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
	}
	if last == nil {
		last = ErrDNS
	}
	return nil, last
}
func (e *Engine) lease() (uint16, bool) {
	e.mu.Lock()
	defer e.mu.Unlock()
	n := int(e.c.DNSLast) - int(e.c.DNSFirst) + 1
	for i := 0; i < n; i++ {
		v := e.cursor
		if e.cursor == e.c.DNSLast {
			e.cursor = e.c.DNSFirst
		} else {
			e.cursor++
		}
		if !e.ports[v] {
			e.ports[v] = true
			return v, true
		}
	}
	return 0, false
}
func (e *Engine) unlease(p uint16) { e.mu.Lock(); delete(e.ports, p); e.mu.Unlock() }

type leasedUDP struct {
	*net.UDPConn
	release func()
	once    sync.Once
}

func (c *leasedUDP) Close() error { x := c.UDPConn.Close(); c.once.Do(c.release); return x }

type leasedTCP struct {
	*net.TCPConn
	release func()
	once    sync.Once
}

func (c *leasedTCP) Close() error { x := c.TCPConn.Close(); c.once.Do(c.release); return x }
func (e *Engine) resolverDial(ctx context.Context, network, address string) (net.Conn, error) {
	a, x := netip.ParseAddrPort(address)
	if x != nil || a.Port() != 53 || !e.resolverAllowed(a.Addr().Unmap()) {
		return nil, ErrDNS
	}
	if network != "udp" && network != "tcp" {
		return nil, ErrDNS
	}
	for i := 0; i < 8; i++ {
		p, ok := e.lease()
		if !ok {
			return nil, ErrLimit
		}
		c, x := e.literal(ctx, network, a.Addr().Unmap(), 53, p, true)
		if x == nil {
			release := func() { e.unlease(p) }
			switch v := c.(type) {
			case *net.UDPConn:
				return &leasedUDP{UDPConn: v, release: release}, nil
			case *net.TCPConn:
				return &leasedTCP{TCPConn: v, release: release}, nil
			default:
				c.Close()
				release()
				return nil, ErrDNS
			}
		}
		e.unlease(p)
		if !errors.Is(x, syscall.EADDRINUSE) && !errors.Is(x, errCollision) {
			return nil, x
		}
	}
	return nil, ErrLimit
}
func Code(err error) wire.Code {
	switch {
	case err == nil:
		return wire.OK
	case errors.Is(err, ErrPolicy):
		return wire.Denied
	case errors.Is(err, ErrLimit) || errors.Is(err, errCollision):
		return wire.Limit
	case errors.Is(err, context.DeadlineExceeded):
		return wire.Timeout
	case errors.Is(err, ErrDNS):
		return wire.Host
	case errors.Is(err, syscall.ENETUNREACH):
		return wire.Network
	case errors.Is(err, syscall.EHOSTUNREACH):
		return wire.Host
	case errors.Is(err, syscall.ECONNREFUSED):
		return wire.Refused
	}
	var ne net.Error
	if errors.As(err, &ne) && ne.Timeout() {
		return wire.Timeout
	}
	return wire.General
}
func Deadline(ctx context.Context) (context.Context, context.CancelFunc) {
	return context.WithTimeout(ctx, 10*time.Second)
}
