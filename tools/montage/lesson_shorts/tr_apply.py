"""python tr_apply.py <part 1|2> : writes <name>.<code>.srt in video-studio for the 4 films of the part, from tr/pN_<code>.txt"""
import json, os, re, subprocess, sys
from pathlib import Path
for d in ["core", "montage", "publication"]:
    sys.path.insert(0, os.path.join("C:/Workspace/creation-studio", d))
sys.path.insert(0, "C:/Workspace/creation-studio")
import publication as P
B = Path('C:/Workspace/creation-lumina/instances/maths-5e-05/videos')
SC = Path(__file__).parent
part = sys.argv[1]
only = sys.argv[2:]          # optional language codes

def dur(f):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(f)],text=True))

def timings(vdir):
    files=[l.split("'")[1] for l in (vdir/'6_videos'/'godot'/'g002'/'video_godot.txt').read_text('utf-8').splitlines() if l.startswith('file')]
    starts,acc={},0.0
    for f in files:
        m=re.match(r"\d+_(\w+?)_\d+m",Path(f).name)
        if m: starts.setdefault(m[1],acc)
        acc+=dur(f)
    sc=json.load(open(vdir/'_fabrication'/'script.json',encoding='utf-8'))['scenes']
    li=json.load(open(vdir/'_fabrication'/'life.json',encoding='utf-8'))['scenes']
    out=[]
    for s,x in zip(sc,li):
        t=starts[s['id']]
        for it in x['lines']:
            r=s['repliques'][it['i']]
            if r.get('choeur'): continue
            out.append((f"{s['id']}_{it['i']:02d}",t+it['t0'],t+it['t1']))
    return out

def zh_cues(text,t0,t1,maxc=18):
    parts=[p for p in re.findall(r'[^，。！？：、…；]+[，。！？：、…；]*',text) if p.strip()]
    chunks=[];cur=''
    for p in parts:
        if cur and len(cur)+len(p)>maxc: chunks.append(cur);cur=p
        else: cur+=p
    if cur: chunks.append(cur)
    tot=sum(len(c) for c in chunks) or 1; at=t0; out=[]
    for c in chunks:
        u=at+(t1-t0)*len(c)/tot; out.append((at,u,c)); at=u
    return out

texts={}
def load(code,l):
    if code=='fr': return dict(json.load(open(SC/f'lines_p{part}fr.json',encoding='utf-8')))
    if code=='en': return dict(json.load(open(SC/f'lines_p{part}en.json',encoding='utf-8')))
    ids=[i for i,_ in json.load(open(SC/f'lines_p{part}fr.json',encoding='utf-8'))]
    arr=(SC/'tr'/f'p{part}_{code}.txt').read_text('utf-8').strip().split('\n')
    assert len(arr)==len(ids),(code,len(arr),len(ids))
    return dict(zip(ids,arr))

def split_to(text, sizes, zh=False):
    """text cut in len(sizes) pieces in proportion to sizes (the characters of the original cues), at word ends."""
    k=len(sizes)
    if k==1: return [text]
    total=sum(sizes) or 1
    if zh:
        marks=[i+1 for i,c in enumerate(text) if c in '，。！？：、…；']
        cuts=[];acc=0
        for z in sizes[:-1]:
            acc+=z; target=len(text)*acc/total
            best=min(marks,key=lambda m:abs(m-target)) if marks else int(target)
            cuts.append(best)
        cuts=sorted(set(cuts)); parts=[];prev=0
        for c in cuts+[len(text)]:
            if c>prev: parts.append(text[prev:c]); prev=c
    else:
        words=text.split(); parts=[];cur=[];acc=0;i=0
        bounds=[sum(sizes[:j+1])/total*len(text) for j in range(k-1)]
        pos=0;j=0
        for w in words:
            cur.append(w); pos+=len(w)+1
            if j<k-1 and pos>=bounds[j]:
                parts.append(' '.join(cur)); cur=[]; j+=1
        if cur: parts.append(' '.join(cur))
    while len(parts)<k: parts.append(parts[-1])
    return parts[:k-1]+[' '.join(parts[k-1:])] if len(parts)>k else parts

def two_lines(p, width=42):
    if len(p)>width and '\n' not in p:
        cut=p.rfind(' ',0,len(p)//2+10)
        if cut>0: return p[:cut]+'\n'+p[cut+1:]
    return p

for l in ('fr','en'):
    vdir=B/f'partie-{part}/{l}'
    name=f"2026-12-18_edu-maths-5e-05-p{part}"+('-en' if l=='en' else '')
    out=Path('C:/Workspace/video-studio/videos')/name/'output'
    tm=timings(vdir)
    own=load(l,l)
    base={i:P.cues(own[i],a,b) for i,a,b in tm}
    for code in ('fr','en','de','es','zh','hi'):
        if code==l: continue
        if only and code not in only: continue
        if code not in ('en','fr') and not (SC/'tr'/f'p{part}_{code}.txt').exists(): continue
        tx=load(code,l); cues=[]
        for i,a,b in tm:
            bc=base[i]
            parts=split_to(tx[i],[len(c[2].replace('\n',' ')) for c in bc],zh=(code=='zh'))
            for (x,y,_),p in zip(bc,parts):
                cues.append((x,y,two_lines(p) if code!='zh' else p))
        cues.sort()
        (out/f'{name}.{code}.srt').write_text(P.srt(cues),encoding='utf-8')
        print(name,code,len(cues))
