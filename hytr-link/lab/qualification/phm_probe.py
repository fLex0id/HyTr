import socket,time,secrets,json
from hub import read,send
now=int(time.time())
v={"schema":2,"nonce":secrets.token_hex(16),"sent":now,"snapshot":{"at":now,"period":120,"measurements":{"ingress":"uncertain","link":"ok","egress":"uncertain"}},"alert":None}
s=socket.socket(socket.AF_UNIX);s.settimeout(8);s.connect("/run/hytr-link-v1/link/link.sock");send(s,8,v);t,a=read(s);s.close()
assert t==9 and a["nonce"]==v["nonce"] and a["status"]==0 and a["ack"]=="",a
print(json.dumps({"PHM":"ack","status":a["status"]}))
