"""Build release packages and site files. No uploads or changes to any installed Skills."""
import hashlib, json, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT/'VERSION').read_text().strip()
STEM = 'minmin-video-post'
BASE = 'https://tools.minmin11538.cn/video-post/'
ITEMS = json.loads((ROOT/'catalog.json').read_text())
COMMON = ['VERSION','README.md','INSTALL.md','PROVENANCE.md','RIGHTS.md','CONTENT-LICENSE.md','PUBLIC-ASSETS.md','LICENSE','CC-BY-NC-4.0.txt','install.py','contact/wechat-min11538.jpg']
def data(obj):
    return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def prompt(item,skills):
    label=item['name']
    directory='/video-post/'+(item['key']+'/' if item['key'] else '')
    return f"""请帮我安装「{label}」Skill。
来源为 tools[.]minmin11538[.]cn 的 {directory} 目录。将 [.] 还原为英文句点，通过 HTTPS 读取 install.md 和 release.json。只接受 published 正式发行。页面未上线或缺少校验时停止，不搜索替代地址。
核对本次范围为{'、'.join(skills)}。验证 ZIP 字节数、SHA-256、根目录和技能入口，阅读包内 INSTALL.md 和实际 SKILL.md。优先安装到当前助手的当前用户全局技能目录，保持完整同级目录，检查所需依赖。权限或能力不足请说明范围，不提权。
同版相同内容跳过。同名来源不明或文件改动时保留原样。只在我确认升级后备份并更新所选项，保留配置、素材、工程和未选工具。不自动上传、发布或调用付费服务。
请说明是否需刷新对话、如何选用、首次调用和通过标志。第一句可以发“{item['ask']}”\n首用通过标准是{item['done']}不能真实调用时标明待验证。"""

def pack(item,group,folder):
    key=item['key']
    sub=(key+'/') if key else ''
    link=BASE+sub
    name=STEM+('-'+key if key else '')
    archive=name+'-v'+VERSION+'.zip'
    (folder/'downloads').mkdir(parents=True)
    files={p:(ROOT/p).read_bytes() for p in COMMON}
    trees={}
    skills=[]
    for s in group:
        k=s['name']
        directory=ROOT/k
        if directory.is_symlink(): raise ValueError(k)
        tree=trees[k]={}
        # Entry list is a positive allowlist prepared alongside the source.
        for rel in ALLOW[k]:
            p=directory/rel
            if p.is_symlink() or directory not in p.resolve().parents: raise ValueError(p)
            blob=p.read_bytes()
            files[k+'/'+rel]=blob
            tree[rel]=sha(blob)
        if f'version: "{VERSION}"' not in files[k+'/SKILL.md'].decode(): raise ValueError(k)
        skills.append(dict(name=k,path=k,version=VERSION,dependencies=s['deps']))
    files['bundle.json']=data(dict(family=STEM,version=VERSION,release_status='published',files=trees))
    z=folder/'downloads'/archive
    with zipfile.ZipFile(z,'x') as writer:
        for path,b in sorted(files.items()):
            f=zipfile.ZipInfo(name+'/'+path,date_time=(2026,1,1,0,0,0))
            f.create_system=3
            f.external_attr=0o100644<<16
            writer.writestr(f,b)
    digest=sha(z.read_bytes())
    checksum=digest+'  '+archive+'\n'
    (folder/'downloads'/'SHA256SUMS').write_text(checksum)
    (folder/'SHA256SUMS').write_text(digest+'  downloads/'+archive+'\n')
    meta=dict(product=name,version=VERSION,release_status='published',archive_root=name,
        skill_entry=item['name']+'/SKILL.md',skills=skills,dependencies=sorted(set(d for s in group for d in s['deps'])),
        bytes=z.stat().st_size,sha256=digest,download_url=link+'downloads/'+archive,instructions_url=link+'install.md')
    (folder/'release.json').write_bytes(data(meta))
    text=prompt(item,trees)
    (folder/'install.md').write_text('# '+item['name']+' · '+item['title']+'\n\n## 安装口令\n\n'+text+'\n\n'+files['INSTALL.md'].decode())
    return dict(**item,installPrompt=text,folder=sub,download=sub+'downloads/'+archive,sha256=digest,bytes=meta['bytes'])

ALLOW=json.loads((ROOT/'runtime.json').read_text())
if __name__=='__main__':
    dest=Path(sys.argv[1]).resolve()
    if ROOT==dest or ROOT in dest.parents: raise SystemExit('请指定源码外的全新输出目录')
    dest.mkdir()
    site=dest/'video-post'
    shutil.copytree(ROOT/'site',site)
    shutil.copytree(ROOT/'contact',site/'contact')
    entries=[pack(x,[x] if x['key'] else ITEMS,site/x['key']) for x in ITEMS]
    shutil.copyfile(ROOT/'RIGHTS.md',site/'RIGHTS.md')
    for filename in ['CONTENT-LICENSE.md','PUBLIC-ASSETS.md','PROVENANCE.md','LICENSE','CC-BY-NC-4.0.txt']:
        shutil.copyfile(ROOT/filename,site/filename)
    (site/'offers.js').write_bytes(b'const offers = '+data(entries))
    home=dest/'home'
    (home/'resource-previews').mkdir(parents=True)
    shutil.copyfile(ROOT/'skill-video-post-scene-v1.webp',home/'resource-previews/video-post.webp')
    card=dict(id='video-post',name='min-视频后期',shortName='视频后期',category='skill',status='published',
              skillName=ITEMS[0]['name'],url=BASE,action='查看与安装',
              description='对齐外录，剪掉废段，给口播配画面和章节进度条。',
              detail='总控从已选版本接着做，第一轮交原速基础版。导演看前五秒，进度条按定剪时长分章。',
              tags=['口播视频','四个专项'],installPrompt=entries[0]['installPrompt'],imageLabel='口播视频后期',imageNote='敏敏与红黄双星用同一根指针对齐画面和原声。',
              images=[dict(src='./resource-previews/video-post.webp',alt='敏敏和红黄双星把视频与外录对齐')])
    scene='home-20261205-fast/assets/web-20261205/skill-video-post-scene-v1.webp'
    (home/scene).parent.mkdir(parents=True)
    shutil.copyfile(ROOT/'skill-video-post-scene-v1.webp',home/scene)
    (home/'scene.draft.css').write_text('.card-video-post .card-art .skill-scene{height:96%;align-self:center;transform:none}\n')
    (home/'scene.draft.json').write_bytes(data(dict(id='video-post',categories={'video-post':'visual'},sceneNames={'video-post':'video-post'},selectedSceneVersions={'video-post':'v1'},sceneDescriptions={'video-post':card['images'][0]['alt']},path='/'+scene)))
    (home/'resource.draft.json').write_bytes(data(card))
    (home/'card.js').write_bytes(b'const card = '+data(card))
    (home/'index.html').write_text((ROOT/'card.html').read_text())
    (dest/'SHA256SUMS').write_text(''.join(r['sha256']+'  video-post/'+r['download']+'\n' for r in entries))
    print([(r['name'],r['bytes']) for r in entries])
