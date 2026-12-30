"""Local preferences and per-film checks. Does not call any generation service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

DEFAULT = dict(enabled=False, count=3, reference="", fingerprint="")


def settings_path(profile):
    if not re.fullmatch(r"[\w-]{1,64}", profile):
        raise ValueError("请用文字、数字、下划线或短横线命名创作者。")
    # macOS often folds filename case. Keep names distinct even there.
    key = hashlib.sha256(profile.encode()).hexdigest()
    return Path.home() / ".config" / "min-video-director" / (key + ".json")


def read(path):
    if not path.exists():
        return DEFAULT.copy()
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.keys() != DEFAULT.keys()
            or any(type(data[k]) is not type(v) for k, v in DEFAULT.items())
            or not 1 <= data["count"] <= sys.maxsize):
        raise ValueError("个人设置损坏，暂停画图。请先检查本地配置。")
    return data


def image_id(path):
    from PIL import Image
    file = Path(path)
    if not path or not file.is_file():
        raise ValueError("请重新选择本机存在的个人参考图或情景图。")
    with Image.open(file, formats=["PNG", "JPEG", "WEBP"]) as im:
        if getattr(im, "is_animated", False):
            raise ValueError("请选择 PNG、JPEG 或 WebP 静态图。")
        pixels = im.convert("RGBA")
        return hashlib.sha256(str(im.size).encode() + pixels.tobytes()).hexdigest()


def persist(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)
    if read(path) != data:
        raise ValueError("保存后读回不一致，请重新加载。")


def run(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["show", "save", "resolve"])
    p.add_argument("--profile", default="default")
    state = p.add_mutually_exclusive_group()
    state.add_argument("--on", dest="enabled", action="store_true", default=None)
    state.add_argument("--off", dest="enabled", action="store_false")
    p.add_argument("--count", type=int)
    p.add_argument("--reference", help="已选原图路径，传空字符串可清除")
    p.add_argument("--included", nargs="*", help="导出片实际用到的各场景原件")
    args = p.parse_args(argv)
    changes = [args.count, args.enabled, args.reference]
    if args.action == "show" and any(v is not None for v in changes):
        p.error("读取设置请勿带改动。")
    if args.included is not None and args.action != "resolve":
        p.error("核对实用张数只用于 resolve。")
    if args.count is not None and not 1 <= args.count <= sys.maxsize:
        p.error(f"张数应在 1 至 {sys.maxsize} 之间。停用请用 --off。")
    path = settings_path(args.profile)
    data = read(path)
    if args.enabled is not None:
        data["enabled"] = args.enabled
    if args.count is not None:
        data["count"] = args.count
    if not data["enabled"] and args.reference and args.action == "save":
        raise ValueError("关闭时保留原配置，启用后再选择新母版。")
    if args.reference is not None and (data["enabled"] or args.action == "save"):
        data["reference"] = str(Path(args.reference).expanduser().resolve()) if args.reference else ""
        data["fingerprint"] = ""
    if args.action == "show":
        return data
    if data["enabled"]:
        digest = image_id(data["reference"])
        if args.reference is None and digest != data["fingerprint"]:
            raise ValueError("参考图内容已变化，请核对身份后重新选择。")
        data["fingerprint"] = digest
    if args.action == "save":
        persist(path, data)
        return read(path)
    target = data["count"] if data["enabled"] else 0
    plan = dict(profile=args.profile, enabled=data["enabled"], target=target,
                reference=data["reference"] if target else None)
    if args.included is not None:
        if not target and args.included:
            raise ValueError("本篇已关，导出片仍有个人情景图，请复核。")
        ids = {image_id(name) for name in args.included}
        if data["fingerprint"] in ids:
            raise ValueError("个人参考图原样贴回不能算新情景。")
        plan.update(distinct=len(ids), count_matches=len(ids) == target,
                    actual_frames_need_review=True)
    return plan


if __name__ == "__main__":
    try:
        out = run()
        print(json.dumps(out, ensure_ascii=False))
        if not out.get("count_matches", True):
            raise SystemExit(2)
    except (ValueError, OSError, ImportError) as exc:
        print(json.dumps({"enabled": False, "target": 0, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
