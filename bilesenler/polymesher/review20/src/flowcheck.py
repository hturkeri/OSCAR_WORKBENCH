from pathlib import Path
from pm_gate import digest
import csv,re,json,math
P=Path(__file__).resolve().parents[1]
def analyze(name):
    text=(P/'work'/(name+'.log')).read_text(encoding='latin1')
    assert text.rstrip().endswith('End') and 'FOAM FATAL' not in text
    data=[]
    for step in re.split(r'(?m)^Time = ',text)[1:]:
        row=dict(run=name,iteration=int(step.splitlines()[0]))
        for key,initial,final,it in re.findall(r'Solving for (\w+), Initial residual = ([^,]+), Final residual = ([^,]+), No Iterations (\d+)',step):
            row[key+'Initial']=float(initial);row[key+'Final']=float(final);row[key+'Iterations']=int(it)
        local,global_,cumulative=re.search(r'sum local = ([^,]+), global = ([^,]+), cumulative = (\S+)',step).groups()
        row.update(local=float(local),globalError=float(global_),cumulative=float(cumulative),seconds=float(re.search('ClockTime = ([0-9.]+)',step)[1]))
        assert all(k+'Final' in row for k in ('Ux','Uy','Uz','p'))
        assert all(math.isfinite(v)for k,v in row.items() if k!='run')
        data.append(row)
    assert len(data)==5
    return data
if __name__=='__main__':
    a=analyze('tight')
    with (P/'20/flow.csv').open('w',newline='')as f:
        z=csv.DictWriter(f,fieldnames=list(a[0]));z.writeheader();z.writerows(a)
    print(a[-1])
