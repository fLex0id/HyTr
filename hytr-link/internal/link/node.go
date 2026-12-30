package link

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"github.com/fLex0id/HyTr/hytr-link/internal/metrics"
	"github.com/fLex0id/HyTr/hytr-link/internal/policy"
	"github.com/fLex0id/HyTr/hytr-link/internal/transport"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"log"
	"math/rand/v2"
	"net/netip"
	"os"
	"sync"
	"time"
)

type Node struct {
	c          *config.Config
	tls        *tls.Config
	m          *metrics.M
	eg         Egress
	mu         sync.Mutex
	session    *Session
	state      string
	generation uint64
	since      int64
	lastError  uint64
}

func NewNode(c *config.Config, t *tls.Config) (*Node, error) {
	n := &Node{c: c, tls: t, m: &metrics.M{}, state: "DOWN", since: time.Now().Unix()}
	if c.Role == "exit" {
		e, x := policy.New(c)
		if x != nil {
			return nil, x
		}
		n.eg = e
	}
	return n, nil
}
func (n *Node) Current() *Session { n.mu.Lock(); defer n.mu.Unlock(); return n.session }
func (n *Node) transition(s string, code uint64) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.state = s
	n.since = time.Now().Unix()
	n.lastError = code
	log.Print("HYTR-Link session: " + s)
}
func (n *Node) install(s *Session) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.session = s
	n.generation++
	n.state = "ESTABLISHED"
	n.since = time.Now().Unix()
	n.lastError = 0
	log.Print("HYTR-Link session: ESTABLISHED")
}
func (n *Node) remove(s *Session) {
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.session == s {
		n.session = nil
		n.state = "DOWN"
		n.since = time.Now().Unix()
		n.lastError = s.code.Load()
	}
}
func (n *Node) Status() []byte {
	n.mu.Lock()
	state, gen, since, last, s := n.state, n.generation, n.since, n.lastError, n.session
	n.mu.Unlock()
	admission := "NOT_READY"
	finger := ""
	version := 0
	if s != nil {
		finger = s.Peer().Fingerprint
		version = 1
		if s.Ready() {
			admission = "READY"
		}
	}
	if f, x := os.ReadDir("/proc/self/fd"); x == nil {
		n.m.Set("fd_active", uint64(len(f)))
	}
	v := map[string]any{"schema": 1, "role": n.c.Role, "process": "running", "session": state, "admission": admission, "observed_exit": "unknown", "protocol_version": version, "peer_fingerprint": finger, "generation": gen, "since": since, "last_error": last, "counters": n.m.Snapshot()}
	b, _ := json.Marshal(v)
	return b
}
func (n *Node) Run(ctx context.Context, secret []byte) error {
	local, x := n.c.Local.Addr()
	if x != nil {
		return x
	}
	addresses, x := policy.LocalAddresses()
	if x != nil || !addresses[local.Addr()] {
		return errors.New("underlay address unavailable")
	}
	t, x := transport.Bind(local)
	if x != nil {
		return x
	}
	defer transport.Close(t)
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	if n.c.Role == "gateway" {
		var prefixes []netip.Prefix
		for _, p := range n.c.PeerCIDRs {
			prefixes = append(prefixes, netip.MustParsePrefix(p))
		}
		l, x := transport.Listen(t, n.tls, prefixes)
		if x != nil {
			return x
		}
		defer l.Close()
		socks, x := ListenSOCKS(ctx, n.c.SocksPort, n.c.RelayFirst, n.c.RelayLast, secret, n.Current)
		if x != nil {
			return x
		}
		sd := make(chan struct{})
		go func() { socks.Run(); close(sd) }()
		defer func() { cancel(); <-sd }()
		return n.runGateway(ctx, l)
	}
	peer, x := n.c.Peer.Addr()
	if x != nil {
		return x
	}
	backoff := time.Second
	for ctx.Err() == nil {
		n.transition("HANDSHAKING", 0)
		n.m.Inc("reconnect_attempts")
		dial, c := context.WithTimeout(ctx, 10*time.Second)
		tr, e := transport.Dial(dial, t, peer, n.tls)
		c()
		if e != nil {
			if transport.Permanent(e) {
				n.m.Inc("auth_rejects")
				n.transition("BLOCKED", wire.Auth)
				<-ctx.Done()
				return nil
			}
			n.m.Inc("handshake_rejects")
		} else {
			n.transition("NEGOTIATING", 0)
			s, e := NewSession(ctx, "exit", n.c.Pair(), n.c.Caps(), tr, n.eg, n.m)
			if e != nil {
				tr.Close(wire.Incompatible)
				if errors.Is(e, ErrIncompatible) || transport.Permanent(e) {
					n.transition("BLOCKED", wire.Incompatible)
					<-ctx.Done()
					return nil
				}
			} else {
				n.install(s)
				started := time.Now()
				s.Run()
				n.remove(s)
				if s.code.Load() == wire.Incompatible || s.code.Load() == wire.Auth {
					n.transition("BLOCKED", s.code.Load())
					<-ctx.Done()
					return nil
				}
				if time.Since(started) >= 60*time.Second {
					backoff = time.Second
				}
			}
		}
		n.transition("DOWN", wire.IO)
		delay := backoff - time.Duration(rand.Float64()*float64(backoff)/5)
		backoff = min(10*time.Second, 2*backoff)
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(delay):
		}
	}
	return nil
}
func (n *Node) runGateway(ctx context.Context, l *transport.Listener) error {
	var active sync.WaitGroup
	slot := make(chan struct{}, 1)
	defer active.Wait()
	for {
		tr, x := l.Accept(ctx)
		if x != nil {
			if ctx.Err() != nil {
				return nil
			}
			n.m.Inc("handshake_rejects")
			continue
		}
		select {
		case slot <- struct{}{}:
		default:
			tr.Close(wire.Busy)
			continue
		}
		active.Add(1)
		go func() {
			defer active.Done()
			defer func() { <-slot }()
			n.transition("NEGOTIATING", 0)
			s, x := NewSession(ctx, "gateway", n.c.Pair(), n.c.Caps(), tr, nil, n.m)
			if x != nil {
				tr.Close(wire.Incompatible)
				n.transition("DOWN", wire.Incompatible)
				return
			}
			n.install(s)
			s.Run()
			n.remove(s)
		}()
	}
}
func (n *Node) PHM(ctx context.Context, b []byte) ([]byte, error) {
	s := n.Current()
	if s == nil {
		return nil, errors.New("link unavailable")
	}
	return s.Report(ctx, b)
}
