package link

// C2 test-only experiment. Two paths: isolated production Gateway fragment/
// writer/sweeper with a real UDP sink (inject), and real reverse mTLS QUIC +
// actual SOCKS5 + both Link UDP engines and numeric loopback origin (wire).
// No private egress bypass enters the application binary. No external traffic;
// execute in a disposable network namespace containing only lo.

import (
 "bytes"
 "context"
 "encoding/binary"
 "encoding/json"
 "errors"
 "fmt"
 "io"
 "math"
 "net"
 "net/netip"
 "os"
 "os/exec"
 "path/filepath"
 "strconv"
 "strings"
 "syscall"
 "testing"
 "time"

 "github.com/fLex0id/HyTr/hytr-link/internal/identity"
 "github.com/fLex0id/HyTr/hytr-link/internal/metrics"
 "github.com/fLex0id/HyTr/hytr-link/internal/transport"
 "github.com/fLex0id/HyTr/hytr-link/internal/wire"
)

type c2Profile struct { Path, Pacing string; Rate, Flows, Size, Seconds int }
type c2SinkResult struct { Unique, Duplicate, Invalid, Reordered uint64; MaxID, MaxLatencyUS uint64; LatencyBuckets [11]uint64 }
type c2Flow struct {
 sink, origin, relay *net.UDPConn
 control *net.TCPConn
 relayAddr, originAddr, targetAddr netip.AddrPort
 a *association
}
type c2Result struct {
 Profile c2Profile
 Planned, Offered, Late, SendErrors uint64
 Sink c2SinkResult
 SinkDrops, ExitSocketDrops, MiddleDrops uint64
 MiddleSocketCount, MiddleRSSKiB int
 SinkRcvbuf, ExitRcvbuf int
 Gateway, Exit map[string]uint64
 OfferedMbps, DeliveredMbps float64
 InputDurationMS int64
}
func c2Listen(t *testing.T, limited bool)*net.UDPConn{
 t.Helper()
 c,e:=net.ListenUDP("udp4",&net.UDPAddr{IP:net.IPv4(127,0,0,1)})
 if e!=nil{t.Fatal(e)}
 if limited{if e=c.SetReadBuffer(64<<10);e!=nil{t.Fatal(e)};if e=c.SetWriteBuffer(64<<10);e!=nil{t.Fatal(e)}}
 t.Cleanup(func(){c.Close()});return c
}
func c2Addr(c *net.UDPConn)netip.AddrPort{return netip.MustParseAddrPort(c.LocalAddr().String())}
func c2Buffer(c *net.UDPConn)(n int,e error){
 rc,x:=c.SyscallConn();if x!=nil{return 0,x}
 var se error;e=rc.Control(func(fd uintptr){n,se=syscall.GetsockoptInt(int(fd),syscall.SOL_SOCKET,syscall.SO_RCVBUF)})
 if e==nil{e=se};return
}
func c2Drops(c *net.UDPConn)(uint64,error){
 // Linux per-socket cumulative drops. Every fixture IPv4 port is unique
 // in the isolated namespace. Do not equate aggregate UDP6 stats with this.
 return c2DropsPort(c2Addr(c).Port())
}
func c2DropsPort(p uint16)(uint64,error){
 b,e:=os.ReadFile("/proc/net/udp");if e!=nil{return 0,e}
 key:=fmt.Sprintf(":%04X",p)
 for _,l:=range strings.Split(string(b),"\n"){
  f:=strings.Fields(l)
  if len(f)>=13&&strings.HasSuffix(f[1],key){return strconv.ParseUint(f[len(f)-1],10,64)}
 }
 return 0,fmt.Errorf("UDP socket %d missing from proc",p)
}
type c2Egress struct { dest map[netip.AddrPort]bool }
func(c2Egress) Ready()(bool,byte){return true,0}
func(c2Egress) Reserve()bool{return true}
func(c2Egress) Release(){}
func(e c2Egress) DialReserved(ctx context.Context,n string,a wire.Addr)(net.Conn,error){
 dest:=netip.AddrPortFrom(a.IP,a.Port)
 if n!="udp"||!e.dest[dest]{return nil,errors.New("fixture refuses non-origin destination")}
 c,x:=(&net.Dialer{}).DialContext(ctx,"udp4",dest.String());if x!=nil{return nil,x}
 u,ok:=c.(*net.UDPConn);if !ok{c.Close();return nil,errors.New("not UDP")}
 if x=u.SetReadBuffer(64<<10);x==nil{x=u.SetWriteBuffer(64<<10)}
 if x!=nil{u.Close();return nil,x};return u,nil
}
func c2Pair(t *testing.T,ctx context.Context,eg Egress)(*Session,*Session,*SOCKS){
 t.Helper()
 const ph="000102030405060708090a0b0c0d0e0f"
 var pair [16]byte;for i:=range pair{pair[i]=byte(i)}
 g,gk,e:=identity.New("gateway",ph,time.Now());if e!=nil{t.Fatal(e)}
 x,xk,e:=identity.New("exit",ph,time.Now());if e!=nil{t.Fatal(e)}
 gt,e:=identity.TLS("gateway",ph,g,gk,[][]byte{x});if e!=nil{t.Fatal(e)}
 xt,e:=identity.TLS("exit",ph,x,xk,[][]byte{g});if e!=nil{t.Fatal(e)}
 a,e:=transport.Bind(netip.MustParseAddrPort("[::1]:0"));if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){transport.Close(a)})
 b,e:=transport.Bind(netip.MustParseAddrPort("[::1]:0"));if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){transport.Close(b)})
 lis,e:=transport.Listen(a,gt,nil);if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){lis.Close()})
 gm,xm:=&metrics.M{},&metrics.M{}
 type result struct{s *Session;e error};ch:=make(chan result,1)
 hc,stop:=context.WithTimeout(ctx,8*time.Second);defer stop()
 go func(){tr,e:=lis.Accept(hc);if e!=nil{ch<-result{nil,e};return};s,e:=NewSession(ctx,"gateway",pair,1,tr,nil,gm);ch<-result{s,e}}()
 tr,e:=transport.Dial(hc,b,a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(),xt);if e!=nil{t.Fatal(e)}
 exit,e:=NewSession(ctx,"exit",pair,1,tr,eg,xm);if e!=nil{t.Fatal(e)}
 rr:=<-ch;if rr.e!=nil{t.Fatal(rr.e)};gateway:=rr.s
 go gateway.Run();go exit.Run()
 socks,e:=ListenSOCKS(ctx,0,25000,25031,[]byte("c2-fixture"),func()*Session{return gateway});if e!=nil{t.Fatal(e)}
 go socks.Run()
 t.Cleanup(func(){gateway.Stop();exit.Stop();for _,s:=range []*Session{gateway,exit}{select{case <-s.Done():case <-time.After(5*time.Second):t.Error("generation not released")}}})
 return gateway,exit,socks
}
func c2Associate(t *testing.T,endpoint string,auth bool,f *c2Flow){
 t.Helper()
 c,e:=net.DialTimeout("tcp4",endpoint,3*time.Second);if e!=nil{t.Fatal(e)}
 f.control=c.(*net.TCPConn);t.Cleanup(func(){c.Close()})
 c.SetDeadline(time.Now().Add(5*time.Second))
 send:=func(b []byte){t.Helper();if e:=wire.WriteFull(c,b);e!=nil{t.Fatal(e)}}
 read:=func(b []byte){t.Helper();v:=make([]byte,len(b));_,e:=io.ReadFull(c,v);if e!=nil||!bytes.Equal(b,v){t.Fatalf("SOCKS expected %x got %x %v",b,v,e)}}
 if auth{
  send([]byte{5,1,2});read([]byte{5,2})
  u,pw:=[]byte("hytr-link"),[]byte("c2-fixture")
  req:=append([]byte{1,byte(len(u))},u...);req=append(req,byte(len(pw)));send(append(req,pw...));read([]byte{1,0})
 }else{send([]byte{5,1,0});read([]byte{5,0})}
 send(wire.AppendAddr([]byte{5,3,0},wire.Addr{IP:netip.IPv4Unspecified()}))
 read([]byte{5,0,0})
 bound,e:=wire.ReadAddr(c,false);if e!=nil{t.Fatal(e)}
 if !auth&&bound.IP.IsUnspecified(){bound.IP=netip.MustParseAddr("127.0.0.1")}
 f.relayAddr=netip.AddrPortFrom(bound.IP,bound.Port)
 if f.relayAddr.Addr()!=netip.MustParseAddr("127.0.0.1"){t.Fatal("non-loopback relay")}
 c.SetDeadline(time.Time{})
 seed:=wire.AppendAddr([]byte{0,0,0},wire.Addr{IP:f.originAddr.Addr(),Port:f.originAddr.Port()})
 seed=append(seed,[]byte("seed")...)
 if _,e=f.sink.WriteToUDPAddrPort(seed,f.relayAddr);e!=nil{t.Fatal(e)}
 f.origin.SetReadDeadline(time.Now().Add(5*time.Second))
 var b [16]byte;n,peer,e:=f.origin.ReadFromUDPAddrPort(b[:])
 if e!=nil||!bytes.Equal(b[:n],[]byte("seed")){t.Fatalf("seed failed %v %x",e,b[:n])}
 f.targetAddr=peer
 f.origin.SetDeadline(time.Time{})
}
// Stock SOCKS integration uses only the official pinned binary in the same
// disposable loopback network. Mixed local inbound -> standard SOCKS outbound
// to the actual Gateway relay. No Hysteria client/production route qualification.
func c2StartStock(t *testing.T,ctx context.Context,s *SOCKS)(string,int){
 t.Helper()
 bin:=os.Getenv("HYTR_C2_SINGBOX");if bin==""{t.Fatal("stock path requires pinned sing-box")}
 l,e:=net.ListenTCP("tcp4",&net.TCPAddr{IP:net.IPv4(127,0,0,1)});if e!=nil{t.Fatal(e)}
 port:=l.Addr().(*net.TCPAddr).Port;l.Close()
 ep:=fmt.Sprintf("127.0.0.1:%d",port)
 cfg:=map[string]any{
  "log":map[string]any{"level":"warn"},
  "inbounds":[]map[string]any{{"type":"mixed","tag":"local","listen":"127.0.0.1","listen_port":port}},
  "outbounds":[]map[string]any{{"type":"socks","tag":"link","server":"127.0.0.1","server_port":s.Addr().(*net.TCPAddr).Port,"version":"5","username":"hytr-link","password":"c2-fixture"}},
  "route":map[string]any{"final":"link"},
 }
 b,e:=json.Marshal(cfg);if e!=nil{t.Fatal(e)};dir:=t.TempDir();fp:=filepath.Join(dir,"stock.json")
 if e=os.WriteFile(fp,b,0600);e!=nil{t.Fatal(e)}
 if b,e:=exec.Command(bin,"check","-c",fp).CombinedOutput();e!=nil{t.Fatalf("stock config: %v %s",e,b)}
 log,e:=os.Create(filepath.Join(dir,"stock.log"));if e!=nil{t.Fatal(e)}
 sc,stop:=context.WithCancel(ctx);cmd:=exec.CommandContext(sc,bin,"run","-c",fp);cmd.Stdout=log;cmd.Stderr=log
 if e=cmd.Start();e!=nil{stop();log.Close();t.Fatal(e)}
 done:=make(chan error,1);go func(){done<-cmd.Wait()}()
 t.Cleanup(func(){stop();select{case <-done:case <-time.After(5*time.Second):cmd.Process.Kill();t.Error("stock process did not join")};log.Close()})
 deadline:=time.Now().Add(8*time.Second)
 for time.Now().Before(deadline){
  c,e:=net.DialTimeout("tcp4",ep,200*time.Millisecond);if e==nil{c.Close();return ep,cmd.Process.Pid}
  time.Sleep(50*time.Millisecond)
 }
 b,_=os.ReadFile(filepath.Join(dir,"stock.log"));t.Fatalf("stock SOCKS not ready: %s",b);return "",0
}
func c2ReadSink(f *c2Flow,p c2Profile,flow int,count uint64,out chan<- c2SinkResult){
 var r c2SinkResult;seen:=make([]bool,count+1)
 scratch:=make([]byte,65535);tail:=bytes.Repeat([]byte{byte(flow+0x50)},p.Size-24)
 for{
  n,_,flags,src,e:=f.sink.ReadMsgUDPAddrPort(scratch,nil);if e!=nil{if ne,ok:=e.(net.Error);!ok||!ne.Timeout(){r.Invalid++};break}
  if flags&syscall.MSG_TRUNC!=0||n<3||src!=f.relayAddr||scratch[0]!=0||scratch[1]!=0||scratch[2]!=0{r.Invalid++;continue}
  addr,off,e:=wire.ParseAddr(scratch[3:n],false)
  if e!=nil||addr.IP!=f.originAddr.Addr()||addr.Port!=f.originAddr.Port()||n-3-off!=p.Size{r.Invalid++;continue}
  b:=scratch[3+off:n];seq:=binary.BigEndian.Uint64(b)
  if seq==0||seq>count||int((seq-1)%uint64(p.Flows))!=flow||binary.BigEndian.Uint64(b[8:])!=uint64(flow)||!bytes.Equal(b[24:],tail){r.Invalid++;continue}
  if seen[seq]{r.Duplicate++;continue};seen[seq]=true;r.Unique++
  age:=time.Now().UnixNano()-int64(binary.BigEndian.Uint64(b[16:]))
  if age<0{r.Invalid++;continue};us:=uint64(age/1000);r.MaxLatencyUS=max(r.MaxLatencyUS,us)
  limits:=[10]uint64{250,500,1000,2000,4000,8000,16000,32000,64000,250000}
  k:=0;for k<len(limits)&&us>limits[k]{k++};r.LatencyBuckets[k]++
  if seq<r.MaxID{r.Reordered++}else{r.MaxID=seq}
 }
 out<-r
}
func c2Delta(a,b map[string]any)map[string]uint64{
 out:=map[string]uint64{}
 for k,v:=range b{
  n,ok:=v.(uint64);if !ok{continue}
  if k=="queue_peak_packets"||k=="queue_packets"||k=="queue_bytes"||k=="udp_assoc_active"||k=="udp_target_active"||k=="reassembly_bytes"{out[k]=n;continue}
  old,_:=a[k].(uint64);if n>=old{out[k]=n-old}
 }
 return out
}
func c2Wait(due time.Time){
 // Identical scheduler policy to the accepted lab load generator; no
 // catch-up of positions older than 2 ms.
 for{d:=time.Until(due);if d<=0{return};if d>300*time.Microsecond{time.Sleep(d-150*time.Microsecond)}}
}
func c2Offset(p c2Profile,idx uint64,pps float64)time.Duration{
 s:=float64(idx)/pps
 if p.Pacing=="burst"{cycle:=math.Floor(s/.004);s=cycle*.004+(s-cycle*.004)/2}
 return time.Duration(s*float64(time.Second))
}
func TestC2RXMeasure(t *testing.T){
 raw:=os.Getenv("HYTR_C2_MEASURE");if raw==""{t.Skip("opt-in C2 measurement")}
 var p c2Profile;if e:=json.Unmarshal([]byte(raw),&p);e!=nil{t.Fatal(e)}
 if p.Flows<1||p.Flows>4||p.Size<24||p.Size>4096||p.Rate<50||p.Rate>200||p.Seconds<1||p.Seconds>10||(p.Path!="inject"&&p.Path!="wire"&&p.Path!="stock")||(p.Pacing!="steady"&&p.Pacing!="burst"){t.Fatal("invalid fixture profile")}
 ifs,e:=net.Interfaces();if e!=nil||len(ifs)!=1||ifs[0].Name!="lo"{t.Fatal("measurement requires isolated net namespace")}
 ctx,cancel:=context.WithCancel(context.Background());t.Cleanup(cancel)
 flows:=make([]c2Flow,p.Flows);dest:=map[netip.AddrPort]bool{}
 for i:=range flows{f:=&flows[i];f.sink=c2Listen(t,false);f.origin=c2Listen(t,false);f.originAddr=c2Addr(f.origin);dest[f.originAddr]=true}
 var g,x *Session;stockPID:=0
 if p.Path=="inject"{
  g=&Session{ctx:ctx,cancel:cancel,m:&metrics.M{},role:"gateway"}
  g.udp=newUDP(g)
  g.Spawn(g.udp.sweepLoop)
  t.Cleanup(func(){cancel();g.udp.closeAll();done:=make(chan struct{});go func(){g.wg.Wait();close(done)}();select{case <-done:case <-time.After(5*time.Second):t.Error("inject workers not released")}})
  for i:=range flows{
   f:=&flows[i];f.relay=c2Listen(t,true);f.relayAddr=c2Addr(f.relay)
   oc,stop:=context.WithCancel(ctx);o:=&operation{id:uint64(i+1),udp:true,ctx:oc,cancel:stop}
   f.a=g.udp.register(o,f.relay)
   g.udp.mu.Lock();f.a.client=c2Addr(f.sink);g.udp.mu.Unlock()
  }
 }else{
  var socks *SOCKS;g,x,socks=c2Pair(t,ctx,c2Egress{dest})
  ep:=socks.Addr().String();auth:=true
  if p.Path=="stock"{ep,stockPID=c2StartStock(t,ctx,socks);auth=false}
  for i:=range flows{c2Associate(t,ep,auth,&flows[i])}
 }
 // No unbounded channel or receiver-side application queue. One reader
 // per client UDP socket with one preallocated datagram buffer and bitmap.
 pps:=float64(p.Rate)*1e6/(8*float64(p.Size))
 count:=uint64(math.Floor(pps*float64(p.Seconds)))
 results:=make(chan c2SinkResult,p.Flows)
 for i:=range flows{go c2ReadSink(&flows[i],p,i,count,results)}
 time.Sleep(100*time.Millisecond)
 beforeG:=g.m.Snapshot();var beforeX map[string]any;if x!=nil{beforeX=x.m.Snapshot()}
 r:=c2Result{Profile:p,Planned:count}
 // Preallocate repeated payload; sequence and flow ID are changed in-place
 // before each syscall. Application receives a unique owned fragment.
 payloads:=make([][]byte,p.Flows);for i:=range payloads{payloads[i]=bytes.Repeat([]byte{byte(i+0x50)},p.Size);binary.BigEndian.PutUint64(payloads[i][8:],uint64(i))}
 start:=time.Now().Add(20*time.Millisecond)
 until:=start.Add(time.Duration(p.Seconds)*time.Second)
 for i:=uint64(0);i<count;i++{
  due:=start.Add(c2Offset(p,i,pps));c2Wait(due)
  if time.Since(due)>2*time.Millisecond||time.Now().After(until){r.Late++;continue}
  k:=int(i%uint64(p.Flows));f:=&flows[k];b:=payloads[k];binary.BigEndian.PutUint64(b,i+1);binary.BigEndian.PutUint64(b[16:],uint64(time.Now().UnixNano()))
  if p.Path!="inject"{
   n,e:=f.origin.WriteToUDPAddrPort(b,f.targetAddr);if e!=nil||n!=len(b){r.SendErrors++;continue}
  }else{
   logical:=append(wire.AppendAddr(nil,wire.Addr{IP:f.originAddr.Addr(),Port:f.originAddr.Port()}),b...)
   // IDs are per association, exactly as production. Global IDs in payload
   // remain distinct. All fragments delivered to the real drain body.
   seq:=i/uint64(p.Flows)+1
   for j:=0;j<wire.Fragments(len(logical));j++{
    msg,e:=wire.MakeFragment(make([]byte,0,wire.MaxMessage),f.a.o.id,seq,logical,j);if e!=nil{t.Fatal(e)}
    frag,e:=wire.ParseFragment(msg);if e!=nil{t.Fatal(e)}
    g.m.Inc("udp_fragment_rx");g.udp.mu.Lock();g.udp.fragment(frag,msg);g.udp.mu.Unlock()
   }
  }
  r.Offered++
 }
 r.InputDurationMS=time.Since(start).Milliseconds()
 // Drain longer than READY TTL and allow actual wire delivery; do not retry.
 time.Sleep(500*time.Millisecond)
 for i:=range flows{flows[i].sink.SetReadDeadline(time.Now())}
 for i:=0;i<p.Flows;i++{v:=<-results;r.Sink.Unique+=v.Unique;r.Sink.Duplicate+=v.Duplicate;r.Sink.Invalid+=v.Invalid;r.Sink.Reordered+=v.Reordered;r.Sink.MaxLatencyUS=max(r.Sink.MaxLatencyUS,v.MaxLatencyUS);for j,n:=range v.LatencyBuckets{r.Sink.LatencyBuckets[j]+=n}}
 for i:=range flows{
  d,e:=c2Drops(flows[i].sink);if e!=nil{t.Fatal(e)};r.SinkDrops+=d
  b,e:=c2Buffer(flows[i].sink);if e!=nil{t.Fatal(e)};if i==0{r.SinkRcvbuf=b}else if b!=r.SinkRcvbuf{t.Fatal("inconsistent sink buffer")}
 }
 if stockPID!=0{
  g.udp.mu.Lock();var ports []uint16
  for _,a:=range g.udp.assocs{if a.client.IsValid(){ports=append(ports,a.client.Port())}}
  g.udp.mu.Unlock()
  if len(ports)==0{t.Fatal("no middle UDP socket")}
  r.MiddleSocketCount=len(ports)
  for _,port:=range ports{d,e:=c2DropsPort(port);if e!=nil{t.Fatal(e)};r.MiddleDrops+=d}
  if b,e:=os.ReadFile(fmt.Sprintf("/proc/%d/status",stockPID));e==nil{for _,l:=range strings.Split(string(b),"\n"){if strings.HasPrefix(l,"VmHWM:"){f:=strings.Fields(l);if len(f)>1{r.MiddleRSSKiB,_=strconv.Atoi(f[1])}}}}
 }
 r.Gateway=c2Delta(beforeG,g.m.Snapshot())
 if x!=nil{
  r.Exit=c2Delta(beforeX,x.m.Snapshot())
  // Each test target has one connected UDP socket, measure its own drops.
  x.udp.mu.Lock()
  var cs []*net.UDPConn
  for _,a:=range x.udp.assocs{for _,v:=range a.targets{if v.conn!=nil{cs=append(cs,v.conn)}}}
  x.udp.mu.Unlock()
  if len(cs)!=p.Flows{t.Fatalf("targets %d != %d",len(cs),p.Flows)}
  for _,c:=range cs{d,e:=c2Drops(c);if e!=nil{t.Fatal(e)};r.ExitSocketDrops+=d;b,e:=c2Buffer(c);if e!=nil{t.Fatal(e)};r.ExitRcvbuf=b}
 }
 r.OfferedMbps=float64(r.Offered)*float64(p.Size)*8/float64(p.Seconds)/1e6
 r.DeliveredMbps=float64(r.Sink.Unique)*float64(p.Size)*8/float64(p.Seconds)/1e6
 out,e:=json.Marshal(r);if e!=nil{t.Fatal(e)};fmt.Printf("C2RESULT %s\n",out)
 if r.Sink.Invalid+r.Sink.Duplicate>0||r.Sink.Unique>r.Offered||r.SendErrors>0{t.Fatal("integrity or generator failure")}
 if r.Gateway["queue_packets"]!=0||r.Gateway["reassembly_bytes"]!=0{t.Fatal("Gateway resources not drained")}
 if p.Path=="inject"&&p.Size==1060{
  if r.Offered!=r.Gateway["udp_user_rx_packets"]+r.Gateway["udp_queue_full_rx"]+r.Gateway["udp_queue_expired"]+r.Gateway["udp_socket_error"]+r.Gateway["udp_socket_timeout"]{t.Fatal("RX accounting not reconciled")}
 }
}
