from pathlib import Path
import hashlib,json,os,signal,subprocess,sys,tempfile

def timeout(*_): raise TimeoutError('No matching Settings response in 90 seconds')
def check(exe,root):
    signal.signal(signal.SIGALRM,timeout)
    signal.alarm(90)
    root.mkdir(mode=0o700)
    home=root/'home'
    uid='mqSyntheticNativeSettings2026'
    profile=home/'.zylch/profiles'/uid
    profile.mkdir(parents=True)
    (profile/'.env').write_text('EMAIL_ADDRESS=native-test@example.invalid\nLLM_PROVIDER=openrouter\nAUTO_UPDATE_ENABLED=n\nLLM_MODEL_PRESET=custom\nMODEL_MEMORY_EXTRACT=moonshotai/kimi-k3\n')
    env={'HOME':str(home),'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','TMPDIR':tempfile.gettempdir(),'AUTO_UPDATE_ENABLED':'n','HF_HUB_OFFLINE':'1','LANG':'C.UTF-8'}
    cmds=[str(exe),'-p',uid,'rpc']
    if sys.platform=='darwin': cmds=['/usr/bin/sandbox-exec','-p','(version 1)(allow default)(deny network*)',*cmds]
    result={'binary_sha256':hashlib.sha256(exe.read_bytes()).hexdigest(),'request_count':0,'passed':False,'methods':[]}
    stderr=root/'stderr.log'
    with stderr.open('xb') as err:
        proc=subprocess.Popen(cmds,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,cwd=home,env=env,text=True,bufsize=1)
        try:
            for i,(name,params) in enumerate([('settings.get',{}),('settings.schema',{}),('llm.models',{'provider':'openrouter'}),('usage.today',{})],101):
                result['request_count']+=1
                proc.stdin.write(json.dumps({'id':i,'jsonrpc':'2.0','method':name,'params':params})+'\n');proc.stdin.flush()
                for line in proc.stdout:
                    try: msg=json.loads(line)
                    except ValueError: continue
                    if msg.get('id')==i: break
                else: raise RuntimeError(f'Sidecar exited before {name} reply')
                if 'error' in msg: raise RuntimeError(f'{name} returned JSON-RPC error {msg["error"]["code"]}')
                data=msg['result']
                if name=='settings.get': assert data.get('values',data).get('LLM_PROVIDER')=='openrouter'
                elif name=='settings.schema': assert bool(data['fields'])
                elif name=='llm.models': assert data['models'] and data['provider']=='openrouter'
                else: assert data['calls_today']==0 and data['spent_usd']==0 and data['reserved_usd']==0
                result['methods'].append(name)
            result['passed']=True
        except Exception as e:
            result['error']=str(e)
        finally:
            signal.alarm(0)
            if proc.poll() is None: proc.terminate()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
    logs=stderr.read_text(errors='replace')
    result['numpy_core_exceptions_missing']="No module named 'numpy._core._exceptions'" in logs
    result['stderr_sha256']=hashlib.sha256(stderr.read_bytes()).hexdigest()
    result['sidecar_exit']=proc.returncode
    (root/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    return result['passed']
if __name__=='__main__': raise SystemExit(0 if check(Path(sys.argv[1]),Path(sys.argv[2])) else 1)
