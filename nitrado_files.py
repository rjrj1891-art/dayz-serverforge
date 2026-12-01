import io, os, json, base64, hashlib, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from flask import request, jsonify, send_file
MAX=8_000_000

def install(app, origin, sessions, lock, upstream, opener):
    def transfer_url(data):
        t=data['data']['token']; url=t['url']; p=urllib.parse.urlsplit(url)
        if p.scheme!='https' or not p.hostname or not (p.hostname=='nitrado.net' or p.hostname.endswith('.nitrado.net')) or p.username or p.password or p.port not in (None,443): raise ValueError('Unapproved transfer host')
        return url,t
    def read(path,s):
        url,_=transfer_url(upstream('/services/'+s['selected']+'/gameservers/file_server/download?'+urllib.parse.urlencode({'file':path}),s['token']))
        with opener.open(url,timeout=45) as r: b=r.read(MAX+1)
        if len(b)>MAX: raise ValueError('File exceeds 8 MB')
        return b
    def validate(path,b):
        if len(b)>MAX: raise ValueError('File exceeds 8 MB')
        text=b.decode('utf-8-sig')
        if path.lower().endswith('.xml'):
            if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper(): raise ValueError('DTD and entities are not supported')
            ET.fromstring(text)
        elif path.lower().endswith('.json'):
            def reject(x): raise ValueError('Invalid JSON constant')
            json.loads(text,parse_constant=reject)
        else: raise ValueError('Only XML and JSON uploads are supported')
    @app.post('/api/nitrado-transfer/<action>')
    def transfer(action):
        import time
        if request.headers.get('Origin')!=origin or not request.is_json: return jsonify(error='Invalid origin or request'),403
        d=request.get_json(silent=True)
        if not isinstance(d,dict): return jsonify(error='Invalid request'),400
        s=sessions.get(request.cookies.get('sf_session',''))
        if not s or s['expires']<time.monotonic() or s['owner']!=request.authorization.username or d.get('id')!=s.get('selected'): return jsonify(error='Reconnect and select your server'),403
        path=d.get('path','')
        if not isinstance(path,str) or not path.startswith('/') or len(path)>1024 or any(x in ('','.','..') for x in path[1:].split('/')) or '\\' in path or any(ord(c)<32 for c in path): return jsonify(error='Invalid file path'),400
        try:
            if action=='download': return send_file(io.BytesIO(read(path,s)),as_attachment=True,download_name=path.rsplit('/',1)[1])
            b=base64.b64decode(d.get('content',''),validate=True); validate(path,b)
            if action=='validate': return jsonify(ok=True)
            if action!='upload': return jsonify(error='Unknown action'),404
            if d.get('confirm')!=path: raise ValueError('Confirm exact destination')
            with lock:
                old=read(path,s)
                if hashlib.sha256(old).hexdigest()!=d.get('original'): raise ValueError('Server file changed; download a fresh backup first')
                if path.lower().endswith('.xml') and ET.fromstring(old).tag!=ET.fromstring(b).tag: raise ValueError('XML root differs from original')
                # Nitrado signed upload endpoint; protocol must be verified on live service.
                directory,name=path.rsplit('/',1)
                url,t=transfer_url(upstream('/services/'+s['selected']+'/gameservers/file_server/upload?'+urllib.parse.urlencode({'path':directory or '/','file':name}),s['token']))
                boundary='sf'+os.urandom(16).hex(); parts=[]
                if t.get('token'): parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="token"\r\n\r\n'+str(t['token'])+'\r\n').encode())
                parts.extend([('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="'+name.replace('"','')+'"\r\nContent-Type: application/octet-stream\r\n\r\n').encode(),b,('\r\n--'+boundary+'--\r\n').encode()])
                req=urllib.request.Request(url,data=b''.join(parts),headers={'Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
                with opener.open(req,timeout=45) as r: r.read(100000)
                if read(path,s)!=b: raise ValueError('Upload verification failed; inspect server and restore downloaded backup if needed')
            return jsonify(ok=True)
        except (ValueError,ET.ParseError,UnicodeError) as e: return jsonify(error=str(e)),400
        except Exception: return jsonify(error='Nitrado transfer failed or unsupported response. Check permissions and server file before retrying.'),502
