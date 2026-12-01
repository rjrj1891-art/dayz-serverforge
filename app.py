import urllib.parse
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
# Private development gate: every application route except health requires a key.
PRIVATE_KEYS={name:os.environ.get(var,'') for name,var in [('owner','OWNER_KEY'),('dev1','DEV1_KEY'),('dev2','DEV2_KEY')]}
@app.before_request
def private_access():
    if request.path=='/welcome' or request.path=='/health' or request.path=='/tickets' or request.path.startswith('/tickets/'): return None
    auth=request.authorization
    if auth and auth.type=='basic':
        auth.username=(auth.username or '').lower()
        expected=PRIVATE_KEYS.get(auth.username,'')
        if len(expected)>=32 and secrets.compare_digest(expected.encode(),(auth.password or '').encode()):
            return None
    return 'Private ServerForge: authorized developers only.',401,{'WWW-Authenticate':'Basic realm="ServerForge Private v2", charset="UTF-8"'}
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
        if session and session.get('owner')!=request.authorization.username: session=None; sid=''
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
                SESSIONS[sid]={'owner':request.authorization.username,'token':t,'ids':{x['id'] for x in services},'services':services,'expires':now+TTL}
            r=jsonify(services=services); r.set_cookie('sf_session',sid,secure=True,httponly=True,samesite='Strict',max_age=TTL); return r
        if action=='session':
            if not session: return jsonify(services=[], selected='')
            return jsonify(services=session['services'], selected=session.get('selected',''))
        if action=='files':
            if not session: return error('Session expired; reconnect.',401)
            i=str(data.get('id',''))
            if i not in session['ids'] or i!=session.get('selected'): return error('Select this service first.',403)
            directory=data.get('directory','/')
            if not isinstance(directory,str) or not directory.startswith('/') or len(directory)>1024 or any(ord(c)<32 for c in directory) or '..' in directory.split('/') or '\\' in directory: return error('Invalid directory',400)
            raw=upstream('/services/'+i+'/gameservers/file_server/list?'+urllib.parse.urlencode({'dir':directory}),session['token'])
            entries=raw.get('data',{}).get('entries')
            if not isinstance(entries,list): return error('Unexpected Nitrado directory response.',502)
            return jsonify(entries=[{k:x.get(k) for k in ('name','path','type','size','is_directory') if k in x} for x in entries[:2000] if isinstance(x,dict)])
        if action=='server':
            if not session: return error('Session expired; reconnect.',401)
            i=str(data.get('id',''))
            if not i.isascii() or not i.isdigit() or i not in session['ids']: return error('Service not authorized',403)
            g=upstream('/services/'+i+'/gameservers',session['token'])['data']['gameserver']; general=g.get('settings',{}).get('general',{})
            with LOCK: session['selected']=i
            return jsonify(name=general.get('servername') or g.get('game'),platform=g.get('platform') or g.get('game'),status=g.get('status'))
        return error('Not found',404)
    except urllib.error.HTTPError as e: return error(f'Nitrado returned HTTP {e.code}. Check token and permissions.',502)
    except Exception: return error('Nitrado unavailable or unexpected response.',502)

import adm_sync
adm_sync.start()
@app.get('/api/adm-status')
def adm_status():
    if request.authorization.username!='owner': return error('Owner access required.',403)
    return jsonify(adm_sync.snapshot())

import management
management.install(app, ORIGIN)
@app.get('/management.js')
def management_js(): return send_file(Path(__file__).with_name('management.js'),mimetype='application/javascript')

import ticket_web
ticket_web.install(app, ORIGIN)
# Ticket bot lifecycle is managed separately by gunicorn.conf.py.

@app.get("/welcome")
def welcome_page():
    return send_file(Path(__file__).with_name("welcome.html"))

import nitrado_files
app.config['MAX_CONTENT_LENGTH']=11_000_000
nitrado_files.install(app, ORIGIN, SESSIONS, LOCK, upstream, opener)
@app.get('/config-editors.js')
def config_editors_js(): return send_file(Path(__file__).with_name('config-editors.js'),mimetype='application/javascript')

@app.get('/nitrado-files.js')
def nitrado_files_js(): return send_file(Path(__file__).with_name('nitrado-files.js'),mimetype='application/javascript')
