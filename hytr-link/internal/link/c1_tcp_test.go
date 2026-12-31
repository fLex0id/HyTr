package link

import (
 "bytes"
 "context"
 "crypto/sha256"
 "errors"
 "fmt"
 "io"
 "net"
 "net/netip"
 "syscall"
 "testing"
 "time"

 "github.com/fLex0id/HyTr/hytr-link/internal/identity"
 "github.com/fLex0id/HyTr/hytr-link/internal/metrics"
 "github.com/fLex0id/HyTr/hytr-link/internal/transport"
 "github.com/fLex0id/HyTr/hytr-link/internal/wire"
)

// Component-only fixture, no production policy bypass: dial exactly one
// ephemeral loopback origin. No real user data, no external addresses.
type c1Egress struct { dest netip.AddrPort }
func (c1Egress) Ready()(bool,byte){return true,0}
func (c1Egress) Reserve()bool{return true}
func (c1Egress) Release(){}
func(e c1Egress) DialReserved(ctx context.Context,network string,a wire.Addr)(net.Conn,error){
 if network!="tcp" || a.IP!=e.dest.Addr() || a.Port!=e.dest.Port(){return nil,errors.New("fixture refuses non-origin destination")}
 return (&net.Dialer{}).DialContext(ctx,"tcp",e.dest.String())
}

type c1Pair struct {
 g,x *Session
 l *net.TCPListener
 socks *SOCKS
 gm,xm *metrics.M
}

func c1MakePair(t *testing.T, addr string) *c1Pair {
 t.Helper()
 ctx,cancel:=context.WithCancel(context.Background())
 t.Cleanup(cancel)
 l,e:=net.ListenTCP("tcp4",&net.TCPAddr{IP:net.IPv4(127,0,0,1)})
 if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){l.Close()})
 const ph="000102030405060708090a0b0c0d0e0f"
 var pair [16]byte
 for i:=range pair{pair[i]=byte(i)}
 g,gk,e:=identity.New("gateway",ph,time.Now()); if e!=nil{t.Fatal(e)}
 x,xk,e:=identity.New("exit",ph,time.Now()); if e!=nil{t.Fatal(e)}
 gt,e:=identity.TLS("gateway",ph,g,gk,[][]byte{x});if e!=nil{t.Fatal(e)}
 xt,e:=identity.TLS("exit",ph,x,xk,[][]byte{g});if e!=nil{t.Fatal(e)}
 a,e:=transport.Bind(netip.MustParseAddrPort(addr));if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){transport.Close(a)})
 b,e:=transport.Bind(netip.MustParseAddrPort(addr));if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){transport.Close(b)})
 lis,e:=transport.Listen(a,gt,nil);if e!=nil{t.Fatal(e)}
 t.Cleanup(func(){lis.Close()})
 p:=&c1Pair{l:l,gm:&metrics.M{},xm:&metrics.M{}}
 type result struct{s *Session;e error}
 ch:=make(chan result,1)
 hc,stop:=context.WithTimeout(ctx,8*time.Second);defer stop()
 go func(){tr,e:=lis.Accept(hc);if e!=nil{ch<-result{nil,e};return};s,e:=NewSession(ctx,"gateway",pair,1,tr,nil,p.gm);ch<-result{s,e}}()
 tr,e:=transport.Dial(hc,b,a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(),xt);if e!=nil{t.Fatal(e)}
 p.x,e=NewSession(ctx,"exit",pair,1,tr,c1Egress{netip.MustParseAddrPort(l.Addr().String())},p.xm);if e!=nil{t.Fatal(e)}
 got:=<-ch;if got.e!=nil{t.Fatal(got.e)};p.g=got.s
 go p.g.Run();go p.x.Run()
 p.socks,e=ListenSOCKS(ctx,0,20000,20031,[]byte("c1-fixture"),func()*Session{return p.g});if e!=nil{t.Fatal(e)}
 go p.socks.Run()
 t.Cleanup(func(){cancel();for _,s:=range []*Session{p.g,p.x}{select{case <-s.Done():case <-time.After(5*time.Second):t.Error("generation not released in 5s")}}})
 return p
}
func c1ReadN(c io.Reader,n int)([]byte,error){b:=make([]byte,n);_,e:=io.ReadFull(c,b);return b,e}
func(p *c1Pair) connect(t *testing.T)(*net.TCPConn,*net.TCPConn){
 t.Helper()
 raw,e:=net.DialTimeout("tcp4",p.socks.Addr().String(),3*time.Second);if e!=nil{t.Fatal(e)}
 c:=raw.(*net.TCPConn);t.Cleanup(func(){c.Close()});c.SetDeadline(time.Now().Add(20*time.Second))
 send:=func(b []byte){t.Helper();if e:=wire.WriteFull(c,b);e!=nil{t.Fatal(e)}}
 read:=func(b []byte){t.Helper();v,e:=c1ReadN(c,len(b));if !bytes.Equal(v,b)||e!=nil{t.Fatalf("SOCKS got %x want %x error %v",v,b,e)}}
 send([]byte{5,1,2});read([]byte{5,2})
 u,pw:=[]byte("hytr-link"),[]byte("c1-fixture")
 req:=append([]byte{1,byte(len(u))},u...);req=append(req,byte(len(pw)));send(append(req,pw...));read([]byte{1,0})
 dest:=p.l.Addr().(*net.TCPAddr).AddrPort()
 send(wire.AppendAddr([]byte{5,1,0},wire.Addr{IP:dest.Addr(),Port:dest.Port()}))
 read([]byte{5,0,0})
 if _,e:=wire.ReadAddr(c,false);e!=nil{t.Fatal(e)}
 p.l.SetDeadline(time.Now().Add(3*time.Second))
 origin,e:=p.l.AcceptTCP();if e!=nil{t.Fatal(e)}
 origin.SetDeadline(time.Now().Add(20*time.Second));t.Cleanup(func(){origin.Close()})
 return c,origin
}
func c1Payload(seed byte,n int)[]byte{b:=make([]byte,n);for i:=range b{b[i]=byte(i^(i>>8)^(i>>16))^seed};return b}
func c1Check(t *testing.T,name string,got,want []byte,e error){
 t.Helper();gh,wh:=sha256.Sum256(got),sha256.Sum256(want)
 t.Logf("%s bytes=%d expected=%d sha256=%x expected_sha256=%x error=%v",name,len(got),len(want),gh,wh,e)
 if e!=nil||len(got)!=len(want)||gh!=wh{t.Errorf("%s non-exact transfer",name)}
}
func c1Write(c *net.TCPConn,b []byte)error{if e:=wire.WriteFull(c,b);e!=nil{return e};return c.CloseWrite()}
func c1Read(c *net.TCPConn,slow bool)([]byte,error){
 if !slow{return io.ReadAll(io.LimitReader(c,9<<20))}
 var out bytes.Buffer;buf:=make([]byte,8192)
 for{n,e:=c.Read(buf);out.Write(buf[:n]);if e!=nil{if e==io.EOF{return out.Bytes(),nil};return out.Bytes(),e};if out.Len()>8<<20{return out.Bytes(),errors.New("oversize")};time.Sleep(time.Millisecond)}
}
func c1Fault(t *testing.T,name string,c *net.TCPConn){
 t.Helper();c.SetReadDeadline(time.Now().Add(5*time.Second))
 var b [1]byte;n,e:=c.Read(b[:]);t.Logf("%s bytes=%d terminal=%v reset=%v",name,n,e,errors.Is(e,syscall.ECONNRESET))
 if n!=0||!errors.Is(e,syscall.ECONNRESET){t.Errorf("%s: expected TCP RST (not EOF or timeout), got n=%d err=%v",name,n,e)}
}
func c1Idle(t *testing.T,p *c1Pair){
 t.Helper();until:=time.Now().Add(5*time.Second)
 for time.Now().Before(until){if p.gm.Snapshot()["tcp_active"]==uint64(0)&&p.xm.Snapshot()["tcp_active"]==uint64(0){return};time.Sleep(10*time.Millisecond)}
 t.Errorf("active operations not released g=%v x=%v",p.gm.Snapshot()["tcp_active"],p.xm.Snapshot()["tcp_active"])
}
func TestC1TCP(t *testing.T){
 for _,addr:=range []string{"127.0.0.1:0","[::1]:0"}{t.Run(addr,func(t *testing.T){
  p:=c1MakePair(t,addr)
  for _,mode:=range []string{"full_duplex","reply_after_eof","early_fin_slow_reader"}{t.Run(mode,func(t *testing.T){
   c,o:=p.connect(t);req:=c1Payload(0x3c,4<<20);resp:=c1Payload(0x9a,4<<20)
   if mode=="early_fin_slow_reader"{req=req[:4096]}
   type result struct{b []byte;e error}
   reported:=make(chan result,1);serverWrite:=make(chan error,1)
   if mode=="full_duplex"{go func(){serverWrite<-c1Write(o,resp)}()}
   go func(){b,e:=c1Read(o,false);reported<-result{b,e};if mode!="full_duplex"{serverWrite<-c1Write(o,resp)}}()
   clientWrite:=make(chan error,1);go func(){clientWrite<-c1Write(c,req)}()
   res,e:=c1Read(c,mode=="early_fin_slow_reader");c1Check(t,"response",res,resp,e)
   got:=<-reported;c1Check(t,"request",got.b,req,got.e)
   if e:=<-clientWrite;e!=nil{t.Errorf("client write: %v",e)};if e:=<-serverWrite;e!=nil{t.Errorf("origin write: %v",e)}
   c1Idle(t,p)
  })}
  t.Run("origin_rst",func(t *testing.T){c,o:=p.connect(t);if e:=o.SetLinger(0);e!=nil{t.Fatal(e)};o.Close();c1Fault(t,"client sees origin RST",c);c1Idle(t,p)})
  t.Run("client_rst",func(t *testing.T){c,o:=p.connect(t);if e:=c.SetLinger(0);e!=nil{t.Fatal(e)};c.Close();c1Fault(t,"origin sees client RST",o);c1Idle(t,p)})
  t.Run("unrelated_flow_after_reset",func(t *testing.T){
   c,o:=p.connect(t)
   msg:=[]byte("independent operation after reset")
   done:=make(chan error,1);go func(){b,e:=io.ReadAll(o);if e==nil&&!bytes.Equal(b,msg){e=fmt.Errorf("wrong request")};if e==nil{e=c1Write(o,msg)};done<-e}()
   if e:=c1Write(c,msg);e!=nil{t.Fatal(e)}
   b,e:=io.ReadAll(c);c1Check(t,"unrelated",b,msg,e);if e:=<-done;e!=nil{t.Error(e)}
   c1Idle(t,p)
  })
  t.Run("session_loss",func(t *testing.T){c,o:=p.connect(t);start:=time.Now();if e:=p.x.t.Close(wire.IO);e!=nil{t.Fatal(e)}
   c1Fault(t,"client on session loss",c);c1Fault(t,"origin on session loss",o)
   for _,s:=range []*Session{p.g,p.x}{select{case <-s.Done():case <-time.After(5*time.Second):t.Error("generation failed release")}}
   t.Logf("session_loss release=%s",time.Since(start));c1Idle(t,p)
  })
 })}
}
