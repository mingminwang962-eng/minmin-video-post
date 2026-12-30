"""只查指定父目录下的四个入口，不读取正文或运行专项。"""
import argparse
import json
import stat
from pathlib import Path


NAMES = ("min-视频对轨", "min-视频精简", "min-视频导演", "min-视频进度条")


def excluded(path):
    return any(p.casefold() in {"evals", "snapshots", "project"} for p in path.parts)


def locate(name, roots):
    entries = {root / name / "SKILL.md" for root in roots}
    paths = set()
    blocked = False
    for entry in entries:
        try:
            target = entry.resolve(strict=True)
            if target not in entries or not stat.S_ISREG(target.stat().st_mode):
                blocked = True
                continue
            with target.open("rb"):
                paths.add(str(target))
        except FileNotFoundError:
            continue
        except (OSError, RuntimeError):
            blocked = True
    if len(paths) > 1:
        status = "conflict"
    elif paths:
        status = "readable"
    else:
        status = "unreadable" if blocked else "missing"
    return {"status": status, "paths": sorted(paths), "usable": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", type=Path,
                        help="只查这些专项父目录，可重复。省略时查总控同级。")
    args = parser.parse_args()
    roots = set()
    for path in args.root or [Path(__file__).resolve().parents[2]]:
        try:
            root = path.expanduser().resolve()
        except (OSError, RuntimeError) as exc:
            parser.error(str(exc))
        if not excluded(path.absolute()) and not excluded(root):
            roots.add(root)
    result = {name: locate(name, roots) for name in NAMES}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
