#!/usr/bin/env python3
"""Local trial. Without --out this command never writes media or reports."""
import sys
sys.dont_write_bytecode = True
import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

import numpy as np

from align import segment, verify_windows
from media import camera, wav_header, pcm, probe, track, run, verify_video, sha, RATE, OUT, FF


def recorder(path):
    header = wav_header(path)
    channels = 1 if header else track(probe(path), 'audio')['channels']
    if channels not in (1, 2):
        raise ValueError('多通道录音需先确认话筒通道')
    x = pcm(path, header=header)
    return x, dict(channels=channels, seconds=len(x)/RATE, sha256=sha(path),
                   header='TX02 两处长度仅在内存校正' if header else '原样')


def render(src, dst, v, report, info):
    segments = report['segments']
    channels = {info[s['audio']]['channels'] for s in segments}
    if len(channels) != 1:
        raise ValueError('分段声道不一致，需复核')
    channels = channels.pop()
    samples = np.zeros((round(report['duration']*OUT), channels), '<f4')
    for key in {s['audio'] for s in segments}:
        p = Path(key)
        if sha(p) != info[key]['sha256']:
            raise ValueError('录音已变更，重新分析')
        take = pcm(p, OUT, header=wav_header(p), channels=channels)
        for s in segments:
            if s['audio'] != key:
                continue
            i, j = round(s['start']*OUT), round(s['end']*OUT)
            k = round(s['audio_start']*OUT)
            if k < 0 or k+j-i > len(take):
                raise ValueError('48 kHz 复核发现音频覆盖不足')
            samples[i:j] = take[k:k+j-i]
            # 2 ms fades only on the sound edges of camera edits.
            fade = np.linspace(0., 1., 96)[:, None]
            samples[i:i+96] *= fade
            samples[j-96:j] *= fade[::-1]
    with tempfile.TemporaryDirectory(dir=dst.parent) as work:
        audio = Path(work)/'track.m4a'
        run(FF + ['-f', 'f32le', '-ar', str(OUT), '-ac', str(channels), '-i', 'pipe:0',
                  '-c:a', 'aac', '-b:a', '256k', '-movie_timescale', str(OUT), str(audio)],
            samples.tobytes())
        run(FF + ['-copyts', '-i', str(src), '-i', str(audio), '-map', '0:v:0', '-map', '1:a:0',
                  '-c', 'copy', '-copytb', '1', '-map_chapters', '-1', '-video_track_timescale',
                  v['time_base'].split('/')[1], '-movie_timescale', str(OUT),
                  '-movflags', '+faststart', '-f', 'mp4', str(dst)])


def check(src, v, path, report, parts):
    report['verification'] = verify_video(src, v, path, report['duration'])
    x = pcm(path)
    errors = []
    for (start, end, q), row in zip(parts, report['segments']):
        checks = verify_windows(q, x, start)
        row['output_checks'] = checks
        errors.extend(abs(c['residual_ms']) for c in checks if c['ok'])
        if not checks or any(not c['ok'] for c in checks):
            row['issues'].append('成品波形复测超限或存在不可靠声窗')
    if any(row['issues'] for row in report['segments']):
        raise ValueError('实际成品未通过声音复测')
    report['verification'].update(windows=len(errors), max_abs_ms=max(errors))


def process(src, bank, info, out, existing, index, report):
    v, duration, parts = camera(src)
    report.update(duration=duration, source_sha256=sha(src), width=v['width'], height=v['height'])
    rows, empty = [], []
    last = 0.
    for start, end, q in parts:
        if start > last:
            empty.append([last, start])
        rows.append(segment(start, end, q, bank) if not existing else dict(start=start, end=end, issues=[]))
        last = end
    if duration > last:
        empty.append([last, duration])
    report.update(segments=rows, camera_no_reference=empty)
    if existing:
        report['checked_file'] = str(existing)
        check(src, v, existing, report, parts)
        report['status'] = '仅核候选与相机参考声及画面相符，未核外录归属'
        return
    for i, row in enumerate(rows):
        if 'audio' not in row:
            continue
        for prior in rows[:i]:
            if prior.get('audio') == row['audio'] and row['audio_start'] < prior['audio_end'] - .002:
                row['issues'].append('同一录音区间倒序或重叠')
    if any(s['issues'] for s in rows):
        return
    if not out:
        report['status'] = '已定位，未导出'
        return
    if shutil.disk_usage(out).free < src.stat().st_size*2 + 2_000_000_000:
        raise ValueError('磁盘剩余空间不足')
    name = f'{index:02d}_{src.stem}_完整对轨_待听验.m4v'
    with tempfile.TemporaryDirectory(dir=out) as work:
        temp = Path(work)/'candidate.m4v'
        render(src, temp, v, report, info)
        check(src, v, temp, report, parts)
        if sha(src) != report['source_sha256']:
            raise ValueError('原片已变更，重新分析')
        # An exclusive link cannot overwrite a pre-existing deliverable.
        os.link(temp, out/name)
    report.update(status='技术候选，待听验和核嘴型', candidate=name)


def summary(results):
    lines = ['对轨复核单', '所有时间均为秒。未听验，未核嘴型。请逐段看首、中、尾及每个接点。']
    for i, r in enumerate(results, 1):
        lines.append(f"\n{i:02d}  {Path(r['source']).name}  {r['status']}")
        if 'error' in r:
            lines.append(r['error'])
        if 'candidate' in r:
            v = r['verification']
            lines.extend([r['candidate'], f"{v['windows']} 个声窗，最大偏差 {v['max_abs_ms']} 毫秒，"
                          f"{v['frame_count']} 帧，{v['size_bytes']:,} 字节。视频包一致，解码通过。"])
            if not v['under_1GB']:
                lines.append('达到十亿字节，不能直接作手机交付。')
        for s in r.get('segments', []):
            line = f"相机 {s['start']:.3f}–{s['end']:.3f}"
            if 'audio' in s:
                line += f"  →  {Path(s['audio']).name}  {s['audio_start']:.3f}–{s['audio_end']:.3f}"
            lines.append(line)
            lines.extend('  待核  '+x for x in s['issues'])
            for a, b in s.get('uncovered', []):
                lines.append(f'  外录缺口  {a:.3f}–{b:.3f}')
            for c in s.get('local_checks', []) + s.get('output_checks', []):
                if not c['ok']:
                    lines.append(f"  复查 {s['start']+c['local_s']:.3f}  {c.get('reason', '声音偏差或证据不足')}")
        for a, b in r.get('camera_no_reference', []):
            lines.append(f'相机无参考声  {a:.3f}–{b:.3f}  核有无漏话')
    return '\n'.join(lines)+'\n'


def main():
    p = argparse.ArgumentParser(description='相机视频与外录对轨。默认只读，JSON 输出到终端。')
    p.add_argument('--video', type=Path, nargs='+', required=True)
    p.add_argument('--audio', type=Path, nargs='+')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--out', type=Path, help='全新目录，仅保存技术候选和验收记录')
    mode.add_argument('--check', type=Path, help='只读核查一条已有完整对轨候选')
    a = p.parse_args()
    if a.check and (a.audio or len(a.video) != 1):
        p.error('--check 仅配一条 --video，不接受 --audio')
    if not a.check and not a.audio:
        p.error('缺少外录 --audio')
    paths = a.video + (a.audio or []) + ([a.check] if a.check else [])
    if not all(x.is_file() for x in paths):
        p.error('仅接收存在的本地文件')
    if len({x.resolve() for x in paths}) != len(paths):
        p.error('输入路径重复')
    out = a.out.resolve() if a.out else None
    if out:
        if out.exists() or a.out.is_symlink() or not out.parent.is_dir():
            p.error('请使用已有父目录下的全新输出目录')
        if any(part in ('01原始素材', '02对轨成片', '03基础精简', '发布交付') for part in out.parts):
            p.error('试用候选请独立存放，不能写入原件或正式目录')
    bank, info = {}, {}
    for path in a.audio or []:
        key = str(path.resolve())
        try:
            bank[key], info[key] = recorder(path.resolve())
        except (ValueError, KeyError, OSError) as e:
            p.error(f'{path} 无法核查，停止匹配以免漏掉备选录音。原因 {e}')
    if out:
        out.mkdir()
    batch = dict(recordings=info, results=[])
    for i, path in enumerate(a.video, 1):
        src = path.resolve()
        result = dict(source=str(src), status='待核', listening='未听验', lip_sync='未核嘴型')
        batch['results'].append(result)
        try:
            process(src, bank, info, out, a.check, i, result)
        except Exception as e:
            result['error'] = f'{type(e).__name__} {e}'
        print(path.name, result['status'], result.get('error', ''), file=sys.stderr, flush=True)
        if out:
            with (out/f'{i:02d}_验收.json').open('x', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
    data = json.dumps(batch, ensure_ascii=False, indent=2)
    if out:
        with (out/'对轨记录.json').open('x', encoding='utf-8') as f:
            f.write(data+'\n')
        with (out/'先看这里.txt').open('x', encoding='utf-8') as f:
            f.write(summary(batch['results']))
        print(out/'对轨记录.json')
    else:
        print(data)
    return 1 if any(r['status'] == '待核' for r in batch['results']) else 0


if __name__ == '__main__':
    sys.exit(main())
