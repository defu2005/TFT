"""Differential regression against independently compiled pinned V0.1 CLI."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

FIX = Path(__file__).resolve().parents[1] / 'fixtures'

def run(binary, args):
    r = subprocess.run([str(binary), *map(str,args)], capture_output=True)
    if r.returncode:
        return (r.returncode, r.stdout, r.stderr), None
    summary = json.loads(r.stderr)
    stable = {k:v for k,v in summary.items() if k not in ('seconds','runs_per_second')}
    return (r.returncode,r.stdout,stable), summary

def main():
    p=argparse.ArgumentParser();p.add_argument('baseline',type=Path);p.add_argument('candidate',type=Path);p.add_argument('--runs',type=int,default=100000);a=p.parse_args()
    if a.runs<1: p.error('runs must be positive')
    baseline,candidate=a.baseline.resolve(),a.candidate.resolve()
    count=0
    def compare(args):
        nonlocal count
        b,bs=run(baseline,args);c,cs=run(candidate,args)
        if b!=c: raise RuntimeError(f'compatibility mismatch: {args}')
        count+=1
        return bs,cs
    duel=FIX/'synthetic-duel.tsv'; seven=FIX/'synthetic-7v7.tsv'
    for fixture in (duel,seven):
        for seed in (0,1,2,42,99,2147483647,9223372036854775807):
            for limit in (100,1200,30000): compare([fixture,seed,limit])
    for args in ([],[duel,-1],[duel,1,0],[duel,1,600001],[duel,1,30000,0],[duel,'bad']):compare(args)
    with tempfile.TemporaryDirectory() as d:
        malformed=Path(d)/'bad.tsv';malformed.write_text('wrong header\n');compare([malformed]);compare([Path(d)/'missing.tsv'])
        lines=duel.read_text().splitlines();same=lines[2].split('\t');same[2:4]=['0','0'];malformed.write_text('\n'.join([lines[0],lines[1],'\t'.join(same)])+'\n');compare([malformed])
    b,c=compare([seven,42,30000,a.runs]);print(json.dumps({'matched_cases':count,'batch_baseline':b,'batch_candidate':c},indent=2))

if __name__=='__main__':main()
