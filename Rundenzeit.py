# -*- coding: utf-8 -*-
"""Rundenzeit 0.9 | Eigenständige Windows-Anwendung für Python ab 3.9."""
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
            ctypes.windll.user32.MessageBoxW(None,message,'Rundenzeit 0.9 - Startfehler',0x40010)
        except Exception: pass
    sys.exit(1)

if __name__=='__main__':
    LOG=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Rundenzeit'/'Start07.txt'
    try:
        LOG.parent.mkdir(parents=True,exist_ok=True)
        LOG.write_text('Rundenzeit 0.9    '+str(datetime.now())+'\n',encoding='utf-8')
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

APP_VERSION='0.9'
UPDATE_FORMAT='Rundenzeit-Windows-1'

REPOSITORY='patrickfroehlich20-debug/Rundenzeit'
RAW_ROOT='https://raw.githubusercontent.com/'+REPOSITORY+'/'

def github_bytes(resource,limit):
    import urllib.request
    url=RAW_ROOT+resource
    req=urllib.request.Request(url,headers={'User-Agent':'Rundenzeit/'+APP_VERSION})
    class DirectOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):
            return None
    with urllib.request.build_opener(DirectOnly()).open(req,timeout=8) as response:
        if response.status!=200 or response.geturl()!=url:
            raise ValueError('Unerwartete GitHub-Antwort')
        data=response.read(limit+1)
    if not data or len(data)>limit: raise ValueError('Ungültige Dateigröße')
    return data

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
        self.update_text='Nach Updates suchen'
        root.title('Rundenzeit 0.9')
        root.configure(bg=BG)
        root.attributes('-topmost',True)
        root.resizable(False,False)
        root.geometry('+35+55')
        self.box=tk.Frame(root,bg=BG,padx=16,pady=10)
        self.box.pack(fill='both',expand=True)
        self.select()
        root.after(650,self.poll)
        if os.name=="nt": root.after(1200,self.check_online)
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
            self.online=button(self.box,self.update_text,self.check_online)
            self.update_control()
            button(self.box,'ZIP installieren   ·   v'+APP_VERSION,self.install_update)
            self.auto=tk.BooleanVar(value=startup.exists())
            tk.Checkbutton(self.box,text='Mit Windows starten',variable=self.auto,command=self.autostart,
                           bg=BG,fg=DIM,selectcolor=CARD,activebackground=BG,activeforeground=INK).pack(anchor='w')
        if msg: label(self.box,msg,9,'#ffcb78',wraplength=300,justify='left')

    def update_control(self):
        widget=getattr(self,'online',None)
        if widget is None or not widget.winfo_exists(): return
        text=self.update_text
        if self.available and not self.busy:
            text='Jetzt auf '+self.available['version']+' aktualisieren'
        widget.configure(text=text,state='disabled' if self.busy else 'normal',
                         bg=GREEN if self.available else CARD,fg=BG if self.available else INK)

    def check_online(self):
        import threading,queue
        if self.busy or self.demo or self.paused: return
        target=self.available
        self.busy=True
        self.update_text='Lade Update …' if target else 'Prüfe GitHub …'
        self.update_control()
        results=queue.Queue()
        def work():
            try:
                results.put((fetch_program(target) if target else latest(),None))
            except Exception as exc:
                results.put((None,str(exc)))
        def complete():
            if results.empty():
                self.root.after(150,complete)
                return
            result,error=results.get()
            self.busy=False
            self.update_text='Erneut nach Updates suchen'
            if error:
                self.available=None
                self.update_text='Prüfung fehlgeschlagen · Erneut prüfen'
                log_step('GitHub: '+error)
                if target and self.online.winfo_exists():
                    messagebox.showerror('Update nicht installiert',error,parent=self.root)
            elif target:
                # The driver may already have started a run while downloading.
                if self.online.winfo_exists() and not self.run and not self.waiting and not self.demo:
                    try:
                        replace_program(Path(__file__).resolve(),result)
                    except OSError as exc:
                        messagebox.showerror('Update nicht installiert',str(exc),parent=self.root)
                    else:
                        self.restart_update=True
                        self.root.destroy()
                        return
            else:
                self.available=result
                self.update_text='v'+APP_VERSION+' aktuell · Erneut prüfen'
            self.update_control()
        threading.Thread(target=work,daemon=True).start()
        self.root.after(150,complete)

    def install_update(self):
        if getattr(self,"busy",False) is True and self.available: return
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
                     'Rundenzeit 0.9',0x40040)
    return None

def main():
    event=None
    if os.name=='nt':
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        user=ctypes.windll.user32
        user.SetProcessDPIAware()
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
            messagebox.showerror('Rundenzeit 0.9',str(value)+'\nBitte Diagnose.cmd verwenden.',parent=root)
    root.report_callback_exception=report
    root.mainloop()
    if getattr(app,'restart_update',False):
        app.real.db.close()
        if '--cmd' in sys.argv: sys.exit(42)
        if event:
            k.CloseHandle(ctypes.c_void_p(event))
            k.CloseHandle(ctypes.c_void_p(k.rz_mutex))
        os.execl(sys.executable,sys.executable,str(Path(__file__).resolve()))


if __name__=='__main__':
    try:
        log_step('Programmstart')
        main()
    except Exception:
        failed()
