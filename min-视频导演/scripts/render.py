"""Local full-frame director proofs. Source and camera times are integer stream PTS."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable
import os
import subprocess

import av
import numpy as np


@dataclass(frozen=True)
class Shot:
    start: int
    stop: int
    kind: str
    paint: Callable  # (native_yuv420p, timeline_pts) -> native_yuv420p


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def select(shots, pts, scope, exclude=()):
    """Return non-overlapping shots. No silent trimming or implicit effects."""
    keys = set(pts)
    lo, hi = scope
    _check(lo in keys and hi in keys and lo < hi, 'Scope must use existing frame boundaries')
    active = sorted((s for s in shots if s.kind not in exclude), key=lambda s: s.start)
    last = lo
    for s in active:
        _check(s.kind and callable(s.paint), 'Missing kind or compositor')
        _check(s.start in keys and s.stop in keys and last <= s.start < s.stop <= hi,
               f'{s.kind}: overlap, out of scope or not a frame boundary')
        last = s.stop
    return active


def _picture(v):
    c = v.codec_context
    _check(c.pix_fmt == 'yuv420p' and (c.colorspace, c.color_primaries, c.color_trc, c.color_range)
           == (1, 1, 1, 1), 'Use the dedicated pipeline for non-BT.709 limited yuv420p')
    _check(v.sample_aspect_ratio in (None, 1) and v.time_base.numerator == 1, 'Unsupported SAR or clock')
    return v.width, v.height, v.time_base


def _read(path):
    with av.open(str(path)) as f:
        _check(len(f.streams.video) == len(f.streams.audio) == 1, 'Expected one picture and one sound stream')
        v, a = f.streams.video[0], f.streams.audio[0]
        _check(v.start_time == a.start_time == 0 and v.duration and a.codec_context.name == 'aac',
               'Use a zero-based timeline with AAC sound')
        frames, sound = [], []
        for pkt in f.demux(v,a):
            if pkt.pts is None:
                continue
            if pkt.stream.index == v.index:
                frames.append(pkt.pts)
            else:
                sound.append((pkt.pts * a.time_base, sha256(bytes(pkt)).digest()))
        frames.sort()
        _check(frames and frames[0] == 0 and len(set(frames)) == len(frames) and
               v.duration > frames[-1] and sound, 'Incomplete or duplicate timestamps')
        return _picture(v), frames + [v.duration], sound


def _encode(path, src, spec, pts, mapped, lut, plan, nav):
    width, height, tb = spec
    durations = dict(zip((t-pts[0] for t in pts), np.diff(pts).tolist()))
    options = {'video_track_timescale': str(tb.denominator), 'movie_timescale':'48000'}
    with av.open(str(src)) as raw, av.open(str(path),'w',format='mp4',options=options) as target:
        cam = raw.streams.video[0]
        _check(_picture(cam) == spec, 'Camera and timeline differ in size or clock')
        raw.seek(mapped[0],stream=cam)
        frames = raw.decode(cam)
        v = target.add_stream('libx264',rate=cam.guessed_rate or 24)
        v.width,v.height,v.pix_fmt = width,height,'yuv420p'
        c = v.codec_context
        v.time_base = c.time_base = tb
        c.max_b_frames = 0
        c.thread_count = 4
        c.color_range = c.colorspace = c.color_primaries = c.color_trc = 1
        v.options = {'preset':'faster','crf':'14','profile':'high',
                     'x264-params':'keyint=48:bframes=0:threads=4:colorprim=bt709:transfer=bt709:colormatrix=bt709'}

        def send(frame):
            for pkt in v.encode(frame):
                pkt.duration = durations[pkt.pts]
                target.mux(pkt)

        for t, q in zip(pts, mapped):
            fr = next((x for x in frames if x.pts >= q),None)
            _check(fr is not None and fr.pts == q and not getattr(fr, 'rotation', 0), f'Bad source frame at {q}')
            y = fr.to_ndarray(format='yuv420p').copy()
            if lut is not None:
                y[:height] = lut[y[:height]]
            s = next((s for s in plan if s.start <= t < s.stop),None)
            if s:
                y = s.paint(y,t)
            if nav:
                y = nav(y,t,s.kind if s else None)
            _check(y.shape == (height*3//2,width) and y.dtype == np.uint8, 'Invalid layer size or format')
            frame = av.VideoFrame.from_ndarray(y,format='yuv420p')
            frame.pts,frame.time_base = t-pts[0],tb
            send(frame)
        send(None)


def render(timeline, dest, shots, *, scope, exclude=(), begin=0, until=None,
           camera=None, mapping=None, luma=None, nav=None):
    """Use timeline ticks for both the proof range and callbacks. Scope limits shot callbacks. A nav callback applies to the entire proof."""
    dest = Path(dest)
    _check(not dest.exists() and dest.suffix.lower() in ('.m4v','.mp4'), 'Choose a new MP4 or M4V file')
    spec, pts, sound = _read(timeline)
    tb = spec[2]
    end = pts[-1] if until is None else until
    _check(end in pts[1:], 'Unknown end boundary')
    _check(begin in pts and begin < end, 'Unknown start boundary')
    full = begin == 0 and end == pts[-1]
    pts = pts[pts.index(begin):pts.index(end)+1]
    plan = select(shots,pts,scope,exclude)
    _check((camera is None) == (mapping is None), 'Camera and mapping must be supplied together')
    mapped = pts[:-1] if mapping is None else [mapping[t] for t in pts[:-1]]
    _check(all(x<y for x,y in zip(mapped,mapped[1:])), 'Map must follow source order')
    if luma is not None:
        _check(len(luma)==256 and all(isinstance(x,int) and 0<=x<=255 for x in luma), 'Bad Y LUT')
        luma = np.asarray(luma,dtype='uint8')
    with TemporaryDirectory(dir=dest.parent) as tmp:
        media, final = Path(tmp)/'video.mp4',Path(tmp)/'proof.mp4'
        _encode(media,camera or timeline,spec,pts,mapped,luma,plan,nav)
        ff = ['ffmpeg','-nostdin','-v','error','-xerror','-n']
        trim = ['-ss', f'{float(begin*tb):.9f}'] if begin else []
        if not full:
            trim += ['-t', f'{float((end-begin)*tb):.9f}']
        audio_src = timeline
        if begin:
            # Seek on the AAC clock. Seeking inside a video container can prepend
            # all packets from the preceding video keyframe to a short proof.
            audio_src = Path(tmp)/'audio.mp4'
            subprocess.run(ff+['-i',str(timeline),'-map','0:a:0','-map_chapters','-1',
                               '-map_metadata','-1','-c','copy','-movie_timescale','48000',
                               str(audio_src)],check=True)
        subprocess.run(ff+['-i',str(media)]+trim+['-i',str(audio_src),'-map','0:v:0','-map','1:a:0',
                       '-map_metadata','-1','-map_chapters','-1','-c','copy','-video_track_timescale',
                       str(tb.denominator),'-movie_timescale','48000','-movflags','+faststart',str(final)],check=True)
        start_time = begin*tb
        first = max((i for i,(t,_) in enumerate(sound) if t<=start_time),default=0) if begin else 0
        expected = sound if full else [(t-start_time,h) for t,h in sound[first:] if t < end*tb]
        spec2,ticks2,audio2 = _read(final)
        _check(spec2 == spec and ticks2 == [t-begin for t in pts], 'Video clock, frame count or dimensions changed')
        _check(audio2 == expected, f'Audio differs from original ({len(audio2)}/{len(expected)} packets)')
        subprocess.run(ff+['-i',str(final),'-map','0:v','-map','0:a','-f','null','-'],check=True)
        os.link(final,dest)
    return dict(frames=len(pts)-1,seconds=float((end-begin)*tb),audio_packets=len(expected),
                layers=[(s.kind,s.start,s.stop) for s in plan],bytes=dest.stat().st_size)
