"""Private typed PHM echo fixture; not the production HYTR hub."""
import json,os,pathlib,socket,struct,sys
path="/run/hytr-link-v1/hub.sock"
def exact(c,n):
 b=b""
 while len(b)<n:
  v=c.recv(n-len(b))
  if not v:raise EOFError()
  b+=v
 return b
def read(c):
 typ,flags,res,n=struct.unpack("!BBHI",exact(c,8))
 if flags or res or n>16352:raise ValueError("header")
 return typ,json.loads(exact(c,n))
def send(c,t,obj):
 b=json.dumps(obj,separators=(",",":")).encode();c.sendall(struct.pack("!BBHI",t,0,0,len(b))+b)
def hub(out):
 s=socket.socket(socket.AF_UNIX);s.bind(path);os.chown(path,0,62001);os.chmod(path,0o660);s.listen(4)
 while True:
  c,_=s.accept()
  with c:
   c.settimeout(8);pid,uid,gid=struct.unpack("3i",c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
   if uid!=62001:continue
   try:
    t,v=read(c)
    if t!=8 or v["schema"]!=2:continue
    tmp=out.with_suffix(".tmp")
    with tmp.open("w") as f:json.dump(v,f);f.flush();os.fsync(f.fileno())
    os.replace(tmp,out)
    df=os.open(out.parent,os.O_DIRECTORY);os.fsync(df);os.close(df)
    send(c,9,{"nonce":v["nonce"],"ack":v["alert"]["id"] if v["alert"] else "","status":0})
   except (ValueError,OSError,EOFError,KeyError):continue
if __name__=="__main__":hub(pathlib.Path(sys.argv[1]))
