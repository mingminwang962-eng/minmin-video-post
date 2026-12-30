"""Build a portable, offline comparison of three palettes."""
import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image, ImageOps


def strings(items):
    return isinstance(items, list) and items and all(isinstance(s, str) and s.strip() for s in items)


def render(source, output):
    if output.suffix.lower() != '.html' or output.exists():
        raise ValueError('请换一个未使用的 HTML 文件名。')
    data = json.loads(source.read_text(encoding='utf-8'))
    frames, choices = data['frames'], data['choices']
    if not strings([data['title']]) or not strings(frames) or len(frames) < 3:
        raise ValueError('请写标题，并依次列出真人、示例和回到真人的画面。')
    if [c['id'] for c in choices] != list('ABC') or data['recommend'] not in list('ABC'):
        raise ValueError('请按 A、B、C 顺序提供方案，并推荐其中一项。')
    clean = dict(title=data['title'], recommend=data['recommend'], frames=frames, choices=[])
    root = source.resolve().parent
    size = None
    cache = {}
    for c in choices:
        colors, paths = c['swatches'], c['images']
        if (not strings([c['name'], c['note']]) or not strings(colors)
                or not all(re.fullmatch('#[0-9a-fA-F]{6}', s) for s in colors)):
            raise ValueError('每组请填写名称、说明和六位十六进制色值。')
        if not strings(paths) or len(paths) != len(frames):
            raise ValueError('三组图片都要逐一对应画面。')
        item = {k: c[k] for k in ('id', 'name', 'note', 'swatches')}
        item['images'] = []
        for name in paths:
            if Path(name).is_absolute() or ':' in name:
                raise ValueError('请用相对路径指定本地图片。')
            path = (root / name).resolve()
            if root not in path.parents or path.suffix.lower() not in ('.jpg', '.jpeg', '.png') or not path.is_file():
                raise ValueError('请把 JPG 或 PNG 放在清单所在目录或子目录。')
            if path not in cache:
                with Image.open(path, formats=['JPEG', 'PNG']) as original:
                    if getattr(original, 'is_animated', False):
                        raise ValueError('请使用静帧。')
                    pic = ImageOps.exif_transpose(original)
                    size = size or pic.size
                    if pic.size != size:
                        raise ValueError('全部图片尺寸要一致。')
                    # Preserve displayed pixels without embedding filenames or EXIF.
                    if pic.mode not in ('RGB', 'RGBA', 'L', 'LA'):
                        pic = pic.convert('RGBA')
                    pic.info = {k: v for k, v in pic.info.items() if k in ('icc_profile', 'transparency')}
                    buf = BytesIO()
                    pic.save(buf, 'PNG', compress_level=2)
                    cache[path] = len(clean.setdefault('pictures', []))
                    clean['pictures'].append('data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode())
            item['images'].append(cache[path])
        clean['choices'].append(item)
    payload = json.dumps(clean, separators=(',', ':')).replace('<', r'\u003c')
    with output.open('x', encoding='utf-8') as dest:
        dest.write(PAGE.replace('__DATA__', payload))


PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>配色对照</title>
<style>
*{box-sizing:border-box}
body{margin:auto;padding:24px 4vw 52px;max-width:1180px;color:#232822;background:#faf9f6;font:15px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header,nav,.row,footer,section,.colors{display:flex;align-items:center;gap:10px}
header,.row,footer{justify-content:space-between}
header{border-bottom:1px solid #252921;padding-bottom:12px;font-size:13px;letter-spacing:.12em}
h1,h2,strong{font-family:Georgia,'Songti SC',serif;margin:0}
h1{font-size:clamp(24px,3.3vw,42px);line-height:1.3;margin:20px 0 14px}
h2{font-size:20px}
nav{flex-wrap:wrap;margin:0 0 20px}
button,textarea{color:inherit;border:1px solid #d6d7d0;border-radius:7px;background:white;font:inherit;padding:8px 16px;cursor:pointer}
button:hover{border-color:#232822}
button[aria-pressed=true],#copy{background:#253b32;color:white;border-color:#253b32}
main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:2vw}
article{display:flex;flex-direction:column;gap:9px}
strong{font-size:20px}
small,p,label{color:#5b615a}
p{margin:0 0 auto}
em{font:600 12px system-ui;color:#944220}
.zoom{padding:0;border:0;position:relative;background:none}
img{display:block;width:100%;max-height:49vh;object-fit:contain}
.zoom span{position:absolute;right:6px;bottom:6px;color:white;background:#1c2420df;border-radius:4px;font-size:12px;padding:3px 7px}
.colors{gap:0;border-radius:4px;overflow:hidden;border:1px solid #0001}
i{height:12px;flex:1}
section{margin:24px 0 14px;justify-content:space-between;border-top:1px solid #acafa9;padding-top:20px}
textarea{display:block;cursor:text;width:100%;resize:vertical;padding:10px;margin:6px 0 12px;font-size:16px}
footer{flex-wrap:wrap}
#copy:disabled{opacity:.45;cursor:default}
dialog{width:fit-content;max-width:98vw;max-height:98dvh;padding:10px;border:0;border-radius:9px;background:#faf9f6}
dialog::backdrop{background:#151c19db}
dialog img{max-height:79dvh;width:auto;max-width:100%;margin:8px auto 0}
dialog .row{position:sticky;top:0;background:#faf9f6;gap:6px}
#big.full{max-width:none;max-height:none;min-width:150vw}
@media(max-width:680px){
body{padding:14px 3vw 28px;font-size:13px}
header{font-size:11px}
nav{gap:5px;margin-bottom:14px}
button{padding:9px 7px}
strong{font-size:15px}
article .row{display:block}
article .row em{display:block;min-height:17px}
article{gap:6px}
.zoom span{font-size:10px;right:2px;bottom:2px;padding:1px 4px}
h2{font-size:17px}
section{margin-top:17px;padding-top:14px}
}
</style>
<header><b>本篇配色</b><span>同一镜头 · 三种选择</span></header>
<h1></h1><nav aria-label="切换镜头"></nav><main></main>
<section><h2>想用哪一版？</h2><button id="none" aria-pressed="false">都不满意</button></section>
<label>补充或混搭
<textarea id="note" rows="2" autocomplete="off" placeholder="例如，用 A 的底色，搭配 C 的标题。"></textarea></label>
<label>回复预览<textarea id="reply" readonly rows="2" placeholder="选择一版或写下想法后，这里会出现回复。"></textarea></label>
<footer><small id="status" role="status">本页不保存选择。请复制后回到聊天发送。</small><button id="copy" disabled>复制回复</button></footer>
<dialog><div class="row"><b id="caption"></b><button id="scale">放大看字</button><button id="close">关闭</button></div><img id="big" alt="画面细节"></dialog>
<script>
const data=__DATA__;
const $=s=>document.querySelector(s);
function add(parent,tag,text=''){
  const el=document.createElement(tag);el.textContent=text;parent.append(el);return el;
}
const note=$('#note'),reply=$('#reply'),copy=$('#copy'),statusLine=$('#status'),tip=statusLine.textContent;
const dialog=$('dialog'),big=$('#big'),scale=$('#scale');
let selected=null,frame=1;
document.title=$('h1').textContent=data.title;
function refresh(){
  for(const b of [...document.querySelectorAll('.pick'),$('#none')]){
    b.setAttribute('aria-pressed',String(selected===b));
    if(b.id!=='none')b.textContent=(selected===b?'已选 ':'选 ')+b.dataset.id;
  }
  const pick=selected===null?'':selected===$('#none')?'三版都不满意。':'我选 '+selected.dataset.id+' '+selected.dataset.name+'。';
  reply.value=[pick,note.value.trim()].filter(Boolean).join(' ');
  copy.disabled=!reply.value;statusLine.textContent=tip;
}
function choose(btn){selected=selected===btn?null:btn;refresh()}
$('#none').onclick=()=>choose($('#none'));
note.oninput=refresh;
copy.onclick=async()=>{
  try{await navigator.clipboard.writeText(reply.value)}
  catch{
    reply.select();
    if(!document.execCommand('copy')){statusLine.textContent='请手动复制已选文字，回到聊天发送。';return}
  }
  statusLine.textContent='已复制，请回到聊天粘贴并发送。';
};
$('#close').onclick=()=>dialog.close();
scale.onclick=()=>{scale.textContent=big.classList.toggle('full')?'看全图':'放大看字'};
const tabs=data.frames.map((title,i)=>{
  const tab=add($('nav'),'button',title);tab.onclick=()=>show(i);return tab;
});
const views=data.choices.map(c=>{
  const col=add($('main'),'article'),head=add(col,'div');head.className='row';
  add(head,'strong',c.id+' · '+c.name);add(head,'em',c.id===data.recommend?'推荐':'');
  const zoom=add(col,'button');zoom.className='zoom';
  const img=add(zoom,'img');add(zoom,'span','放大');
  zoom.onclick=()=>{
    $('#caption').textContent=img.alt;big.src=img.src;big.className='';scale.textContent='放大看字';dialog.showModal();
  };
  const colors=add(col,'div');colors.className='colors';
  for(const hex of c.swatches)add(colors,'i').style.backgroundColor=hex;
  add(col,'p',c.note);
  const btn=add(col,'button');btn.className='pick';btn.dataset.id=c.id;btn.dataset.name=c.name;
  btn.onclick=()=>choose(btn);
  return i=>{img.alt=c.id+' '+data.frames[i];img.src=data.pictures[c.images[i]]};
});
function show(i){
  frame=i;tabs.forEach((t,k)=>t.setAttribute('aria-pressed',String(k===i)));
  views.forEach(view=>view(i));
}
show(frame);refresh();
</script></html>
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        render(args.source, args.output)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))
