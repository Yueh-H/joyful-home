"""Exercise real app and adapter using an isolated in-memory CAS collection."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from server.app import create_app
from server.mongo_inventory import MongoInventory, empty_inventory
from server.butler import record, forecast, now, reconcile

class Collection:
    def __init__(self):
        self.data = dict(_id='home', schema_version=1, version=0,inventory=empty_inventory(),layout={})

    def find_one(self, query):
        return deepcopy(self.data)

    def update_one(self, query, changes):
        ok = all(self.data[k]==v for k,v in query.items())
        if ok:
            self.data.update(deepcopy(changes['$set']))
            self.data['version'] +=1
        return SimpleNamespace(matched_count=int(ok))

@pytest.fixture
def client(tmp_path):
    store=MongoInventory.__new__(MongoInventory)
    store.home_id='home'
    store.collection=Collection()
    store.retries=2
    app=create_app(grocy=store,db_path=tmp_path/'test.db',password='test',secret='a'*35,chat_store=object())
    c=TestClient(app,headers={'Origin':'http://testserver'})
    assert c.post('/api/login',json={'password':'test'}).is_success
    return c

url='/api/butler'
row=dict(name='牙膏',category='supplies',location='浴室',quantity=1,unit='條',min_quantity=1,target=4,auto=True)

def save(c,rows):
    ver=c.get('/api/state').json()['butler']['version']
    return c.post(url,json=dict(version=ver,rows=rows))

def test_batch_and_stale(client):
    c=client
    old=c.get(url).json()['version']
    assert save(c,[row,row]).status_code==409
    assert not c.get('/api/state').json()['items']
    assert save(c,[row]).is_success
    assert c.post(url,json=dict(version=old,rows=[row])).status_code==409
    assert save(c,[dict(row,id=1)]).is_success
    state=c.get('/api/state').json()
    assert [r['amount'] for r in state['shopping']]==[3]
    assert c.post(url,json=dict(version=state['butler']['version'],delete=1)).status_code==409
    store=c.app.state.grocy
    store.action(dict(type='shopping_complete',item_id=1,shopping_id=1,amount=1),'2026-12-30')
    assert store.state()['shopping'][0]['amount']==2
    with pytest.raises(Exception):
        store.action(dict(type='shopping_complete',item_id=1,shopping_id=1,amount=1),'2026-12-30')
    store.action(dict(type='shopping_complete',item_id=1,shopping_id=2,amount=2),'2026-12-30')
    assert not store.state()['shopping']
    store.action(dict(type='consume',item_id=1,amount=3),'2026-12-30')
    assert store.state()['shopping'][0]['amount']==3

def test_command(client):
    c=client
    def ask(m):
        return c.post(url+'/preview',json={'message':m}).json()
    for msg in ['新增牙膏 2 條，放在浴室','記住無香','把牙膏改成零條','刪除牙膏']:
        before=c.get(url).json()
        result=ask(msg)
        assert before==c.get(url).json()
        assert result.pop('reply') and result.get('version'),result
        assert c.post(url,json=result).is_success
    assert not c.get('/api/state').json()['items']
    assert '無香' in ask('家庭偏好')['reply']

def test_ha(client,monkeypatch):
    assert save(client,[row]).is_success
    token='x'*40
    monkeypatch.setenv('BUTLER_HA_TOKEN',token)
    assert client.get(url+'/summary').status_code==403
    client.cookies.clear()
    assert client.get(url).status_code==401
    res=client.get(url+'/summary',headers={'Authorization':'Bearer '+token}).json()
    assert res['low']==res['pending']==1 and res['names']==['牙膏']
    assert 'preferences' not in res

def test_demand(client):
    assert save(client,[dict(row,quantity=3)]).is_success
    data=client.app.state.grocy.document()['inventory']
    stamp=now()
    record(data,1,2,stamp-timedelta(days=3))
    assert next(forecast(data,stamp))['days'] is None
    record(data,1,2,stamp)
    f=next(forecast(data,stamp))
    assert f['days']==3 and f['daily']==1 and f['buy']==1
    reconcile(data)
    assert not data['shopping']

def test_export_preferences_and_usage(client,monkeypatch):
    from scripts import mongo_household
    c=client
    assert save(c,[row]).is_success
    store=c.app.state.grocy
    store.collection.data['layout']={'revision':1,'objects':[]}
    store.action(dict(type='consume',item_id=1,amount=1),'2026-12-30')
    info=c.get(url).json()
    assert not info['share_preferences']
    assert c.post(url,json=dict(version=info['version'],preferences='無香')).is_success
    dto=mongo_household.export_snapshot(store)
    monkeypatch.setattr(mongo_household,'validate_layout',lambda layout,path: layout)
    _,data,_=mongo_household.canonical(dto)
    assert data['butler']==store.document()['inventory']['butler']
    assert data['butler']['preferences']=='無香'

def test_auto_list_direct_purchase(client):
    assert save(client,[row]).is_success
    store=client.app.state.grocy
    store.action(dict(type='purchase',item_id=1,amount=3),'2026-12-30')
    assert not store.state()['shopping']
    assert client.post(url+'/preview',json={'message':'這週買什麼'}).is_success
