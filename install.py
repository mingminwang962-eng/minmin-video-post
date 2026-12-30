"""Offline installer. Read-only by default. Use verified archives and an explicit user skills directory."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

NAMES = {'min-视频'+s for s in ('后期','对轨','精简','导演','进度条')}

def tree(p):
    if p.is_symlink() or not p.is_dir():
        raise ValueError(f'请保留这个未知目录并核实来源 {p}')
    files = {}
    for f in sorted(p.rglob('*')):
        if f.is_symlink() or not (f.is_file() or f.is_dir()):
            raise ValueError(f'不能合并链接或特殊文件 {f}')
        if f.is_file():
            files[f.relative_to(p).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return files

def read(root):
    data = json.loads((root/'bundle.json').read_text(encoding='utf8'))
    v = tuple(map(int,data['version'].split('.')))
    if len(v)!=3 or data['family']!='minmin-video-post' or not data['files']:
        raise ValueError('请核对包来源和版本')
    names = set(data['files'])
    if names != NAMES and not (len(names)==1 and names < NAMES and 'min-视频后期' not in names):
        raise ValueError('包范围错误')
    for name,files in data['files'].items():
        if 'SKILL.md' not in files or files!=tree(root/name):
            raise ValueError('文件与清单不一致 '+name)
    return v,data['files']

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dest',type=Path,required=True,help='已核实的当前用户技能父目录')
    ap.add_argument('--apply',action='store_true',help='明确执行本次安装计划')
    ap.add_argument('--previous',type=Path,action='append',default=[],help='已验证的旧版解包根目录，可多次指定')
    ap.add_argument('--backup',type=Path,help='升级时必须指定扫描范围外、同磁盘的全新备份目录')
    a=ap.parse_args()
    root=Path(__file__).resolve().parent
    dest=a.dest.expanduser().resolve()
    if dest==root or dest in root.parents or root in dest.parents or a.dest.is_symlink():
        ap.error('请指定独立的目标目录')
    version,files=read(root)
    old=[read(p.expanduser().resolve()) for p in a.previous]
    actions={}
    existing={}
    for name,expected in files.items():
        target=dest/name
        if not target.exists() and not target.is_symlink():
            actions[name]='新增'
            continue
        seen=tree(target)
        if seen==expected:
            actions[name]='相同，保留'
        elif any(v<version and parts.get(name)==seen for v,parts in old):
            actions[name]='备份后更新'
            existing[name]=seen
        else:
            ap.error(f'{name} 同名内容有差异，未更改任何技能。请核实来源、版本和自定义内容')
    if existing:
        backup=a.backup.expanduser().resolve() if a.backup else None
        if not backup or backup.exists() or a.backup.is_symlink() or not backup.parent.is_dir() or any(q==backup or q in backup.parents for q in [dest,root]) or backup.parent.stat().st_dev!=dest.stat().st_dev:
            ap.error('升级需要同磁盘、技能目录外的全新备份路径')
    print(json.dumps(actions,ensure_ascii=False))
    todo=[n for n in files if actions[n]!='相同，保留']
    if not a.apply or not todo: return
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.video-post-') as scratch:
        tmp=Path(scratch)
        for n in todo:
            shutil.copytree(root/n,tmp/n)
            if tree(tmp/n)!=files[n]: raise ValueError('暂存校验失败 '+n)
        moved,added=[],[]
        if existing: backup.mkdir()
        try:
            for n in todo:
                target=dest/n
                if n in existing:
                    if tree(target)!=existing[n]: raise ValueError('现场已变化 '+n)
                    target.rename(backup/n)
                    moved.append(n)
                if target.exists() or target.is_symlink(): raise FileExistsError(str(target))
                (tmp/n).rename(target)
                added.append(n)
            for n in files:
                if tree(dest/n)!=files[n]: raise ValueError('读回失败 '+n)
        except BaseException:
            for n in reversed(added):
                if tree(dest/n)==files[n]: (dest/n).rename(tmp/n)
            for n in reversed(moved):
                if not (dest/n).exists() and not (dest/n).is_symlink(): (backup/n).rename(dest/n)
            raise
    print('文件已读回。请在当前助手中验证识别和首次调用。')

if __name__=='__main__': main()
