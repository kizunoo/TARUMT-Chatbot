import urllib.request, json

base = 'http://localhost:8000'

def post(path, data, token=None):
    payload = json.dumps(data).encode()
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(base + path, data=payload, headers=headers, method='POST')
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return {'error': e.code, 'detail': e.read().decode()}

def get(path, token=None):
    headers = {}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(base + path, headers=headers, method='GET')
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return {'error': e.code, 'detail': e.read().decode()}

print('--- Register ---')
reg = post('/auth/register', {
    'student_id': 'TEST001',
    'student_name': 'Test Student',
    'password': 'TestPass123!'
})
print(reg if 'error' in reg else 'Registered OK')

print('--- Login ---')
login = post('/auth/login', {'student_id': 'TEST001', 'password': 'TestPass123!'})
token = login.get('access_token')
print('Token acquired:', bool(token))

print('--- /auth/me ---')
me = get('/auth/me', token)
print('student_id=' + str(me.get('student_id')) + ' is_admin=' + str(me.get('is_admin')))

print('--- Chat history ---')
hist = get('/api/chat/history', token)
print('History rows:', len(hist) if isinstance(hist, list) else hist)

print('--- Admin register (ADMIN001) ---')
reg2 = post('/auth/register', {
    'student_id': 'ADMIN001',
    'student_name': 'Admin User',
    'password': 'admin'
})
print(reg2 if 'error' in reg2 else 'Admin registered OK')

print('--- Admin login ---')
admin_login = post('/auth/login', {'student_id': 'ADMIN001', 'password': 'admin'})
admin_token = admin_login.get('access_token')
admin_me = get('/auth/me', admin_token) if admin_token else {}
print('is_admin=' + str(admin_me.get('is_admin')))
