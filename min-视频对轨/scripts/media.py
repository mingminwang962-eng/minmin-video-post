"""Local MP4 audio timeline, PCM decoding and verification of stream copies."""
import hashlib
import json
import struct
import subprocess as sp
from pathlib import Path

import numpy as np
from scipy import signal

RATE = 8000
OUT = 48000
FF = ['ffmpeg', '-nostdin', '-hide_banner', '-v', 'error', '-xerror', '-n']


def run(args, data=None):
    p = sp.run(args, input=data, stdout=sp.PIPE, stderr=sp.PIPE)
    if p.returncode or p.stderr.strip():
        raise ValueError(p.stderr.decode(errors='replace')[-500:] or f'{args[0]} failed')
    return p.stdout


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


def probe(path):
    return json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)]))['streams']


def track(streams, kind):
    tracks = [x for x in streams if x['codec_type'] == kind]
    if len(tracks) != 1:
        raise ValueError(f'{kind} 轨道数为 {len(tracks)}，请明确单轨来源')
    return tracks[0]


def boxes(f, start, end):
    while start < end:
        f.seek(start)
        size, kind = struct.unpack('>I4s', f.read(8))
        if size == 1:
            size = struct.unpack('>Q', f.read(8))[0]
        elif size == 0:
            size = end - start
        if not f.tell() <= start + size <= end:
            raise ValueError('无效媒体块')
        yield kind, (f.tell(), start + size)
        start += size


def edits(path):
    """Parse a single sound track. Keep movie seconds separate from media seconds."""
    with path.open('rb') as f:
        def child(span, kind):
            return next((pos for tag, pos in boxes(f, *span) if tag == kind), None)

        def body(span):
            f.seek(span[0])
            return f.read(span[1] - span[0])

        def scale(span):
            data = body(span)
            return struct.unpack_from('>I', data, 20 if data[0] else 12)[0]

        top = list(boxes(f, 0, path.stat().st_size))
        if any(kind == b'moof' for kind, _ in top):
            raise ValueError('分片媒体需先核实原始时间轴')
        movie = dict(top)[b'moov']
        movie_scale = scale(child(movie, b'mvhd'))
        for tag, tr in boxes(f, *movie):
            if tag != b'trak':
                continue
            mdia = child(tr, b'mdia')
            if body(child(mdia, b'hdlr'))[8:12] != b'soun':
                continue
            media_scale = scale(child(mdia, b'mdhd'))
            ed = child(tr, b'edts')
            el = ed and child(ed, b'elst')
            if not el:
                return []
            data = body(el)
            fmt = struct.Struct('>Qqhh' if data[0] == 1 else '>Iihh')
            if data[0] > 1 or len(data) != 8 + fmt.size * struct.unpack_from('>I', data, 4)[0]:
                raise ValueError('音轨编辑表格式异常')
            result = []
            pos = 0
            for duration, source, rate, frac in fmt.iter_unpack(data[8:]):
                if (rate, frac) != (1, 0) or source < -1 or not duration:
                    raise ValueError('遇到变速或异常媒体段，需复核')
                if source >= 0:
                    result.append((pos/movie_scale, (pos+duration)/movie_scale, source/media_scale))
                pos += duration
            if not result:
                raise ValueError('没有可用的参考声音段')
            return result
    raise ValueError('找不到相机参考声')


def wav_header(path):
    # The TX02 recorder counts both 8-byte headers in the declared lengths.
    if path.suffix.lower() != '.wav':
        return None
    size = path.stat().st_size
    with path.open('rb') as f:
        h = f.read(32776)
    if h[:4] != b'RIFF' or h[8:12] != b'WAVE':
        raise ValueError('请核查 WAV 容器')
    if int.from_bytes(h[4:8], 'little') == size - 8:
        return None
    if not (len(h) == 32776 and h[12:16] == b'fmt ' and
            struct.unpack_from('<HHIIHH', h, 20) == (1, 1, OUT, 144000, 3, 24)
            and h[32768:32772] == b'data' and (size-32776) % 3 == 0
            and int.from_bytes(h[4:8], 'little') == size
            and int.from_bytes(h[-4:], 'little') == size-32768):
        raise ValueError('未知 WAV 长度异常，保留原件待核')
    return h[:4] + struct.pack('<I', size-8) + h[8:-4] + struct.pack('<I', size-32776)


def pcm(path, rate=RATE, raw=False, header=None, channels=1):
    args = FF + (['-ignore_editlist', '1'] if raw else [])
    buf = None
    if header:
        with path.open('rb') as f:
            f.seek(len(header))
            buf = header + f.read()
    data = run(args + ['-i', 'pipe:0' if buf else str(path), '-map', '0:a:0',
                       '-ac', str(channels), '-ar', str(rate), '-f', 'f32le', 'pipe:1'], buf)
    y = np.frombuffer(data, '<f4')
    if not y.size or not np.isfinite(y).all():
        raise ValueError('音频为空或样本异常')
    if rate == RATE:
        bp = signal.butter(3, [180, 2800], fs=RATE, btype='bandpass', output='sos')
        return signal.sosfilt(bp, y).astype('f')
    return y.reshape(-1, channels)


def camera(path):
    streams = probe(path)
    v, a = track(streams, 'video'), track(streams, 'audio')
    if abs(float(v['start_time'])) > 1e-6 or v['codec_name'] not in ('h264', 'hevc'):
        raise ValueError('仅支持零起点 H.264 或 HEVC 相机视频')
    duration = float(v['duration'])
    spans = edits(path)
    ref = pcm(path, raw=bool(spans))
    if not spans:
        start = float(a['start_time'])
        spans = [(start, start + float(a['duration']), 0)]
    parts = []
    for start, end, offset in spans:
        if start < 0 or end > duration + .002 or offset + end - start > len(ref)/RATE + .002:
            raise ValueError('参考声或画面范围与编辑表不一致')
        end = min(end, duration)
        i = round(offset * RATE)
        parts.append((start, end, ref[i:i+round((end-start)*RATE)]))
    return v, duration, parts


def packets(path):
    rows = run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_packets',
                '-show_data_hash', 'sha256', '-show_entries',
                'packet=pts,dts,duration,size,flags,data_hash', '-of', 'compact', str(path)])
    if not rows or b'SHA256:' not in rows:
        raise ValueError('无法取得视频包校验值')
    return rows


def verify_video(src, v, dst, duration):
    streams = probe(dst)
    u, a = track(streams, 'video'), track(streams, 'audio')
    if len(streams) != 2:
        raise ValueError('候选包含额外轨道')
    keys = ('codec_name width height pix_fmt sample_aspect_ratio color_range color_space '
            'color_transfer color_primaries field_order time_base start_pts duration_ts nb_frames').split()
    diffs = [key for key in keys if v.get(key) != u.get(key)]
    def rotation(s):
        return [x['displaymatrix'] for x in s.get('side_data_list', []) if 'displaymatrix' in x]
    if diffs or rotation(v) != rotation(u):
        raise ValueError('画幅、方向、色彩、帧数或时序变化 ' + str(diffs))
    rows = packets(dst)
    if packets(src) != rows:
        raise ValueError('视频包内容、顺序或时间戳与原片不同')
    if abs(float(a['start_time'])) > .0001 or abs(float(a['duration']) - duration) > .002:
        raise ValueError('候选音轨起止与画面不吻合')
    run(FF + ['-i', str(dst), '-map', '0:v:0', '-map', '0:a:0',
              '-fps_mode', 'passthrough', '-enc_time_base:v', v['time_base'], '-f', 'null', '-'])
    return dict(video_exact=True, full_decode=True, packets=rows.count(b'packet|'),
                frame_count=int(u['nb_frames']), packet_table_sha256=hashlib.sha256(rows).hexdigest(),
                time_base=u['time_base'], audio_duration=float(a['duration']), channels=a['channels'],
                size_bytes=dst.stat().st_size, sha256=sha(dst), under_1GB=dst.stat().st_size < 10**9)
