import os, secrets, time, threading, json, urllib.request, urllib.error
from flask import Flask, request, jsonify, send_file
from pathlib import Path
app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=16000
ORIGIN=os.environ.get('PUBLIC_ORIGIN','').rstrip('/')
if not ORIGIN.startswith('https://'): raise RuntimeError('Set PUBLIC_ORIGIN to your HTTPS website origin')
SESSIONS={}; LOCK=threading.RLock(); TTL=1800
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=urllib.request.build_opener(NoRedirect())
def upstream(path,token):
    req=urllib.request.Request('https://api.nitrado.net'+path,headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
    with opener.open(req,timeout=15) as r: return json.loads(r.read(4000000))
def error(msg,status): return jsonify(error=msg),status
@app.after_request
def headers(r):
    r.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Strict-Transport-Security':'max-age=31536000','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}); return r
@app.get('/')
def home(): return send_file(Path(__file__).with_name('index.html'))
@app.get('/health')
def health(): return jsonify(ok=True)
@app.post('/api/<action>')
def api(action):
    if request.headers.get('Origin')!=ORIGIN or not request.is_json: return error('Open the hosted HTTPS website directly.',403)
    data=request.get_json(silent=True)
    if not isinstance(data,dict): return error('Invalid request',400)
    sid=request.cookies.get('sf_session',''); now=time.monotonic()
    with LOCK:
        for k,v in list(SESSIONS.items()):
            if v['expires']<now: del SESSIONS[k]
        session=SESSIONS.get(sid)
        if action in ('connect','disconnect'): SESSIONS.pop(sid,None)
    try:
        if action=='disconnect':
            r=jsonify(ok=True); r.delete_cookie('sf_session',secure=True,httponly=True,samesite='Strict'); return r
        if action=='connect':
            t=data.get('token','')
            if not isinstance(t,str) or not 1<=len(t)<=8000 or any(c.isspace() for c in t): return error('Invalid token',400)
            raw=upstream('/services',t); services=[]
            for x in raw['data']['services']:
                if x.get('type')=='gameserver': services.append({'id':str(x['id']),'label':str(x.get('comment') or 'Game server')+' #'+str(x['id'])})
            sid=secrets.token_urlsafe(32)
            with LOCK:
                if len(SESSIONS)>=500: return error('Server busy; try later',503)
                SESSIONS[sid]={'token':t,'ids':{x['id'] for x in services},'expires':now+TTL}
            r=jsonify(services=services); r.set_cookie('sf_session',sid,secure=True,httponly=True,samesite='Strict',max_age=TTL); return r
        if action=='server':
            if not session: return error('Session expired; reconnect.',401)
            i=str(data.get('id',''))
            if not i.isascii() or not i.isdigit() or i not in session['ids']: return error('Service not authorized',403)
            g=upstream('/services/'+i+'/gameservers',session['token'])['data']['gameserver']; general=g.get('settings',{}).get('general',{})
            return jsonify(name=general.get('servername') or g.get('game'),platform=g.get('platform') or g.get('game'),status=g.get('status'))
        return error('Not found',404)
    except urllib.error.HTTPError as e: return error(f'Nitrado returned HTTP {e.code}. Check token and permissions.',502)
    except Exception: return error('Nitrado unavailable or unexpected response.',502)
