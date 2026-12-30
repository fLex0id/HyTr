package config

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/netip"
	"os"
	"path/filepath"
	"strings"
	"syscall"
)

const RuntimeDir = "/run/hytr-link-v1"
const ConfigDir = "/etc/hytr-link-v1"

type Endpoint struct {
	IP   string `json:"ip"`
	Port uint16 `json:"port"`
}

func (e Endpoint) Addr() (netip.AddrPort, error) {
	ip, err := netip.ParseAddr(e.IP)
	if err != nil || ip.Zone() != "" || ip.Is4In6() || !ip.IsGlobalUnicast() || e.Port == 0 {
		return netip.AddrPort{}, errors.New("invalid numeric endpoint")
	}
	return netip.AddrPortFrom(ip, e.Port), nil
}

type Config struct {
	Version    int       `json:"config_version"`
	Role       string    `json:"role"`
	PairID     string    `json:"pair_id"`
	Transport  string    `json:"transport"`
	Local      Endpoint  `json:"local_underlay"`
	Peer       *Endpoint `json:"peer_endpoint,omitempty"`
	PeerCIDRs  []string  `json:"peer_source_cidrs,omitempty"`
	CertFile   string    `json:"cert_file"`
	KeyFile    string    `json:"key_file"`
	PeerFiles  []string  `json:"peer_cert_files"`
	PHM        bool      `json:"phm_enabled"`
	SocksPort  uint16    `json:"socks_port,omitempty"`
	RelayFirst uint16    `json:"relay_first,omitempty"`
	RelayLast  uint16    `json:"relay_last,omitempty"`
	SecretFile string    `json:"socks_secret_file,omitempty"`
	EgressIP   string    `json:"egress_ip,omitempty"`
	IPv6       bool      `json:"ipv6_egress,omitempty"`
	Deny       []string  `json:"deny_cidrs,omitempty"`
	Infra      []string  `json:"infra_ips,omitempty"`
	Resolvers  []string  `json:"resolver_ips,omitempty"`
	DNSFirst   uint16    `json:"dns_first,omitempty"`
	DNSLast    uint16    `json:"dns_last,omitempty"`
	Generation string    `json:"policy_generation"`
}

func LowerHex(s string, n int) bool {
	if len(s) != 2*n || s != strings.ToLower(s) {
		return false
	}
	_, e := hex.DecodeString(s)
	return e == nil
}
func (c *Config) Pair() [16]byte {
	var p [16]byte
	b, _ := hex.DecodeString(c.PairID)
	copy(p[:], b)
	return p
}
func (c *Config) Caps() uint32 {
	if c.PHM {
		return 3
	}
	return 1
}
func (c *Config) Validate() error {
	if c.Version != 1 || c.Transport != "quic" || !LowerHex(c.PairID, 16) || !LowerHex(c.Generation, 32) || (c.Role != "gateway" && c.Role != "exit") {
		return errors.New("invalid version/role/pair/transport/generation")
	}
	local, e := c.Local.Addr()
	if e != nil {
		return e
	}
	if len(c.PeerFiles) < 1 || len(c.PeerFiles) > 2 || c.CertFile == "" || c.KeyFile == "" {
		return errors.New("missing credentials")
	}
	for _, p := range append([]string{c.CertFile, c.KeyFile}, c.PeerFiles...) {
		if !filepath.IsAbs(p) || filepath.Clean(p) != p {
			return errors.New("invalid credential path")
		}
	}
	if c.Role == "gateway" {
		if c.Peer != nil || c.EgressIP != "" || c.IPv6 || len(c.Deny) > 0 || len(c.Infra) > 0 || len(c.Resolvers) > 0 || c.DNSFirst != 0 || c.DNSLast != 0 {
			return errors.New("exit fields on gateway")
		}
		if c.SocksPort == 0 {
			c.SocksPort = 1080
		}
		if c.RelayFirst == 0 && c.RelayLast == 0 {
			c.RelayFirst = 20000
			c.RelayLast = 21023
		}
		if c.SecretFile == "" || !filepath.IsAbs(c.SecretFile) || filepath.Clean(c.SecretFile) != c.SecretFile || c.RelayFirst < 1024 || int(c.RelayLast)-int(c.RelayFirst)+1 < 512 || c.SocksPort == local.Port() || in(c.SocksPort, c.RelayFirst, c.RelayLast) || in(local.Port(), c.RelayFirst, c.RelayLast) {
			return errors.New("invalid proxy ports/secret")
		}
		for _, s := range c.PeerCIDRs {
			p, e := netip.ParsePrefix(s)
			if e != nil || p != p.Masked() || p.Addr().Is4In6() || p.Addr().Is4() != local.Addr().Is4() {
				return errors.New("invalid source CIDR")
			}
		}
	} else {
		if c.Peer == nil || len(c.PeerCIDRs) > 0 || c.SocksPort != 0 || c.RelayFirst != 0 || c.RelayLast != 0 || c.SecretFile != "" || local.Port() < 1024 {
			return errors.New("gateway fields or invalid exit underlay")
		}
		peer, e := c.Peer.Addr()
		if e != nil || peer.Addr().Is4() != local.Addr().Is4() || peer == local {
			return errors.New("invalid peer endpoint")
		}
		if c.DNSFirst == 0 && c.DNSLast == 0 {
			c.DNSFirst = 22000
			c.DNSLast = 22255
		}
		if c.DNSFirst < 1024 || int(c.DNSLast)-int(c.DNSFirst)+1 < 128 || in(local.Port(), c.DNSFirst, c.DNSLast) || len(c.Resolvers) < 1 || len(c.Resolvers) > 3 {
			return errors.New("invalid resolver pool")
		}
		if c.EgressIP != "" {
			p, e := netip.ParseAddr(c.EgressIP)
			if e != nil || p.Is4In6() || p.Zone() != "" || !p.IsGlobalUnicast() || p == local.Addr() {
				return errors.New("invalid dedicated source")
			}
		}
		for _, s := range c.Deny {
			p, e := netip.ParsePrefix(s)
			if e != nil || p != p.Masked() || p.Addr().Is4In6() {
				return errors.New("invalid deny CIDR")
			}
		}
		for _, s := range append(append([]string{}, c.Infra...), c.Resolvers...) {
			p, e := netip.ParseAddr(s)
			if e != nil || p.Zone() != "" || p.Is4In6() || p.IsUnspecified() || p.IsMulticast() {
				return errors.New("invalid infra/resolver IP")
			}
		}
	}
	return nil
}
func in(n, a, b uint16) bool { return n >= a && n <= b }

// Root-owned configuration hierarchy. Reject symlinks and writable parent directories.
func SafeRootFile(path string, secret bool, limit int64) ([]byte, error) {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path {
		return nil, errors.New("unsafe path")
	}
	for d := filepath.Dir(path); ; d = filepath.Dir(d) {
		i, e := os.Lstat(d)
		if e != nil || !i.IsDir() || i.Mode().Perm()&0022 != 0 {
			return nil, errors.New("unsafe directory")
		}
		if st, ok := i.Sys().(*syscall.Stat_t); !ok || st.Uid != 0 {
			return nil, errors.New("directory owner")
		}
		if d == "/" {
			break
		}
	}
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW, 0)
	if e != nil {
		return nil, e
	}
	defer f.Close()
	i, e := f.Stat()
	if e != nil || !i.Mode().IsRegular() || i.Mode().Perm()&0022 != 0 || i.Size() > limit {
		return nil, errors.New("unsafe config file")
	}
	if st, ok := i.Sys().(*syscall.Stat_t); !ok || st.Uid != 0 {
		return nil, errors.New("file owner")
	}
	if secret && i.Mode().Perm()&0007 != 0 {
		return nil, errors.New("secret permissions")
	}
	b, e := io.ReadAll(io.LimitReader(f, limit+1))
	if int64(len(b)) > limit {
		return nil, errors.New("file too large")
	}
	return b, e
}
func Load(path string) (*Config, []byte, error) {
	b, e := SafeRootFile(path, false, 65536)
	if e != nil {
		return nil, nil, e
	}
	var c Config
	if e = Decode(b, &c); e != nil {
		return nil, nil, e
	}
	if e = c.Validate(); e != nil {
		return nil, nil, e
	}
	// Strict role field ownership, including explicit empty or false fields.
	var fields map[string]any
	if e = Decode(b, &fields); e != nil {
		return nil, nil, e
	}
	required := []string{"config_version", "role", "pair_id", "transport", "local_underlay", "cert_file", "key_file", "peer_cert_files", "phm_enabled", "policy_generation"}
	forbidden := []string{"peer_endpoint", "egress_ip", "ipv6_egress", "deny_cidrs", "infra_ips", "resolver_ips", "dns_first", "dns_last"}
	if c.Role == "exit" {
		required = append(required, "peer_endpoint", "egress_ip", "ipv6_egress", "deny_cidrs", "infra_ips", "resolver_ips")
		forbidden = []string{"socks_port", "relay_first", "relay_last", "socks_secret_file", "peer_source_cidrs"}
	} else {
		required = append(required, "socks_secret_file")
	}
	for _, k := range required {
		v, ok := fields[k]
		if !ok || v == nil {
			return nil, nil, fmt.Errorf("missing required field %s", k)
		}
	}
	for _, k := range forbidden {
		if _, ok := fields[k]; ok {
			return nil, nil, fmt.Errorf("wrong-role field %s", k)
		}
	}
	return &c, b, nil
}
func (c *Config) Secret() ([]byte, error) {
	b, e := SafeRootFile(c.SecretFile, true, 43)
	if e != nil {
		return nil, e
	}
	d, e := base64.RawURLEncoding.Strict().DecodeString(string(b))
	if e != nil || len(d) != 32 || len(b) != 43 {
		return nil, errors.New("invalid SOCKS password")
	}
	return b, nil
}

type Receipt struct {
	ConfigSHA   string `json:"config_sha256"`
	Generation  string `json:"policy_generation"`
	UID         uint32 `json:"uid"`
	Role        string `json:"role"`
	NetNS       uint64 `json:"netns_inode"`
	GuardSHA    string `json:"guard_sha256"`
	ResolverSHA string `json:"resolver_sha256"`
}

func Hash(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func CheckReceipt(c *Config, raw []byte) error {
	if os.Geteuid() == 0 {
		return errors.New("Link must not run as root")
	}
	b, e := SafeRootFile(RuntimeDir+"/guard.json", false, 4096)
	if e != nil {
		return fmt.Errorf("guard receipt: %w", e)
	}
	var r Receipt
	if e = Decode(b, &r); e != nil {
		return e
	}
	i, e := os.Stat("/proc/self/ns/net")
	if e != nil {
		return e
	}
	st, ok := i.Sys().(*syscall.Stat_t)
	if !ok || r.NetNS != st.Ino || r.UID != uint32(os.Geteuid()) || r.ConfigSHA != Hash(raw) || r.Generation != c.Generation || r.Role != c.Role || !LowerHex(r.GuardSHA, 32) {
		return errors.New("guard receipt mismatch")
	}
	if c.Role == "exit" {
		b, e := os.ReadFile("/etc/resolv.conf")
		if e != nil || r.ResolverSHA != Hash(b) {
			return errors.New("resolver changed since guard apply")
		}
	}
	return nil
}
