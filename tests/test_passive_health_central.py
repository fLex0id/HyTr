import json
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hytr'))
import passive_health_central as c
import passive_health_agent as a
import passive_health_telegram as tg


class CentralTest(unittest.TestCase):
    def snap(self, ts=1000):
        return {'at': ts, 'period': 300, 'measurements': {'tt': 'ok', 'cascade': 'ok'}}

    def payload(self, ts=1000, alert=None):
        return {'schema': 1, 'nonce': '0'*32, 'sent': ts, 'snapshot': self.snap(ts), 'alert': alert}

    def test_authenticated_framing_ack_and_queue(self):
        key = b'k'*32
        client, server = socket.socketpair()
        hub = {}
        def receive():
            with server:
                value = c.receive_frame(server, key)
                ack = c.accept_peer(hub, value, 1000)
                server.sendall(c.encode_frame(key, ack))
        t = threading.Thread(target=receive)
        t.start()
        ok, ack = c.push_peer(self.snap(), 'incident', now=1000, key=key, connector=lambda: client)
        t.join(2)
        self.assertTrue(ok and ack)
        self.assertEqual(hub['pending'], ['incident'])
        self.assertEqual(hub['peer']['snapshot'], self.snap())

    def test_invalid_key_and_size(self):
        self.assertRaises(ValueError, c.encode_frame, b'k'*32, 'a'*20000)
        x,y=socket.socketpair()
        with x,y:
            x.sendall(c.encode_frame(b'k'*32, self.payload()))
            with self.assertRaises(ValueError):
                c.receive_frame(y,b'x'*32)

    def test_duplicates_do_not_extend_freshness_or_duplicate_alert(self):
        import hashlib
        hub = {}
        alert = {'id': hashlib.sha256(b'alert').hexdigest(), 'text':'alert'}
        p = self.payload(alert=alert)
        ack = c.accept_peer(hub,p,1000)
        self.assertEqual(ack['ack'],alert['id'])
        self.assertEqual(c.accept_peer(hub,p,1010),ack)
        self.assertEqual(hub['peer']['received'],1000)
        self.assertEqual(hub['pending'],['alert'])
        self.assertTrue(c.peer_fresh(hub,1600))
        self.assertFalse(c.peer_fresh(hub,1601))
        self.assertIn('нет свежей',c.peer_event(hub,1601))
        self.assertIsNone(c.peer_event(hub,1602))
        c.accept_peer(hub,self.payload(1700),1700)
        self.assertIn('восстановлен',c.peer_event(hub,1700))
        self.assertIsNone(c.peer_event(hub,1701))

    def test_stale_malformed_or_full_queue(self):
        hub={}
        with self.assertRaises(ValueError): c.accept_peer(hub,self.payload(),1500)
        p=self.payload();p['snapshot']['measurements']['dns']='ok'
        with self.assertRaises(ValueError): c.accept_peer(hub,p,1000)
        hub={'pending':['x']*64}
        import hashlib
        p=self.payload(alert={'id':hashlib.sha256(b'y').hexdigest(),'text':'y'})
        self.assertEqual(c.accept_peer(hub,p,1000)['ack'],'')
        self.assertEqual(len(hub['pending']),64)

    def test_user_and_chat_authorization(self):
        msg={'message':{'chat':{'type':'private','id':123456},'from':{'id':123456,'is_bot':False},'date':1000,'text':'/vps1'}}
        self.assertEqual(c.command_for(msg,'123456',1000),'vps1')
        self.assertIsNone(c.command_for(msg,'123456',1700))
        msg['message']['from']['id']=123457
        self.assertIsNone(c.command_for(msg,'123456',1000))
        msg['message']['from']['id']=123456;msg['message']['chat']['type']='group'
        self.assertIsNone(c.command_for(msg,'123456',1000))
        msg['message']['chat']['type']='private';msg['message']['text']='/restart'
        self.assertIsNone(c.command_for(msg,'123456',1000))

    def test_gateway_no_telegram_even_with_old_credentials(self):
        data={'queue':['x'],'reference_period':900}
        with patch.object(a,'credentials',side_effect=AssertionError), patch.object(a,'deliver',side_effect=AssertionError), patch.object(a,'probe',side_effect=AssertionError):
            a.flush('gateway',data,1000);a.reference_tick('gateway',data,1000)
        with patch.object(a,'push_peer',return_value=(False,False)),patch.object(a,'save_state'):
            a.gateway_sync(data,300,1000,True)
        self.assertEqual(data['queue'],['x'])
        with patch.object(a,'push_peer',return_value=(True,True)),patch.object(a,'save_state'):
            a.gateway_sync(data,300,1300,True)
        self.assertEqual(data['queue'],[])
        self.assertEqual(a.agent_main(['gateway','reverse-hy2','300','legacy-send']),0)
        with self.assertRaises(ValueError): tg.api_request('1:'+'A'*32,'getUpdates',role='gateway')

    def test_one_bot_consumer_real_command_flow(self):
        import tempfile, time
        now=int(time.time())
        good={'update_id':5,'message':{'chat':{'type':'private','id':123456},'from':{'id':123456,'is_bot':False},'date':now,'text':'/vps1'}}
        bad={'update_id':4,'message':{'chat':{'type':'private','id':999999},'from':{'id':999999,'is_bot':False},'date':now,'text':'/status'}}
        calls=[]
        def api(token,method,*,role,body):
            self.assertEqual(role,'server');calls.append((method,body))
            if method=='getUpdates':
                if sum(x[0]=='getUpdates' for x in calls)>1:raise KeyboardInterrupt
                return 'ok',None,[bad,good]
            return 'ok',None,{}
        with tempfile.TemporaryDirectory() as d,patch.object(a,'ROOT',Path(d)),patch.object(a,'credentials',return_value=('123456:'+'A'*32,'123456')),patch.object(a,'api_request',side_effect=api),patch.object(a,'reference_tick'):
            with self.assertRaises(KeyboardInterrupt): a.hub_main(False,300)
            self.assertEqual(a.load_hub()['offset'],6)
        replies=[body for method,body in calls if method=='sendMessage']
        self.assertEqual(len(replies),2) # one keyboard welcome, one authorised report
        self.assertTrue(all(x['chat_id']=='123456' for x in replies))
        self.assertIn('VPS-1',replies[-1]['text'])
        self.assertIn('keyboard',json.loads(replies[-1]['reply_markup']))

    def test_reports_distinguish_telemetry_and_user_reachability(self):
        hub={};c.accept_peer(hub,self.payload(),1000)
        text=a.central_report('link',{'states':{},'last_tick':1000},hub,1000,300,True)
        self.assertIn('Обмен телеметрией: подтверждён',text)
        self.assertIn('watchdog',text)
        text=a.central_report('link',{},hub,1601,300,True)
        self.assertIn('нет свежей телеметрии',text)
        self.assertNotIn('подтверждён',text)
        self.assertNotIn('DNS',text)

if __name__=='__main__': unittest.main()
