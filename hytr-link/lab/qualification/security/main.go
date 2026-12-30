// Test-only P1 fixture. No user operations or payloads.
package main

import (
 "context"
 "crypto/tls"
 "fmt"
 "net"
 "net/netip"
 "os"
 "path/filepath"
 "github.com/fLex0id/HyTr/hytr-link/internal/wire"
 "time"

 "github.com/fLex0id/HyTr/hytr-link/internal/identity"
 "github.com/fLex0id/HyTr/hytr-link/internal/transport"
)

const pair = "000102030405060708090a0b0c0d0e0f"
const other = "100102030405060708090a0b0c0d0e0f"
type leaf struct { cert,key []byte }
func newLeaf(role,p string,at time.Time) leaf {
 c,k,e:=identity.New(role,p,at); if e!=nil {panic(e)}; return leaf{c,k}
}
func cfg(role string,own,peer leaf) *tls.Config {
 c,e:=identity.TLS(role,pair,own.cert,own.key,[][]byte{peer.cert})
 if e!=nil {panic(e)}; return c
}
func mutate(c *tls.Config,l leaf) *tls.Config {
 q:=c.Clone(); k,e:=tls.X509KeyPair(l.cert,l.key); if e!=nil{panic(e)}
 q.Certificates=[]tls.Certificate{k}
 return q
}
func handshake(addr string,g,x *tls.Config,expect bool) {
 a,e:=transport.Bind(netip.MustParseAddrPort(addr)); if e!=nil{panic(e)}; defer transport.Close(a)
 b,e:=transport.Bind(netip.MustParseAddrPort(addr)); if e!=nil{panic(e)}; defer transport.Close(b)
 l,e:=transport.Listen(a,g,nil); if e!=nil{panic(e)}; defer l.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),2*time.Second); defer cancel()
 ch:=make(chan bool,1)
 returned:=make(chan struct{});defer close(returned)
 go func(){ s,e:=l.Accept(ctx); if e==nil {defer s.Close(0)}; ch<-e==nil; <-returned }()
 s,e:=transport.Dial(ctx,b,a.Conn.LocalAddr().(*net.UDPAddr).AddrPort(),x)
 if s!=nil {defer s.Close(0)}
 ok:=<-ch
 if expect && (e!=nil||!ok){panic(fmt.Sprintf("valid identity not accepted: %v %v", e,ok))}
 if !expect && ok {panic("SECURITY: invalid identity accepted on gateway")}
 // The client may finish TLS before the server observes a bad client cert.
 // Acceptance on Gateway and usable authenticated session are decisive.
}
func duplicate(){
 if len(os.Args)!=5{panic("duplicate arguments")}
 rd:=func(n string)[]byte{b,e:=os.ReadFile(filepath.Join(os.Args[4],n));if e!=nil{panic(e)};return b}
 tc,e:=identity.TLS("exit",pair,rd("exit/cert.pem"),rd("exit/key.pem"),[][]byte{rd("gateway/cert.pem")});if e!=nil{panic(e)}
 t,e:=transport.Bind(netip.MustParseAddrPort(os.Args[2]));if e!=nil{panic(e)};defer transport.Close(t)
 ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second);defer cancel()
 tr,e:=transport.Dial(ctx,t,netip.MustParseAddrPort(os.Args[3]),tc)
 if e!=nil {fmt.Println("duplicate rejected before negotiation");return}
 defer tr.Close(0)
 ctl,e:=tr.Open(ctx);if e!=nil{fmt.Println("duplicate closed");return}
 ctl.SetWriteDeadline(time.Now().Add(time.Second));ctl.SetReadDeadline(time.Now().Add(time.Second))
 var p [16]byte;for i:=range p{p[i]=byte(i)}
 if e=wire.Write(ctl,wire.Hello,wire.HelloBody(p,wire.CapUDP|wire.CapPHM));e!=nil{fmt.Println("duplicate closed");return}
 typ,_,e:=wire.Read(ctl);if e==nil && typ==wire.Select{panic("SECURITY: duplicate pair negotiated")}
 fmt.Println("duplicate rejected")
}
func main(){
 if len(os.Args)>1 && os.Args[1]=="duplicate"{duplicate();return}
 now:=time.Now(); g:=newLeaf("gateway",pair,now); x:=newLeaf("exit",pair,now)
 gx:=cfg("gateway",g,x); xx:=cfg("exit",x,g)
 badX:=newLeaf("exit",pair,now); badG:=newLeaf("gateway",pair,now)
 wrongRole:=newLeaf("gateway",pair,now); wrongPair:=newLeaf("exit",other,now)
 expired:=newLeaf("exit",pair,now.Add(-366*24*time.Hour))
 for _,addr:=range []string{"127.0.0.1:0","[::1]:0"}{
  handshake(addr,gx,xx,true)
  for i:=0;i<10;i++{
   for _,v:=range []struct{name string;g,x *tls.Config}{
    {"untrusted-exit",gx,mutate(xx,badX)},{"untrusted-gateway",mutate(gx,badG),xx},
    {"wrong-role",gx,mutate(xx,wrongRole)},{"wrong-pair",gx,mutate(xx,wrongPair)},
    {"expired",gx,mutate(xx,expired)},{"revoked-exit",cfg("gateway",g,badX),xx},
    {"revoked-gateway",gx,cfg("exit",x,badG)},
   }{handshake(addr,v.g,v.x,false);fmt.Printf("%s %s %d rejected\n",addr,v.name,i+1)}
   if _,e:=identity.TLS("exit",pair,x.cert,badX.key,[][]byte{g.cert});e==nil {panic("SECURITY: mismatched key")}
   if _,e:=identity.TLS("gateway",pair,g.cert,g.key,[][]byte{x.cert,x.cert});e==nil {panic("SECURITY: duplicate pin")}
   if !gx.SessionTicketsDisabled || !xx.SessionTicketsDisabled || transport.QUICConfig("gateway").Allow0RTT {panic("SECURITY: resumption or 0RTT enabled")}
  }
  handshake(addr,gx,xx,true)
 }
}
