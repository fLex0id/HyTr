from candidates import *
from series import tcp, recovery

def full_check():
    start=clock()
    end=start+2400
    dump(RAW/'focused-window.json',dict(start_unix=start,end_unix=end))
    parallel(lambda role:run(role,'bash','-c',f'printf "%s %s\\n" {start} {end} > {BASE}/load-window'))
    try:
        for index,label in enumerate(('stock','pair-a','pair-a','stock'),1):
            select(label)
            configure('A5')
            directory=RAW/f'full-{index}-{label}'
            directory.mkdir(exist_ok=True)
            assert functional('http2',directory,'readiness',4)
            for rate in ((100,200) if index<=2 else (200,100)):
                name=f'A5-{rate}-{label}-full{index}'
                for candidate in (name,name+'-retry',name+'-retry2',name+'-retry3'):
                    folder=RAW/candidate
                    result=folder/'result.json'
                    if result.exists():
                        if json.loads(result.read_text())['valid']:
                            break
                        continue
                    if folder.exists():
                        continue
                    if position_full(candidate,rate,label):
                        break
                else:
                    print(f'{name} failed to qualify',flush=True)
            if not (directory/'recovery.json').exists():
                assert tcp(directory)
                recovery('http2', directory)
    finally:
        select('stock')

def position_full(name, rate, label):
    return __import__('drive').position(name,'http2',rate,label=label)

if __name__=='__main__':
    full_check()
