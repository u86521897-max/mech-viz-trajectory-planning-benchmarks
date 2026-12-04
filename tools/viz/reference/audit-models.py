import collections
import json
import math
import pathlib
import sys
import tempfile
import zipfile

import cbor2

temp=pathlib.Path(tempfile.gettempdir())
scratch=temp/'viz-inventory-01a23ec3'
lib=pathlib.Path('C:/Users/Public/Documents/Mech-Mind/Robot Library 2.0')
output=pathlib.Path('C:/path/to/benchmark-work')
projects=scratch/'generation.json'
items=json.loads(projects.read_text(encoding='utf-8'))
pkg={f.stem.casefold():f for f in lib.rglob('*.3dpkg')}
states=collections.Counter()
issues={}
for project, status in items.items():
    if not status['generated']:
        states['trajectory missing']+=1
        continue
    directory=output/project/'project'
    data=cbor2.loads((directory/'project.viz').read_bytes())
    robot=data['robots'][0]
    key=robot['robot_type'].casefold()
    package=pkg.get(key)
    model_config=None
    if package:
        algo=package.with_name(package.stem+'_algo.json')
        profile=package.with_name(package.stem+'_profile.json')
        if algo.is_file() and profile.is_file():
            model_config=json.loads(algo.read_text(encoding='utf-8-sig'))
            json.loads(profile.read_text(encoding='utf-8-sig'))
        else:
            issues[project]='Local robot package missing algorithm or profile file'
    else:
        for file in directory.glob('*.mrob'):
            with zipfile.ZipFile(file) as bundle:
                match=next((n for n in bundle.namelist() if pathlib.Path(n).stem.casefold()==key and n.lower().endswith('.3dpkg')),None)
                if not match:
                    continue
                algo=match.removesuffix('.3dpkg')+'_algo.json'
                profile=match.removesuffix('.3dpkg')+'_profile.json'
                if algo in bundle.namelist() and profile in bundle.namelist():
                    model_config=json.loads(bundle.read(algo))
                    json.loads(bundle.read(profile))
                    break
    if model_config is None:
        status['model']=False
        states['model missing']+=1
        continue
    bounds=[model_config.get('min_limits'),model_config.get('max_limits')]
    same_limits=all(isinstance(a,list) and len(a)==len(b) and all(math.isclose(x,y,rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(a,b)) for a,b in zip(bounds,robot['softLimits']))
    if not same_limits:
        issues[project]='Configured limits differ from currently installed robot algorithm'
        status['model']=True
        states['configured limits differ']+=1
        continue
    if not all(len(node['target'])==len(bounds[0]) for node in data['mission']['tasks']):
        issues[project]='Incorrect configured number of joints'
        status['model']=True
        states['axis mismatch']+=1
        continue
    status['model']=True
    states['model available and matches trajectory']+=1
print(dict(states))
for project,problem in issues.items():
    print(project,problem)
if '--commit' in sys.argv:
    pending=projects.with_suffix('.updated')
    pending.write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    pending.replace(projects)
(scratch/'resource-audit.json').write_text(json.dumps({'states':dict(states),'issues':issues},ensure_ascii=False,indent=2),encoding='utf-8')

