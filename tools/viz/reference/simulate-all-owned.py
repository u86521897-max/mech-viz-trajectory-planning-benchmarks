import collections
import datetime
import json
import os
import pathlib
import re
import subprocess
import tempfile
import time

import grpc
from unified_service.caller import HubCaller, ServiceCaller

scratch=pathlib.Path(tempfile.gettempdir())/'viz-inventory-01a23ec3'
root=pathlib.Path('C:/path/to/benchmark-work')
app=pathlib.Path('C:/Mech-Mind/Mech-Vision & Mech-Viz-2.2.2/Mech-Viz')
exe=app/'mmind_viz.exe'
result_path=scratch/'all-trajectory-simulation.jsonl'
catalog=json.loads((scratch/'generation.json').read_text(encoding='utf-8'))
initial=[name for name in ('01_fanuc_m_710ic_70','02_kawasaki_rs010n','71_abb_irb_660_180_3_15','1354_others_gantry_robot_right_hand_4columns_4axis','1447_staubli_ts2_80_floor_l200','1115_kuka_kr_350_r2700_2') if name in catalog]
order=list(dict.fromkeys(["393_epson_g20_854s"]+initial+[name for name in catalog if name not in initial]))
if result_path.exists():
    done={r['project']:r for r in [json.loads(s) for s in result_path.read_text(encoding='utf-8').splitlines() if s]}
else:
    done={}
counts=collections.Counter(r['status'] for r in done.values())
last_finish=0.0
proc=None
hub=None
local_powershell=os.environ.get('VIZ_BATCH_POWERSHELL','powershell.exe')
hidden=subprocess.STARTUPINFO()
hidden.dwFlags|=subprocess.STARTF_USESHOWWINDOW
hidden.wShowWindow=0
no_window=subprocess.CREATE_NO_WINDOW

def save(name,status,reason,**extra):
    record=dict(project=name,status=status,reason=reason,**extra)
    with result_path.open('a',encoding='utf-8') as f:
        f.write(json.dumps(record,ensure_ascii=False)+'\n')
        f.flush()
    counts[status]+=1
    if status!='pass' or sum(counts.values())<=8 or sum(counts.values())%50==0:
        print(sum(counts.values()),name,status,reason,dict(counts),flush=True)

def running_viz():
    got=subprocess.run(['tasklist','/FI','IMAGENAME eq mmind_viz.exe','/FO','CSV','/NH'],capture_output=True,text=True,errors='replace',creationflags=no_window)
    return 'mmind_viz.exe' in got.stdout.lower()

def stop():
    global proc,hub
    if proc is None:
        return
    if proc.poll() is None:
        time.sleep(max(0,.1-(time.monotonic()-last_finish)))
        close=f'$p=Get-Process -Id {proc.pid} -ErrorAction SilentlyContinue; if($p -and ($p.ProcessName -eq "mmind_viz")){{$null=$p.CloseMainWindow()}}'
        subprocess.run([local_powershell,'-NoProfile','-Command',close],creationflags=no_window,timeout=5,capture_output=True)
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
    proc=None
    hub=None

def start():
    global proc,hub
    if proc is not None and proc.poll() is None and hub is not None:
        return
    if running_viz():
        print('Waiting for local Mech-Viz to be available; no call sent to the other instance', flush=True)
        while running_viz():
            time.sleep(5)
    proc=subprocess.Popen([str(exe)],cwd=str(app),startupinfo=hidden,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    hub=HubCaller('127.0.0.1:5308')
    registry=hub
    for _ in range(50):
        if proc.poll() is not None:
            break
        try:
            services=registry.find_services_by_name('executor',timeout=2)
            if services:
                tcp=subprocess.run(['netstat','-ano','-p','tcp'],capture_output=True,text=True,errors='replace',creationflags=no_window,timeout=6)
                owned={line.split()[1].rsplit(':',1)[-1] for line in tcp.stdout.splitlines() if len(line.split())==5 and line.split()[-2:]==['LISTENING',str(proc.pid)]}
                service=next((row for row in services if str(row['port']) in owned),None)
                if service:
                    hub=ServiceCaller(address='127.0.0.1:'+str(service['port']))
                    print('Background executor ready, PID',proc.pid,flush=True)
                    return
        except grpc.RpcError:
            pass
        time.sleep(.25)
    raise RuntimeError('Background Mech-Viz executor did not become ready')

def logpath():
    date=datetime.datetime.now().date().isoformat()
    return app/'logs'/(date+'.log')

def read_tail(log,size):
    if not log.exists():
        return ''
    with log.open('rb') as f:
        f.seek(size)
        return f.read().decode('utf-8','replace')

def classify(log,anchor,expected):
    lines=log.splitlines()
    errors=[l for l in lines if '[E]' in l or '规划失败' in l or '异常停止' in l or '创建机器人失败' in l or '打开工程时存在一些错误' in l]
    if errors:
        prefer=[l for l in errors if re.search('碰撞|限位|未能|失败|不可达|奇异',l) and '未在通信组件中注册' not in l]
        reason=re.sub(r'^\S+\[[A-Z]\]\s*(?:\[[^\]]+\]\s*)?','', (prefer or errors)[0])
        return False,reason[:260]
    planned='路径规划结束' in log
    completed='任务执行结束' in log
    motion=len(set(re.findall(r'"move_id":\s*(\d+)',log)))
    if anchor not in log or '"simulate":true' not in log:
        return False,'日志未记录目标工程的仿真启动'
    if not planned:
        warnings=[l for l in lines if '[W]' in l and '版本检查' not in l and '未在通信组件中注册' not in l]
        return False,(warnings[-1].split('] ',2)[-1][:230] if warnings else '未记录路径规划完成')
    if not completed:
        return False,'未记录任务正常结束'
    if motion<expected:
        return False,f'仅记录 {motion} 个运动目标，预期至少 {expected} 个'
    return True,''

def attempt(project,expected):
    global last_finish
    start()
    log=logpath()
    offset=log.stat().st_size if log.exists() else 0
    anchor=(root/project/'project').as_posix()
    since=time.monotonic()
    msg=dict(function='run',project_dir=anchor,simulate=True,wait_for='Finished',wait_all_moves_finished=True)
    msg['_rpc_caller']=True
    try:
        response=hub.call('run',msg,timeout=40)
    except grpc.FutureTimeoutError:
        segment=read_tail(log,offset)
        relevant=[line for line in segment.splitlines() if '创建机器人失败' in line or '打开工程时存在一些错误' in line]
        if not relevant:
            raise
        reason=relevant[-1].split('] ',2)[-1]
        (scratch/'simulation-errors').mkdir(exist_ok=True)
        (scratch/'simulation-errors'/(project+'.log')).write_text(segment,encoding='utf-8')
        stop()
        return False,reason[:260],round(time.monotonic()-since,2)
    deadline=time.monotonic()+.3
    log_text=''
    while True:
        log_text=read_tail(log,offset)
        if '任务执行结束' in log_text and '路径规划结束' in log_text or time.monotonic()>deadline:
            break
        time.sleep(.02)
    last_finish=time.monotonic()
    passed,reason=classify(log_text,anchor,expected)
    reply=json.loads(response) if response else {}
    if not passed and reply.get('msg') and '失败' in reply['msg']:
        reason=reply['msg'][:260]
    if not passed:
        (scratch/'simulation-errors').mkdir(exist_ok=True)
        (scratch/'simulation-errors'/(project+'.log')).write_text(log_text,encoding='utf-8')
    return passed,reason,round(last_finish-since,2)

try:
    for name in order:
        if name in done:
            continue
        row=catalog[name]
        path=root/name/'project'/'project.viz'
        if not row['generated'] or not path.is_file():
            save(name,'blocked','厂商缺对应模型包，未生成 .viz')
            continue
        try:
            ok,reason,seconds=attempt(name,4)
        except (grpc.RpcError,grpc.FutureTimeoutError,ValueError,subprocess.TimeoutExpired,RuntimeError) as exc:
            stop()
            try:
                ok,reason,seconds=attempt(name,4)
            except (grpc.RpcError,grpc.FutureTimeoutError,ValueError,subprocess.TimeoutExpired,RuntimeError) as retry:
                save(name,'fail','仿真 RPC 返回异常：'+(str(retry).strip().splitlines() or [type(retry).__name__])[0][:180])
                stop()
                continue
        save(name,'pass' if ok else 'fail',reason,seconds=seconds)
finally:
    stop()
print('FINISHED',dict(counts),flush=True)

