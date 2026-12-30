'use strict'

// 透明 Canvas 试排示例。字体、颜色、当前章提示和端点均由这一篇的实帧设计决定。
function drawNavigation(ctx, state, style) {
  const {width, height} = ctx.canvas
  const u = width/360
  const {normal,active,track,played,accent,highlight,edge,tip,font} = style
  const lineY = (style.lineY ?? 7.25)*u
  const textY = (style.textY ?? 22.2)*u
  const weight = Math.max(1,Math.round(2.85*u))
  const y = Math.round(lineY - weight/2)
  if (height < Math.ceil(textY+9*u)) throw new Error('章条画布高度不足')
  const box=(x,y,w,h,c,r=0)=>{
    if(w<=0)return
    ctx.fillStyle=c
    ctx.beginPath()
    if(r)ctx.roundRect(x,y,w,h,r)
    else ctx.rect(x,y,w,h)
    ctx.fill()
  }
  const dot=(x,y,r,c)=>{
    ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill()
  }
  ctx.save()
  ctx.clearRect(0,0,width,height)
  ctx.lineJoin='round'
  ctx.textAlign='center';ctx.textBaseline='alphabetic'
  const labels = []
  for (const [i,s] of state.parts.entries()) {
    const isCurrent = state.current === i
    const center = (s.x+s.right)/2
    const size = (isCurrent ? 13.25 : 12.25)*u
    ctx.font=(isCurrent?'700 ':'500 ')+size+'px '+font
    const m = ctx.measureText(s.name)
    const tw=m.width
    const mid = textY+(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2
    const padding = edge ? 1.1*u : 0
    // 字留在本章正下方。描边可进入两章之间留白的一半，不借用别章线长。
    const limitLeft = i ? (state.parts[i-1].right+s.x)/2 : 0
    const limitRight = i+1<state.parts.length ? (s.right+state.parts[i+1].x)/2 : width
    if (tw > s.right-s.x+.2*u || center-tw/2-padding < limitLeft ||
        center+tw/2+padding > limitRight)
      throw new Error('请缩短章名或改用独立标注，保持线长不变。当前章名为 '+s.name)
    const left=center-tw/2
    labels.push({left,right:left+tw,top:mid-m.actualBoundingBoxAscent,bottom:mid+m.actualBoundingBoxDescent})
    // 只在实际笔画与轨道边沿作保护，不填通栏底色。
    if(edge)box(s.x-.55*u,y-.72*u,s.right-s.x+1.1*u,weight+1.44*u,edge,.8*u)
    box(s.x,y,s.right-s.x,weight,track)
    box(s.x,y,s.front-s.x,weight,played)
    if(isCurrent && highlight) {
      ctx.save()
      const length=Math.min(s.right-s.x-.4*u,tw+4*u)
      ctx.translate(center,textY+4.7*u);ctx.rotate(-.028)
      box(-length/2,-2.55*u,length,5.1*u,highlight,2.45*u)
      ctx.restore()
    }
    if(edge){
      ctx.save()
      ctx.strokeStyle=edge;ctx.lineWidth=1.65*u
      ctx.shadowBlur=1.75*u;ctx.shadowOffsetY=.6*u;ctx.shadowColor=edge
      ctx.strokeText(s.name,center,mid)
      ctx.restore()
    }
    ctx.fillStyle=isCurrent?active:normal
    ctx.fillText(s.name,center,mid)
  }
  const x = state.parts[state.current].front
  const border=style.rim || edge
  if(!state.final && tip==='point'){
    if(border)dot(x,lineY,3.67*u,border)
    dot(x,lineY,2.88*u,accent)
  }
  if(!state.final && tip==='tick'){
    if(border)box(x-2*u,lineY-4.4*u,4*u,8.8*u,border,1.2*u)
    box(x-1.2*u,lineY-3.83*u,2.4*u,7.66*u,accent,1.1*u)
  }
  ctx.restore()
  return labels
}
if (typeof module !== 'undefined') module.exports = {drawNavigation}

