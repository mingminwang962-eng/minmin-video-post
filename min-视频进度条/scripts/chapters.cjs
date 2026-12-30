'use strict'

// 时间单位为最终视频流的整数 tick。传入完整片的真实显示时间戳。
function buildTimeline({pts, end, chapters, width, margin, gap}) {
  const ok = Number.isSafeInteger
  if (!Array.isArray(pts) || !pts.length || pts[0] !== 0 ||
      pts.some((p,i) => !ok(p) || (i && p <= pts[i-1])) || !ok(end) || end <= pts.at(-1))
    throw new Error('须提供从零开始、严格递增的完整显示帧时间和真实流终点')
  if (![width,margin,gap].every(ok) || width < 1 || margin < 0 || gap < 0)
    throw new Error('画面宽度、单侧边距、间隔必须是合法整数像素')
  const index = new Map(pts.map((p,i) => [p,i]))
  if (!Array.isArray(chapters) || !chapters.length || chapters[0].start !== 0 ||
      chapters.some(({name,start},i) => typeof name !== 'string' || !name.trim() ||
        !index.has(start) || (i && start <= chapters[i-1].start)))
    throw new Error('章节必须有短名，从首帧开始且依次落在实帧上。改剪改速后重标')
  const usable = width - 2*margin - gap*(chapters.length-1)
  const slots = chapters.map(({name,start},i) => {
    const stop = chapters[i+1]?.start ?? end
    const base = margin + i*gap
    const x = base + Math.round(usable * (start/end))
    const right = base + Math.round(usable * (stop/end))
    if (right <= x) throw new Error('该章不足一个像素。保留实际时长，重新设计标注')
    return {name, start, stop, x, right}
  })
  function at(t) {
    if (!index.has(t)) throw new Error('用当前版本的显示时间戳取帧')
    const current = slots.findIndex(s => t < s.stop)
    const final = t === pts.at(-1)
    const parts = slots.map((s,i) => {
      const fraction = final || i < current ? 1 :
        (i > current ? 0 : (t-s.start)/(s.stop-s.start))
      return {...s, fraction, front:s.x + fraction*(s.right-s.x)}
    })
    return {t, current, final, parts}
  }
  return {usable, slots, at}
}

if (typeof module !== 'undefined') module.exports = {buildTimeline}
if (typeof require !== 'undefined' && require.main === module) {
  const fs = require('node:fs')
  const spec = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))
  const {usable, slots, at} = buildTimeline(spec)
  const sample = spec.sample || spec.pts
  const json = JSON.stringify({usable,slots,frames:sample.map(at)}) + '\n'
  if (process.argv[3]) fs.writeFileSync(process.argv[3], json, {flag:'wx'})
  else process.stdout.write(json)
}

