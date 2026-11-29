import os, sqlite3, json, uuid
from flask import request,jsonify

def install(app, origin):
    def db():
        c=sqlite3.connect(os.getenv('SF_DB','serverforge.sqlite3'))
        c.execute('CREATE TABLE IF NOT EXISTS records (owner TEXT, service TEXT, section TEXT, id TEXT, body TEXT, PRIMARY KEY(owner,service,section,id))')
        return c
    @app.post('/api/management')
    def manage():
        if request.headers.get('Origin')!=origin or not request.is_json: return jsonify(error='Invalid origin'),403
        d=request.get_json(silent=True)
        if not isinstance(d,dict): return jsonify(error='Invalid request'),400
        section=d.get('section'); service=str(d.get('service','')); action=d.get('action')
        if section not in ('zones','factions','shop','scheduler','discord','server') or not service.isascii() or not service.isdigit() or len(service)>20: return jsonify(error='Invalid section or service ID'),400
        owner=request.authorization.username
        with db() as c:
            key=(owner,service,section)
            if action=='save':
                body=d.get('body'); ident=d.get('id') or uuid.uuid4().hex
                if not isinstance(body,dict) or not isinstance(ident,str) or len(ident)>64 or len(json.dumps(body))>12000: return jsonify(error='Invalid record'),400
                c.execute('INSERT OR REPLACE INTO records VALUES (?,?,?,?,?)',(*key,ident,json.dumps(body)))
            elif action=='delete': c.execute('DELETE FROM records WHERE owner=? AND service=? AND section=? AND id=?',(*key,str(d.get('id',''))))
            elif action!='list': return jsonify(error='Invalid action'),400
            rows=c.execute('SELECT id,body FROM records WHERE owner=? AND service=? AND section=? ORDER BY rowid',key).fetchall()
        return jsonify(records=[dict(id=i,body=json.loads(b)) for i,b in rows])
