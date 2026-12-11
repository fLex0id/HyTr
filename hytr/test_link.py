import base64, hashlib, unittest, pathlib, tempfile, json, socket, io
from contextlib import redirect_stdout
from unittest.mock import patch
import link

class PairingTests(unittest.TestCase):
    def setUp(self):
        self.seed=bytes(range(16)); self.pin=hashlib.sha256(b"test certificate").digest()
    def token(self, mode="reverse-hy2", obfs="none"):
        return link.encode(mode,obfs,"8.8.8.8",4444,self.seed,self.pin,8443)
    def test_roundtrip(self):
        for mode in ("direct-hy2","reverse-hy2"):
            for obfs in ("none","salamander","gecko"):
                t=self.token(mode,obfs)
                self.assertEqual(len(t),82)
                self.assertEqual(link.decode(t),(mode,obfs,"8.8.8.8",4444,self.seed,self.pin,8443))
    @patch("link.pub", side_effect=lambda k: base64.b64encode(hashlib.sha256(k.encode()).digest()).decode())
    def test_ipv6_matrix(self,_):
        ip="2606:4700:1234::8"
        for mode in ("direct-hy2","reverse-hy2"):
            for obfs in ("none","salamander","gecko"):
                t=link.encode(mode,obfs,ip,4444,self.seed,self.pin)
                self.assertEqual(len(t),98)
                self.assertTrue(t.startswith("H6-"))
                self.assertEqual(link.decode(t),(mode,obfs,ip,4444,self.seed,self.pin,8443))
                a,aw,ah,ag=link.render(t,True)
                b,bw,bh,bg=link.render(t,False)
                self.assertEqual(a["family"],6)
                self.assertEqual(ah["listen"],f"[{ip}]:4444")
                self.assertEqual(bh["server"],f"[{ip}]:4444")
                self.assertEqual(ah.get("obfs"),bh.get("obfs"))
                self.assertIn("10.77.0.",aw)
                self.assertIn("Endpoint = 127.0.0.1:51820",bw)
                self.assertEqual(a["local"],b["peer"])
                self.assertIn("iifname != \"lo\" udp dport",ag)
                self.assertIn("tcp dport 8443 drop",ag if a["role"]=="server" else bg)
                with self.assertRaises(ValueError): link.decode("H2-"+t[3:])
        for bad in ("::1","fe80::1","fd00::1","ff02::1","::ffff:8.8.8.8","2001:db8::1","2606:4700::1%eth0"):
            with self.assertRaises(ValueError): link.encode("reverse-hy2","gecko",bad,4444,self.seed,self.pin)
    def test_outer_udp_443(self):
        for ip in ("8.8.8.8", "2606:4700:1234::8"):
            for mode in ("direct-hy2", "reverse-hy2"):
                t=link.encode(mode,"none",ip,443,self.seed,self.pin,8443)
                self.assertEqual(link.decode(t)[3],443)
        with self.assertRaises(ValueError):
            link.encode("direct-hy2","none","8.8.8.8",80,self.seed,self.pin,8443)
    def test_corruption(self):
        t=self.token()
        for bad in (t[:-1],t+"x",t[:10]+("A" if t[10]!="A" else "B")+t[11:], "bad", "H1-"+t[3:]):
            with self.assertRaises(ValueError): link.decode(bad)
    def test_invalid_port(self):
        for p in (0,22,80,443,8008,1987,51820,51821,4444,65536):
            with self.assertRaises(ValueError): link.encode("reverse-hy2","none","8.8.8.8",4444,self.seed,self.pin,p)
    @patch("link.pub", side_effect=lambda k: base64.b64encode(hashlib.sha256(k.encode()).digest()).decode())
    def test_pair_matrix(self,_):
        for mode in ("direct-hy2","reverse-hy2"):
            for obfs in ("none","salamander","gecko"):
                token=self.token(mode,obfs)
                a,aw,ah,ag=link.render(token,True)
                b,bw,bh,bg=link.render(token,False)
                self.assertEqual(a["role"],"gateway" if mode=="reverse-hy2" else "server")
                self.assertNotEqual(a["role"],b["role"])
                self.assertEqual(a["local"],b["peer"])
                self.assertEqual(ah["auth"]["password"],bh["auth"])
                self.assertEqual(bh["tls"]["pinSHA256"].replace(":","").lower(),self.pin.hex())
                self.assertEqual("obfs" in ah,obfs!="none")
                self.assertEqual(ah.get("obfs"),bh.get("obfs"))
                if obfs!="none": self.assertEqual(ah["obfs"]["type"],obfs)
                raw=base64.urlsafe_b64decode(token[3:]+"=")
                self.assertEqual(raw[0],(8 if obfs=="gecko" else 4+2*(obfs=="salamander"))+(mode=="reverse-hy2"))
                for wg in (aw,bw):
                    self.assertIn("Table = off",wg)
                    self.assertIn("MTU = 1120",wg)
                    self.assertNotIn("0.0.0.0/0",wg)
                self.assertNotIn("Endpoint =",aw); self.assertIn("Endpoint = 127.0.0.1:51820",bw)
                server_guard=ag if a["role"]=="server" else bg
                self.assertIn('iifname != { "lo", "wg-hytr" } tcp dport 8443 drop',server_guard)
                self.assertIn('udp dport 8443 accept',server_guard)
                self.assertNotIn("19080",server_guard)
class EgressInfrastructureTests(unittest.TestCase):
    def test_registered_domains_and_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            managed = root / "managed"
            managed.write_text("tp.example.test - admin@example.test\n")
            consumers = root / "consumers.d"
            consumers.mkdir()
            (consumers / "another.json").write_text(json.dumps({
                "domain": "service.example.test", "sans": ["alias.example.test"]}))
            records = {"vpn.example.test": ["192.0.2.10", "2001:db8::10"],
                       "tp.example.test": ["192.0.2.20"],
                       "service.example.test": ["192.0.2.30"],
                       "alias.example.test": ["192.0.2.31"]}
            def resolve(host, _, family, __):
                values = [a for a in records[host] if (":" in a) == (family == socket.AF_INET6)]
                if not values:
                    raise socket.gaierror(socket.EAI_NONAME, "no record")
                return [(family, socket.SOCK_STREAM, 0, "", (a, 0)) for a in values]
            with patch("link.socket.getaddrinfo", side_effect=resolve):
                reserved = link.infrastructure_addresses(["vpn.example.test"], managed, consumers)
            self.assertEqual(reserved, {a for values in records.values() for a in values})
            route = {"dev": "eth0", "gateway": "192.0.2.1", "prefsrc": "192.0.2.2"}
            def ip_json(*args):
                if args[0] == "route":
                    return [route]
                return [{"ifname": "eth0", "addr_info": [
                    {"scope": "global", "local": a} for a in
                    ("192.0.2.2", "192.0.2.3", "192.0.2.10", "192.0.2.20",
                     "192.0.2.30", "192.0.2.31", "192.0.2.40")]}]
            with patch("link.D", root/"missing"), patch("link.ip_json", side_effect=ip_json), \
                 patch("link.infrastructure_addresses", return_value=reserved):
                out = io.StringIO()
                with redirect_stdout(out):
                    link.egress_addresses("192.0.2.3", ["vpn.example.test"])
                self.assertEqual(out.getvalue().split(), ["192.0.2.40"])
            with patch("link.socket.getaddrinfo", side_effect=socket.gaierror(socket.EAI_AGAIN, "DNS failed")):
                with self.assertRaises(ValueError):
                    link.infrastructure_addresses(["vpn.example.test"], managed, consumers)

if __name__=="__main__": unittest.main()
