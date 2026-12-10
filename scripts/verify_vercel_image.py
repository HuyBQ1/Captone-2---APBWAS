"""Run inside the release image with DATABASE_URL=sqlite://."""
import sys
sys.path.insert(0,'/app')
from fastapi.testclient import TestClient
from app.vercel_web import app

with TestClient(app) as client:
    for path in ('/', '/login', '/reports/nova-sales/2026-10'):
        response=client.get(path)
        assert response.status_code==200, path
        assert 'text/html' in response.headers['content-type']
    assert client.get('/api/health').json()=={'status':'ok'}
    assert client.get('/api/does-not-exist').status_code==404
    assert client.get('/assets/does-not-exist.js').status_code==404
    assert client.get('/mail/callback').headers['referrer-policy']=='no-referrer'
print('Vercel image routing verified.')
