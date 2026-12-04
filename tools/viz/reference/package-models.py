import collections
import json
import pathlib
import shutil
import struct
import tempfile
import uuid
import zipfile

import cbor2

work=pathlib.Path('C:/path/to/benchmark-work')
lib=pathlib.Path('C:/Users/Public/Documents/Mech-Mind/Robot Library 2.0')
scratch=pathlib.Path(tempfile.gettempdir())/'viz-inventory-01a23ec3'
source=scratch/'generation.json'
rows=json.loads(source.read_text(encoding='utf-8'))
lookup={p.stem.casefold():p for p in lib.rglob('*.3dpkg')}
counts=collections.Counter()
issues={}

def verify(p,key):
    try:
        with p.open('rb') as f:
            if f.read(8)!=b'\0\0\0\0PK\x03\x04':
                return False
            f.seek(-22,2)
            eocd=f.read(22)
            if eocd[:4]!=b'PK\x05\x06':
                return False
            directory=struct.unpack_from('<I',eocd,16)[0]
            f.seek(directory+4)
            if f.read(4)!=b'PK\x01\x02':
                return False
        with zipfile.ZipFile(p) as z:
            names={item.filename.casefold():item.file_size for item in z.infolist()}
            return all(names.get(key+ext,0)>0 for ext in ('.3dpkg','_algo.json','_profile.json','_preview.png')) and z.testzip() is None
    except (OSError,zipfile.BadZipFile):
        return False

def package(folder,model_file,key):
    base=model_file.stem
    destination=folder/(base+'.mrob')
    paths=[model_file.with_name(base+suffix) for suffix in ('.3dpkg','_algo.json','_preview.png','_profile.json')]
    if any(not p.is_file() for p in paths if p.suffix!='.png'):
        raise ValueError('Installed model lacks a model, preview, profile, or algorithm file')
    for p in paths:
        if p.suffix=='.json':
            json.loads(p.read_text(encoding='utf-8-sig'))
    name='.'+str(uuid.uuid4())
    zp=folder/(name+'.zip.tmp')
    pending=folder/(name+'.mrob.tmp')
    try:
        with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            for p in paths:
                z.write(p if p.is_file() else lib/'default_robot_image.png',p.name)
        with pending.open('xb') as out, zp.open('rb') as contents:
            out.write(b'\0'*4)
            shutil.copyfileobj(contents,out)
        if not verify(pending,key):
            raise ValueError('Constructed model package failed native layout or CRC verification')
        pending.replace(destination)
        return destination
    finally:
        zp.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)

for name,row in rows.items():
    if not row['generated']:
        counts['no trajectory']+=1
        continue
    folder=work/name/'project'
    d=cbor2.loads((folder/'project.viz').read_bytes())
    key=d['robots'][0]['robot_type'].casefold()
    packaged=next((p for p in folder.glob('*.mrob') if p.stem.casefold()==key and verify(p,key)),None)
    if packaged:
        counts['native package verified']+=1
        row['model']=True
        continue
    try:
        model=lookup.get(key)
        if not model:
            raise ValueError('No matching verified model file')
        package(folder,model,key)
        counts['package added']+=1
        row['model']=True
    except (ValueError,OSError) as e:
        counts['unresolved']+=1
        row['model']=False
        issues[name]=str(e)
pending=source.with_suffix('.packaged')
pending.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
pending.replace(source)
(scratch/'packaging-status.json').write_text(json.dumps({'counts':dict(counts),'issues':issues},ensure_ascii=False,indent=2),encoding='utf-8')
print(dict(counts),flush=True)

