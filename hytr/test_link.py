import base64, hashlib, unittest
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
if __name__=="__main__": unittest.main()
