import os, json, secrets, time, sqlite3, threading, urllib.parse, urllib.request, urllib.error
from flask import request, jsonify, redirect, send_file, session
from pathlib import Path
DB=os.getenv('TICKET_DB','tickets.sqlite3')
DEFAULT={'title':'ServerForge Support Center','message':'Select a category to open a private ticket. Never share passwords or tokens.','color':'#A855F7','categories':['General Support','Tool Support','Bug Report','Bot Support','Feature Request'],'staff':'','category':'','log':'','panel':''}
def db():
    c=sqlite3.connect(DB,timeout=10); c.execute('CREATE TABLE IF NOT EXISTS settings (guild TEXT PRIMARY KEY, config TEXT NOT NULL)'); return c
def config(g):
    with db() as c:
        r=c.execute('SELECT config FROM settings WHERE guild=?',(str(g),)).fetchone()
    return json.loads(r[0]) if r else dict(DEFAULT)
def save(g,v):
    with db() as c: c.execute('INSERT INTO settings VALUES (?,?) ON CONFLICT(guild) DO UPDATE SET config=excluded.config',(str(g),json.dumps(v)))
def api(path,token,bot=False):
    req=urllib.request.Request('https://discord.com/api/v10'+path,headers={'Authorization':('Bot ' if bot else 'Bearer ')+token,'User-Agent':'ServerForge (https://dayz-serverforge.onrender.com, 2.0)'})
    with urllib.request.urlopen(req,timeout=12) as r:return json.load(r)
def install(app,origin):
    app.secret_key=os.getenv('TICKET_SESSION_SECRET') or secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_SECURE=True,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_NAME='sf_ticket_session')
    sessions={}; lock=threading.Lock()
    client=os.getenv('DISCORD_CLIENT_ID','1576774557044572170').strip(); callback=origin+'/tickets/callback'
    def token():
        with lock:
            r=sessions.get(session.get('ticket_sid'))
            return r[0] if r and r[1]>time.time() else None
    def guilds(t):
        return [g for g in api('/users/@me/guilds',t) if g.get('owner') or int(g['permissions']) & 32 or int(g['permissions']) & 8]
    @app.get('/tickets')
    def page():return send_file(Path(__file__).with_name('tickets.html'))
    @app.get('/tickets/login')
    def login():
        if not os.getenv('DISCORD_CLIENT_SECRET'):return 'Discord OAuth is not configured.',503
        session['oauth_state']=secrets.token_urlsafe(32)
        return redirect('https://discord.com/oauth2/authorize?'+urllib.parse.urlencode(dict(client_id=client,response_type='code',redirect_uri=callback,scope='identify guilds',state=session['oauth_state'])))
    @app.get('/tickets/callback')
    def cb():
        state=session.pop('oauth_state','')
        if not state or not secrets.compare_digest(state,request.args.get('state','')):return 'Invalid login state',400
        if request.args.get('error') or not request.args.get('code'):
            return 'Discord authorization cancelled or missing. Start a new login.',400
        try:
            body=urllib.parse.urlencode(dict(client_id=client,client_secret=os.environ['DISCORD_CLIENT_SECRET'].strip(),grant_type='authorization_code',code=request.args['code'],redirect_uri=callback)).encode()
            with urllib.request.urlopen(urllib.request.Request('https://discord.com/api/v10/oauth2/token',data=body,headers={'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json','User-Agent':'DiscordBot (https://dayz-serverforge.onrender.com, 2.0)'}),timeout=12) as r:v=json.load(r)
            sid=secrets.token_urlsafe(32)
            with lock:
                for k in list(sessions):
                    if sessions[k][1]<time.time():del sessions[k]
                if len(sessions)>=1000:return 'Server busy',503
                sessions[sid]=(v['access_token'],time.time()+min(int(v['expires_in']),3600))
            session['ticket_sid']=sid;return redirect('/tickets')
        except urllib.error.HTTPError as e:
            reason='unknown'
            try:
                value=json.loads(e.read(4096)).get('error')
                if value in ('invalid_client','invalid_grant','invalid_request','unauthorized_client','unsupported_grant_type','invalid_scope','access_denied'):
                    reason=value
            except Exception:
                pass
            app.logger.warning('Discord OAuth token exchange failed: HTTP %s, reason=%s',e.code,reason)
            return 'Discord login failed. Start a new login. Administrator: check Render logs.',502
        except Exception as e:
            app.logger.warning('Discord OAuth callback failed: %s',type(e).__name__)
            return 'Discord login failed. Start a new login. Administrator: check Render logs.',502
    @app.post('/tickets/logout')
    def logout():
        if request.headers.get('Origin')!=origin:return '',403
        with lock:sessions.pop(session.pop('ticket_sid',None),None)
        return jsonify(ok=True)
    @app.get('/tickets/api/guilds')
    def listing():
        t=token()
        if not t:return jsonify(error='Log in with Discord'),401
        try:return jsonify(guilds=[{'id':g['id'],'name':g['name']} for g in guilds(t)])
        except Exception:return jsonify(error='Discord unavailable'),502
    @app.route('/tickets/api/guild/<g>',methods=['GET','POST'])
    def settings(g):
        t=token()
        if not t:return jsonify(error='Log in with Discord'),401
        if not g.isascii() or not g.isdigit():return '',400
        try:
            if g not in {x['id'] for x in guilds(t)}:return jsonify(error='Not authorized'),403
            b=os.environ['DISCORD_BOT_TOKEN']; roles=api('/guilds/'+g+'/roles',b,True); channels=api('/guilds/'+g+'/channels',b,True)
            role_ids={x['id'] for x in roles if x['id']!=g and not x.get('managed')}; text_ids={x['id'] for x in channels if x['type']==0}; cat_ids={x['id'] for x in channels if x['type']==4}
            if request.method=='POST':
                if request.headers.get('Origin')!=origin or not request.is_json:return jsonify(error='Request origin or content type rejected. Check PUBLIC_ORIGIN.'),403
                v=request.get_json(); import re
                if not isinstance(v,dict) or not all(isinstance(v.get(k),str) for k in ('title','message','color','staff','category','log','panel')):return jsonify(error='Invalid settings'),400
                checks=[(1<=len(v['title'])<=256,'Enter a title'),(1<=len(v['message'])<=4000,'Enter a welcome message'),(re.fullmatch(r'#[0-9a-fA-F]{6}',v['color']),'Choose a valid color'),(v['staff'] in role_ids,'Select a support role'),(v['category'] in cat_ids,'Select a ticket category'),(v['log'] in text_ids,'Select a private transcript channel'),(v['panel'] in text_ids,'Select a public panel channel'),(v['log']!=v['panel'],'Transcript and panel channels must differ')]
                for valid,message in checks:
                    if not valid:return jsonify(error=message),400
                cats=v.get('categories');
                if not isinstance(cats,list) or not 1<=len(cats)<=25 or not all(isinstance(x,str) and 1<=len(x)<=100 for x in cats) or len(set(cats))!=len(cats):return jsonify(error='Use 1–25 unique categories'),400
                try:
                    save(g,{k:v[k] for k in DEFAULT})
                    if config(g)!={k:v[k] for k in DEFAULT}:raise RuntimeError('Readback mismatch')
                except Exception:
                    app.logger.exception('Ticket settings storage failed')
                    return jsonify(error='Settings storage failed. Check Render logs.'),500
            counts={'open':0,'closed':0,'claimed':0}
            for ch in channels:
                p=(ch.get('topic') or '').split(':')
                if len(p)==4 and p[0]=='sf-ticket' and p[2] in ('open','closed') and ch.get('parent_id')==config(g)['category']:
                    counts[p[2]]+=1;counts['claimed']+=int(p[2]=='open' and p[3]!='0')
            return jsonify(config=config(g),roles=[x for x in roles if x['id'] in role_ids],channels=[x for x in channels if x['type'] in (0,4)],counts=counts)
        except Exception:return jsonify(error='Bot must be installed and Discord reachable'),502
