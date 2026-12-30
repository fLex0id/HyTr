"""New measurement-tool regressions, not product qualification."""
import json,pathlib,struct,tempfile,unittest
from profiles import positions
from analyze import REC,summarize
from evidence import pcap,snmp,snmp6,delta
from functional import addr
from stand import BUDGET
class TestKit(unittest.TestCase):
    def test_budget_and_matrix(self):
        p=positions()
        self.assertEqual(len(p),60)
        self.assertEqual(sum(BUDGET.values()),360)
        self.assertEqual(sum(x["warmup_s"]+x["marked_s"]+x["drain_s"] for x in p),1800)
        self.assertEqual(len({(x["name"],x["direction"],x["repeat"]) for x in p}),60)
    def test_loss_sets(self):
        with tempfile.TemporaryDirectory() as w:
            d=pathlib.Path(w);profile=dict(positions()[0],pps=4,warmup_s=0,marked_s=1,drain_s=1,start_ns=1_000_000_000)
            def row(t,q,code):return REC.pack(t,q,0,0,1,code,1060,0)
            (d/"send.bin").write_bytes(b"".join(row(1_000_000_000+i*250_000_000,i+1,0)+row(1_000_000_001+i*250_000_000,i+1,4) for i in range(4)))
            (d/"receive.bin").write_bytes(row(1_300_000_000,2,0)+row(1_310_000_000,1,0)+row(1_320_000_000,2,0)+row(2_100_000_000,4,0))
            r=summarize(d,profile,False,7)
            self.assertEqual((r["unique_rx"],r["missing"],r["reorder"],r["duplicate_frames"],r["late_within_drain"]),(3,1,1,1,1))
    def test_pcap_decode(self):
        with tempfile.TemporaryDirectory() as w:
            p=pathlib.Path(w)/"x.pcap"
            eth=b"\0"*12+b"\x08\x00"
            ipv4=b"\x45\0"+struct.pack("!H",32)+b"\0\0\0\0\x40\x11\0\0"+bytes([198,18,0,1,198,18,0,2])
            udp=struct.pack("!HHHH",24443,24443,12,0)+b"abcd"
            v=eth+ipv4+udp
            p.write_bytes(b"\xd4\xc3\xb2\xa1"+struct.pack("<HHIIII",2,4,0,0,96,1)+struct.pack("<IIII",1,0,len(v),len(v))+v)
            x=pcap(p)["by_direction"]["198.18.0.1 > 198.18.0.2"]
            self.assertEqual((x["l3_bytes"],x["quic_udp"],x["quic_max_udp"]),(32,1,4))
    def test_kernel_delta(self):
        self.assertEqual(delta(snmp("Udp: InDatagrams RcvbufErrors\nUdp: 1 4\n"),snmp("Udp: InDatagrams RcvbufErrors\nUdp: 7 6\n")),{"Udp.InDatagrams":6,"Udp.RcvbufErrors":2})
        self.assertEqual(snmp6("Udp6InErrors 3\n"),{"Udp6InErrors":3})
    def test_socks_addr(self):
        self.assertEqual(len(addr("198.19.0.2",53)),7)
        self.assertEqual(len(addr("2001:db8:20::2",53)),19)
        self.assertEqual(addr("test.invalid",53)[:2],b"\x03\x0c")
if __name__=="__main__":unittest.main()
