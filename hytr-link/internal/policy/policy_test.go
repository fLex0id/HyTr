package policy

import (
	"github.com/fLex0id/HyTr/hytr-link/internal/config"
	"net/netip"
	"testing"
)

func TestOrdinaryLoopbackResolver(t *testing.T) {
	r := netip.MustParseAddr("127.0.0.53")
	e := &Engine{c: &config.Config{}, resolvers: map[netip.Addr]bool{r: true}}
	if !e.resolverAllowed(r) {
		t.Fatal("configured ordinary loopback stub rejected")
	}
	if e.resolverAllowed(netip.MustParseAddr("127.0.0.54")) {
		t.Fatal("unknown stub allowed")
	}
	e.source = netip.MustParseAddr("198.18.0.4")
	e.deny = []netip.Prefix{netip.MustParsePrefix("127.0.0.0/8")}
	if e.resolverAllowed(r) {
		t.Fatal("dedicated exit used local stub")
	}
}
