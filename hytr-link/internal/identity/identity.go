package identity

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/hex"
	"encoding/pem"
	"errors"
	"fmt"
	"math/big"
	"os"
	"path/filepath"
	"time"

	"github.com/fLex0id/HyTr/hytr-link/internal/config"
)

const ALPN = "hytr-link"

func SAN(role, pair string) string { return role + "." + pair + ".hytr.invalid" }
func Opposite(role string) string {
	if role == "gateway" {
		return "exit"
	}
	return "gateway"
}
func usage(role string) x509.ExtKeyUsage {
	if role == "gateway" {
		return x509.ExtKeyUsageServerAuth
	}
	return x509.ExtKeyUsageClientAuth
}
func New(role, pair string, now time.Time) (cert, key []byte, err error) {
	if (role != "gateway" && role != "exit") || !config.LowerHex(pair, 16) {
		return nil, nil, errors.New("invalid identity")
	}
	priv, e := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if e != nil {
		return nil, nil, e
	}
	serial, e := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 128))
	if e != nil {
		return nil, nil, e
	}
	if serial.Sign() == 0 {
		serial.SetInt64(1)
	}
	san := SAN(role, pair)
	t := &x509.Certificate{SerialNumber: serial, Subject: pkix.Name{CommonName: san}, DNSNames: []string{san}, NotBefore: now.Add(-5 * time.Minute), NotAfter: now.Add(365 * 24 * time.Hour), KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{usage(role)}, BasicConstraintsValid: true, SignatureAlgorithm: x509.ECDSAWithSHA256}
	der, e := x509.CreateCertificate(rand.Reader, t, t, &priv.PublicKey, priv)
	if e != nil {
		return nil, nil, e
	}
	k, e := x509.MarshalPKCS8PrivateKey(priv)
	if e != nil {
		return nil, nil, e
	}
	return pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: k}), nil
}
func Parse(b []byte) (*x509.Certificate, error) {
	p, rest := pem.Decode(b)
	if p == nil || p.Type != "CERTIFICATE" || len(rest) != 0 {
		return nil, errors.New("expected a single leaf PEM")
	}
	return x509.ParseCertificate(p.Bytes)
}
func VerifyLeaf(c *x509.Certificate, role, pair string, now time.Time) error {
	k, ok := c.PublicKey.(*ecdsa.PublicKey)
	if !ok || k.Curve != elliptic.P256() || c.SignatureAlgorithm != x509.ECDSAWithSHA256 || c.IsCA || !c.BasicConstraintsValid || c.KeyUsage != x509.KeyUsageDigitalSignature || len(c.ExtKeyUsage) != 1 || c.ExtKeyUsage[0] != usage(role) || len(c.UnknownExtKeyUsage) > 0 || len(c.DNSNames) != 1 || c.DNSNames[0] != SAN(role, pair) || len(c.IPAddresses) > 0 || len(c.EmailAddresses) > 0 || len(c.URIs) > 0 || now.Before(c.NotBefore) || !now.Before(c.NotAfter) || c.SerialNumber.Sign() <= 0 || c.SerialNumber.BitLen() > 128 {
		return errors.New("invalid leaf role/pair/profile/time")
	}
	if e := c.CheckSignature(c.SignatureAlgorithm, c.RawTBSCertificate, c.Signature); e != nil {
		return errors.New("invalid self signature")
	}
	return nil
}
func Fingerprint(c *x509.Certificate) string {
	h := sha256.Sum256(c.Raw)
	return hex.EncodeToString(h[:])
}
func TLS(role, pair string, certPEM, keyPEM []byte, peerPEMs [][]byte) (*tls.Config, error) {
	own, e := Parse(certPEM)
	if e != nil {
		return nil, e
	}
	if e = VerifyLeaf(own, role, pair, time.Now()); e != nil {
		return nil, e
	}
	kp, e := tls.X509KeyPair(certPEM, keyPEM)
	if e != nil {
		return nil, e
	}
	p, _ := pem.Decode(keyPEM)
	if p == nil || p.Type != "PRIVATE KEY" {
		return nil, errors.New("expected PKCS8 key")
	}
	if len(peerPEMs) < 1 || len(peerPEMs) > 2 {
		return nil, errors.New("invalid pin count")
	}
	pool := x509.NewCertPool()
	pins := map[[32]byte]bool{}
	for _, b := range peerPEMs {
		c, e := Parse(b)
		if e != nil {
			return nil, e
		}
		if e = VerifyLeaf(c, Opposite(role), pair, time.Now()); e != nil {
			return nil, e
		}
		h := sha256.Sum256(c.Raw)
		if pins[h] {
			return nil, errors.New("duplicate pin")
		}
		pins[h] = true
		pool.AddCert(c)
	}
	kp.Leaf = own
	cfg := &tls.Config{MinVersion: tls.VersionTLS13, MaxVersion: tls.VersionTLS13, NextProtos: []string{ALPN}, Certificates: []tls.Certificate{kp}, SessionTicketsDisabled: true}
	if role == "gateway" {
		cfg.ClientAuth = tls.RequireAndVerifyClientCert
		cfg.ClientCAs = pool
	} else {
		cfg.RootCAs = pool
		cfg.ServerName = SAN("gateway", pair)
	}
	cfg.VerifyConnection = func(s tls.ConnectionState) error {
		if s.Version != tls.VersionTLS13 || s.NegotiatedProtocol != ALPN || s.DidResume || len(s.PeerCertificates) != 1 {
			return errors.New("invalid TLS identity")
		}
		c := s.PeerCertificates[0]
		if !pins[sha256.Sum256(c.Raw)] {
			return errors.New("unapproved peer")
		}
		return VerifyLeaf(c, Opposite(role), pair, time.Now())
	}
	return cfg, nil
}
func Load(c *config.Config) (*tls.Config, error) {
	cert, e := config.SafeRootFile(c.CertFile, false, 8192)
	if e != nil {
		return nil, e
	}
	key, e := config.SafeRootFile(c.KeyFile, true, 8192)
	if e != nil {
		return nil, e
	}
	var peers [][]byte
	for _, p := range c.PeerFiles {
		b, e := config.SafeRootFile(p, false, 8192)
		if e != nil {
			return nil, e
		}
		peers = append(peers, b)
	}
	return TLS(c.Role, c.PairID, cert, key, peers)
}
func Generate(role, pair, out string) (string, string, error) {
	if os.Geteuid() != 0 {
		return "", "", errors.New("keygen requires local root")
	}
	if pair == "" && role == "gateway" {
		var b [16]byte
		if _, e := rand.Read(b[:]); e != nil {
			return "", "", e
		}
		pair = hex.EncodeToString(b[:])
	}
	cert, key, e := New(role, pair, time.Now())
	if e != nil {
		return "", "", e
	}
	if e = os.Mkdir(out, 0700); e != nil {
		return "", "", e
	}
	ok := false
	defer func() {
		if !ok {
			_ = os.Remove(filepath.Join(out, "cert.pem"))
			_ = os.Remove(filepath.Join(out, "key.pem"))
			_ = os.Remove(out)
		}
	}()
	for n, b := range map[string][]byte{"cert.pem": cert, "key.pem": key} {
		f, e := os.OpenFile(filepath.Join(out, n), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if e != nil {
			return "", "", e
		}
		_, e = f.Write(b)
		if e == nil {
			e = f.Sync()
		}
		ce := f.Close()
		if e != nil {
			return "", "", e
		}
		if ce != nil {
			return "", "", ce
		}
	}
	c, e := Parse(cert)
	if e != nil {
		return "", "", e
	}
	ok = true
	return pair, fmt.Sprint(Fingerprint(c)), nil
}
