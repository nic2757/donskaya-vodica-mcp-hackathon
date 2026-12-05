"""One bound payment GET. No create/capture/refund, database writes or LLM data export."""
import re,json,urllib.request
from django.db import transaction,connection
from django.utils import timezone
from .orders import accessible_orders
from .models import LivePaymentAttempt
from . import aqua_payment_confirmation as bank


def present(number,reference,observation):
 status=observation.get('status')
 if observation.get('reason') or status not in ('succeeded','pending','waiting_for_capture','canceled'):
  return {'message':f'Заказ №{number}: ответ ЮKassa не прошёл сверку суммы или привязки. Статус оплаты не подтверждён.','mode':'live read-only'}
 labels={'succeeded':'Оплата подтверждена ЮKassa.','pending':'ЮKassa ожидает оплату. Оплата пока не подтверждена.','waiting_for_capture':'Деньги авторизованы, окончательное списание не подтверждено.','canceled':'Этот платёж отменён. Наличие другой оплаты требует отдельной сверки.'}
 amount=observation['amount_minor'];value=f'{amount//100}.{amount%100:02d}'
 return {'order':str(number),'paid':status=='succeeded','mode':'model + live YooKassa MCP + API validation','checked_at':timezone.now().isoformat(),'payment':{'id':reference,'status':status,'amount':{'value':value,'currency':'RUB'}},'message':f'Заказ №{number}: '+labels[status]+f' Сумма: {value} ₽.','trace':[{'method':'LLM.tool_call','tool':'get_payment'},{'method':'tools/call','tool':'get_payment'},{'method':'GET','tool':'validate_payment_binding'}]}


def validate_attempt(data,attempt,order,merchant):
 try:
  if data.get('id')!=attempt.reference or data.get('test') is not False or data.get('recipient',{}).get('account_id')!=merchant or merchant!=attempt.merchant:raise ValueError
  amount=bank._money_minor(data.get('amount'))
  if amount!=attempt.amount_minor or amount!=int(order.total*100) or amount<=0:raise ValueError
  metadata=data.get('metadata',{})
  if metadata.get('order_id')!=str(order.pk) or metadata.get('attempt_id')!=str(attempt.pk):raise ValueError
  status=data.get('status');paid=data.get('paid')
  if status not in ('pending','waiting_for_capture','succeeded','canceled') or type(paid) is not bool:raise ValueError
  if status=='succeeded' and paid is not True:raise ValueError
  if status in ('pending','canceled') and paid is not False:raise ValueError
  if bank._money_minor(data.get('refunded_amount'))!=0:raise ValueError
  return {'status':status,'amount_minor':amount,'reason':''}
 except (ValueError,TypeError,KeyError,AttributeError):return {'reason':'payment_evidence_mismatch'}


def query_payment(actor,text):
 numbers=re.findall(r'(?<!\d)\d{1,10}(?!\d)',text)
 if len(numbers)!=1:
  return {'message':'Укажите один номер заказа CRM: «Оплачен ли заказ 1047?»','mode':'live read-only'}
 number=int(numbers[0])
 # Read-only transaction enforces the user's prohibition at the DB level too.
 with transaction.atomic():
  if connection.vendor=='postgresql':
   with connection.cursor() as cursor:cursor.execute('SET TRANSACTION READ ONLY')
  rows=list(accessible_orders(actor).filter(crm_number=number,organization__active=True)[:2])
  if len(rows)!=1:return {'message':'Заказ не найден или недоступен вашей учётной записи.','mode':'live read-only'}
  order=rows[0]
  if order.snapshot.get('source')=='aqua':
   from .operator_bank_recheck import _source
   source=_source(order,for_retry=False)
   if not source:return {'message':f'Заказ №{number}: нет однозначной подтверждённой привязки платежа ЮKassa. По этому ответу нельзя заключить, что заказ не оплачен. Нужна сверка.','mode':'live read-only'}
   guard=source[3];reference=guard['reference']
   from .connectors.yookassa_live import load_live_client
   reader=bank.AquaPaymentReader(load_live_client('/etc/dvcrm-live/aqua-yookassa.json'),timeout=3)
   if reader.merchant!=bank.AQUA_MERCHANT:raise ValueError('Магазин ЮKassa не соответствует привязке.')
   observation=bank._description_observation(reader.payment(reference),reference,guard['source_id'],guard['amount_minor'])
  else:
   attempts=list(LivePaymentAttempt.objects.filter(order=order).exclude(reference='')[:2])
   if len(attempts)!=1:return {'message':f'Заказ №{number}: нет единственного связанного платежа ЮKassa. Возможны наличные, другой способ оплаты или несколько попыток — нужна сверка.','mode':'live read-only'}
   attempt=attempts[0];reference=attempt.reference
   from .live_flow import client
   reader=bank.AquaPaymentReader(client(),timeout=3)
   observation=validate_attempt(reader.payment(reference),attempt,order,reader.merchant)
  if reader.merchant!='1235533':
   return {'message':f'Заказ №{number}: для его магазина рабочий MCP пока не подключён.','mode':'live read-only'}
  request=urllib.request.Request('http://127.0.0.1:18950/get-payment',data=json.dumps({'id':reference}).encode(),headers={'Content-Type':'application/json'})
  with urllib.request.urlopen(request,timeout=40) as response:mcp=json.loads(response.read(65537))
  if mcp.get('id')!=reference or mcp.get('status')!=observation.get('status') or bank._money_minor(mcp.get('amount'))!=observation.get('amount_minor'):
   observation={'reason':'mcp_evidence_mismatch'}
  elif order.snapshot.get('source')=='aqua' and mcp.get('description')!='Заказ №'+guard['source_id']:
   observation={'reason':'mcp_evidence_mismatch'}
  return present(number,reference,observation)


def query_live(actor,text):
 numbers=re.findall(r'(?<!\d)\d{1,10}(?!\d)',text)
 if len(numbers)!=1:return {'message':'Укажите один номер заказа CRM.','mode':'read-only'}
 number=int(numbers[0])
 # Check scope before any remote call; refresh it once again after the payment read.
 if not accessible_orders(actor).filter(crm_number=number,organization__active=True).exists():
  return {'message':'Заказ не найден или недоступен вашей учётной записи.','mode':'read-only'}
 try:result=query_payment(actor,text)
 except Exception:
  result={'message':f'Заказ №{number}: проверка оплаты сейчас недоступна. Статус оплаты неизвестен.','mode':'read-only / payment unavailable'}
 order=accessible_orders(actor).filter(crm_number=number,organization__active=True).first()
 if order is None:return {'message':'Заказ больше недоступен вашей учётной записи.','mode':'read-only'}
 state={'code':order.status,'label':order.get_status_display(),'delivery_date':order.delivery_date.isoformat(),
        'total':str(order.total),'version':order.version,'updated_at':order.updated_at.isoformat(),'read_at':timezone.now().isoformat()}
 result['order']=str(number);result['order_state']=state
 result['message']+='\nСостояние заказа в CRM: '+state['label']+'.\nДата доставки: '+order.delivery_date.strftime('%d.%m.%Y')+'.'
 return result
