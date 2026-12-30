import base64,http.server,ipaddress,json,ssl,struct,sys,time
from pathlib import Path
from urllib.parse import urlparse,parse_qs
class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self,q):
        i=12;labels=[]
        while q[i]:
            n=q[i];i+=1;labels.append(q[i:i+n].decode("ascii"));i+=n
        i+=1;t,c=struct.unpack_from("!HH",q,i);name=".".join(labels)
        nx=name.startswith("nx-");ip="198.19.0.2" if t==1 else "2001:db8:20::2"
        data=ipaddress.ip_address(ip).packed
        a=b"\xc0\x0c"+struct.pack("!HHIH",t,1,1,len(data))+data if t in (1,28) and not nx else b""
        b=q[:2]+struct.pack("!HHHHH",0x8183 if nx else 0x8180,1,int(bool(a)),0,0)+q[12:i+4]+a
        with open(sys.argv[3],"a") as f:f.write(json.dumps({"name":name,"type":t,"source":self.client_address[0]})+"\n")
        self.send_response(200);self.send_header("Content-Type","application/dns-message");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        q=parse_qs(urlparse(self.path).query)["dns"][0];self.answer(base64.urlsafe_b64decode(q+"="*((-len(q))%4)))
    def do_POST(self):self.answer(self.rfile.read(int(self.headers["Content-Length"])))
    def log_message(self,*_):pass
s=http.server.ThreadingHTTPServer(("198.19.0.2",18444),Handler)
c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);c.load_cert_chain(sys.argv[1],sys.argv[2]);s.socket=c.wrap_socket(s.socket,server_side=True)
Path(sys.argv[4]).touch();s.serve_forever()
