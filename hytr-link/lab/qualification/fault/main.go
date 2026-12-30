// Test-only controlled peer; never installed or imported by the product.
package main
import (
 "context"
 "encoding/json"
 "fmt"
 "net"
 "net/netip"
 "os"
 "os/signal"
 "sync/atomic"
 "syscall"
 "time"

 "github.com/fLex0id/HyTr/hytr-link/internal/config"
 "github.com/fLex0id/HyTr/hytr-link/internal/identity"
 "github.com/fLex0id/HyTr/hytr-link/internal/link"
 "github.com/fLex0id/HyTr/hytr-link/internal/metrics"
 "github.com/fLex0id/HyTr/hytr-link/internal/policy"
 "github.com/fLex0id/HyTr/hytr-link/internal/transport"
 "github.com/fLex0id/HyTr/hytr-link/internal/wire"
)
type stream struct {transport.Stream; mode string; ctx context.Context}
func (s *stream) Write(b []byte)(int,error){
 if s.mode=="delay" && len(b)==8 && b[0]==wire.Pong && wire.U32(b[4:])==8 {
  fmt.Println("FAULT PONG delay 3s")
  select {case <-s.ctx.Done():return 0,s.ctx.Err();case <-time.After(3*time.Second):}
 }
 return s.Stream.Write(b)
}
type peer struct{transport.Session;mode string;first atomic.Bool;pending [][]byte;held []byte}
func(p *peer) Open(ctx context.Context)(transport.Stream,error){
 s,e:=p.Session.Open(ctx);if e==nil && !p.first.Swap(true){return &stream{s,p.mode,p.Context()},nil};return s,e
}
func(p *peer) Receive(ctx context.Context)([]byte,error){
 if p.mode!="fragment" {return p.Session.Receive(ctx)}
 for {
  if len(p.pending)>0 {b:=p.pending[0];p.pending=p.pending[1:];return b,nil}
  b,e:=p.Session.Receive(ctx);if e!=nil{return nil,e}
  f,e:=wire.ParseFragment(b);if e!=nil{return b,nil}
  if f.Seq==3 && f.Index==1{fmt.Println("FAULT fragment drop seq3 idx1");continue}
  if f.Seq==4 && f.Index==0 {p.held=append([]byte(nil),b...);continue}
  if f.Seq==4 && f.Index==1 && p.held!=nil {p.pending=append(p.pending,p.held);p.held=nil;fmt.Println("FAULT fragment reorder seq4")}
  if f.Seq==5 && f.Index==0 {p.pending=append(p.pending,append([]byte(nil),b...));fmt.Println("FAULT fragment duplicate seq5")}
  if f.Seq==6 && f.Index==0 {x:=append([]byte(nil),b...);x[len(x)-1]^=1;p.pending=append(p.pending,x);fmt.Println("FAULT fragment conflict seq6")}
  return b,nil
 }
}
func must(e error){if e!=nil{panic(e)}}
func blocked(){
 ctx,cancel:=context.WithTimeout(context.Background(),15*time.Second);defer cancel()
 pair:="000102030405060708090a0b0c0d0e0f"
 g,gk,e:=identity.New("gateway",pair,time.Now());must(e)
 x,xk,e:=identity.New("exit",pair,time.Now());must(e)
 gt,e:=identity.TLS("gateway",pair,g,gk,[][]byte{x});must(e)
 xt,e:=identity.TLS("exit",pair,x,xk,[][]byte{g});must(e)
 a,e:=transport.Bind(netip.MustParseAddrPort("[::1]:0"));must(e);defer transport.Close(a)
 b,e:=transport.Bind(netip.MustParseAddrPort("[::1]:0"));must(e);defer transport.Close(b)
 l,e:=transport.Listen(a,gt,nil);must(e);defer l.Close()
 ch:=make(chan transport.Session,1);go func(){v,e:=l.Accept(ctx);must(e);ch<-v}()
 exit,e:=transport.Dial(ctx,b,a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(),xt);must(e);defer exit.Close(0)
 gate:=<-ch;defer gate.Close(0)
 ctl,e:=exit.Open(ctx);must(e);ctl.Priority(0,false)
 done:=make(chan error,1)
 go func(){_,e:=ctl.Write(make([]byte,8<<20));done<-e}()
 blocked,e:=gate.Accept(ctx);must(e);defer blocked.Release()
 // Deliberately never read the control stream; native stream flow credit,
 // not a sleeping fake Write. DATAGRAM must still make progress.
 select{case e:=<-done:panic(fmt.Sprintf("control write did not block: %v",e));case <-time.After(300*time.Millisecond):}
 must(exit.Send([]byte("independent")))
 v,e:=gate.Receive(ctx);must(e);if string(v)!="independent"{panic("independent datagram corruption")}
 t:=time.Now();must(exit.Close(0))
 select{case e:=<-done:if e==nil{panic("blocked write unexpectedly succeeded")};fmt.Printf("blocked control Write released in %v; independent DATAGRAM delivered\n",time.Since(t));case <-time.After(5*time.Second):panic("blocked control Write not released")}
}
func main(){
 if len(os.Args)==2 && os.Args[1]=="blocked-control"{blocked();return}
 if len(os.Args)!=3 || (os.Args[2]!="delay" && os.Args[2]!="fragment"){panic("usage: hytr-fault config mode")}
 ctx,cancel:=signal.NotifyContext(context.Background(),syscall.SIGTERM,syscall.SIGINT);defer cancel()
 c,raw,e:=config.Load(os.Args[1]);must(e);must(config.CheckReceipt(c,raw))
 if c.Role!="exit"{panic("fault peer is Exit only")}
 tls,e:=identity.Load(c);must(e);eg,e:=policy.New(c);must(e)
 local,e:=c.Local.Addr();must(e);remote,e:=c.Peer.Addr();must(e)
 t,e:=transport.Bind(local);must(e);defer transport.Close(t)
 tr,e:=transport.Dial(ctx,t,remote,tls);must(e)
 m:=&metrics.M{}
 s,e:=link.NewSession(ctx,"exit",c.Pair(),c.Caps(),&peer{Session:tr,mode:os.Args[2]},eg,m);must(e)
 go s.Run()
 tick:=time.NewTicker(time.Second);defer tick.Stop()
 for {select{
 case <-s.Done():return
 case <-ctx.Done():s.Stop();select {case <-s.Done():return;case <-time.After(5*time.Second):panic("fault peer cleanup deadline")}
 case <-tick.C: b,_:=json.Marshal(m.Snapshot());fmt.Println(string(b))
 }}
}
