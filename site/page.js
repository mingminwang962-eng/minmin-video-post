'use strict'
const $=selector=>document.querySelector(selector)
const modal=$('dialog')
const originHome='https://me.minmin11538.cn'
const returnTo=new URL(location.href).searchParams.get('return_to')
if(returnTo) {
  try {
    const url=new URL(returnTo)
    if(url.origin===originHome&&!url.username&&!url.password) {
      $('#back').href=url.href
      for(const a of document.querySelectorAll('nav a:not([aria-current])')){
        const jump=new URL(a.href)
        jump.searchParams.set('return_to',url.href)
        a.href=jump.href
      }
    }
  } catch {}
}
let current
function reset(){
  $('#feedback').textContent=''
  $('#fallback').value=''
  $('#fallback').hidden=true
}
function select(item) {
  current=item
  reset()
  const name=item.key?item.title:'整套'
  for(const b of $('#choices').children)b.setAttribute('aria-pressed',String(b.dataset.id===item.key))
  $('#headline').textContent=item.heading
  $('#description').textContent=item.summary
  $('#copy').textContent='复制'+name+'口令'
  $('#download').href=item.download
  $('#download').textContent='下载'+name+' ZIP'
  $('#example').textContent=item.ask
  $('#success').textContent=item.done
  $('#manual').href=item.folder+'install.md'
  $('#manifest').href=item.folder+'release.json'
  $('#sums').href=item.folder+'SHA256SUMS'
  $('#requirements').textContent='本包需要 '+(item.key?item.deps:[...new Set(offers.flatMap(x=>x.deps))]).join('、')+'。'
  $('#checksum').textContent=item.bytes.toLocaleString('zh-CN')+' 字节　SHA-256 '+item.sha256
  $('#draft').textContent=item.installPrompt
}
for(const item of offers) {
  const el=document.createElement('button')
  el.textContent=item.title
  el.dataset.id=item.key
  el.onclick=()=>select(item)
  $('#choices').append(el)
}
select(offers[0])
$('.close').onclick=()=>modal.close()
for(const button of document.querySelectorAll('.art'))button.onclick=()=>{
  const img=button.querySelector('img')
  $('#message').hidden=true
  $('#zoom').hidden=false
  $('#zoom img').src=img.src
  $('#zoom img').alt=img.alt
  $('#modalTitle').textContent=img.alt
  modal.showModal()
}
async function copyText(text){
  try{await navigator.clipboard.writeText(text);return true}catch{}
  const field=document.createElement('textarea')
  field.value=text;field.style.position='fixed';field.style.left='-200vw'
  document.body.append(field)
  try{field.select();return document.execCommand('copy')}catch{return false}finally{field.remove()}
}
$('#copy').onclick=async()=>{
  const item=current
  reset()
  const ok=await copyText(item.installPrompt)
  if(current!==item)return
  if(ok){
    $('#modalTitle').textContent=item.title+'口令已复制'
    $('#message').hidden=false
    $('#zoom').hidden=true
    modal.showModal()
  }else{
    $('#feedback').textContent=item.title+'口令未能自动复制，请手动复制下方全文。'
    const area=$('#fallback')
    area.hidden=false
    area.value=item.installPrompt
    area.focus();area.select()
  }
}
$('#contact').onclick=async()=>{
  $('#contactMsg').textContent=await copyText('min11538')?'微信号已复制':'请手动复制 min11538'
}
