"""Extract an unlabelled proof sheet. One row per shot, three frames per row."""
import argparse
from pathlib import Path
import re
import subprocess


def mask(box, row=None):
    x, y, w, h = map(float, box.split(","))
    if not (0 <= x < x+w <= 1 and 0 <= y < y+h <= 1):
        raise ValueError("遮挡框使用画幅内的 x,y,宽,高 比例。")
    when = "" if row is None else f":enable='between(n,{3*row},{3*row+2})'"
    return f"drawbox=iw*{x}:ih*{y}:iw*{w}:ih*{h}:0x808080:fill{when}"


def sheet(video, output, rows, common=()):
    if not video.is_file() or output.suffix.lower() != ".png" or output.exists():
        raise ValueError("请指定本地视频和全新的 PNG 路径。")
    frames, filters = [], [mask(box) for box in common]
    for row, (numbers, *extra) in enumerate(rows):
        triple = list(map(int, numbers.split(",")))
        if len(triple) != 3:
            raise ValueError("每镜取三个帧号。")
        frames.extend(triple)
        filters.extend(mask(box, row) for box in extra)
    if not frames or min(frames) < 0 or frames != sorted(set(frames)):
        raise ValueError("按播放顺序传入从零开始、严格递增的帧号。")
    select = "+".join(f"eq(n,{n})" for n in frames)
    filters = [f"select='{select}'", *filters, "showinfo=checksum=0",
               "scale=270:-2:flags=area", f"tile=3x{len(rows)}:padding=4:color=0x303030"]
    result = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats",
                             "-i", str(video.resolve()), "-map", "0:v:0", "-an",
                             "-vf", ",".join(filters), "-frames:v", "1",
                             "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-500:])
    found = len(re.findall(rb"Parsed_showinfo_[^\n]*?\bn:\s*\d+\s+pts:", result.stderr))
    if found != len(frames) or not result.stdout.startswith(b"\x89PNG"):
        raise ValueError(f"需 {len(frames)} 帧，实际读取 {found} 帧，请核对帧号。")
    with output.open("xb") as dest:
        dest.write(result.stdout)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--row", action="append", nargs="+", required=True,
                   help="起势帧,接触帧,结果帧 后可接该行的遮挡框")
    p.add_argument("--hide", action="append", default=[], help="公共遮挡框 x,y,宽,高，均为比例")
    args = p.parse_args()
    try:
        sheet(args.video, args.output, args.row, args.hide)
    except (ValueError, OSError) as error:
        p.error(str(error))
