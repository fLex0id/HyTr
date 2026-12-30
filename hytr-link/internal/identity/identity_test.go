package identity

import (
	"testing"
	"time"
)

func TestIdentityPolicy(t *testing.T) {
	p := "000102030405060708090a0b0c0d0e0f"
	now := time.Now()
	g, gk, e := New("gateway", p, now)
	if e != nil {
		t.Fatal(e)
	}
	x, _, e := New("exit", p, now)
	if e != nil {
		t.Fatal(e)
	}
	if _, e = TLS("gateway", p, g, gk, [][]byte{x}); e != nil {
		t.Fatal(e)
	}
	for _, peer := range [][][]byte{{g}, {x, x}} {
		if _, e = TLS("gateway", p, g, gk, peer); e == nil {
			t.Fatal("accepted wrong/duplicate peer")
		}
	}
	old, _, _ := New("exit", p, now.Add(-366*24*time.Hour))
	if _, e = TLS("gateway", p, g, gk, [][]byte{old}); e == nil {
		t.Fatal("accepted expired leaf")
	}
	other, _, _ := New("exit", "f00102030405060708090a0b0c0d0e0f", now)
	if _, e = TLS("gateway", p, g, gk, [][]byte{other}); e == nil {
		t.Fatal("accepted different pair")
	}
}
