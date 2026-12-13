"""Isolated fictional shop API: reference and intentionally broken release."""
from fastapi import FastAPI, Request, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from threading import RLock
from collections import defaultdict

class Product(BaseModel):
    id: int
    name: str
    price: float
    stock: int

class OrderInput(BaseModel):
    product_id: int
    quantity: int

class Order(BaseModel):
    id: str
    product_id: int
    quantity: int
    status: str
    total: float

class Coupon(BaseModel):
    code: str
    discount: int

app = FastAPI(title='RegressAI demo lab', docs_url=None)

def make_shop(broken: bool):
    shop = FastAPI(title='Northstar Shop API', version='1.1' if broken else '1.0', servers=[])
    lock = RLock()
    states = defaultdict(lambda: {'orders': {}, 'keys': {}, 'counter': 0})
    def respond(data, status=200): return JSONResponse(data, status_code=status)
    def state(request):
        key = request.headers.get('x-lab-run', 'manual')[:100]
        if key not in states and len(states) >= 500: states.pop(next(iter(states)))
        return states[key]
    @shop.get('/products', response_model=list[Product])
    def products(): return [{'id':1,'name':'Orbit keyboard','price':49.0,'stock':20}]
    @shop.get('/products/{product_id}', response_model=Product, responses={404:{'description':'Not found'}})
    def product(product_id:int):
        if product_id != 1: return respond({'detail':'Not found'},404)
        return respond({'id':1,'name':'Orbit keyboard','price':'49.00' if broken else 49.0,'stock':20})
    @shop.post('/orders',response_model=Order,status_code=201,responses={400:{'description':'Invalid quantity or product'}})
    def create(data:OrderInput, request:Request, idempotency_key:str|None=Header(default=None)):
        if data.product_id != 1 or (not broken and not 1<=data.quantity<=20): return respond({'detail':'Invalid order'},400)
        with lock:
            s=state(request)
            if idempotency_key and idempotency_key in s['keys'] and not broken: return respond(s['orders'][s['keys'][idempotency_key]],201)
            s['counter']+=1; oid=str(s['counter']); order={'id':oid,'product_id':1,'quantity':data.quantity,'status':'created','total':49.0*data.quantity}
            s['orders'][oid]=order
            if idempotency_key: s['keys'][idempotency_key]=oid
            return respond(order,201)
    @shop.get('/orders/{order_id}',response_model=Order,responses={404:{'description':'Not found'}})
    def get_order(order_id:str,request:Request):
        with lock:
            order=state(request)['orders'].get(order_id)
            if not order: return respond({'detail':'Not found'},404)
            return respond({**order,'quantity':order['quantity']+1} if broken else order)
    @shop.post('/orders/{order_id}/cancel',response_model=Order,responses={404:{'description':'Not found'},409:{'description':'Invalid state'}})
    def cancel(order_id:str,request:Request):
        with lock:
            order=state(request)['orders'].get(order_id)
            if not order: return respond({'detail':'Not found'},404)
            if order['status']!='created': return respond({'detail':'Invalid state'},409)
            order['status']='cancelled'; return respond(order)
    @shop.post('/orders/{order_id}/pay',response_model=Order,responses={404:{'description':'Not found'},409:{'description':'Invalid state'}})
    def pay(order_id:str,request:Request):
        with lock:
            order=state(request)['orders'].get(order_id)
            if not order: return respond({'detail':'Not found'},404)
            if order['status']!='created' and not broken: return respond({'detail':'Invalid state'},409)
            order['status']='paid'; return respond(order)
    @shop.get('/coupons/{code}',response_model=Coupon,responses={404:{'description':'Unknown coupon'}})
    def coupon(code:str):
        if code=='WELCOME': return {'code':code,'discount':10}
        return respond({'code':code,'discount':0},200) if broken else respond({'detail':'Unknown coupon'},404)
    @shop.get('/health')
    def health(): return {'status':'ok'}
    return shop

def make_lab():
    lab = FastAPI(title='RegressAI isolated demo lab', docs_url=None)
    lab.mount('/v1',make_shop(False)); lab.mount('/v2',make_shop(True))
    return lab

app = make_lab()
