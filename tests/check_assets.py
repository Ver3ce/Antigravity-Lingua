"""Smoke-test the sandbox backend's own HTTPS static-file handler."""
import concurrent.futures
from collections import Counter
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import time
from urllib.parse import quote


def check_assets(client, mounted, work):
    profile=work/'http-profile'
    profile.mkdir(exist_ok=True)
    env=dict(os.environ)
    for key in ('HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TMP','TEMP','GEMINI_HOME'):
        env[key]=str(profile)
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    token=secrets.token_hex(24)
    theme_dir=mounted/'symbols-icons'
    theme=json.loads((theme_dir/'symbol-icon-theme.json').read_bytes())
    icons=theme['iconDefinitions']
    for key in ('file','folder'):
        assert theme[key] in icons
    for key in ('fileExtensions','fileNames','languageIds','folderNames'):
        assert set(theme[key].values())<=icons.keys(),key
    from xml.etree import ElementTree
    for icon in icons.values():
        path=(theme_dir/icon['iconPath']).resolve()
        assert path.is_relative_to(theme_dir) and ElementTree.parse(path).getroot().tag.endswith('}svg'),path
    exe=client/'resources/bin/language_server.exe'
    args=[str(exe),'--standalone','--override_ide_name','antigravity','--subclient_type','hub',
          '--https_server_port',str(port),'--csrf_token',token,'--exit_on_stdin_close','--disable_telemetry',
          '--gemini_dir',str(profile/'gemini'),'--web_bundle_path',str(mounted),
          '--api_server_url','http://127.0.0.1:1','--cloud_code_endpoint','http://127.0.0.1:1']
    tls=ssl._create_unverified_context()  # Ephemeral loopback certificate of our own child.
    def request(name):
        conn=http.client.HTTPSConnection('127.0.0.1',port,context=tls,timeout=6)
        try:
            conn.request('GET','/'+quote(name),headers={'X-Codeium-Csrf-Token':token})
            res=conn.getresponse()
            return res.status,res.getheader('Content-Type',''),res.read()
        finally:conn.close()
    with (work/'backend-http.log').open('wb') as log:
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=log,stderr=log,env=env,cwd=profile,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(150):
                if proc.poll() is not None:raise RuntimeError('Sandbox backend exited; inspect backend-http.log')
                try:
                    if request('index.html')[0]==200:break
                except OSError:pass
                time.sleep(.2)
            names=[p.relative_to(mounted).as_posix() for p in mounted.rglob('*') if p.is_file()]
            def check(name):
                status,mime,body=request(name)
                original=(mounted/name).read_bytes()
                assert status==200,(name,status)
                if name=='index.html':
                    assert 'text/html' in mime and all(part in body for part in
                        (b'<div id="root"></div>',b'src="/main.js"',b'src="/prism_bundle.js"'))
                else:
                    assert body==original,(name,status,mime,len(body),len(original))
                suffix=Path(name).suffix.lower()
                if suffix=='.svg':assert 'svg' in mime,(name,mime)
                if suffix=='.json':assert 'json' in mime,(name,mime)
                if suffix=='.js':assert 'javascript' in mime,(name,mime)
                if suffix!='.html':assert 'text/html' not in mime,(name,mime)
                return mime.split(';')[0]
            with concurrent.futures.ThreadPoolExecutor(6) as pool:types=list(pool.map(check,names))
            print('Sandbox HTTPS 200, byte content and MIME verified:',len(names),dict(Counter(types)),flush=True)
        finally:
            proc.stdin.close()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate();proc.wait(timeout=10)

