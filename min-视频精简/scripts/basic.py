"""原速口播。输入是人工逐处判过的安全区间。不能据此判断某句话是否该删。"""
from bisect import bisect_left, bisect_right
from pathlib import Path
from fractions import Fraction
import os, json, subprocess, tempfile, shutil

import numpy as np

def check(ok, why):
    if not ok:
        raise ValueError(why)

def clock(path):
    data = json.loads(subprocess.check_output([
        'ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']
    video, audio = [[s for s in data if s['codec_type']==k] for k in ['video','audio']]
    check(len(video)==len(audio)==1, '需单路视频及一条已对齐声音')
    v, a = video[0], audio[0]
    check(v['start_pts']==a['start_pts']==0 and Fraction(v['time_base']).numerator==1,
          '仅支持音画零点对齐的常规时基')
    check(all(not x.get('rotation') for x in v.get('side_data_list',[])) and
          v.get('sample_aspect_ratio','1:1') in ('1:1','N/A'), '方向或像素比例需专门处理')
    check(v['pix_fmt']=='yuv420p' and v.get('color_range')=='tv' and
          all(v.get(k)=='bt709' for k in ('color_space','color_transfer','color_primaries')),
          '仅支持限幅 BT.709 yuv420p')
    hz = Fraction(v['time_base']).denominator
    rate = int(a['sample_rate'])
    check(rate==48000 and rate%hz==0 and a['channels'] in (1,2), '需可精确换算的 48 kHz 单或双声道')
    cmd = ['ffprobe','-v','error','-select_streams','v:0','-show_packets',
           '-show_entries','packet=pts','-of','csv=p=0',str(path)]
    pts = sorted(int(x.split(',')[0]) for x in subprocess.check_output(cmd,text=True).splitlines() if x.strip())
    check(pts and pts[0]==0 and len(set(pts))==len(pts) and pts[-1]<v['duration_ts'],'帧时间不完整')
    check(abs(Fraction(v['duration_ts'],hz)-a['duration_ts']*Fraction(a['time_base']))<=Fraction(1,500),
          '声音长度与视频不符')
    packets = json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
        '-show_packets','-show_entries','packet=pts,duration:packet_side_data=skip_samples,discard_padding','-of','json',str(path)]))['packets']
    check(Fraction(a['time_base'])==Fraction(1,rate),'请按音频原时基复核')
    check_audio(packets,a['duration_ts'])
    return (v['width'],v['height'],hz,rate,a['channels']), pts+[v['duration_ts']]

def check_audio(packets, duration):
    check(packets and all(x.get('duration',0)>0 for x in packets)
          and all(x['pts']+x['duration']==y['pts'] for x,y in zip(packets,packets[1:])),
          '声音包时序不连续，回完整源分段核实')
    first,last=packets[0],packets[-1]
    skip=sum(t.get('skip_samples',0) for t in first.get('side_data_list',[]))
    pad=sum(t.get('discard_padding',0) for t in last.get('side_data_list',[]))
    check(first['pts']+skip==0 and last['pts']+last['duration']-pad==duration,
          '扣除预留采样后音频起止与声明不符')

def plan(pts, hz, proposals, protect=()):
    """proposals 每条 (最早可删秒, 最晚可删终点秒, 类型, 理由)，左闭右开。"""
    check(hz>0 and len(pts)>=2 and pts[0]==0 and all(a<b for a,b in zip(pts,pts[1:])), '帧点须递增')
    def ticks(sec): return Fraction(str(sec))*hz
    guard=[(ticks(a),ticks(b)) for a,b in protect]
    check(all(0<=a<b<=pts[-1] for a,b in guard), '保留段越界')
    cuts, saved, segments = [], [], []
    previous=0
    for start,end,kind,reason in proposals:
        a,b=ticks(start),ticks(end)
        check(0<=a<b<=pts[-1] and a>=previous,'删除建议越界、乱序或重叠')
        previous=b
        i,j=bisect_left(pts,a),bisect_right(pts,b)-1
        if kind not in ('待机','长等待','重来','试起','现场交接','缩气口') or not reason.strip():
            saved.append([str(start),str(end),'不属于可删范围或理由不足'])
        elif j<=i:
            saved.append([str(start),str(end),'没有完整安全帧'])
        elif any(pts[i]<y and x<pts[j] for x,y in guard):
            saved.append([str(start),str(end),'与保留段相交'])
        else:
            cuts.append(dict(first=i,stop=j,start=pts[i],end=pts[j],kind=kind,why=reason))
    prev=out=0
    for cut in cuts+[dict(first=len(pts)-1,stop=len(pts)-1)]:
        i=cut['first']
        if prev<i:
            segments.append(dict(first=prev,stop=i,start=pts[prev],end=pts[i],out=out))
            out+=pts[i]-pts[prev]
        prev=cut['stop']
    check(out>0,'不可删空')
    return dict(guards=[(int(x),-(-y//1)) for x,y in guard],hz=hz,source_end=pts[-1],source_frames=len(pts)-1,cuts=cuts,preserved=saved,
                keep=segments,output_ticks=out,frames=sum(s['stop']-s['first'] for s in segments))

def expected(pts,p):
    return [q-k['start']+k['out'] for k in p['keep'] for q in pts[k['first']:k['stop']]]+[p['output_ticks']]

def cut_pcm(wave, samples_per_tick, p):
    check(len(wave)>=samples_per_tick*p['source_end'],'音轨短缺')
    chunks=[]
    for k in p['keep']:
        x=wave[k['start']*samples_per_tick:k['end']*samples_per_tick].copy()
        # 仅在新切点内各做 2ms 微淡入淡出，不跨词、不移位。
        fade=min(len(x)//2,96)
        if fade:
            ramp=np.linspace(0,1,fade,dtype=np.float32).reshape((fade,)+(1,)*(x.ndim-1))
            def clear(left,right):
                return not any(left<y*samples_per_tick and x*samples_per_tick<right
                               for x,y in p.get('guards',()))
            a,b=k['start']*samples_per_tick,k['end']*samples_per_tick
            if a and clear(a,a+fade): x[:fade]*=ramp
            if k['end']<p['source_end'] and clear(b-fade,b): x[-fade:]*=ramp[::-1]
        chunks.append(x)
    return np.concatenate(chunks)

def render(source,dest,proposals,protect=(),*,pcm=None,hw=False,verified=False):
    """从完整对轨版和已听判区间重算，重建全部原帧时间。另有同一对轨的原始 PCM 时可传入。"""
    source,dest=map(Path,(source,dest))
    check(verified and source.is_file(),'先验完整对轨及本轮删除依据')
    check(dest.suffix.lower() in ('.m4v','.mp4') and not dest.exists(),'另存新文件')
    spec,pts=clock(source)
    w,h,hz,rate,ch=spec
    p=plan(pts,hz,proposals,protect)
    check(p['cuts'],'没有可剪区间，沿用对轨片')
    verify_decoded(source,pts)
    target=expected(pts,p)
    check(shutil.disk_usage(dest.parent).free>p['output_ticks']/hz*2600000+2000000000,'请先核剩余空间')
    ff=['ffmpeg','-v','error','-nostdin','-xerror','-n']
    if pcm is None:
        buf=subprocess.check_output(ff+['-i',str(source),'-map','0:a:0','-f','f32le','-'])
        pcm=np.frombuffer(buf,'<f4').reshape(-1,ch)
    else:
        pcm=np.asarray(pcm,dtype='<f4')
        check(pcm.shape in [(pts[-1]*rate//hz,ch)]+([(pts[-1]*rate//hz,)] if ch==1 else []),
              '外部 PCM 与对轨片时钟或声道不一致')
    wave=cut_pcm(pcm,rate//hz,p)
    select='+'.join("gte(n,%d)*lt(n,%d)"%(c['first'],c['stop']) for c in p['cuts'])
    shifts=''.join("-gte(PTS,%d)*%d"%(c['end'],c['end']-c['start']) for c in p['cuts'])
    vf=f"select='not({select})',setpts='PTS{shifts}'"
    last=f"setts=duration=if(eq(N\\,{len(target)-2})\\,{target[-1]-target[-2]}\\,DURATION)"
    accel=['-hwaccel','videotoolbox'] if hw else []
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        f=Path(td)/'review.mp4'
        cmd=ff+['-copyts']+accel+['-threads','2','-i',str(source),'-f','f32le','-ar',str(rate),
            '-ac',str(ch),'-i','pipe:0','-filter_threads','2','-map','0:v:0','-map','1:a:0','-vf',vf,
            '-c:v','libx264','-crf','16','-preset','veryfast','-threads:v','5','-maxrate','19700k',
            '-bufsize','36M','-bf','0','-g','72','-fps_mode','passthrough','-enc_time_base:v',f'1:{hz}',
            '-bsf:v',last,'-video_track_timescale',str(hz),'-movie_timescale',str(rate),'-color_range','tv',
            '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:a','aac','-b:a','256k',
            '-map_metadata','-1','-map_chapters','-1','-moov_size','1048576',str(f)]
        subprocess.run(cmd,input=wave.tobytes(),check=True)
        s2,out=clock(f)
        check(s2==spec and out==target,'时序、帧数或规格改变')
        verify_decoded(f,target)
        subprocess.run(ff+['-i',str(f),'-map','0:a:0','-f','null','-'],check=True)
        p.update(bytes=f.stat().st_size,source=str(source),output=str(dest),size=[w,h],
                 decode=True,all_pts=True,stage='待核接点与同步')
        os.link(f,dest)
    return p

def verify_decoded(path,pts):
    import av
    with av.open(str(path)) as file:
        video=file.streams.video[0]
        video.thread_count=4
        video.codec_context.options={"err_detect":"explode"}
        decoded=[frame.pts for frame in file.decode(video=0)]
    check(decoded==pts[:-1], '实际解码帧与计划不符')
