import concurrent.futures as cf
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import urllib.parse as url

tmp=Path(tempfile.gettempdir())
task=tmp/'viz-inventory-01a23ec3'
cache=tmp/'robot2.0'
lib=Path('C:/Users/Public/Documents/Mech-Mind/Robot Library 2.0')
catalog=json.loads((task/'catalog.json').read_text(encoding='utf-8-sig'))['online']
index=json.loads((cache/'robot_md5.json').read_text(encoding='utf-8-sig'))
records={}
for row in catalog:
    records.setdefault(row['robot_name'].casefold(), row)
cached={f.name.removesuffix('_algo.json').casefold():f.parent for f in cache.rglob('*_algo.json')}
existing={f.stem.casefold():f for f in lib.rglob('*.3dpkg')}
checksums={(brand.casefold(),name.casefold()):digest for brand,files in index.items() for name,digest in files.items()}
passed_log=task/'model-download-combined.jsonl'

class Missing(Exception): pass

def connection(target):
    d=url.urlsplit(target)
    cls=http.client.HTTPSConnection if d.scheme=='https' else http.client.HTTPConnection
    return cls(d.hostname,d.port,timeout=16),d

mask=(1<<64)-1
table=[]
for byte in range(256):
    crc=byte
    for _ in range(8):
        crc=(crc>>1)^0xC96C5795D7870F42 if crc&1 else crc>>1
    table.append(crc)

def crc64(p):
    crc=mask
    with p.open('rb') as f:
        while True:
            block=f.read(262144)
            if not block:
                break
            for value in block:
                crc=table[(crc^value)&255]^(crc>>8)
    return crc^mask

def retrieve(key, brand, destination, checksum):
    query=url.urlencode({'manufacturer':brand,'robot_type':key})
    endpoint='http://support.mech-mind.net:8888/online_robot_library/download_robot_model?'+query
    for _ in range(4):
        conn,d=connection(endpoint)
        try:
            conn.request('GET',d.path+('?' + d.query if d.query else ''),headers={'User-Agent':'Mech-Viz resource retrieval','Accept':'*/*'})
            response=conn.getresponse()
            if response.status in (301,302,303,307,308):
                redirect=response.getheader('Location')
                if not redirect:
                    raise Missing('Download redirect lacks a target')
                endpoint=url.urljoin(endpoint,redirect)
                nxt=url.urlsplit(endpoint)
                if nxt.scheme!='https' or not (nxt.hostname or '').endswith('.myqcloud.com'):
                    raise Missing('Unexpected model download host')
                if not url.unquote(nxt.path).casefold().endswith(f'/{key}/{key}.3dpkg'.casefold()):
                    raise Missing('The CDN path does not match the requested model')
                continue
            if response.status in (400,403,404,410):
                raise Missing('HTTP '+str(response.status))
            if response.status!=200:
                raise OSError('HTTP '+str(response.status))
            mime=response.getheader('Content-Type','').lower()
            if not any(x in mime for x in ('octet-stream','application/zip','application/x-zip')):
                raise Missing('Unexpected response type '+mime)
            size=0
            digest=hashlib.md5()
            with destination.open('wb') as output:
                while True:
                    chunk=response.read(65536)
                    if not chunk:
                        break
                    size+=len(chunk)
                    if size>150*1024*1024:
                        raise OSError('Unexpected package above 150 MiB')
                    digest.update(chunk)
                    output.write(chunk)
            if size<1024 or (response.length not in (0,None)):
                raise OSError('Incomplete package')
            if checksum and checksum.lower()!=digest.hexdigest():
                official_crc=response.getheader('x-cos-hash-crc64ecma','')
                if not official_crc.isdecimal() or crc64(destination)!=int(official_crc):
                    raise Missing('Package checksum mismatch and CDN CRC64 not verified')
                return size,'CDN CRC64 matches; vendor index MD5 differs'
            return size,''
        finally:
            conn.close()
    raise Missing('Too many redirects')

def download(pair):
    low,row=pair
    remote=row['robot_name']
    cached_dir=cached.get(low)
    manufacturer=row.get('manufacturer','')
    brand=cached_dir.parent.name if cached_dir else manufacturer
    key=cached_dir.name if cached_dir else remote
    if not all(re.fullmatch(r'[A-Za-z0-9_ .+-]+',s) and s not in ('.','..') for s in (key,brand)):
        return low,'failed',0,'Unrecognized filename'
    if low in existing:
        return low,'existing',existing[low].stat().st_size,''
    checksum=checksums.get((brand.casefold(),low+'.3dpkg'))
    directory=lib/brand/key
    directory.mkdir(parents=True,exist_ok=True)
    pkg=directory/(key+'.3dpkg')
    partial=directory/(key+'.downloading')
    error='Unknown error'
    try:
        for attempt in range(3):
            try:
                size,version_note=retrieve(key,brand,partial,checksum)
                if cached_dir:
                    for src in cached_dir.iterdir():
                        if src.name.lower().endswith(('_algo.json','_profile.json','_preview.png')):
                            dest=directory/src.name
                            if not dest.exists():
                                shutil.copyfile(src,dest)
                partial.replace(pkg)
                return low,'downloaded_with_cdn_crc64' if version_note else 'downloaded',size,version_note
            except Missing as e:
                return low,'unavailable',0,str(e)
            except (OSError,http.client.HTTPException) as e:
                error=str(e)[:150]
                time.sleep((attempt+1)*0.55)
        return low,'failed',0,error
    finally:
        partial.unlink(missing_ok=True)

counts={}
start=time.monotonic()
with cf.ThreadPoolExecutor(max_workers=16) as pool, passed_log.open('a',encoding='utf-8') as out:
    jobs=[pool.submit(download,pair) for pair in records.items()]
    for n,j in enumerate(cf.as_completed(jobs),1):
        key,state,size,error=j.result()
        counts[state]=counts.get(state,0)+1
        out.write(json.dumps({'id':key,'state':state,'bytes':size,'error':error})+'\n')
        out.flush()
        if n%50==0 or n==len(jobs):
            print(n,'of',len(jobs),counts,'seconds',round(time.monotonic()-start),flush=True)

