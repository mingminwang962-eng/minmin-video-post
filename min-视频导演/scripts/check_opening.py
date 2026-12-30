"""Read presentation times for manually identified opening frames. No media writes."""
import argparse
from fractions import Fraction


def check(pts, overview, face=None, keyword_first=None):
    """pts are seconds in display order. Frame numbers are zero-based, ends exclusive."""
    start, clear, stop = overview
    if not 0 <= start <= clear < stop < len(pts):
        raise ValueError("总览帧界无效或超出实片")
    if face is not None and not 0 <= face[0] < face[1] < len(pts):
        raise ValueError("真人帧界无效或超出实片")
    if any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("帧时间不递增，请先核对时间轴")
    duration = pts[stop] - pts[start]
    errors = []
    if duration > 1:
        errors.append("总览含转场超过 1 秒")
    limit = 2
    if keyword_first is not None:
        back, end = keyword_first
        if not 0 < back < end == start or end - back < 2:
            errors.append("关键词意象与总览之间缺少连续的全屏真人")
        else:
            limit = 5
    if pts[clear] - pts[0] >= limit or clear + 1 == stop:
        errors.append(f"前 {limit} 秒未及时看全或仅闪一帧")
    if face is None or face[0] != stop:
        errors.append("总览后没有直接回到已核实的全屏真人")
    elif face[1] - face[0] == 1:
        errors.append("真人只出现一帧")
    return duration, errors


def read_pts(path, last):
    import av
    times = []
    with av.open(path) as src:
        for frame in src.decode(video=0):
            if frame.pts is None:
                raise ValueError("缺少实帧时间")
            times.append(frame.pts * Fraction(frame.time_base))
            if len(times) > last:
                break
    return times


def main():
    parser = argparse.ArgumentParser(description="按已核实的帧号检查开头总览和回人时序")
    parser.add_argument("video")
    parser.add_argument("--overview", nargs=3, type=int, required=True,
                        metavar=("第一帧显图", "首次看全", "首次退净"))
    parser.add_argument("--face", nargs=2, type=int, metavar=("全屏真人起", "真人止"))
    parser.add_argument("--keyword-first", nargs=2, type=int,
                        metavar=("意象退净回人帧", "总览显图帧"),
                        help="仅观点片已确认演过关键词且中间有完整真人表达时使用")
    args = parser.parse_args()
    try:
        pts = read_pts(args.video, max(args.overview + (args.face or [])))
        duration, errors = check(pts, args.overview, args.face, args.keyword_first)
    except ValueError as exc:
        parser.error(str(exc))
    start, clear, stop = (pts[i] - pts[0] for i in args.overview)
    print(f"总览 {float(start):.4f}–{float(stop):.4f} 秒，含进出 {float(duration):.4f} 秒，首次看全 {float(clear):.4f} 秒")
    if args.face:
        left, right = (pts[i] - pts[0] for i in args.face)
        print(f"标注的全屏真人 {float(left):.4f}–{float(right):.4f} 秒")
    if errors:
        raise SystemExit("退回。" + "。".join(errors))
    if args.keyword_first:
        left, right = (pts[i] - pts[0] for i in args.keyword_first)
        print(f"标注的演词后、总览前真人 {float(left):.4f}–{float(right):.4f} 秒")
    print("帧界通过。仍须按原速确认所选意象贴合原意、总览可辨、每次回人讲完短句或完成反应。")


if __name__ == "__main__":
    main()
