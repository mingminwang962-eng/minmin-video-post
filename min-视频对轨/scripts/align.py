"""Find unique waveform matches in recorder time, then check the rendered track."""
import numpy as np
from scipy.signal import correlate

from media import RATE

PEAK = .30
LIMIT = .020


def peaks(x, q):
    """Return the two strongest normalized peaks outside the same 10 ms cluster."""
    n = len(q)
    if n < RATE // 5 or len(x) < n or np.std(q) < 1e-5:
        return 0., 0, 0.
    q = q - q.mean()
    sums = np.r_[0., np.cumsum(x.astype('d')**2)]
    denom = np.sqrt(np.maximum(sums[n:] - sums[:-n], 1e-12) * np.dot(q, q))
    score = np.abs(correlate(x, q, mode='valid', method='fft')) / denom
    k = int(score.argmax())
    first = float(score[k])
    score[max(0, k-RATE//100):k+RATE//100+1] = 0
    return first, k, float(score.max())


def anchor(bank, query, t):
    candidates = []
    for path, x in bank.items():
        score, sample, other = peaks(x, query)
        candidates.append((score, path, sample, other))
    candidates.sort(key=lambda c: c[0], reverse=True)
    score, path, sample, other = candidates[0]
    runner = max(other, candidates[1][0] if len(candidates) > 1 else 0.)
    state = 'weak' if score < PEAK else ('ambiguous' if runner >= .85*score else 'unique')
    return dict(time=t, seconds=len(query)/RATE, audio=path, audio_start=sample/RATE,
                offset=sample/RATE-t, score=round(score, 4), runner_up=round(runner, 4), state=state)


def windows(q):
    length = min(4*RATE, int(len(q)*.28))
    pad = min(round(.08*RATE), len(q)//20)
    return [(i, length) for i in (pad, (len(q)-length)//2, len(q)-length-pad)]


def verify_windows(q, x, origin):
    """Sample edges and interior against the expected location, including AAC playback."""
    checks = []
    # A long correlation window can hide a missing syllable. Also scan the
    # full common span for runs of near-digital silence over active reference.
    base = round(origin*RATE)
    step = RATE//100
    blocks = min(len(q), len(x)-base)//step
    if base >= 0 and blocks >= 4:
        def rms(a):
            return np.sqrt(np.mean(a[:blocks*step].reshape(blocks, step)**2, axis=1))
        lost = (rms(q) > 1e-4) & (rms(x[base:]) < 1e-6)
        edges = np.flatnonzero(np.diff(np.r_[False, lost, False]))
        for a, b in edges.reshape(-1, 2):
            if b-a >= 4:
                checks.append(dict(local_s=int(a)/100, end_s=int(b)/100, residual_ms=None,
                                   reason='参考有声，被测近静音，需听验', ok=False))
    points = windows(q)
    n = points[0][1]
    for i in range(8*RATE, len(q)-n, 8*RATE):
        if all(abs(i-j) > RATE for j, _ in points):
            points.append((i, n))
    for i, length in sorted(points):
        pos = round(origin*RATE)+i
        lo = max(0, pos - RATE//8)
        hi = min(len(x), pos+length+RATE//8)
        value, k, other = peaks(x[lo:hi], q[i:i+length])
        dt = (lo+k-pos)/RATE
        good = value >= PEAK and other < .85*value
        checks.append(dict(local_s=i/RATE, score=round(value, 4),
                           residual_ms=round(dt*1000, 3) if good else None,
                           ok=bool(good and abs(dt) <= LIMIT)))
    return checks


def segment(start, end, q, bank):
    result = dict(start=start, end=end, issues=[])
    issues = result['issues']
    if len(q) < RATE:
        issues.append('连续参考声不足一秒，须人工定位')
        return result
    anchors = [anchor(bank, q[i:i+n], start+i/RATE) for i, n in windows(q)]
    result['anchors'] = anchors
    good = [a for a in anchors if a['state'] == 'unique']
    if any(a['state'] == 'ambiguous' for a in anchors):
        issues.append('存在重复声音或多份录音接近，无法唯一配对')
    if len(good) < 3:
        issues.append('首中尾锚点不全')
    if len(good) < 2 or len({a['audio'] for a in good}) != 1:
        issues.append('没有可靠对应或段内换录音，需分段复核')
        return result
    key = good[0]['audio']
    offsets = [a['offset'] for a in good]
    offset = float(np.median(offsets))
    spread = max(offsets) - min(offsets)
    result.update(audio=key, offset=offset, audio_start=start+offset,
                  audio_end=end+offset, spread_ms=round(spread*1000, 3))
    if spread > LIMIT:
        issues.append('段内偏移跨度超过 20 毫秒，疑似漂移或停录')
    gaps = []
    if round((start+offset)*RATE) < 0:
        gaps.append([start, min(end, -offset)])
    limit = len(bank[key])/RATE-offset
    if round((end+offset)*RATE) > len(bank[key]):
        gaps.append([max(start, limit), end])
    if gaps:
        result['uncovered'] = gaps
        issues.append('外录未覆盖整段，是否含讲话待听验')
    if not issues:
        result['local_checks'] = verify_windows(q, bank[key], start+offset)
        if not all(c['ok'] for c in result['local_checks']):
            issues.append('段内复测存在不可靠声窗或偏差超限')
    return result
