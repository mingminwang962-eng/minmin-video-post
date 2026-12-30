"""只计算一条完整、原速近景的落点。所有时间用同一单位，结果为 Fraction。"""
from fractions import Fraction


def _time(value):
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"无效时间：{value!r}") from None


def fit_shot(duration, actions, allowed, frame_pts=None):
    """actions 为 (素材动作点, 发声起, 发声止[, 重音点]) 列表，allowed 为可覆盖区间列表。
    输入区间均左闭右开。ranges 各项为 (最早起点, 起点上界, 上界是否可取)。
    frame_pts 只限定起点。无重音取最早，有重音按重音推算起点的均值选帧。
    未给出实帧且目标在开区间右界或其外时，以该区间中点作试排候选。
    """
    length = _time(duration)
    if length <= 0:
        raise ValueError("素材时长须大于零")
    lower, upper, targets, offsets = float("-inf"), float("inf"), [], []
    for row in actions:
        if len(row) not in (3, 4):
            raise ValueError("每个动作须给出素材动作点、发声起止和可选的重音点")
        at, a, b = map(_time, row[:3])
        if not 0 <= at < length or a >= b:
            raise ValueError("动作点须在素材内，发声起点须早于终点")
        offsets.append(at)
        lower, upper = max(lower, a - at), min(upper, b - at)
        if len(row) == 4 and row[3] is not None:
            targets.append(_time(row[3]) - at)

    windows = []
    for a, b in sorted((_time(a), _time(b)) for a, b in allowed):
        if a >= b:
            raise ValueError("可覆盖区间起点须早于终点")
        if windows and a <= windows[-1][1]:
            a, previous_end = windows.pop()
            b = max(b, previous_end)
        windows.append((a, b))

    ranges = []
    for a, b in windows:
        lo, last = max(a, lower), b - length
        # 整条近景可以恰好结束在授权终点，动作不能落在发声终点。
        if lo <= last and lo < upper:
            ranges.append((lo, min(last, upper), last < upper))
    if not ranges:
        reason = "各动作的起点范围没有交集" if lower >= upper else "授权区间内无法连续容纳整条近景并对齐动作"
        return dict(ranges=[], start=None, reason=reason)

    target = sum(targets) / len(targets) if targets else ranges[0][0]
    if frame_pts is None:
        choices = []
        for lo, hi, closed in ranges:
            if target >= hi and not closed:
                choices.append((lo + hi) / 2)
            else:
                choices.append(min(max(lo, target), hi))
    else:
        choices = [t for t in map(_time, frame_pts)
                   if any(lo <= t < hi or (closed and t == hi) for lo, hi, closed in ranges)]
        if not choices:
            return dict(ranges=ranges, start=None, reason="可行起点范围内没有原片帧点")
    start = min(choices, key=lambda t: (abs(t - target), t))
    return dict(ranges=ranges, start=start, end=start + length, hits=[start + at for at in offsets])
