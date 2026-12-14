"""Bounded HTTP execution, independent verification and repeatable evidence."""
import os, re, json, time, uuid, shlex, hashlib
from urllib.parse import urlsplit
from datetime import datetime, timezone
import httpx
from jsonschema import Draft202012Validator

LAB=os.getenv('REGRESSAI_LAB','http://127.0.0.1:8001').rstrip('/')
DEFAULT_TARGET=LAB+'/v2'; DEFAULT_BASELINE=LAB+'/v1'
MAX_REQUESTS=100

def now(): return datetime.now(timezone.utc).isoformat()
def allowed_target(url):
    url=url.rstrip('/')
    p=urlsplit(url)
    allowed={DEFAULT_TARGET,DEFAULT_BASELINE,*[x.strip().rstrip('/') for x in os.getenv('REGRESSAI_ALLOWED_TARGETS','').split(',') if x.strip()]}
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or p.fragment or url not in allowed:
        raise ValueError('Target must exactly match a configured lab or REGRESSAI_ALLOWED_TARGETS URL.')
    return url

def safe_path(path):
    if not path.startswith('/') or path.startswith('//') or not re.fullmatch(r'/[A-Za-z0-9_./~{}-]*',path) or any(x in ('.','..') for x in path.split('/')):
        raise ValueError('Use a relative API path without traversal, encoded characters or query strings.')
    return path

def redact(value):
    if isinstance(value,dict): return {k:('[REDACTED]' if re.search(r'password|secret|token|authorization|cookie|api.?key',k,re.I) else redact(v)) for k,v in value.items()}
    if isinstance(value,list): return [redact(v) for v in value]
    return value

def replace_secret(value,secret):
    if isinstance(value,str): return value.replace(secret,'[REDACTED]') if secret else value
    if isinstance(value,dict): return {k:replace_secret(v,secret) for k,v in value.items()}
    if isinstance(value,list): return [replace_secret(v,secret) for v in value]
    return value

class Engine:
    def __init__(self,target,baseline='',spec_path='/openapi.json',token='',notify=lambda _:None, *, client=None, lab_urls=None):
        self.lab_urls=tuple(lab_urls or (DEFAULT_TARGET,DEFAULT_BASELINE))
        def validate(url):
            if lab_urls is not None:
                if url not in self.lab_urls: raise ValueError('Only the isolated demo lab is permitted.')
                return url
            return allowed_target(url)
        self.target=validate(target); self.baseline=validate(baseline) if baseline else ''
        self.lab=self.target in self.lab_urls
        self.spec_path=safe_path(spec_path); self.token=token; self.notify=notify
        self.client=client if client is not None else httpx.Client(timeout=8,follow_redirects=False,trust_env=False)
        self.spec={}; self.operations={}; self.events=[]; self.requests=[]; self.checks=[]; self.findings=[]; self.run_id=uuid.uuid4().hex; self.started=now(); self._count=0; self._raw={}
    def close(self): self.client.close()
    def log(self,kind,message):
        event={'time':now(),'kind':kind,'message':str(message)[:1200]}; self.events.append(event); self.notify(event)
    def fetch(self,base,method,path,body=None,key='',namespace='main',record=True):
        safe_path(path); self._count+=1
        if self._count>MAX_REQUESTS: raise RuntimeError('HTTP request budget exhausted')
        if method not in ('GET','POST') or (method!='GET' and base not in self.lab_urls): raise ValueError('External targets are GET-only; writes are limited to the fictional lab.')
        headers={'Accept':'application/json','X-Lab-Run':self.run_id+'-'+hashlib.sha256(namespace.encode()).hexdigest()[:16]}
        if self.token and base==self.target and not self.lab: headers['Authorization']='Bearer '+self.token
        if key: headers['Idempotency-Key']=key
        start=time.perf_counter()
        with self.client.stream(method,base+path,headers=headers,json=body if method=='POST' else None) as response:
            buf=bytearray()
            for chunk in response.iter_bytes():
                buf.extend(chunk)
                if len(buf)>1_000_000: raise ValueError('Response exceeds 1 MB limit')
            try: data=json.loads(buf)
            except (ValueError,UnicodeError): data=None
            elapsed=round((time.perf_counter()-start)*1000,1)
            status=response.status_code
        cmd=['curl','-X',method,base+path]
        if self.token and not self.lab and base==self.target: cmd+=['-H','Authorization: Bearer <YOUR_TOKEN>']
        if self.lab: cmd+=['-H','X-Lab-Run: '+self.run_id+'-'+hashlib.sha256(namespace.encode()).hexdigest()[:16]]
        if key: cmd+=['-H','Idempotency-Key: '+key]
        if body is not None: cmd+=['-H','Content-Type: application/json','-d',json.dumps(redact(body))]
        if record and self.token and data is not None:
            sanitized=replace_secret(redact(data),self.token)
        else: sanitized=redact(data) if record else data
        result={'id':len(self.requests)+1,'method':method,'path':path,'base':base,'status':status,'ms':elapsed,'body':sanitized,'curl':shlex.join(cmd)}
        if record:
            self._raw[result['id']]=data
            self.requests.append(result); self.log('HTTP',f'{method} {path}  |  {status}  |  {elapsed} ms')
        return result
    def discover(self):
        # JSON OpenAPI 3.x only in this version.
        r=self.fetch(self.target,'GET',self.spec_path,record=False)
        if r['status']!=200 or not isinstance(r['body'],dict) or not isinstance(r['body'].get('paths'),dict): raise ValueError('Expected an OpenAPI JSON document with paths.')
        self.spec=r['body']
        if not str(self.spec.get('openapi','')).startswith('3.'): raise ValueError('Only OpenAPI 3.x is supported.')
        self.operations={(m.upper(),p):o for p,methods in self.spec['paths'].items() if isinstance(methods,dict) for m,o in methods.items() if m in ('get','post') and isinstance(o,dict)}
        self.log('DISCOVERY',f'Discovered {len(self.operations)} GET/POST operations')
        return [{'method':m,'path':p,'summary':o.get('summary',''),'parameters':o.get('parameters',[])} for (m,p),o in self.operations.items()]
    def match(self,method,path):
        safe_path(path)
        for (m,p),o in self.operations.items():
            pattern=re.sub(r'\\\{[^}]+\\\}',r'[^/]+',re.escape(p))
            if m==method and re.fullmatch(pattern,path): return p,o
        raise ValueError('Path/method is absent from the discovered contract.')
    def schema_errors(self,response,operation):
        responses=operation.get('responses',{}); spec=responses.get(str(response['status']),responses.get('default'))
        if not spec: return ['Undocumented HTTP status '+str(response['status'])]
        schema=spec.get('content',{}).get('application/json',{}).get('schema')
        if not schema: return []
        # Only local refs; never resolve network references.
        def resolve(v,depth=0):
            if depth>20: raise ValueError('Recursive schema is unsupported')
            if isinstance(v,dict):
                if '$ref' in v:
                    ref=v['$ref']; node=self.spec
                    if not ref.startswith('#/'): raise ValueError('Remote schema references are unsupported')
                    for part in ref[2:].split('/'): node=node[part.replace('~1','/').replace('~0','~')]
                    return resolve(node,depth+1)
                out={k:resolve(x,depth+1) for k,x in v.items()}
                if out.pop('nullable',False) and isinstance(out.get('type'),str): out['type']=[out['type'],'null']
                return out
            if isinstance(v,list): return [resolve(x,depth+1) for x in v]
            return v
        return [f'{"/".join(map(str,e.absolute_path)) or "body"}: schema rule {e.validator} failed' for e in Draft202012Validator(resolve(schema)).iter_errors(self._raw.get(response['id'],response['body']))][:10]
    def inspect(self,path,method='GET'):
        return self.match(method.upper(),path)[1]
    def probe(self,path):
        template,op=self.match('GET',path)
        def one(base,ns):
            r=self.fetch(base,'GET',path,namespace=ns); errors=self.schema_errors(r,op)
            return (not errors, '; '.join(errors) if errors else 'Documented response matches schema',[r])
        return self.evaluate('contract:'+path,'Contract validation','GET '+template,one)
    def evaluate(self,name,category,endpoint,fn):
        if any(c['name']==name for c in self.checks): return next(c for c in self.checks if c['name']==name)
        self.log('CHECK',name)
        ok,actual,ev=fn(self.target,name+'-target'); base=None; again=None; evidence=ev[:]
        if self.baseline:
            base=fn(self.baseline,name+'-baseline'); evidence+=base[2]
        if not ok:
            again=fn(self.target,name+'-repeat'); evidence+=again[2]
        confirmed=not ok and again is not None and not again[0] and (category!='Agent hypothesis' or (base is not None and base[0]))
        result={'name':name,'category':category,'endpoint':endpoint,'passed':ok,'actual':actual,'baseline_passed':base[0] if base else None,'confirmed':confirmed,'evidence_ids':[r['id'] for r in evidence]}
        self.checks.append(result)
        if confirmed:
            finding={'id':f'BUG-{len(self.findings)+1:03d}','title':name.replace('_',' ').replace(':',' · '),'category':category,'endpoint':endpoint,'severity':'High' if category in ('Business logic','State consistency') else 'Medium','expected':base[1] if base and base[0] else 'The documented assertion passes','actual':actual,'classification':'New regression' if base and base[0] else 'Existing / unbaselined','reproduced':'2/2','evidence':evidence}
            self.findings.append(finding); self.log('FINDING',finding['id']+' '+finding['title'])
        return result
    def scenario(self,name):
        if not self.lab or (self.baseline and self.baseline not in self.lab_urls): raise ValueError('Business scenarios are only enabled in the isolated lab.')
        if name not in SCENARIOS: raise ValueError('Unknown scenario')
        category,endpoint,func=SCENARIOS[name]
        def one(base,ns):
            evidence=[]
            def call(method,path,body=None,key=''):
                self.match(method,path); r=self.fetch(base,method,path,body,key,ns); evidence.append(r); return r
            ok,msg=func(call); return ok,msg,evidence
        return self.evaluate(name,category,endpoint,one)
    def report(self,mode,status='completed',error='',model=None):
        covered=set()
        for r in self.requests:
            if r['base']==self.target:
                try: covered.add((r['method'],self.match(r['method'],r['path'])[0]))
                except ValueError: pass
        return {'id':self.run_id,'target':self.target,'baseline':self.baseline,'mode':mode,'status':status,'error':error,'started':self.started,'finished':now(),'model':model,'total_operations':len(self.operations),'covered_operations':len(covered),'checks':self.checks,'findings':self.findings,'requests':self.requests,'events':self.events}

def create(call,qty=2,key=''):
    return call('POST','/orders',{'product_id':1,'quantity':qty},key)
def order_id(r):
    if r['status']!=201 or not isinstance(r['body'],dict) or 'id' not in r['body']: raise RuntimeError('Order setup failed')
    return r['body']['id']
def quantity(call):
    r=create(call,-1); return r['status']==400,f'Negative quantity returns {r["status"]}; expected 400'
def oversize(call):
    r=create(call,21); return r['status']==400,f'Quantity above stock returns {r["status"]}; expected 400'
def duplicate(call):
    a=create(call,key='same-order'); b=create(call,key='same-order'); x,y=order_id(a),order_id(b); return x==y,f'Same idempotency key returns order IDs {x} and {y}; expected same ID'
def consistency(call):
    a=create(call); b=call('GET','/orders/'+order_id(a)); q=b['body'].get('quantity') if isinstance(b['body'],dict) else None; return b['status']==200 and q==2,f'GET quantity is {q}; expected 2'
def lifecycle(call):
    oid=order_id(create(call)); a=call('POST',f'/orders/{oid}/cancel'); b=call('POST',f'/orders/{oid}/pay'); return a['status']==200 and b['status']==409,f'Payment after cancellation returns {b["status"]}; expected 409'
def coupon(call):
    r=call('GET','/coupons/UNKNOWN'); return r['status']==404,f'Unknown coupon returns {r["status"]}; expected 404'
def valid_order(call):
    r=create(call); b=call('POST','/orders/'+order_id(r)+'/pay'); return b['status']==200 and b['body'].get('status')=='paid','Valid order can be paid'
def missing_product(call):
    r=call('GET','/products/999'); return r['status']==404,f'Unknown product returns {r["status"]}; expected 404'
SCENARIOS={
 'negative_quantity':('Boundary testing','POST /orders',quantity), 'stock_limit':('Boundary testing','POST /orders',oversize), 'duplicate_order':('Business logic','POST /orders',duplicate), 'read_after_write':('State consistency','GET /orders/{order_id}',consistency), 'cancelled_order_payment':('Business logic','POST /orders/{order_id}/pay',lifecycle), 'unknown_coupon':('Business logic','GET /coupons/{code}',coupon), 'valid_order_payment':('Business logic','POST /orders/{order_id}/pay',valid_order), 'missing_product':('Boundary testing','GET /products/{product_id}',missing_product)}

def custom_sequence(engine, title, steps_json, assertion_json):
    """Model-authored lab scenario, independently evaluated and replayed."""
    if not engine.lab or (engine.baseline and engine.baseline not in engine.lab_urls): raise ValueError('Custom sequences require the fictional lab')
    steps=json.loads(steps_json); assertion=json.loads(assertion_json)
    if not isinstance(steps,list) or not 1<=len(steps)<=6: raise ValueError('Supply 1-6 steps')
    if not isinstance(assertion,dict) or set(assertion)!={'left','op','right'} or assertion['op'] not in ('eq','ne'): raise ValueError('Assertion requires left, op (eq/ne), right')
    name='custom:'+re.sub(r'[^a-zA-Z0-9_-]+','-',title)[:65]
    def one(base,ns):
        evidence=[]; values=[]
        def deref(v):
            if isinstance(v,str) and v.startswith('$'):
                match=re.fullmatch(r'\$(\d+)\.(status|body(?:\.[A-Za-z0-9_]+)*)',v)
                if not match: raise ValueError('Invalid reference '+v)
                idx=int(match[1]); obj=values[idx]
                for part in match[2].split('.'): obj=obj[part]
                return obj
            if isinstance(v,dict): return {k:deref(x) for k,x in v.items()}
            if isinstance(v,list): return [deref(x) for x in v]
            return v
        for step in steps:
            if not isinstance(step,dict) or not set(step)<= {'method','path','body','key'}: raise ValueError('Invalid step')
            method=step['method'].upper(); path=re.sub(r'\{(\$[^{}]+)\}',lambda m:str(deref(m[1])),step['path']); engine.match(method,path)
            if method not in ('GET','POST'): raise ValueError('Only GET and POST')
            r=engine.fetch(base,method,path,deref(step.get('body')),str(step.get('key',''))[:100],ns); values.append(r); evidence.append(r)
        left,right=deref(assertion['left']),deref(assertion['right']); ok=(left==right) if assertion['op']=='eq' else (left!=right)
        return ok,f'{str(left)[:200]} {assertion["op"]} {str(right)[:200]} = {ok}',evidence
    return engine.evaluate(name,'Agent hypothesis','Custom lab sequence',one)
