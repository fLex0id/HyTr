// Package phm implements the typed private handoff; the existing HYTR hub owns
// persistence, alert deduplication and Telegram, not this binary.
package phm

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"github.com/fLex0id/HyTr/hytr-link/internal/wire"
	"net"
	"os"
	"syscall"
	"time"
	"unicode/utf8"
)

type Snapshot struct {
	At           int64             `json:"at"`
	Period       int               `json:"period"`
	Measurements map[string]string `json:"measurements"`
}
type Alert struct {
	ID   string `json:"id"`
	Text string `json:"text"`
}
type Report struct {
	Schema   int      `json:"schema"`
	Nonce    string   `json:"nonce"`
	Sent     int64    `json:"sent"`
	Snapshot Snapshot `json:"snapshot"`
	Alert    *Alert   `json:"alert"`
}
type Ack struct {
	Nonce  string `json:"nonce"`
	Ack    string `json:"ack"`
	Status int    `json:"status"`
}

func ReportFrom(b []byte, now time.Time) (Report, error) {
	var r Report
	if len(b) < 1 || len(b) > 16352 {
		return r, wire.ErrInvalid
	}
	if e := config.Decode(b, &r); e != nil {
		return r, e
	}
	var fields map[string]json.RawMessage
	if e := config.Decode(b, &fields); e != nil {
		return r, e
	}
	if len(fields) != 5 || fields["alert"] == nil {
		return r, wire.ErrInvalid
	}
	t := now.Unix()
	s := r.Snapshot
	if r.Schema != 2 || !config.LowerHex(r.Nonce, 16) || r.Sent < t-120 || r.Sent > t+120 || (s.Period != 120 && s.Period != 300) || s.At < 0 || s.At > t+120 || (s.At != 0 && s.At < t-int64(2*s.Period+120)) || s.Measurements == nil {
		return r, wire.ErrInvalid
	}
	for k, v := range s.Measurements {
		if k != "ingress" && k != "link" && k != "egress" {
			return r, wire.ErrInvalid
		}
		if v != "ok" && v != "failed" && v != "stopped" && v != "degraded" && v != "uncertain" {
			return r, wire.ErrInvalid
		}
		if s.At == 0 && v != "uncertain" {
			return r, wire.ErrInvalid
		}
	}
	if r.Alert != nil {
		a := r.Alert
		h := sha256.Sum256([]byte(a.Text))
		if utf8.RuneCountInString(a.Text) < 1 || utf8.RuneCountInString(a.Text) > 3000 || a.ID != hex.EncodeToString(h[:]) {
			return r, wire.ErrInvalid
		}
	}
	return r, nil
}
func AckFrom(b []byte, r Report) (Ack, error) {
	var a Ack
	if len(b) < 1 || len(b) > 256 {
		return a, wire.ErrInvalid
	}
	if e := config.Decode(b, &a); e != nil {
		return a, e
	}
	var m map[string]json.RawMessage
	if e := config.Decode(b, &m); e != nil || len(m) != 3 || m["nonce"] == nil || m["ack"] == nil || m["status"] == nil {
		return a, wire.ErrInvalid
	}
	if a.Nonce != r.Nonce || a.Status < 0 || a.Status > 3 {
		return a, wire.ErrInvalid
	}
	want := ""
	if a.Status == 0 && r.Alert != nil {
		want = r.Alert.ID
	}
	if a.Ack != want {
		return a, wire.ErrInvalid
	}
	return a, nil
}
func Failure(r Report, status int) []byte {
	b, _ := json.Marshal(Ack{Nonce: r.Nonce, Status: status})
	return b
}
func PeerUID(c *net.UnixConn) (uint32, error) {
	raw, e := c.SyscallConn()
	if e != nil {
		return 0, e
	}
	var cr *syscall.Ucred
	var x error
	e = raw.Control(func(fd uintptr) { cr, x = syscall.GetsockoptUcred(int(fd), syscall.SOL_SOCKET, syscall.SO_PEERCRED) })
	if e != nil {
		return 0, e
	}
	if x != nil {
		return 0, x
	}
	return cr.Uid, nil
}
func Hub(ctx context.Context, b []byte, r Report) ([]byte, error) {
	p := config.RuntimeDir + "/hub.sock"
	i, e := os.Lstat(p)
	if e != nil || i.Mode()&os.ModeSocket == 0 {
		return nil, errors.New("hub unavailable")
	}
	if st, ok := i.Sys().(*syscall.Stat_t); !ok || st.Uid != 0 {
		return nil, errors.New("hub owner")
	}
	d := net.Dialer{}
	c, e := d.DialContext(ctx, "unix", p)
	if e != nil {
		return nil, e
	}
	defer c.Close()
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()
	uid, e := PeerUID(c.(*net.UnixConn))
	if e != nil || uid != 0 {
		return nil, errors.New("hub peer")
	}
	c.SetDeadline(time.Now().Add(8 * time.Second))
	if e = wire.Write(c, wire.PHMReport, b); e != nil {
		return nil, e
	}
	t, a, e := wire.Read(c)
	if e != nil || t != wire.PHMAck {
		return nil, wire.ErrInvalid
	}
	if _, e = AckFrom(a, r); e != nil {
		return nil, e
	}
	return a, nil
}
