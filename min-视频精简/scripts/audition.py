"""仅制作内容取舍的原速 A/B 试听，不改写基础时间线。"""
import wave
from pathlib import Path
import numpy as np
from basic import check, expected, cut_pcm
from rhythm import validate

def audition(path, pts, base, pcm, ticks, *, before, cost, reason):
    """ticks 为同一基础版上的 (试听开始, 试删起, 试删止, 试听结束)。"""
    hz=base['hz']
    pcm,step,_,_=validate(pts,base,pcm)
    s,a,b,e=ticks
    check(0<=s<a<b<e<=base['output_ticks'] and set(ticks)<=set(expected(pts,base)),
          '同一基础版需四个有序帧界')
    check(all(v.strip() for v in (before,cost,reason)), '需说明作用、取舍和替代依据')
    spans=[]
    for k in base['keep']:
        d=k['start']-k['out']
        u,v=max(k['start'],a+d),min(k['end'],b+d)
        if u<v:spans.append([u,v])
        left,right=max(k['start']*step,(a+d)*step-96),min(k['end']*step,(b+d)*step+96)
        check(left>=right or not any(left<y*step and right>x*step for x,y in base['guards']),
              '试删或淡化会触及保护区')
    check(sum(v-u for u,v in spans)==b-a, '源映射不完整')
    data=cut_pcm(pcm,step,base)
    first=data[s*step:e*step]
    p=data[s*step:a*step].copy()
    q=data[b*step:e*step].copy()
    check(min(len(p),len(q))>=24000,'两侧至少各带半秒语境')
    ramp=np.linspace(0,1,96,dtype=np.float32).reshape((96,)+(1,)*(data.ndim-1))
    p[-96:]*=ramp[::-1]
    q[:96]*=ramp
    gap=np.zeros((38400,)+data.shape[1:],dtype=np.float32)
    full=np.concatenate([first,gap,p,q])
    path=Path(path)
    check(path.suffix.lower()=='.wav' and not path.exists(),'试听另存 WAV')
    payload=(np.clip(full,-1,1)*32766).astype('<i2').tobytes()
    with path.open('xb') as fd, wave.open(fd,'wb') as f:
        f.setparams((1 if data.ndim==1 else data.shape[1],2,48000,0,'NONE',''))
        f.writeframes(payload)
    with wave.open(str(path)) as f:
        check(f.getnframes()==len(full) and f.readframes(len(full))==payload,'试听读回不符')
    return dict(status='只供试听',hz=hz,ticks=ticks,source_spans=spans,role=before,
                cost=cost,reason=reason,second=(e-s)/hz+.8,join=(e-s+a-s)/hz+.8,
                saved=(b-a)/hz,total=len(full)/48000)
