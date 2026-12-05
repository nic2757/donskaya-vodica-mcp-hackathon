import json,sys,runpy,unittest
from pathlib import Path
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'gateway'))
intent=runpy.run_path(str(BASE/'intent/intent.py'))
gateway=runpy.run_path(str(BASE/'gateway/server_gateway.py'))
class Reply:
 def __init__(self,value):self.value=value
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def read(self,*a):return json.dumps(self.value).encode()
class Tests(unittest.TestCase):
 def test_model_selection(self):
  def fake(req,**kw):
   p=json.loads(req.data);self.assertEqual(p['model'],'qwen3:4b-instruct');self.assertEqual(p['format']['properties']['tool']['enum'],['get_payment']);return Reply({'message':{'content':'{"tool":"get_payment"}'}})
  with patch('urllib.request.urlopen',fake):self.assertTrue(intent['choose']()['live'])
 def test_model_write_rejected(self):
  with patch('urllib.request.urlopen',return_value=Reply({'message':{'content':'{"tool":"create_payment"}'}})):
   with self.assertRaises(ValueError):intent['choose']()
 def test_gateway_no_customer_data_leaves(self):
  ref='00000000-0000-4000-8000-000000000001'
  def fake(req,**kw):self.assertEqual(json.loads(req.data),{'task':'check_payment'});return Reply({'tool':'get_payment','live':True})
  ns=gateway['check'].__globals__
  with patch('urllib.request.urlopen',fake),patch.dict(ns,{'payment':lambda token,r:{'id':r,'status':'succeeded'}}):self.assertEqual(gateway['check'](ref)['id'],ref)
 def test_wrong_decision_no_mcp(self):
  ns=gateway['check'].__globals__
  with patch('urllib.request.urlopen',return_value=Reply({'tool':'create_refund','live':True})),patch.dict(ns,{'payment':lambda *a:self.fail('MCP must not run')}):
   with self.assertRaises(ValueError):gateway['check']('00000000-0000-4000-8000-000000000001')
if __name__=='__main__':unittest.main()
