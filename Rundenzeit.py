# -*- coding: utf-8 -*-
"""Rundenzeit 0.11 | Eigenständige Windows-Anwendung für Python ab 3.9."""
import sys, os, traceback
from pathlib import Path
from datetime import datetime

def log_step(text):
    line=datetime.now().strftime('%H:%M:%S  ')+str(text)
    if sys.stdout is not None:
        try: print(line,flush=True)
        except Exception: pass
    if __name__=='__main__':
        try:
            with LOG.open('a',encoding='utf-8') as stream:
                stream.write(line+'\n')
        except OSError: pass

def failed():
    error=traceback.format_exc()
    log_step(error)
    message=error.strip().splitlines()[-1]+'\n\nProtokoll: '+str(LOG)
    if os.name=='nt':
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,message,'Rundenzeit 0.11 - Startfehler',0x40010)
        except Exception: pass
    sys.exit(1)

if __name__=='__main__':
    LOG=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Rundenzeit'/'Start07.txt'
    try:
        LOG.parent.mkdir(parents=True,exist_ok=True)
        LOG.write_text('Rundenzeit 0.11    '+str(datetime.now())+'\n',encoding='utf-8')
    except OSError:
        LOG=Path(os.environ.get('TEMP','.'))/'Rundenzeit-Start07.txt'
    log_step('Python '+sys.version.split()[0])
try:
    if sys.version_info<(3,9): raise RuntimeError('Python ab Version 3.9 erforderlich')
    import ctypes, sqlite3, tkinter
    from tkinter import ttk, messagebox
    from dataclasses import dataclass
except Exception:
    if __name__=='__main__': failed()
    raise

import ctypes as c
import struct
import re
import sqlite3
import time
from dataclasses import dataclass

@dataclass(frozen=True)
class Frame:
    key: tuple
    session: int
    count: int
    ms: int
    live: bool
    moving: bool
    incidents: int = None

def integer(data, pos):
    return struct.unpack_from('<i', data, pos)[0]

def ac(g, s):
    def wide(start):
        return s[start:start+66].decode('utf-16-le','replace').split('\0')[0].strip()
    key = ('Assetto Corsa', wide(134), wide(524), wide(68))
    status = integer(g,4)
    if status not in (2,3) or not key[1] or not key[3]:
        return
    return Frame(key, integer(g,8), integer(g,132), integer(g,144),
                 status == 2, integer(g,160)==0 and integer(g,140)>1000)

class NotReady(Exception):
    pass

def vehicle(info,idx):
    def field(name,src=info):
        m=re.search(r'(?m)^[ \t-]*'+name+r':[ \t]*([^\r\n]*)',src)
        return m.group(1).strip().strip('"') if m else ''
    track=field('TrackName') or field('TrackDisplayName')
    if not track: raise NotReady('Strecke noch unbekannt')
    if idx is None or idx<0:
        local=field('DriverCarIdx')
        if not local.isdecimal(): raise NotReady('Fahrerplatz fehlt')
        idx=int(local)
    drivers=info.split('Drivers:',1)[-1]
    for block in re.split(r'(?m)^[ \t]*-[ \t]*CarIdx:[ \t]*',drivers)[1:]:
        if block.partition('\n')[0].strip().strip('"')==str(idx):
            car=field('CarPath',block) or field('CarScreenName',block)
            if car: return ('iRacing',track,field('TrackConfigName'),car)
    raise NotReady(f'Auto für Fahrerplatz {idx} noch unbekannt')

def ir(read,cache=None):
    if cache is None: cache={}
    h=read(0,112)
    if not integer(h,4)&1: raise NotReady('Sitzung noch nicht verbunden')
    version,length,start,n,table,buffers,size=struct.unpack_from('<7i',h,12)
    if not (0<n<5000 and 0<buffers<=4 and 0<size<2000000 and 0<length<8000000):
        raise NotReady('Sitzungsdaten werden geladen')
    tick,pos=max(struct.unpack_from('<ii',h,48+i*16) for i in range(buffers))
    signature=(integer(h,0),table,n,size)
    if cache.get('signature')!=signature or tick<cache.get('tick',-1):
        cache.clear()
        meta=read(table,n*144)
        fields={}
        for off in range(0,len(meta),144):
            name=meta[off+16:off+48].split(b'\0')[0].decode('ascii','ignore')
            if name in ('LapCompleted','LapLastLapTime','SessionNum','IsOnTrack','IsReplayPlaying',
                        'OnPitRoad','LapCurrentLapTime','PlayerCarIdx','IsReplaySession',
                        'PlayerCarMyIncidentCount','PlayerCarDriverIncidentCount','PlayerCarTeamIncidentCount'):
                typ,idx=struct.unpack_from('<ii',meta,off)
                if 0<=typ<6 and idx>=0: fields[name]=('<'+'c?iIfd'[typ],idx)
        for required in ('LapCompleted','LapLastLapTime','SessionNum','IsOnTrack'):
            if required not in fields: raise NotReady('Messwert fehlt: '+required)
        cache.update(signature=signature,fields=fields)
    cache['tick']=tick
    data=read(pos,size)
    v={name:struct.unpack_from(fmt,data,idx)[0] for name,(fmt,idx) in cache['fields'].items()}
    if v.get('IsReplaySession') or (v.get('IsReplayPlaying') and not v['IsOnTrack']):
        raise NotReady('Wiedergabe aktiv – ins Fahrzeug wechseln')
    key=(version,start,length,v.get('PlayerCarIdx'),v['SessionNum'])
    if cache.get('key')!=key:
        info=read(start,length).split(b'\x00',1)[0].decode('cp1252','replace')
        cache['vehicle']=vehicle(info,v.get('PlayerCarIdx'))
        cache['key']=key
    incidents=next((v[k] for k in ('PlayerCarMyIncidentCount','PlayerCarDriverIncidentCount',
                                    'PlayerCarTeamIncidentCount') if k in v and v[k]>=0),None)
    return Frame(cache['vehicle'],v['SessionNum'],v['LapCompleted'],round(v['LapLastLapTime']*1000),
                 bool(v['IsOnTrack']),bool(v['IsOnTrack']) and not v.get('OnPitRoad') and v.get('LapCurrentLapTime',0)>1,incidents)

class Mapping:
    def __init__(self,name):
        self.name=name
    def __enter__(self):
        k=c.WinDLL('kernel32',use_last_error=True)
        self.k=k
        ptr=c.c_void_p
        k.OpenFileMappingW.argtypes=[c.c_uint,c.c_int,c.c_wchar_p]
        k.OpenFileMappingW.restype=ptr
        k.MapViewOfFile.argtypes=[ptr,c.c_uint,c.c_uint,c.c_uint,c.c_size_t]
        k.MapViewOfFile.restype=ptr
        k.CloseHandle.argtypes=[ptr]
        k.UnmapViewOfFile.argtypes=[ptr]
        k.VirtualQuery.argtypes=[ptr,ptr,c.c_size_t]
        handle=k.OpenFileMappingW(4,0,self.name)
        if not handle:
            raise c.WinError(c.get_last_error())
        self.base=k.MapViewOfFile(handle,4,0,0,0)
        err=c.get_last_error()
        k.CloseHandle(handle)
        if not self.base:
            raise c.WinError(err)
        buf=c.create_string_buffer(64)
        self.size=0
        if k.VirtualQuery(self.base,buf,64):
            self.size=c.c_size_t.from_buffer(buf,24 if c.sizeof(ptr)==8 else 12).value
        return self.read
    def read(self,offset,size):
        if offset<0 or size<0 or offset+size>self.size:
            raise ValueError('Speicherbereich')
        return c.string_at(self.base+offset,size)
    def __exit__(self,*args):
        self.k.UnmapViewOfFile(self.base)

_ir_cache={}
diagnosis='Suche nach Spieldaten …'

def sample():
    global diagnosis
    try:
        with Mapping(r'Local\IRSDKMemMapFileName') as read:
            f=ir(read,_ir_cache)
            diagnosis='iRacing verbunden'
            return f
    except OSError as e:
        _ir_cache.clear()
        code=getattr(e,'winerror',None)
        diagnosis={2:'iRacing-Speicher nicht gefunden • irsdkEnableMem prüfen',
                   5:'iRacing verweigert Lesezugriff (Windows 5)'}.get(code,f'iRacing • Windows-Fehler {code}')
    except NotReady as e:
        diagnosis='iRacing erkannt • '+str(e)
        if 'verbunden' in str(e): _ir_cache.clear()
    except (ValueError,KeyError,IndexError,struct.error,OverflowError) as e:
        _ir_cache.clear()
        diagnosis='iRacing • Lesefehler '+str(e)[:90]
    try:
        with Mapping('acpmf_graphics') as g, Mapping('acpmf_static') as s:
            f=ac(g(0,164),s(0,590))
            diagnosis='Assetto Corsa verbunden' if f else 'Assetto Corsa • keine aktive Fahrt'
            return f
    except (OSError,ValueError,struct.error):
        return None

class Board:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS drivers (id TEXT PRIMARY KEY, name TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS runs (game TEXT, track TEXT, layout TEXT, car TEXT,
          name TEXT, best INTEGER, times TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
    def driver(self,name):
        name=' '.join(name.split())
        if not 1<=len(name)<=45:
            raise ValueError('Bitte 1 bis 45 Zeichen eingeben.')
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO drivers VALUES (?,?)',(name.casefold(),name))
        return self.db.execute('SELECT name FROM drivers WHERE id=?',(name.casefold(),)).fetchone()[0]
    def names(self):
        return [r[0] for r in self.db.execute('SELECT name FROM drivers ORDER BY id')]
    def keys(self):
        return list(self.db.execute('SELECT DISTINCT game,track,layout,car FROM runs ORDER BY 1,2,3,4'))
    def ranks(self,key):
        return list(self.db.execute('''SELECT name,min(best) FROM runs WHERE game=? AND track=?
          AND layout=? AND car=? AND best IS NOT NULL GROUP BY name ORDER BY min(best),name''',key))
    def attempts(self,key):
        rows=self.db.execute("""SELECT name,times,datetime(created,'localtime') FROM runs
            WHERE game=? AND track=? AND layout=? AND car=? ORDER BY rowid DESC""",key)
        return [(name,i,int(t) if t.isdecimal() else t,stamp) for name,times,stamp in rows
                for i,t in enumerate(times.split(','),1)]
    def history(self,key):
        return [r for r in self.attempts(key) if isinstance(r[2],int)]
    def save(self,key,name,laps,row=None):
        if not 1<=len(laps)<=5 or not all((isinstance(t,int) and 0<t<86400000)
            or t in ('Incident','Prüfung fehlt','Keine Zeit','Datenlücke') for t in laps):
            raise ValueError('Ungültige Zeit')
        vals=(min((v for v in laps if isinstance(v,int)),default=None),','.join(map(str,laps)))
        with self.db:
            if row is None:
                return self.db.execute('INSERT INTO runs(game,track,layout,car,name,best,times) VALUES(?,?,?,?,?,?,?)',
                                (*key,name,*vals)).lastrowid
            cursor=self.db.execute('UPDATE runs SET best=?,times=? WHERE rowid=? AND game=? AND track=? AND layout=? AND car=? AND name=?',
                                   (*vals,row,*key,name))
            if cursor.rowcount!=1: raise sqlite3.DatabaseError('Serie fehlt')
            return row

def choices(keys,game=None,car=None):
    if game is None: return sorted({k[0] for k in keys})
    if car is None: return sorted({k[3] for k in keys if k[0]==game})
    return sorted(k for k in keys if k[0]==game and k[3]==car)

class Run:
    def __init__(self,board,name,f):
        self.board,self.name,self.key,self.session=board,name,f.key,f.session
        self.count=max(0,f.count)
        self.attempts=[]
        self.row=None
        self.previous=f.ms
        self.skip=f.moving
        self.pending=None
        self.check=f.key[0] in ('iRacing','DEMO')
        self.counter=f.incidents
        self.flag='Prüfung fehlt' if self.check and f.incidents is None else ''
        self.note='Laufende Runde zählt nicht' if self.skip else 'Bereit für Runde 1'

    @property
    def laps(self):
        return [v for v in self.attempts if isinstance(v,int)]

    @property
    def used(self):
        return len(self.attempts)

    def finish(self,value):
        if self.used>=5: return
        attempts=self.attempts+[value]
        self.row=self.board.save(self.key,self.name,attempts,self.row)
        self.attempts=attempts
        self.pending=None
        if isinstance(value,str):
            self.note=f'Runde {self.used} • {value} • ohne Wertung'
        else:
            self.note='Runde gespeichert ✓'
        if self.used==5: self.note+='   ·   Serie beendet'

    def update(self,f):
        if self.used==5: return
        if f.key!=self.key or f.session!=self.session or max(0,f.count)<self.count:
            raise ValueError('Neue Sitzung erkannt. Bitte Fahrer erneut bestätigen.')
        if self.check:
            if f.incidents is None or self.counter is None or f.incidents<self.counter:
                self.flag=self.flag or 'Prüfung fehlt'
            elif f.incidents>self.counter:
                self.flag='Incident'
            self.counter=f.incidents

        if f.count>self.count:
            if self.pending is not None:
                self.finish('Keine Zeit')
                if self.used==5: return
            jump=f.count-self.count
            self.count=f.count
            reason=self.flag
            self.flag='Prüfung fehlt' if self.check and self.counter is None else ''
            if self.skip:
                self.skip=False
                jump-=1
                self.note='Übersprungen • nächste Runde zählt'
            if jump!=1:
                for _ in range(min(jump,5-self.used)):
                    self.finish('Datenlücke')
                self.previous=f.ms
                return
            if reason:
                self.finish(reason)
                self.previous=f.ms
                return
            self.pending=time.monotonic()
        if self.pending is None:
            self.previous=f.ms
            return
        delay=time.monotonic()-self.pending
        if not 0<f.ms<86400000:
            if delay<3: return
            if self.check: self.finish('Keine Zeit')
            else:
                self.note='Keine Zeit • bitte weiterfahren'
                self.pending=None
        elif f.ms==self.previous and delay<0.65:
            return
        else:
            self.finish(f.ms)
        self.previous=f.ms

def clock(ms):
    return f'{ms//60000}:{ms//1000%60:02d},{ms%1000:03d}' if ms else '–:––,–––'

import os,sys,sqlite3,time,ctypes
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox


BG='#10151f'
CARD='#202939'
INK='#f3f6fa'
DIM='#aab8ca'
GREEN='#51ebaf'
DEMO=('DEMO','Daytona','Road Course','Ford GT3')
startup=Path(os.environ.get('APPDATA','.'))/'Microsoft/Windows/Start Menu/Programs/Startup/Rundenzeit_local.cmd'

def desc(key):
    return '  ·  '.join(x.replace('_',' ') for x in key if x)

def label(parent,value='',size=10,color=INK,bold=False,**kw):
    w=tk.Label(parent,text=value,font=('Segoe UI',size,'bold' if bold else 'normal'),fg=color,bg=BG,anchor='w',**kw)
    w.pack(fill='x',pady=2)
    return w

def button(parent,txt,fn,primary=False):
    w=tk.Button(parent,text=txt,command=fn,bg=GREEN if primary else CARD,fg=BG if primary else INK,
                activebackground='#98f5d1',activeforeground=BG,bd=0,pady=6,padx=10,
                font=('Segoe UI',10,'bold'),cursor='hand2')
    w.pack(fill='x',pady=3)
    return w

APP_VERSION='0.11'
UPDATE_FORMAT='Rundenzeit-Windows-1'

REPOSITORY='patrickfroehlich20-debug/Rundenzeit'
RAW_ROOT='https://raw.githubusercontent.com/'+REPOSITORY+'/'

def github_bytes(resource,limit):
    import urllib.request
    ref,filename=resource.split('/',1)
    if resource!='main/update.json' and not (re.fullmatch('[a-f0-9]{40}',ref) and filename=='Rundenzeit.py'):
        raise ValueError('Unbekannte Updatedatei')
    api='https://api.github.com/repos/'+REPOSITORY+'/contents/'+filename+'?ref='+ref
    raw=RAW_ROOT+resource
    if ref=='main':
        raw+='?check='+str(time.time_ns())
    class DirectOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    errors=[]
    for url in (raw,api):
        try:
            headers={'User-Agent':'Rundenzeit/'+APP_VERSION,'Cache-Control':'no-cache'}
            if url==api: headers['Accept']='application/vnd.github.raw+json'
            req=urllib.request.Request(url,headers=headers)
            with urllib.request.build_opener(DirectOnly()).open(req,timeout=7) as response:
                if response.status!=200 or response.geturl()!=url:
                    raise ValueError('Unerwartete GitHub-Antwort')
                data=response.read(limit+1)
            if not data or len(data)>limit: raise ValueError('Ungültige Dateigröße')
            if filename=='update.json':
                import json
                parsed=json.loads(data)
                if not isinstance(parsed,dict) or 'version' not in parsed:
                    raise ValueError('Versionsdatei fehlt')
            elif data.lstrip().startswith(b'<'):
                raise ValueError('Webseite statt Programmdatei empfangen')
            return data
        except (OSError,ValueError) as exc:
            errors.append(('GitHub API' if url==api else 'GitHub Raw')+' – '+str(exc)[:155])
    raise OSError('\n'.join(errors))

def latest():
    import json
    manifest=json.loads(github_bytes('main/update.json',8192))
    if not isinstance(manifest,dict): raise ValueError('Versionsdatei fehlt')
    for key,pattern in [('version',r'[0-9]{1,4}\.[0-9]{1,4}'),('commit','[a-f0-9]{40}'),('sha256','[a-f0-9]{64}')]:
        if not isinstance(manifest.get(key),str) or not re.fullmatch(pattern,manifest[key]):
            raise ValueError('Fehler in der Versionsdatei')
    if tuple(map(int,manifest['version'].split('.')))>tuple(map(int,APP_VERSION.split('.'))):
        return manifest

def fetch_program(info):
    import hashlib
    data=github_bytes(info['commit']+'/Rundenzeit.py',2_000_000)
    if hashlib.sha256(data).hexdigest()!=info['sha256']:
        raise ValueError('Prüfsumme stimmt nicht überein')
    version,_=validate_program(data)
    if version!=info['version']: raise ValueError('Versionsnummer stimmt nicht überein')
    return data

def read_update(path):
    import ast,zipfile
    with zipfile.ZipFile(path) as archive:
        files=[f for f in archive.infolist() if f.filename.split('/')[-1]=='Rundenzeit.py']
        if len(files)!=1 or not 1000<=files[0].file_size<=2_000_000:
            raise ValueError('Die ZIP muss genau eine passende Rundenzeit.py enthalten.')
        data=archive.read(files[0])
    return validate_program(data)

def validate_program(data):
    import ast
    tree=ast.parse(data,filename='Rundenzeit.py')
    compile(tree,'Rundenzeit.py','exec')
    settings={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant):
            for var in node.targets:
                if isinstance(var,ast.Name):
                    settings[var.id]=node.value.value
    version=settings.get('APP_VERSION')
    if (settings.get('UPDATE_FORMAT')!=UPDATE_FORMAT or not isinstance(version,str)
        or not re.fullmatch(r'[0-9]{1,4}\.[0-9]{1,4}',version)
        or not any(isinstance(n,ast.ClassDef) and n.name=='App' for n in tree.body)):
        raise ValueError('Dieses Paket passt nicht zu Rundenzeit.')
    if tuple(map(int,version.split('.')))<=tuple(map(int,APP_VERSION.split('.'))):
        raise ValueError('Version '+version+' ist bereits installiert oder älter.')
    return version,data

def replace_program(target,data):
    import tempfile
    def write(path,content):
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as tmp:
            name=Path(tmp.name)
            try:
                tmp.write(content)
                tmp.flush()
                os.fsync(tmp.fileno())
            except Exception:
                tmp.close()
                name.unlink(missing_ok=True)
                raise
        try: os.replace(name,path)
        finally: name.unlink(missing_ok=True)
    write(target.with_suffix('.py.bak'),target.read_bytes())
    write(target,data)

def tab_look(active,scale):
    return dict(font=('Segoe UI',13,'bold') if active else ('Segoe UI',10,'normal'),
                bg=GREEN if active else CARD,fg=BG if active else DIM,
                activebackground=GREEN if active else '#30425a',
                activeforeground=BG if active else INK,
                padx=round((22 if active else 13)*scale),
                pady=round((10 if active else 5)*scale))

def switch_tab(index,buttons,panels,scale):
    for i,(button,panel) in enumerate(zip(buttons,panels)):
        button.configure(**tab_look(i==index,scale))
        if i==index: panel.grid(row=0,column=0,sticky='nsew')
        else: panel.grid_remove()

ICON_DATA=b'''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
'''

def racing_icon(folder):
    import base64,gzip
    data=gzip.decompress(base64.b64decode(ICON_DATA))
    icon=folder/'Rundenzeit-Racing.ico'
    if not icon.is_file() or icon.read_bytes()!=data:
        icon.write_bytes(data)
    return icon

def desktop_link(script,interpreter,icon):
    import subprocess
    pythonw=interpreter.with_name('pythonw.exe')
    if not pythonw.is_file():
        raise FileNotFoundError('pythonw.exe fehlt neben Python. Bitte die Python-Installation prüfen.')
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    args='"'+str(script)+'"'
    env=dict(os.environ,RZ_EXE=str(pythonw),RZ_ARGS=args,RZ_FOLDER=str(script.parent),RZ_ICON=str(icon))
    # Pass paths as data, including spaces, apostrophes and German umlauts.
    command="""
$ErrorActionPreference='Stop'
$ws=New-Object -ComObject WScript.Shell
$desktop=$ws.SpecialFolders.Item('Desktop')
if (-not $desktop) { exit 3 }
$link=Join-Path $desktop 'Rundenzeit.lnk'
$marker='Rundenzeit Racing Desktop'
if (Test-Path -LiteralPath $link) {
    $old=$ws.CreateShortcut($link)
    if ($old.Description -ne $marker) { exit 2 }
}
$sc=$ws.CreateShortcut($link)
$sc.TargetPath=$env:RZ_EXE
$sc.Arguments=$env:RZ_ARGS
$sc.WorkingDirectory=$env:RZ_FOLDER
$sc.IconLocation=$env:RZ_ICON+',0'
$sc.Description=$marker
$sc.WindowStyle=1
$sc.Save()
if (-not (Test-Path -LiteralPath $link)) { exit 4 }
"""
    result=subprocess.run([str(ps),'-NoLogo','-NoProfile','-NonInteractive','-Command',command],
                          env=env,creationflags=subprocess.CREATE_NO_WINDOW,
                          capture_output=True,timeout=15)
    if result.returncode==2:
        raise FileExistsError('Es gibt bereits eine andere Verknüpfung namens Rundenzeit. Bitte zuerst umbenennen.')
    if result.returncode:
        raise OSError('Windows konnte die Verknüpfung nicht erstellen. Bitte Desktop-Zugriff prüfen. Fehler '+str(result.returncode))

class App:
    def __init__(self,root,path):
        self.root=root
        self.diagnostic=self.paused="--diagnose" in sys.argv
        self.real=Board(path)
        self.board=self.real
        self.demo=False
        self.frame=self.run=self.waiting=None
        self.last=time.monotonic()
        self.bar=None
        self.busy=False
        self.available=None
        self.update_text='Update suchen und installieren'
        root.title('Rundenzeit 0.11')
        self.icon_folder=Path(path).parent
        if os.name=='nt':
            try:
                root.iconbitmap(default=str(racing_icon(self.icon_folder)))
            except (OSError,tk.TclError) as exc:
                log_step('Symbol: '+str(exc))
        root.configure(bg=BG)
        root.attributes('-topmost',True)
        root.resizable(False,False)
        root.geometry('+35+55')
        self.box=tk.Frame(root,bg=BG,padx=16,pady=10)
        self.box.pack(fill='both',expand=True)
        self.select()
        root.after(650,self.poll)
        if os.name=="nt": root.after(1200,self.check_online,False)
        if os.name=='nt': root.after(400,self.watch)
        if '--leise' in sys.argv: root.withdraw()

    def watch(self):
        # Only check for game launch while hidden after Windows sign-in.
        if self.root.state()!='withdrawn': return
        from ctypes import wintypes as w
        class Entry(ctypes.Structure):
            _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),
                      ('heap',ctypes.c_size_t),('module',w.DWORD),('threads',w.DWORD),
                      ('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),
                      ('exe',w.WCHAR*260)]
        k=ctypes.WinDLL('kernel32')
        k.CreateToolhelp32Snapshot.restype=w.HANDLE
        snap=k.CreateToolhelp32Snapshot(2,0)
        if snap not in (None,ctypes.c_void_p(-1).value):
            handle=w.HANDLE(snap)
            try:
                entry=Entry()
                entry.size=ctypes.sizeof(entry)
                ok=k.Process32FirstW(handle,ctypes.byref(entry))
                while ok:
                    exe=entry.exe.lower()
                    if exe.startswith('iracingsim') or exe in ('acs.exe','acs_x86.exe','assettocorsa.exe','iracingui.exe','iracingui64.exe'):
                        self.show()
                        return
                    ok=k.Process32NextW(handle,ctypes.byref(entry))
            finally:
                k.CloseHandle(handle)
        self.root.after(3500,self.watch)

    def show(self):
        self.root.deiconify()
        self.root.lift()

    def restore(self):
        # A manual launch should reveal the controls, never reset a run.
        self.root.update_idletasks()
        width=self.root.winfo_reqwidth()
        x=max(0,(self.root.winfo_screenwidth()-width)//2)
        self.root.geometry(f'+{x}+{18 if self.bar is not None else 55}')
        self.root.attributes('-topmost',True)
        self.show()
        if self.bar is not None and not self.box.winfo_manager():
            self.toggle_menu()
        self.root.update_idletasks()
        if os.name=='nt':
            user=ctypes.windll.user32
            user.GetAncestor.restype=ctypes.c_void_p
            hwnd=user.GetAncestor(ctypes.c_void_p(self.root.winfo_id()),2)
            if hwnd: user.SetForegroundWindow(ctypes.c_void_p(hwnd))
        if self.diagnostic: print('Fenster eingeblendet. Spieldaten zunächst pausiert.')

    def enable_data(self):
        self.paused=False
        self.enable_button.destroy()
        self.status.config(text='Suche nach Spieldaten …')
        print('Spieldaten aktiviert.')

    def clear(self):
        for w in self.box.winfo_children(): w.destroy()
        label(self.box,'RUNDENZEIT    /    '+('DEMO' if self.demo else 'BEST OF 5'),10,GREEN,True,width=40)
        self.status=label(self.box,'',9,DIM,wraplength=310,justify='left')
        self.status.config(text=self.connection())
        if self.paused and not self.demo:
            self.enable_button=button(self.box,'Spieldaten verbinden',self.enable_data,True)

    def connection(self):
        if getattr(self,'paused',False) and not self.demo: return 'Diagnose • Spieldaten pausiert'
        if not self.frame: return diagnosis
        return desc(self.frame.key)+('' if self.frame.live else '  •  Pause / Garage')

    def select(self,msg=''):
        self.close_bar()
        self.run=self.waiting=None
        self.clear()
        label(self.box,'Wer fährt?',20,INK,True)
        label(self.box,'Fahrer auswählen oder neuen Namen eingeben',10,DIM)
        field=ttk.Combobox(self.box,values=self.board.names(),font=('Segoe UI',12),width=30)
        field.pack(fill='x',pady=7)
        field.focus_set()
        def confirm(*_):
            try: self.waiting=self.board.driver(field.get())
            except (ValueError,sqlite3.Error) as e:
                messagebox.showwarning('Fahrer',str(e),parent=self.root)
                return
            self.start()
        field.bind('<Return>',confirm)
        button(self.box,'Bestätigen • Overlay 01 aktivieren',confirm,True)
        if not self.demo:
            def preview():
                name=' '.join(field.get().split()) or 'Demo-Fahrer'
                self.toggle()
                self.waiting=self.board.driver(name[:45])
                self.start()
            button(self.box,'Overlay 01 testen • ohne Spiel',preview)
        label(self.box,'Leiste anklicken für das Menü • Ziehen zum Verschieben',9,DIM,wraplength=310)
        button(self.box,'Rangliste',self.ranking)
        button(self.box,'Demo verlassen' if self.demo else 'Demo ausprobieren',self.toggle)
        if os.name=='nt' and not self.demo:
            button(self.box,'Desktop-Symbol erstellen',self.add_shortcut)
            self.online=button(self.box,self.update_text,self.check_online)
            self.update_control()
            button(self.box,'ZIP installieren   ·   v'+APP_VERSION,self.install_update)
            self.auto=tk.BooleanVar(value=startup.exists())
            tk.Checkbutton(self.box,text='Mit Windows starten',variable=self.auto,command=self.autostart,
                           bg=BG,fg=DIM,selectcolor=CARD,activebackground=BG,activeforeground=INK).pack(anchor='w')
        if msg: label(self.box,msg,9,'#ffcb78',wraplength=300,justify='left')

    def add_shortcut(self):
        try:
            desktop_link(Path(__file__).resolve(),Path(sys.executable),racing_icon(self.icon_folder))
        except Exception as exc:
            messagebox.showerror('Desktop-Symbol',str(exc),parent=self.root)
            return
        messagebox.showinfo('Rundenzeit','Die Verknüpfung „Rundenzeit“ liegt auf deinem Desktop. '
            'Bitte den Programmordner an seinem jetzigen Ort lassen.',parent=self.root)

    def update_control(self):
        widget=getattr(self,'online',None)
        if widget is None or not widget.winfo_exists(): return
        text=self.update_text
        if self.available and not self.busy:
            text='Jetzt auf '+self.available['version']+' aktualisieren'
        widget.configure(text=text,state='disabled' if self.busy else 'normal',
                         bg=GREEN if self.available else CARD,fg=BG if self.available else INK)

    def check_online(self,install=True):
        import threading,queue
        if self.busy or self.demo or self.paused: return
        self.installing=install
        self.busy=True
        self.update_text='Prüfe GitHub …'
        self.update_control()
        control=getattr(self,'online',None)
        results=queue.Queue()
        def work():
            try:
                info=latest()
                data=None
                if install and info:
                    results.put(('progress',info,None))
                    data=fetch_program(info)
                results.put(('done',info,data))
            except Exception as exc:
                results.put(('error',str(exc),None))
        def complete():
            if results.empty():
                self.root.after(150,complete)
                return
            state,info,data=results.get()
            if state=='progress':
                self.update_text='Lade und prüfe Version '+info['version']+' …'
                self.update_control()
                self.root.after(100,complete)
                return
            self.busy=False
            self.available=None
            self.update_text='Update suchen und installieren'
            safe=(control is not None and control is getattr(self,'online',None)
                  and control.winfo_exists() and not self.run and not self.waiting and not self.demo)
            if state=='error':
                self.update_text='Fehler · Update erneut versuchen'
                log_step('GitHub: '+info)
                if install and safe:
                    messagebox.showerror('Update nicht installiert',info+'\n\nAlternativ „ZIP installieren“ verwenden.',parent=self.root)
            elif info:
                self.available=info
                if install and safe:
                    try:
                        replace_program(Path(__file__).resolve(),data)
                    except OSError as exc:
                        messagebox.showerror('Update nicht installiert',str(exc),parent=self.root)
                    else:
                        log_step('Update auf '+info['version']+' installiert')
                        self.restart_update=True
                        self.root.destroy()
                        return
            else:
                self.update_text='v'+APP_VERSION+' aktuell · Update suchen und installieren'
                if install and safe:
                    messagebox.showinfo('Rundenzeit','Du verwendest die aktuelle Version '+APP_VERSION+'.',parent=self.root)
            self.update_control()
        threading.Thread(target=work,daemon=True).start()
        self.root.after(150,complete)

    def install_update(self):
        if getattr(self,"busy",False) is True and self.installing: return
        from tkinter import filedialog
        downloads=Path.home()/'Downloads'
        path=filedialog.askopenfilename(parent=self.root,title='Rundenzeit-Update auswählen',
              initialdir=str(downloads if downloads.is_dir() else Path.home()),
              filetypes=[('Rundenzeit-Update','*.zip')])
        if not path: return
        try:
            version,data=read_update(path)
            if not messagebox.askyesno('Update installieren',
                f'Rundenzeit {APP_VERSION} → {version}\n{Path(path).name}\n\n'
                'Die App sichert die bisherige Programmdatei und startet neu. '
                'Nur eine ZIP aus vertrauenswürdiger Quelle verwenden. '
                'Das Paket ist nicht signiert.\n\nJetzt installieren?',parent=self.root):
                return
            replace_program(Path(__file__).resolve(),data)
        except Exception as exc:
            messagebox.showerror('Update nicht installiert',str(exc),parent=self.root)
            return
        self.restart_update=True
        self.root.destroy()

    def autostart(self):
        try:
            if self.auto.get():
                startup.parent.mkdir(parents=True,exist_ok=True)
                exe=Path(sys.executable).with_name('pythonw.exe')
                line='@echo off\r\nchcp 65001 >nul\r\nstart "" "'+str(exe)+'" "'+str(Path(__file__).resolve())+'" --leise\r\n'
                with startup.open('xb') as f: f.write(line.replace('%','%%').encode())
            else: startup.unlink()
        except OSError as e:
            self.auto.set(startup.exists())
            messagebox.showerror('Autostart',str(e),parent=self.root)

    def toggle(self):
        if getattr(self,'rankwin',None) and self.rankwin.winfo_exists(): self.rankwin.destroy()
        if self.demo: self.board.db.close()
        self.demo=not self.demo
        self.frame=Frame(DEMO,0,0,0,True,False,0) if self.demo else None
        self.board=Board(':memory:') if self.demo else self.real
        if self.demo:
            self.board.save(('DEMO','Daytona','Road Course','BMW GT3'),'Beispiel A',[105321])
            self.board.save(('DEMO','Spielberg','GP','Ford GT3'),'Beispiel B',[92230,90982])
        self.select()

    def close_bar(self):
        if getattr(self,'bar',None) is None: return
        self.root.withdraw()
        self.bar.destroy()
        self.bar=None
        if os.name=='nt': self.root.attributes('-transparentcolor','')
        self.root.overrideredirect(False)
        self.root.configure(bg=BG)
        self.root.geometry('+35+55')
        self.root.deiconify()
        self.box.pack(fill='both',expand=True)

    def toggle_menu(self,*_):
        if self.box.winfo_manager():
            self.box.pack_forget()
        else:
            self.box.pack(fill='x')
            self.root.lift()

    def move_start(self,e):
        self.drag=(e.x_root,e.y_root,self.root.winfo_x(),self.root.winfo_y())
        self.moved=False

    def move_bar(self,e):
        x,y,left,top=self.drag
        dx,dy=e.x_root-x,e.y_root-y
        if abs(dx)+abs(dy)>4: self.moved=True
        if self.moved:
            self.root.geometry(f'+{max(0,left+dx)}+{max(0,top+dy)}')

    def make_bar(self):
        self.box.pack_forget()
        self.root.withdraw()
        key='#ff00fe'
        self.root.overrideredirect(True)
        if os.name=='nt':
            self.root.attributes('-transparentcolor',key)
        else: key=BG
        scale=max(1,self.root.winfo_fpixels('1i')/96)
        w,h=round(528*scale),round(49*scale)
        self.root.geometry(f'+{max(0,(self.root.winfo_screenwidth()-w)//2)}+18')
        c=self.bar=tk.Canvas(self.root,width=w,height=h,highlightthickness=0,bd=0,bg=key,cursor='hand2')
        c.pack(side='top')
        def pts(*coords): return [round(a*scale) for a in coords]
        c.create_polygon(*pts(1,47,18,1,527,1,510,47),fill='#090c0f',outline='#49545b')
        for start in (24,464):
            for x in range(start,start+30,10):
                c.create_polygon(*pts(x,33,x+8,15,x+15,15,x+7,33),fill=GREEN)
        for x in (275,345):
            c.create_line(*pts(x,13,x,36),fill='#7f898e',width=scale)
        from tkinter.font import Font
        self.font=Font(family='Segoe UI',size=-round(19*scale),weight='bold')
        name=self.run.name if self.run else self.waiting
        if self.demo: name='DEMO · '+name
        if self.font.measure(name)>196*scale:
            while name and self.font.measure(name+'…')>196*scale: name=name[:-1]
            name+='…'
        for x,tag,value in ((170,'name',name),(310,'count','0/5'),(403,'best','–:––,–––')):
            c.create_text(*pts(x,24),text=value,font=self.font,fill=INK,tags=tag)
        c.bind('<ButtonPress-1>',self.move_start)
        c.bind('<B1-Motion>',self.move_bar)
        c.bind('<ButtonRelease-1>',lambda e: None if self.moved else self.toggle_menu())
        c.bind('<Button-3>',self.toggle_menu)
        self.root.update_idletasks()
        self.root.deiconify()
        self.root.attributes('-topmost',True)
        self.root.lift()
        self.drawn=None
        if self.run: self.refresh()
        else: self.bar.itemconfigure('count',fill='#ffc966')

    def start(self):
        self.close_bar()
        self.clear()
        name=self.waiting
        label(self.box,name,14,INK,True,wraplength=430)
        self.run=None
        if self.frame:
            self.run=Run(self.board,name,self.frame)
            self.waiting=None
        self.detail=label(self.box,'Letzte Runde    –:––,–––',10,DIM)
        self.note=label(self.box,'Fahrer bestätigt • Warte auf Messwerte',10)
        if self.demo:
            button(self.box,'Testrunde fahren',self.simulate,True)
            button(self.box,'Testrunde mit Incident',lambda: self.simulate(True))
        button(self.box,'Rangliste',self.ranking,not self.demo)
        button(self.box,'Nutzer wechseln',self.change)
        if self.demo: button(self.box,'Demo verlassen',self.toggle)
        button(self.box,'Neue Serie',self.restart)
        button(self.box,'Menü schließen',self.toggle_menu)
        button(self.box,'Rundenzeit beenden',self.root.destroy)
        self.make_bar()
        if self.demo or not self.frame: self.toggle_menu()

    def connect(self,f):
        self.run=Run(self.board,self.waiting,f)
        self.waiting=None
        if self.box.winfo_manager(): self.toggle_menu()

    def restart(self):
        if self.run: self.waiting=self.run.name
        self.start()

    def change(self):
        self.select('Bereits gespeicherte Runden bleiben in der Rangliste.')

    def simulate(self,incident=False):
        if self.run.pending is None and self.run.used<5:
            n=self.frame.count+1
            self.frame=Frame(DEMO,0,n,[92120,91750,90988,91355,92013,89420,93002][(n-1)%7],True,False,self.frame.incidents+int(incident))
            self.record(self.frame)

    def record(self,f):
        done=self.run.used==5
        self.run.update(f)
        self.refresh()
        if not done and self.run.used==5:
            self.ranking()

    def refresh(self):
        laps=self.run.laps
        state=(tuple(self.run.attempts),self.run.flag,self.run.note,bool(self.frame))
        if self.drawn==state: return
        self.drawn=state
        invalid=self.run.flag or (self.run.used and isinstance(self.run.attempts[-1],str))
        color='#ffc966' if not self.frame else '#ff737b' if invalid else INK
        self.bar.itemconfigure('count',text=f'{self.run.used}/5',fill=color)
        self.bar.itemconfigure('best',text=clock(min(laps,default=0)))
        self.detail.config(text=f'{len(laps)} gültig   •   Letzte gültige Runde   '+clock(laps[-1] if laps else 0))
        self.note.config(text=('Aktuelle Runde • '+self.run.flag if self.run.flag else self.run.note),
                         fg='#ff929a' if invalid else GREEN)

    def ranking(self):
        board=self.board
        keys=board.keys()
        active=self.frame.key if self.frame else self.run.key if self.run else None
        if active and active not in keys: keys.append(active)
        if not keys:
            messagebox.showinfo('Rangliste','Noch keine Runden gespeichert.',parent=self.root)
            return
        if getattr(self,'rankwin',None) and self.rankwin.winfo_exists():
            self.rankwin.destroy()
        win=self.rankwin=tk.Toplevel(self.root,bg=BG,padx=16,pady=14)
        win.title('Rundenzeit • Rangliste')
        win.attributes('-topmost',True)
        style=ttk.Style(win)
        if style.theme_use()!='clam': style.theme_use('clam')
        scale=max(1,win.winfo_fpixels('1i')/96)
        style.configure('Race.Treeview',background=BG,fieldbackground=BG,foreground=INK,
                        borderwidth=0,rowheight=round(34*scale),font=('Segoe UI',10))
        style.map('Race.Treeview',background=[('selected','#28455a')],foreground=[('selected',INK)])
        style.configure('Race.Treeview.Heading',font=('Segoe UI',9,'bold'),padding=7,
                        foreground=DIM,background='#223043',borderwidth=0,relief='flat')
        style.map('Race.Treeview.Heading',background=[('active','#28384b')])
        style.configure('Race.TCombobox',arrowcolor=GREEN,background=CARD,bordercolor=CARD,
                        darkcolor=CARD,lightcolor=CARD,padding=5)
        style.map('Race.TCombobox',fieldbackground=[('readonly',CARD)],foreground=[('readonly',INK)],
                  selectbackground=[('readonly',CARD)],selectforeground=[('readonly',INK)])
        style.configure('Race.Vertical.TScrollbar',troughcolor=BG,background=CARD,arrowcolor=DIM,borderwidth=0)
        label(win,'///   RUNDENZEIT     /     '+('DEMO' if self.demo else 'BEST OF 5'),9,GREEN,True)
        label(win,'Rangliste',20,INK,True)
        filters=tk.Frame(win,bg=BG)
        filters.pack(fill='x',pady=(0,12))
        def picker(title,col,width):
            filters.columnconfigure(col,weight=1)
            tk.Label(filters,text=title,bg=BG,fg=DIM,font=('Segoe UI',9,'bold')).grid(row=0,column=col,sticky='w')
            w=ttk.Combobox(filters,state='readonly',style='Race.TCombobox',width=width,font=('Segoe UI',10))
            w.grid(row=1,column=col,sticky='ew',padx=(0,6 if col!=2 else 0))
            return w
        game=picker('SPIEL',0,15)
        car=picker('AUTO',1,22)
        track=picker('STRECKE  /  LAYOUT',2,27)
        banner=tk.Frame(win,bg='#113537',padx=15,pady=8,highlightthickness=1,highlightbackground='#225e54')
        banner.pack(fill='x')
        tk.Label(banner,text='01   /   BESTZEIT',bg='#113537',fg=GREEN,font=('Segoe UI',9,'bold')).grid(row=0,column=0,sticky='w')
        leader=tk.Label(banner,bg='#113537',fg=INK,font=('Segoe UI',14,'bold'),anchor='w')
        leader.grid(row=1,column=0,sticky='w')
        fastest=tk.Label(banner,bg='#113537',fg=GREEN,font=('Consolas',22,'bold'))
        fastest.grid(row=0,column=1,rowspan=2,sticky='e')
        banner.columnconfigure(0,weight=1)
        strip=tk.Frame(win,bg=BG)
        strip.pack(fill='x',pady=(12,0))
        tk.Frame(win,bg=GREEN,height=max(2,round(2*scale))).pack(fill='x')
        tabs=tk.Frame(win,bg=BG)
        tabs.pack(fill='both',expand=True,pady=(0,5))
        tabs.columnconfigure(0,weight=1)
        tabs.rowconfigure(0,weight=1)
        buttons,panels=[],[]
        def choose(index):
            switch_tab(index,buttons,panels,scale)
        def table(title,columns,widths):
            index=len(buttons)
            tab=tk.Button(strip,text=title,bd=0,highlightthickness=0,relief='flat',
                          cursor='hand2',command=lambda:choose(index))
            tab.pack(side='left',anchor='s',padx=(0,5))
            tab.bind('<Return>',lambda e:choose(index))
            buttons.append(tab)
            panel=tk.Frame(tabs,bg=BG)
            panels.append(panel)
            tree=ttk.Treeview(panel,columns=columns,show='headings',height=7,style='Race.Treeview')
            for col,width in zip(columns,widths):
                align='center' if col in ('Platz','Runde') else 'w' if col=='Fahrer' else 'e'
                tree.heading(col,text=col.upper(),anchor=align)
                tree.column(col,width=round(width*scale),anchor=align)
            scroll=ttk.Scrollbar(panel,command=tree.yview,style='Race.Vertical.TScrollbar')
            scroll.pack(side='right',fill='y')
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(fill='both',expand=True)
            tree.tag_configure('top',background='#163e3c',foreground=GREEN,font=('Segoe UI',10,'bold'))
            tree.tag_configure('odd',background='#182131')
            tree.tag_configure('even',background='#101925')
            return tree
        best=table('Bestzeiten',('Platz','Fahrer','Bestzeit','Abstand'),(68,244,140,130))
        alltimes=table('Alle Runden',('Fahrer','Runde','Zeit','Serienstart'),(162,68,146,182))
        choose(0)
        note=label(win,'',10,DIM)
        group=[]
        last=[None]
        def draw(*_):
            if track.current()<0: return
            key=group[track.current()]
            last[0]=(key,board.db.total_changes)
            ranks=board.ranks(key)
            rows=board.history(key)
            name,ms=ranks[0] if ranks else ('Keine gültige Zeit',0)
            leader.config(text=name if len(name)<=30 else name[:29]+'…')
            fastest.config(text=clock(ms))
            for tree in (best,alltimes): tree.delete(*tree.get_children())
            for i,(name,ms) in enumerate(ranks,1):
                diff=ms-ranks[0][1]
                gap='—' if not diff else f'+{diff//1000},{diff%1000:03d} s'
                tag='top' if not diff else 'odd' if i%2 else 'even'
                best.insert('','end',values=(f'{i:02d}',name,clock(ms),gap),tags=(tag,))
            for j,(name,i,ms,stamp) in enumerate(rows):
                tag='odd' if j%2 else 'even'
                alltimes.insert('','end',values=(name,i,clock(ms),stamp),tags=(tag,))
            count='1 gewertete Runde' if len(rows)==1 else f'{len(rows)} gewertete Runden'
            note.config(text=f'{len(ranks)} Fahrer mit Zeit     /     {count}')
        def tracks(*_):
            group[:]=choices(keys,game.get(),cars[car.current()])
            track.configure(values=[desc(k[1:3]) for k in group])
            track.current(group.index(active) if active in group else 0)
            draw()
        cars=[]
        def autos(*_):
            cars[:]=choices(keys,game.get())
            car.configure(values=[v.replace('_',' ') for v in cars])
            car.current(cars.index(active[3]) if active and active[3] in cars else 0)
            tracks()
        games=choices(keys)
        game.configure(values=games)
        game.current(games.index(active[0]) if active else 0)
        game.bind('<<ComboboxSelected>>',autos)
        car.bind('<<ComboboxSelected>>',tracks)
        track.bind('<<ComboboxSelected>>',draw)
        autos()
        def sync():
            if last[0] and last[0][1]!=board.db.total_changes: draw()
            win.after(600,sync)
        sync()
        button(win,'Schließen',win.destroy)

    def poll(self):
        try:
            if not self.demo and getattr(self,'paused',False): return
            f=self.frame if self.demo else sample()
            if f:
                self.last=time.monotonic()
                if not self.frame: self.show()
                self.frame=f
                if self.waiting: self.connect(f)
                if self.run: self.record(f)
            elif self.frame and time.monotonic()-self.last>3:
                self.frame=None
                if self.run: self.refresh()
            status=self.connection()
            if status!=self.status.cget('text'):
                self.status.config(text=status)
                if getattr(self,'diagnostic',False): print(status)
        except ValueError as e: self.select(str(e))
        except sqlite3.Error as e: self.select('Speicherfehler: '+str(e))
        finally: self.root.after(250 if self.frame else 750,self.poll)

def single_instance(k,user):
    ptr=ctypes.c_void_p
    k.CreateMutexW.argtypes=[ptr,ctypes.c_int,ctypes.c_wchar_p]
    k.CreateMutexW.restype=ptr
    k.CreateEventW.argtypes=[ptr,ctypes.c_int,ctypes.c_int,ctypes.c_wchar_p]
    k.CreateEventW.restype=ptr
    k.SetEvent.argtypes=[ptr]
    k.WaitForSingleObject.argtypes=[ptr,ctypes.c_uint]
    ctypes.set_last_error(0)
    mutex=k.CreateMutexW(None,False,r'Local\Rundenzeit_v1_Overlay')
    err=ctypes.get_last_error()
    if not mutex: raise ctypes.WinError(err)
    exists=err==183
    ctypes.set_last_error(0)
    event=k.CreateEventW(None,False,False,r'Local\Rundenzeit_05_Anzeigen')
    eventerr=ctypes.get_last_error()
    if not event: raise ctypes.WinError(eventerr)
    if not exists:
        k.rz_mutex=mutex
        return event
    if eventerr==183:
        if not k.SetEvent(event): raise ctypes.WinError(ctypes.get_last_error())
        print('Rundenzeit läuft bereits. Fenster angefordert.')
        return None
    # Releases up to 0.4 know only the shared mutex.
    user.FindWindowW.restype=ptr
    for title in ('Rundenzeit 0.5','Rundenzeit 0.4','Rundenzeit 0.3','Rundenzeit'):
        hwnd=ptr(user.FindWindowW(None,title))
        if hwnd:
            user.ShowWindow(hwnd,9)
            user.SetForegroundWindow(hwnd)
            break
    user.MessageBoxW(None,'Eine ältere Version läuft oder Rundenzeit startet gerade. '
                     'Alte Version über das Menü beenden und Start.cmd erneut öffnen.',
                     'Rundenzeit 0.11',0x40040)
    return None

def main():
    event=None
    if os.name=='nt':
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        user=ctypes.windll.user32
        user.SetProcessDPIAware()
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Rundenzeit.Racing.Desktop')
        except (AttributeError,OSError): pass
        event=single_instance(k,user)
        if not event:
            log_step('Rundenzeit bereits gestartet. Bestehendes Fenster angefordert.')
            return
    log_step('Fenster wird erstellt')
    root=tk.Tk()
    folder=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Rundenzeit'
    folder.mkdir(exist_ok=True)
    log_step('Datenbank und Fahrerauswahl werden geladen')
    app=App(root,folder/'zeiten.sqlite')
    log_step('Fahrerauswahl geladen')
    if event:
        def check_request():
            if k.WaitForSingleObject(event,0)==0:
                app.restore()
            root.after(350,check_request)
        root.after(350,check_request)
    if '--leise' not in sys.argv:
        root.after(40,app.restore)
    def report(kind,value,tb):
        import traceback
        if not getattr(app,'reported',False):
            log_step(''.join(traceback.format_exception(kind,value,tb)))
        if not getattr(app,'reported',False):
            app.reported=True
            messagebox.showerror('Rundenzeit 0.11',str(value)+'\nBitte Diagnose.cmd verwenden.',parent=root)
    root.report_callback_exception=report
    root.mainloop()
    if getattr(app,'restart_update',False):
        app.real.db.close()
        if '--cmd' in sys.argv: sys.exit(42)
        if event:
            k.CloseHandle(ctypes.c_void_p(event))
            k.CloseHandle(ctypes.c_void_p(k.rz_mutex))
        import subprocess
        subprocess.Popen([sys.executable,str(Path(__file__).resolve())],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


if __name__=='__main__':
    try:
        log_step('Programmstart')
        main()
    except Exception:
        failed()
