package main

// CI fixture from 52e0dccd, with a nonzero TTL only for the cache probe.
// All recovery queries keep the original TTL of zero.
import (
 "encoding/binary"
 "fmt"
 "io"
 "log"
 "net"
 "net/http"
 "os"
 "strings"
 "sync"
 "time"
)
func reply(b []byte) (string,uint16,[]byte,error) {
 if len(b)<17 || binary.BigEndian.Uint16(b[4:6])!=1 { return "",0,nil,fmt.Errorf("bad question") }
 i:=12; labels:=[]string{}
 for i<len(b)&&b[i]!=0 {
  n:=int(b[i]); if n>63 || i+n>=len(b) {return "",0,nil,fmt.Errorf("bad label")}
  labels=append(labels,strings.ToLower(string(b[i+1:i+1+n]))); i+=1+n
 }
 if i+5>len(b)||binary.BigEndian.Uint16(b[i+3:i+5])!=1 {return "",0,nil,fmt.Errorf("bad class")}
 name:=strings.Join(labels,"."); qtype:=binary.BigEndian.Uint16(b[i+1:i+3])
 accepted:=strings.HasSuffix(name,".rolling-ci.test")
 out:=make([]byte,12);copy(out[:2],b[:2])
 flags:=uint16(0x8183); if accepted {flags=0x8180}
 binary.BigEndian.PutUint16(out[2:4],flags); binary.BigEndian.PutUint16(out[4:6],1)
 if accepted&&qtype==1 {binary.BigEndian.PutUint16(out[6:8],1)}
 out=append(out,b[12:i+5]...)
 var ttl byte
 if strings.HasPrefix(name,"cache-") {ttl=60}
 if accepted&&qtype==1 {out=append(out,[]byte{0xc0,0x0c,0,1,0,1,0,0,0,ttl,0,4,203,0,113,42}...)}
 return name,qtype,out,nil
}
func main(){
 if len(os.Args)!=4 {log.Fatal("cert key audit required")}
 var mu sync.Mutex
 handler:=http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.Method!="POST" || r.URL.Path!="/dns-query" {http.Error(w,"bad request",400);return}
  b,err:=io.ReadAll(io.LimitReader(r.Body,65536));if err!=nil||len(b)>65535 {http.Error(w,"bad body",400);return}
  name,qtype,out,err:=reply(b);if err!=nil {http.Error(w,"bad DNS",400);return}
  ip,_,err:=net.SplitHostPort(r.RemoteAddr);if err!=nil {http.Error(w,"bad peer",400);return}
  qname:=fmt.Sprint(qtype);if qtype==1 {qname="A"} else if qtype==28 {qname="AAAA"}
  mu.Lock()
  f,err:=os.OpenFile(os.Args[3],os.O_APPEND|os.O_WRONLY,0600)
  if err==nil {_,err=fmt.Fprintf(f,"%s %s %s\n",ip,name,qname);f.Close()}
  fmt.Printf("H2QUERY %s %s %s t=%s\n",r.RemoteAddr,r.Proto,name,time.Now().Format(time.RFC3339Nano))
  mu.Unlock()
  if err!=nil {http.Error(w,"audit failed",500);return}
  w.Header().Set("Content-Type","application/dns-message");w.Header().Set("Content-Length",fmt.Sprint(len(out)));w.Write(out)
 })
 server:=&http.Server{Addr:"93.184.216.34:18444",Handler:handler}
 log.Fatal(server.ListenAndServeTLS(os.Args[1],os.Args[2]))
}
