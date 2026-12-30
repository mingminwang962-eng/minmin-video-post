"""在本次基础版时间线上查低电平。用已复核的留白映回源帧，空选择不剪。"""
from bisect import bisect_left, bisect_right
from fractions import Fraction as F
import hashlib, json
import numpy as np
from basic import check, cut_pcm, expected, plan

RATE = 48000

def audio(pcm):
    x=np.asarray(pcm)
    check(x.ndim in (1,2) and (x.ndim==1 or x.shape[1] in (1,2)) and
          x.dtype.kind=='f' and np.isfinite(x).all(), '需有穷的浮点 PCM')
    return x

def scan(pcm, db=-35, min_ms=120):
    """返回剪后 PCM 中半开区间的采样编号。双声道任一有声便排除。"""
    x=audio(pcm)
    check(-100<=db<0 and min_ms>0,'请核本篇录音门限')
    low=np.abs(x)<10**(db/20)
    if x.ndim==2: low=low.all(axis=1)
    edges=np.flatnonzero(np.diff(low,prepend=False,append=False)).reshape(-1,2)
    return [(int(a),int(b)) for a,b in edges if b-a>=min_ms*48]

def original(base):
    hz=base['hz']
    return [(F(c['start'],hz),F(c['end'],hz),c['kind'],c['why']) for c in base['cuts']]

def validate(pts,base,pcm):
    pcm=audio(pcm)
    hz=base['hz']
    check(hz>0 and RATE%hz==0 and 'guards' in base, '从原保护表重新生成基础计划')
    step=RATE//hz
    check(len(pcm)==pts[-1]*step,'源音轨长度不符')
    guard=[(F(a,hz),F(b,hz)) for a,b in base['guards']]
    cuts=original(base)
    rebuilt=plan(pts,hz,cuts,guard)
    check(all(rebuilt[k]==base[k] for k in ('keep','cuts','source_end','source_frames','frames','output_ticks')),'需同一源帧计划')
    return pcm,step,guard,cuts

def batch(pts,base,pcm,review=None,*,source,verified_id=None,db=-35,min_ms=120):
    """先不传 review。复核后携带首次 id 与逐点听看决定，变更须重听。"""
    hz=base['hz']
    pcm,step,guard,cuts=validate(pts,base,pcm)
    digest=hashlib.sha256()
    with open(source,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):digest.update(block)
        check(f.tell()>0,'空源文件')
    digest.update(json.dumps([hz,base['guards'],cuts,pcm.shape,pcm.dtype.str,db,min_ms],default=str).encode())
    digest.update(np.asarray(pts,dtype='<i8').tobytes())
    digest.update(np.ascontiguousarray(pcm))
    identity=digest.hexdigest()
    check(not review or verified_id==identity,'底版指纹与听看记录不符，须重新审核')
    bounds=expected(pts,base)
    joints=[k['out'] for k in base['keep']]+[base['output_ticks']]
    intervals=scan(cut_pcm(pcm,step,base),db,min_ms)
    review=review or {}
    check(set(review).issubset(intervals),'旧选点与本次扫描结果不符')
    rows=[]
    for a,b in intervals:
        row=dict(identity=identity,samples=[a,b],ms=round((b-a)/48,3),status='保留',why='未指定收短')
        rows.append(row)
        if (a,b) not in review: continue
        left,right,reason,cross=review[a,b]
        if min(left,right)<60 or not reason.strip():
            row.update(why='两端余量或听看依据不足')
            continue
        i=bisect_left(bounds,F(a+48*left,step))
        j=bisect_right(bounds,F(b-48*right,step))-1
        if i>=j:
            row.update(why='余量内无完整帧')
            continue
        x,y=bounds[i],bounds[j]
        nearby=[z for z in joints if x*step-14400<z*step<y*step+14400]
        if a==0 or b==bounds[-1]*step or (nearby and
                (cross is not True or len(nearby)!=1 or not x<=nearby[0]<=y)):
            row.update(why='首尾、旧切口旁短跳或跨接点未核')
            continue
        parts=[]
        for k in base['keep']:
            offset=k['start']-k['out']
            u,v=max(k['start'],x+offset),min(k['end'],y+offset)
            if u<v: parts.append((F(u,hz),F(v,hz),'缩气口',reason))
        trial=plan(pts,hz,parts,guard)
        if trial['preserved'] or pts[-1]-trial['output_ticks']!=y-x:
            row.update(why='保护段或源帧冲突，整处保留')
            continue
        cuts.extend(parts)
        row.update(status='试收',why=reason,trim=[x,y],source=trial['cuts'],
                   remain_ms=round((b-a-(y-x)*step)/48,3))
    cuts.sort()
    result=plan(pts,hz,cuts,guard)
    check(not result['preserved'] and base['output_ticks']-result['output_ticks']==
          sum(r['trim'][1]-r['trim'][0] for r in rows if 'trim' in r),'须复核源帧交接')
    return result,rows,cuts,guard
