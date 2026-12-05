"""Minimal official Streamable HTTP protocol client, get_payment only."""
import json,urllib.request

def payment(token,reference):
 endpoint='https://mcp.yookassa.ru'
 headers={'Authorization':'Bearer '+token,'Accept':'application/json, text/event-stream','Content-Type':'application/json'}
 def rpc(method,params,ident=None):
  if method not in ('initialize','notifications/initialized','tools/list','tools/call'):raise ValueError('Forbidden MCP method')
  if method=='tools/call' and params!={'name':'get_payment','arguments':{'id':reference}}:raise ValueError('Forbidden tool')
  body={'jsonrpc':'2.0','method':method,'params':params}
  if ident is not None:body['id']=ident
  req=urllib.request.Request(endpoint,data=json.dumps(body).encode(),headers=headers)
  with urllib.request.urlopen(req,timeout=10) as r:
   session=r.headers.get('Mcp-Session-Id')
   if session:headers['Mcp-Session-Id']=session
   raw=r.read(1048577).decode()
  if len(raw)>1048576:raise ValueError
  if ident is None:return None
  try:data=json.loads(raw)
  except ValueError:
   candidates=[json.loads(line[5:].strip()) for line in raw.splitlines() if line.startswith('data:')]
   data=next((x for x in candidates if x.get('id')==ident),None)
  if not isinstance(data,dict) or data.get('id')!=ident or data.get('error'):raise ValueError('MCP request failed')
  return data['result']
 initialized=rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'donskaya-readonly','version':'1.0'}},1)
 headers['MCP-Protocol-Version']=initialized['protocolVersion']
 rpc('notifications/initialized',{})
 tools=rpc('tools/list',{},2).get('tools',[])
 if not any(t.get('name')=='get_payment' and 'id' in t.get('inputSchema',{}).get('required',[]) for t in tools):raise ValueError('Tool unavailable')
 result=rpc('tools/call',{'name':'get_payment','arguments':{'id':reference}},3)
 if result.get('isError'):raise ValueError('Payment read failed')
 data=result.get('structuredContent')
 if data is None:data=json.loads('\n'.join(c['text'] for c in result.get('content',[]) if c.get('type')=='text'))
 if not isinstance(data,dict) or data.get('id')!=reference:raise ValueError('Payment identity mismatch')
 return data
