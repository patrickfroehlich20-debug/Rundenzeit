import hashlib,json,unittest
from unittest.mock import patch
from pathlib import Path
import Rundenzeit as app

class Online(unittest.TestCase):
    def setUp(self):
        self.data=Path(app.__file__).read_bytes().replace(b"APP_VERSION='0.11'",b"APP_VERSION='0.12'")
        self.manifest=dict(version='0.12',commit='a'*40,sha256=hashlib.sha256(self.data).hexdigest())
    def test_new(self):
        with patch.object(app,'github_bytes',side_effect=[json.dumps(self.manifest),self.data]) as get:
            self.assertEqual(app.fetch_program(app.latest()),self.data)
            self.assertEqual(get.call_args.args[0],'a'*40+'/Rundenzeit.py')
    def test_old(self):
        for v in ['0.9','0.11']:
            with patch.object(app,'github_bytes',return_value=json.dumps(dict(self.manifest,version=v))):
                self.assertIsNone(app.latest())
    def test_corrupt(self):
        with patch.object(app,'github_bytes',return_value=self.data+b' '):
            with self.assertRaises(ValueError): app.fetch_program(self.manifest)
    def test_no_external_source(self):
        with patch.object(app,'github_bytes',return_value=json.dumps(dict(self.manifest,commit='https://example.org'))):
            with self.assertRaises(ValueError): app.latest()
    def test_version_mismatch(self):
        with patch.object(app,'github_bytes',return_value=self.data):
            with self.assertRaises(ValueError): app.fetch_program(dict(self.manifest,version='1.0'))

class ClickTests(unittest.TestCase):
    def exercise(self,manual=True,info=True,racing=False,error=False):
        from unittest.mock import Mock
        import threading
        a=app.App.__new__(app.App)
        a.busy=a.demo=a.paused=False
        a.root=Mock()
        a.available=a.run=a.waiting=None
        a.online=Mock()
        a.online.winfo_exists.return_value=True
        events=[]
        a.root.after.side_effect=lambda t,cb: events.append(cb)
        with patch.object(app,'latest',return_value={'version':'0.12'} if info else None) as check, \
             patch.object(app,'fetch_program',return_value=b'test') as fetch, \
             patch.object(app,'replace_program') as change,patch.object(app,'messagebox') as box, \
             patch.object(threading.Thread,'start',lambda t:t.run()):
            if error: check.side_effect=OSError('offline')
            a.check_online(manual)
            if racing:a.run=object()
            while events: events.pop(0)()
            self.assertFalse(a.busy)
            if error:box.showerror.assert_called_once()
            if not info and not error:box.showinfo.assert_called_once()
            if manual and info and not racing and not error:
                change.assert_called_once()
                self.assertTrue(a.restart_update)
                a.root.destroy.assert_called_once()
            else:
                change.assert_not_called()
            if not manual:fetch.assert_not_called()
    def test_one_click(self):self.exercise()
    def test_no_update(self):self.exercise(info=False)
    def test_error(self):self.exercise(error=True)
    def test_startup_checks_only(self):self.exercise(manual=False)
    def test_cancel_during_race(self):self.exercise(racing=True)
    def test_alternate_route(self):
        from unittest.mock import MagicMock
        response=MagicMock()
        response.__enter__.return_value=response
        response.status=200
        response.geturl.return_value='https://api.github.com/repos/'+app.REPOSITORY+'/contents/update.json?ref=main'
        response.read.return_value=b'{"version":"0.12"}'
        with patch('urllib.request.build_opener') as op:
            op.return_value.open.side_effect=[OSError('unreachable'),response]
            self.assertEqual(app.github_bytes('main/update.json',8192),response.read.return_value)
