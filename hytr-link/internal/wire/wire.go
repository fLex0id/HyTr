// Package wire implements HYTR-Link v1 independently of the transport.
package wire

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net/netip"
	"strings"
)

const (
	Version   uint16 = 1
	CapUDP    uint32 = 1
	CapPHM    uint32 = 2
	MaxBody          = 16384
	Hello     byte   = 1
	Select    byte   = 2
	Ready     byte   = 3
	ExitState byte   = 4
	Ping      byte   = 5
	Pong      byte   = 6
	GoingAway byte   = 7
	PHMReport byte   = 8
	PHMAck    byte   = 9
)
const (
	TCPOpen       byte = 0x10
	UDPOpen       byte = 0x11
	Result        byte = 0x12
	Fragment      byte = 0x20
	StatusRequest byte = 0x40
	StatusReply   byte = 0x41
)

type Code byte

const (
	OK Code = iota
	General
	Denied
	Network
	Host
	Refused
	Timeout
	Limit
	NotReady
	BadAddress
	Unsupported
)
const (
	Normal uint64 = iota
	ProtocolError
	Auth
	Incompatible
	Busy
	Deadline
	IO
	Canceled
	Policy
	Shutdown
)

var ErrInvalid = errors.New("invalid HYTR-Link frame")

func U16(b []byte) uint16      { return binary.BigEndian.Uint16(b) }
func U32(b []byte) uint32      { return binary.BigEndian.Uint32(b) }
func U64(b []byte) uint64      { return binary.BigEndian.Uint64(b) }
func Put16(b []byte, v uint16) { binary.BigEndian.PutUint16(b, v) }
func Put32(b []byte, v uint32) { binary.BigEndian.PutUint32(b, v) }
func Put64(b []byte, v uint64) { binary.BigEndian.PutUint64(b, v) }

func ValidLength(t byte, n int) bool {
	switch t {
	case Hello:
		return n == 24
	case Select:
		return n == 30
	case Ready, ExitState:
		return n == 4
	case Ping, Pong, UDPOpen:
		return n == 8
	case GoingAway:
		return n == 1
	case PHMReport:
		return n >= 1 && n <= 16352
	case PHMAck:
		return n >= 1 && n <= 256
	case TCPOpen:
		return n >= 13 && n <= 265
	case Result:
		return n == 9 || n == 16 || n == 28
	case StatusRequest:
		return n == 0
	case StatusReply:
		return n >= 1 && n <= 4096
	}
	return false
}
func Read(r io.Reader) (byte, []byte, error) {
	var h [8]byte
	if _, e := io.ReadFull(r, h[:]); e != nil {
		return 0, nil, e
	}
	n := U32(h[4:])
	if h[1] != 0 || h[2] != 0 || h[3] != 0 || n > MaxBody || !ValidLength(h[0], int(n)) {
		return 0, nil, ErrInvalid
	}
	b := make([]byte, n)
	if _, e := io.ReadFull(r, b); e != nil {
		return 0, nil, e
	}
	return h[0], b, nil
}
func WriteFull(w io.Writer, b []byte) error {
	for len(b) > 0 {
		n, e := w.Write(b)
		if n < 0 || n > len(b) {
			return io.ErrShortWrite
		}
		b = b[n:]
		if e != nil {
			return e
		}
		if n == 0 {
			return io.ErrShortWrite
		}
	}
	return nil
}
func Write(w io.Writer, t byte, b []byte) error {
	if !ValidLength(t, len(b)) {
		return ErrInvalid
	}
	var h [8]byte
	h[0] = t
	Put32(h[4:], uint32(len(b)))
	if e := WriteFull(w, h[:]); e != nil {
		return e
	}
	return WriteFull(w, b)
}

type Addr struct {
	IP     netip.Addr
	Domain string
	Port   uint16
}

func (a Addr) String() string {
	if a.IP.IsValid() {
		return netip.AddrPortFrom(a.IP, a.Port).String()
	}
	return fmt.Sprintf("%s:%d", a.Domain, a.Port)
}
func (a Addr) Numeric() bool { return a.IP.IsValid() }
func ValidDomain(s string) bool {
	if len(s) < 1 || len(s) > 253 {
		return false
	}
	if _, err := netip.ParseAddr(s); err == nil {
		return false
	}
	trim := strings.TrimSuffix(s, ".")
	if trim == "" {
		return false
	}
	// A dotted all-numeric value must not fall through to DNS.
	allDigits := true
	for _, c := range trim {
		if c != '.' && (c < '0' || c > '9') {
			allDigits = false
			break
		}
	}
	if allDigits {
		return false
	}
	for _, label := range strings.Split(trim, ".") {
		if len(label) < 1 || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return false
		}
		for _, c := range label {
			if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '-') {
				return false
			}
		}
	}
	return true
}
func ParseAddr(b []byte, allowZero bool) (Addr, int, error) {
	var a Addr
	if len(b) == 0 {
		return a, 0, ErrInvalid
	}
	var n int
	switch b[0] {
	case 1:
		n = 7
		if len(b) < n {
			return a, 0, ErrInvalid
		}
		a.IP = netip.AddrFrom4([4]byte(b[1:5]))
	case 4:
		n = 19
		if len(b) < n {
			return a, 0, ErrInvalid
		}
		a.IP = netip.AddrFrom16([16]byte(b[1:17])).Unmap()
	case 3:
		if len(b) < 2 {
			return a, 0, ErrInvalid
		}
		n = 4 + int(b[1])
		if len(b) < n || !ValidDomain(string(b[2:n-2])) {
			return a, 0, ErrInvalid
		}
		a.Domain = strings.ToLower(string(b[2 : n-2]))
	default:
		return a, 0, ErrInvalid
	}
	a.Port = U16(b[n-2 : n])
	if !allowZero && a.Port == 0 {
		return Addr{}, 0, ErrInvalid
	}
	return a, n, nil
}
func ReadAddr(r io.Reader, allowZero bool) (Addr, error) {
	var h [2]byte
	if _, e := io.ReadFull(r, h[:1]); e != nil {
		return Addr{}, e
	}
	n := 0
	p := 1
	switch h[0] {
	case 1:
		n = 7
	case 4:
		n = 19
	case 3:
		if _, e := io.ReadFull(r, h[1:2]); e != nil {
			return Addr{}, e
		}
		n = 4 + int(h[1])
		p = 2
	default:
		return Addr{}, ErrInvalid
	}
	var b [257]byte
	copy(b[:p], h[:p])
	if _, e := io.ReadFull(r, b[p:n]); e != nil {
		return Addr{}, e
	}
	a, _, e := ParseAddr(b[:n], allowZero)
	return a, e
}
func AppendAddr(dst []byte, a Addr) []byte {
	if a.IP.IsValid() {
		ip := a.IP.Unmap()
		if ip.Is4() {
			v := ip.As4()
			dst = append(dst, 1)
			dst = append(dst, v[:]...)
		} else {
			v := ip.As16()
			dst = append(dst, 4)
			dst = append(dst, v[:]...)
		}
	} else {
		dst = append(dst, 3, byte(len(a.Domain)))
		dst = append(dst, a.Domain...)
	}
	return binary.BigEndian.AppendUint16(dst, a.Port)
}
func HelloBody(pair [16]byte, caps uint32) []byte {
	b := make([]byte, 24)
	copy(b, pair[:])
	Put16(b[16:], 1)
	Put16(b[18:], 1)
	Put32(b[20:], caps)
	return b
}
func SelectBody(pair [16]byte, caps uint32) []byte {
	b := make([]byte, 30)
	copy(b, pair[:])
	Put16(b[16:], 1)
	Put16(b[18:], 1)
	Put16(b[20:], 1)
	Put32(b[22:], caps)
	Put32(b[26:], caps)
	return b
}
func ValidState(b []byte) bool {
	return len(b) == 4 && b[2] == 0 && b[3] == 0 && ((b[0] == 1 && b[1] == 0) || (b[0] == 0 && b[1] >= 1 && b[1] <= 4))
}
func State(ready bool, reason byte) []byte {
	if ready {
		return []byte{1, 0, 0, 0}
	}
	return []byte{0, reason, 0, 0}
}
func OpenBody(id uint64, a *Addr) []byte {
	b := make([]byte, 8)
	Put64(b, id)
	if a != nil {
		b = AppendAddr(b, *a)
	}
	return b
}
func ResultBody(id uint64, code Code, a *Addr) []byte {
	b := make([]byte, 9)
	Put64(b, id)
	b[8] = byte(code)
	if code == OK && a != nil {
		b = AppendAddr(b, *a)
	}
	return b
}
func ParseResult(b []byte, id uint64, tcp bool) (Code, Addr, error) {
	if len(b) < 9 || U64(b) != id || b[8] > byte(Unsupported) {
		return General, Addr{}, ErrInvalid
	}
	c := Code(b[8])
	if c != OK || !tcp {
		if len(b) != 9 {
			return General, Addr{}, ErrInvalid
		}
		return c, Addr{}, nil
	}
	a, n, e := ParseAddr(b[9:], false)
	if e != nil || !a.Numeric() || a.IP.IsUnspecified() || n != len(b)-9 {
		return General, Addr{}, ErrInvalid
	}
	return c, a, nil
}
func REP(c Code) byte {
	switch c {
	case OK:
		return 0
	case Denied:
		return 2
	case Network:
		return 3
	case Host, Timeout:
		return 4
	case Refused:
		return 5
	case BadAddress:
		return 8
	case Unsupported:
		return 7
	}
	return 1
}
