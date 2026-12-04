import cbor2
import copy
import json
import math
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path

root = Path('C:/path/to/benchmark-work')
scratch = Path(tempfile.gettempdir()) / 'viz-inventory-01a23ec3'
catalog = json.loads((scratch/'catalog.json').read_text(encoding='utf-8-sig'))
local_library = Path('C:/Users/Public/Documents/Mech-Mind/Robot Library 2.0')
cache = Path(tempfile.gettempdir()) / 'robot2.0'
local_packages = {p.stem.lower():p for p in local_library.rglob('*.3dpkg')}
algo_files = {p.name.removesuffix('_algo.json').lower():p for p in cache.rglob('*_algo.json')}
algo_files.update({p.name.removesuffix('_algo.json').lower():p for p in local_library.rglob('*_algo.json')})
models = {}
for item in catalog['online']:
    models.setdefault(item['robot_name'].strip().lower(), item)
first = ['fanuc_m_710ic_70','kawasaki_rs010n','abb_irb_6700_205_2_80','fanuc_lr_mate_200id','abb_irb_4600_40_2_55']
order = first + sorted(set(models)-set(first))
template = cbor2.loads((root/'01_fanuc_m_710ic_70/project/project.viz').read_bytes())
scratch_backups = scratch/'previous_sample_resources'
def guid():
    return '{'+str(uuid.uuid4())+'}'

def design(config, initial, index):
    lows, highs = config['min_limits'], config['max_limits']
    n = len(lows)
    if n != len(highs) or n < 3 or not all(math.isfinite(a) and math.isfinite(b) and a<=b for a,b in zip(lows, highs)):
        raise ValueError('Invalid axis limits')
    kind = config['algo_type'].lower()
    if 'cartesian' in kind or 'truss' in kind:
        linear = {0,1,2}
    elif 'translation_1st' in kind:
        linear = {0}
    elif 'scara' in kind:
        linear = {2}
    else:
        linear = set()
    factor = [0.001 if i in linear else math.pi/180 for i in range(n)]
    lo, hi = [[x*c for x,c in zip(a,factor)] for a in (lows, highs)]
    home = list(initial) if initial and len(initial) == n else [0.0]*n
    sizes = [min((b-a)*0.10, (0.018+0.002*((index+i)%5) if i in linear else math.radians(3+(index+2*i)%6))) for i,(a,b) in enumerate(zip(lo, hi))]
    for i,(a,b,step) in enumerate(zip(lo,hi,sizes)):
        if not a<=home[i]<=b or (i in linear and not a+step<=home[i]<=b-step):
            home[i] = (a+b)*0.5
    active = [i for i,step in enumerate(sizes) if step>1e-7]
    if not active:
        raise ValueError('No movable axis')

    a, b, c = (home.copy() for _ in range(3))
    for i in active:
        step = sizes[i]
        sign = 1 if (i+index)%2==0 else -1
        if not lo[i]<=home[i]+sign*step<=hi[i]:
            sign = -sign
        a[i] += sign*step
        if lo[i]<=home[i]-sign*step<=hi[i]:
            b[i] -= sign*step
        else:
            b[i] += sign*step*0.35
        c[i] += (b[i]-home[i])*0.45 if i%2 else (a[i]-home[i])*0.45
    points = [a,b,c,home]
    assert len(set(map(tuple,points)))==4
    assert all(all(l-1e-10<=x<=h+1e-10 for x,l,h in zip(q,lo,hi)) for q in points)
    assert all(all(abs(q[i]-prior[i])>1e-8 for q,prior in zip(points,[home,*points[:-1]])) for i in active)
    rot = [i for i in active if i not in linear]
    lin = [i for i in active if i in linear]
    chunks = []
    if rot:
        amount = [sizes[i]/factor[i] for i in rot]
        chunks.append(f'\u65cb\u8f6c\u8f74 {min(amount):.0f}\u2013{max(amount):.0f}\u00b0')
    if lin:
        amount = [sizes[i]/factor[i] for i in lin]
        chunks.append(f'\u76f4\u7ebf\u8f74 {min(amount):.0f}\u2013{max(amount):.0f} mm')
    summary = f'{len(active)} \u8f74\u8054\u52a8\uff0c'+'\u3001'.join(chunks)+'\uff0c\u5207\u6362\u59ff\u6001\u540e\u56de\u4f4d\u3002'
    return home, points, summary, len(active)
 
def generate(name, key, idx, item):
    if idx==1:
        assert all(len({t['target'][i] for t in template['mission']['tasks']})>1 for i in range(6))
        return {'generated':True,'model':True,'passed':True,'actual_axes':6}
    config_file=algo_files.get(key)
    if config_file is None:
        return {'generated':False,'model':False,'reason':'缺运动学参数'}
    config = json.loads(config_file.read_text(encoding='utf-8-sig'))
    target=root/name
    project=target/'project'
    viz=project/'project.viz'
    existing=cbor2.loads(viz.read_bytes()) if viz.exists() else None
    original=None
    if idx<=5 and existing:
        model=existing['robots'][0]
        if model['robot_type'].lower()==key:
            original=model.get('robot_initial_position')
    if original is None and item.get('home_jps') and len(item['home_jps'])==len(config['min_limits']) and len(config['min_limits'])>=5:
        original=[math.radians(x) for x in item['home_jps']]
    home,points,summary,active_axes=design(config,original,idx)
    data=copy.deepcopy(template)
    robot=data['robots'][0]
    robot.update(guid=guid(),robot_type=config_file.name.removesuffix('_algo.json').upper(),
                 robot_name=config_file.name.removesuffix('_algo.json').upper(),
                 robot_initial_position=home,softLimits=[config['min_limits'],config['max_limits']])
    mission=data['mission']
    mission['guid']=guid()
    mission['entry']['guid']=guid()
    task_template=mission['tasks'][0]
    mission['tasks']=[]
    mission['transitions']=[]
    previous=mission['entry']['guid']
    for i,q in enumerate(points,1):
        task=copy.deepcopy(task_template)
        task.update(guid=guid(),scene_pos=[0,100*i],taskID=i,target=q,objectName=f'Joint move {i}',velocity=0.45,blend_radius=0)
        mission['tasks'].append(task)
        mission['transitions'].append({'source_guid':previous,'dest_guid':task['guid'],'out_port':0})
        previous=task['guid']
    encoded=cbor2.dumps(data)
    assert cbor2.loads(encoded)==data
    project.mkdir(parents=True,exist_ok=True)
    package=local_packages.get(key)
    has_model=False
    for embedded in project.glob('*.mrob'):
        with zipfile.ZipFile(embedded) as archive:
            has_model |= any(Path(n).stem.lower()==key and n.lower().endswith('.3dpkg') for n in archive.namelist())
    if package:
        mrob=project/(package.stem+'.mrob')
        if not mrob.exists():
            with tempfile.NamedTemporaryFile(dir=project,suffix='.mrob',delete=False) as stream:
                temp_package=Path(stream.name)
                stream.write(b'\x00'*4)
                with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
                    for suffix in ('.3dpkg','_algo.json','_preview.png','_profile.json'):
                        file=package.with_name(package.stem+suffix)
                        if file.is_file():
                            archive.write(file,file.name)
            temp_package.replace(mrob)
        with zipfile.ZipFile(mrob) as archive:
            has_model=package.name in archive.namelist()
    if idx<=5:
        for rel in ('resource/tool_library','resource/workobject_library','project/model_library','project/vision_records'):
            old=target/rel
            if old.exists():
                archived=scratch_backups/name/rel
                archived.parent.mkdir(parents=True,exist_ok=True)
                old.rename(archived)
    if not (target/'.msoln').exists():
        shutil.copyfile(root/'01_fanuc_m_710ic_70/.msoln',target/'.msoln')
    with tempfile.NamedTemporaryFile(dir=project,suffix='.viz',delete=False) as stream:
        temporary=Path(stream.name)
        stream.write(encoded)
    temporary.replace(viz)
    assert cbor2.loads(viz.read_bytes())['executor']['check_pcl_collision'] is True
    return {'generated':True,'model':has_model,'summary':summary,'passed':False,'actual_axes':len(home),'active_axes':active_axes,'config_axes':len(config['min_limits'])}

results={}
limit=int(os.environ.get('VIZ_BATCH_LIMIT',len(order)))
for idx,key in enumerate(order[:limit],1):
    name=str(idx).zfill(2)+'_'+re.sub(r'[^a-z0-9]+','_',key).strip('_')
    try:
        results[name]=generate(name,key,idx,models[key])
    except (OSError,ValueError,KeyError,AssertionError,TypeError) as exc:
        results[name]={'generated':False,'model':False,'reason':str(exc)}
(scratch/'generation.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print('Catalog',len(order),'generated',sum(r['generated'] for r in results.values()),'with models',sum(r['model'] for r in results.values()))
for name,r in results.items():
    if not r['generated']:
        print(name,ascii(r['reason']))
