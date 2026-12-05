import requests
import json
import base64
import sys

URL = 'http://localhost:8001'

print('Attempting to connect to server...')
# Register
res_register = requests.post(f'{URL}/auth/register', json={'student_id': 'TESTIMG07', 'student_name': 'Img Tester', 'password': 'password'})

# Login
res_login = requests.post(f'{URL}/auth/login', json={'student_id': 'TESTIMG07', 'password': 'password'})
token = res_login.json().get('access_token')

headers = {'Authorization': f'Bearer {token}'}

# Upload image
print('Uploading user image...')
with open('test_images/test_user_img.png', 'rb') as f:
    files = {'file': ('Screenshot 2026-07-06 113847.png', f, 'image/png')}
    res_upload = requests.post(f'{URL}/api/chat/upload', headers=headers, files=files)
    
print('Upload Result HTTP Status:', res_upload.status_code)
try:
    upload_data = res_upload.json()
    extracted = upload_data.get('extracted_grades')
    print('Extracted Data:', extracted)
except Exception as e:
    print('Failed to parse upload JSON:', e, res_upload.text)
