import os,struct,sys,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch,Mock
import Rundenzeit as app

class IconTests(unittest.TestCase):
    def test_icon(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            icon=app.racing_icon(folder)
            data=icon.read_bytes()
            self.assertEqual(struct.unpack_from('<HHH',data),(0,1,4))
            self.assertEqual([data[6+16*i] for i in range(4)],[64,48,32,16])
            self.assertEqual(app.racing_icon(folder).read_bytes(),data)
    def test_desktop(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,SystemRoot=d),patch.object(subprocess,'CREATE_NO_WINDOW',0,create=True),patch.object(subprocess,'run') as invoke:
            folder=Path(d)
            script=folder/"Läufe & Tests"/'Rundenzeit.py'
            exe=folder/'python.exe'
            icon=app.racing_icon(folder)
            with self.assertRaises(FileNotFoundError): app.desktop_link(script,exe,icon)
            (folder/'pythonw.exe').touch()
            invoke.return_value=Mock(returncode=0)
            app.desktop_link(script,exe,icon)
            env=invoke.call_args.kwargs['env']
            self.assertEqual(env['RZ_ARGS'],'"'+str(script)+'"')
            self.assertEqual(env['RZ_EXE'],str(folder/'pythonw.exe'))
            self.assertNotIn(str(script),invoke.call_args.args[0][-1])
            invoke.return_value=Mock(returncode=2)
            with self.assertRaises(FileExistsError): app.desktop_link(script,exe,icon)
