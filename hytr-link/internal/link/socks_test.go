package link

import (
	"bytes"
	"context"
	"io"
	"net"
	"testing"
	"time"
)

func TestSOCKSFailClosedWithoutSession(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	password := bytes.Repeat([]byte("X"), 43)
	srv, e := ListenSOCKS(ctx, 0, 20000, 21023, password, func() *Session { return nil })
	if e != nil {
		t.Fatal(e)
	}
	done := make(chan struct{})
	go func() { srv.Run(); close(done) }()
	defer func() {
		cancel()
		select {
		case <-done:
		case <-time.After(2 * time.Second):
			t.Error("SOCKS did not terminate")
		}
	}()
	for _, tc := range []struct {
		name   string
		method byte
		secret []byte
		want   byte
	}{
		{"noauth", 0, password, 255}, {"wrong", 2, []byte("incorrect"), 1}, {"no_session", 2, password, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, e := net.DialTimeout("tcp", srv.Addr().String(), time.Second)
			if e != nil {
				t.Fatal(e)
			}
			defer c.Close()
			c.SetDeadline(time.Now().Add(time.Second))
			c.Write([]byte{5, 1, tc.method})
			b := make([]byte, 2)
			if _, e = io.ReadFull(c, b); e != nil {
				t.Fatal(e)
			}
			if tc.method == 0 {
				if b[1] != 255 {
					t.Fatal(b)
				}
				return
			}
			if b[1] != 2 {
				t.Fatal(b)
			}
			auth := append([]byte{1, 9}, []byte("hytr-link")...)
			auth = append(auth, byte(len(tc.secret)))
			auth = append(auth, tc.secret...)
			c.Write(auth)
			if _, e = io.ReadFull(c, b); e != nil {
				t.Fatal(e)
			}
			if tc.name == "wrong" {
				if b[1] != 1 {
					t.Fatal(b)
				}
				return
			}
			if b[1] != 0 {
				t.Fatal(b)
			}
			// No dial should be possible without a negotiated generation.
			c.Write([]byte{5, 1, 0, 1, 198, 18, 0, 2, 0, 53})
			if _, e = io.ReadFull(c, b); e != nil || b[1] != tc.want {
				t.Fatal(b, e)
			}
		})
	}
}
