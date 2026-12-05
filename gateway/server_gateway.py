"""Loopback-only live MCP gateway. Only get_payment; token stays in server environment."""
import json,re,sys,threading,urllib.request,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os
from readonly_mcp_http import payment
TOKEN=os.environ.get('YOOKASSA_MCP_TOKEN','')
LIMIT=threading.BoundedSemaphore(2)

def check(reference):
 if not isinstance(reference,str) or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f-]{27}',reference):raise ValueError
 # NL receives only a fixed task label; no keys or customer/payment identifiers.
 request=urllib.request.Request('https://ai.tvvend.ru/crm-assistant-intent',data=json.dumps({'task':'check_payment'}).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(request,timeout=50) as response:decision=json.loads(response.read(4097))
 if decision.get('tool')!='get_payment' or decision.get('live') is not True:raise ValueError('Model action refused')
 data=payment(TOKEN,reference)
 if data.get('id')!=reference or data.get('status') not in ('succeeded','pending','waiting_for_capture','canceled'):raise ValueError
 return {key:data[key] for key in ('id','status','paid','test','amount','recipient','description','metadata','refunded_amount','created_at') if key in data}

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def respond(self,status,data):
  raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
 def do_GET(self):self.respond(404,{'error':'not found'})
 def do_POST(self):
  if self.path!='/get-payment' or self.headers.get('Origin'):return self.respond(403,{'error':'forbidden'})
  acquired=False
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=256:raise ValueError
   data=json.loads(self.rfile.read(size))
   if not isinstance(data,dict) or set(data)!={'id'}:raise ValueError
   acquired=LIMIT.acquire(False)
   if not acquired:return self.respond(429,{'error':'busy'})
   self.respond(200,check(data['id']))
  except Exception:self.respond(502,{'error':'read unavailable'})
  finally:
   if acquired:LIMIT.release()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',18950),Handler).serve_forever()
