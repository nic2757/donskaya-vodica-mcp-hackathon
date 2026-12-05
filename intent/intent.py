"""Isolated CRM tool selector; no keys, customer data or payment IDs."""
import json,threading,urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
LOCK=threading.BoundedSemaphore(1)

def choose():
 p={'model':'qwen3:4b-instruct','stream':False,'messages':[{'role':'system','content':'Choose the read-only tool for checking an existing payment. Return JSON only.'},{'role':'user','content':'Check whether an existing order is paid. Do not create payments or refunds.'}],'format':{'type':'object','properties':{'tool':{'type':'string','enum':['get_payment']}},'required':['tool'],'additionalProperties':False},'options':{'temperature':0,'num_predict':40}}
 req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=45) as r:data=json.loads(r.read(65537))
 result=json.loads(data['message']['content'])
 if result!={'tool':'get_payment'}:raise ValueError('Forbidden model action')
 return {'tool':'get_payment','model':'qwen3:4b-instruct','source':'Lenya NL / Ollama','live':True}

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def respond(self,status,data):
  raw=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
 def do_GET(self):self.respond(404,{'error':'not found'})
 def do_POST(self):
  acquired=False
  try:
   if self.path!='/choose' or self.headers.get('Origin'):return self.respond(403,{'error':'forbidden'})
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=100:raise ValueError
   data=json.loads(self.rfile.read(size))
   if data!={'task':'check_payment'}:return self.respond(400,{'error':'unsupported task'})
   acquired=LOCK.acquire(False)
   if not acquired:return self.respond(429,{'error':'busy'})
   self.respond(200,choose())
  except Exception:self.respond(502,{'error':'model unavailable'})
  finally:
   if acquired:LOCK.release()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',18951),Handler).serve_forever()
