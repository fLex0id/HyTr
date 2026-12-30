package transport

import (
	"context"
	"crypto/tls"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/identity"
	quic "github.com/quic-go/quic-go"
	"net"
	"net/netip"
	"sync"
	"time"
)

type qstream struct {
	*quic.Stream
	accepted bool
	once     sync.Once
}

func (s *qstream) CloseWrite() error { return s.Stream.Close() }
func (s *qstream) Reset(code uint64) {
	s.CancelRead(quic.StreamErrorCode(0x200 + code))
	s.CancelWrite(quic.StreamErrorCode(0x200 + code))
}
func (s *qstream) Release() {
	if s.accepted {
		s.once.Do(s.ReleaseStreamCredit)
	}
}
func (s *qstream) Priority(u int8, i bool) { s.SetPriority(u, i) }

type qsession struct {
	*quic.Conn
	peer Peer
}

func (s *qsession) Open(ctx context.Context) (Stream, error) {
	q, e := s.OpenStreamSync(ctx)
	if e != nil {
		return nil, e
	}
	return &qstream{Stream: q}, nil
}
func (s *qsession) Accept(ctx context.Context) (Stream, error) {
	q, e := s.AcceptStream(ctx)
	if e != nil {
		return nil, e
	}
	return &qstream{Stream: q, accepted: true}, nil
}
func (s *qsession) Send(b []byte) error {
	if len(b) > 1112 {
		return ErrMessageTooLarge
	}
	err := s.SendDatagram(b)
	var tooLarge *quic.DatagramTooLargeError
	if errors.As(err, &tooLarge) {
		return ErrMessageTooLarge
	}
	return err
}
func (s *qsession) Receive(c context.Context) ([]byte, error) { return s.ReceiveDatagram(c) }
func (s *qsession) Close(code uint64) error {
	return s.CloseWithError(quic.ApplicationErrorCode(0x100+code), "")
}
func (s *qsession) Peer() Peer { return s.peer }
func wrap(q *quic.Conn, own *tls.Config) (Session, error) {
	st := q.ConnectionState()
	if !st.TLS.HandshakeComplete || st.Used0RTT || st.TLS.NegotiatedProtocol != identity.ALPN || !st.SupportsDatagrams.Local || !st.SupportsDatagrams.Remote || len(st.TLS.PeerCertificates) != 1 {
		q.CloseWithError(0x103, "")
		return nil, errors.New("incompatible authenticated transport")
	}
	p := st.TLS.PeerCertificates[0]
	expires := p.NotAfter
	if len(own.Certificates) > 0 {
		c := own.Certificates[0].Leaf
		if c != nil && c.NotAfter.Before(expires) {
			expires = c.NotAfter
		}
	}
	return &qsession{Conn: q, peer: Peer{identity.Fingerprint(p), expires}}, nil
}
func QUICConfig(role string) *quic.Config {
	n := int64(768)
	if role == "gateway" {
		n = 1
	}
	return &quic.Config{Versions: []quic.Version{quic.Version1}, HandshakeIdleTimeout: 5 * time.Second, MaxIdleTimeout: 35 * time.Second, InitialStreamReceiveWindow: 256 << 10, MaxStreamReceiveWindow: 4 << 20, InitialConnectionReceiveWindow: 2 << 20, MaxConnectionReceiveWindow: 32 << 20, MaxIncomingStreams: n, MaxIncomingUniStreams: -1, RequireStreamCreditRelease: true, InitialPacketSize: 1200, DisablePathMTUDiscovery: true, EnableDatagrams: true}
}

// Bind a single numeric UDP socket, no wildcard or reuse.
func Bind(addr netip.AddrPort) (*quic.Transport, error) {
	family := "udp4"
	if addr.Addr().Is6() {
		family = "udp6"
	}
	c, e := net.ListenUDP(family, net.UDPAddrFromAddrPort(addr))
	if e != nil {
		return nil, e
	}
	return &quic.Transport{Conn: c}, nil
}
func Close(t *quic.Transport) { _ = t.Close(); _ = t.Conn.Close() }

type Listener struct {
	l   *quic.Listener
	tls *tls.Config
}

func (l *Listener) Accept(ctx context.Context) (Session, error) {
	q, e := l.l.Accept(ctx)
	if e != nil {
		return nil, e
	}
	return wrap(q, l.tls)
}
func (l *Listener) Close() error { return l.l.Close() }
func Listen(t *quic.Transport, tlsCfg *tls.Config, prefixes []netip.Prefix) (*Listener, error) {
	t.VerifySourceAddress = func(net.Addr) bool { return true }
	// Bound token bucket and concurrent handshakes. ConnContext itself is canceled
	// at connection close or handshake failure; slots are released after a bounded
	// handshake timeout or cancellation, so a live session doesn't hold admission forever.
	var mu sync.Mutex
	tokens := float64(16)
	last := time.Now()
	slots := make(chan struct{}, 8)
	t.ConnContext = func(ctx context.Context, info *quic.ClientInfo) (context.Context, error) {
		a, ok := info.RemoteAddr.(*net.UDPAddr)
		if !ok {
			return nil, errors.New("invalid peer")
		}
		ip := a.AddrPort().Addr().Unmap()
		allowed := len(prefixes) == 0
		for _, p := range prefixes {
			allowed = allowed || p.Contains(ip)
		}
		if !allowed {
			return nil, errors.New("source rejected")
		}
		mu.Lock()
		now := time.Now()
		tokens = min(16, tokens+now.Sub(last).Seconds()*8)
		last = now
		if tokens < 1 {
			mu.Unlock()
			return nil, errors.New("rate limited")
		}
		tokens--
		mu.Unlock()
		select {
		case slots <- struct{}{}:
		default:
			return nil, errors.New("handshake limit")
		}
		go func() {
			timer := time.NewTimer(10 * time.Second)
			defer timer.Stop()
			select {
			case <-ctx.Done():
			case <-timer.C:
			}
			<-slots
		}()
		return ctx, nil
	}
	l, e := t.Listen(tlsCfg, QUICConfig("gateway"))
	if e != nil {
		return nil, e
	}
	return &Listener{l, tlsCfg}, nil
}
func Dial(ctx context.Context, t *quic.Transport, peer netip.AddrPort, tlsCfg *tls.Config) (Session, error) {
	q, e := t.Dial(ctx, net.UDPAddrFromAddrPort(peer), tlsCfg, QUICConfig("exit"))
	if e != nil {
		return nil, e
	}
	return wrap(q, tlsCfg)
}

// Permanent identifies authenticated incompatibility / certificate alerts,
// rather than treating network timeouts as a permanent configuration error.
func Permanent(err error) bool {
	var te *quic.TransportError
	if errors.As(err, &te) && te.ErrorCode.IsCryptoError() {
		return true
	}
	var ae *quic.ApplicationError
	if errors.As(err, &ae) && (ae.ErrorCode == 0x102 || ae.ErrorCode == 0x103) {
		return true
	}
	return false
}
