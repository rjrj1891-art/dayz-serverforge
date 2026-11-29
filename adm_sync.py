"""Private, owner-configured background ADM reader. No browser token persistence."""
import os, threading, time, urllib.parse, urllib.request, json
from collections import OrderedDict
LOCK=threading.Lock()
STATE={'status':'Not configured','last_sync':None,'files':0,'lines':0}
LOGS=OrderedDict()
SERVICE=os.getenv('ADM_SERVICE_ID','')
TOKEN=os.getenv('ADM_TOKEN','')
DIRECTORY=os.getenv('ADM_DIRECTORY','')
MAX=8_000_000
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
OPENER=urllib.request.build_opener(NoRedirect())
def get(url,token=None):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or not p.hostname or not (p.hostname=='nitrado.net' or p.hostname.endswith('.nitrado.net')) or p.username or p.password or p.port not in (None,443): raise ValueError('Unapproved download host')
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+token} if token else {})
    with OPENER.open(req,timeout=25) as r:
        b=r.read(MAX+1)
        if len(b)>MAX: raise ValueError('ADM file exceeds size limit')
        return b
def api(endpoint,params):
    return json.loads(get('https://api.nitrado.net/services/'+SERVICE+'/gameservers/file_server/'+endpoint+'?'+urllib.parse.urlencode(params),TOKEN))['data']
def sync():
    entries=api('list',{'dir':DIRECTORY})['entries']
    names=sorted({e['name'] for e in entries if isinstance(e,dict) and isinstance(e.get('name'),str) and e['name'].lower().endswith('.adm') and '/' not in e['name'] and '\\' not in e['name']})[-5:]
    if not names: raise ValueError('No ADM files found in configured directory')
    fresh={}
    for name in names:
        path=DIRECTORY.rstrip('/')+'/'+name
        d=api('download',{'file':path}); url=d['token']['url']
        fresh[name]=get(url).decode('utf-8-sig',errors='replace')
    with LOCK:
        for name,content in fresh.items(): LOGS[name]=content
        while len(LOGS)>5: LOGS.popitem(last=False)
        STATE.update(status='Synchronized',last_sync=time.time(),files=len(LOGS),lines=sum(len(x.splitlines()) for x in LOGS.values()))
def loop():
    while True:
        try: sync()
        except Exception as e:
            with LOCK: STATE['status']='Sync failed: '+(str(e) if isinstance(e,ValueError) and not isinstance(e,json.JSONDecodeError) else type(e).__name__)
        time.sleep(60)
def start():
    if SERVICE.isascii() and SERVICE.isdigit() and TOKEN and DIRECTORY.startswith('/'):
        STATE['status']='Waiting for first sync'; threading.Thread(target=loop,daemon=True).start()
def snapshot():
    with LOCK: return dict(STATE,service=SERVICE,log='\n'.join(LOGS.values()))
