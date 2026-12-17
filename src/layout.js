'use strict';
// All distances are in mm. +X right, +Y up. Component angles describe the local X axis.
const TAU = Math.PI * 2;
const presets = {
  spiral: { count:40, diameter:80, radius:35, inner:5, turns:2.9, angle:-84, clockwise:true },
  ring:   { count:24, diameter:90, radius:40, angle:90, clockwise:true },
  matrix: { count:36, diameter:90, columns:6, pitch:10, angle:0 }
};
const round = v => Math.round(v * 1e5) / 1e5;
const deg = a => round((a * 360 / TAU % 360 + 360) % 360) % 360;

function settings(raw) {
  if (!raw || typeof raw!=='object' || Array.isArray(raw)) throw Error('需要 JSON 参数对象');
  const shape = raw.shape ?? 'spiral';
  if (typeof shape!=='string' || !Object.hasOwn(presets, shape)) throw Error('请选择 spiral、ring 或 matrix');
  const p = { shape, ...presets[shape], gap:0.5, edge:1, size:5, caps:true, reverse:false };
  for (const [key, val] of Object.entries(raw)) {
    if (!Object.hasOwn(p, key)) throw Error('当前布局不支持参数 ' + key);
    if (typeof val !== typeof p[key] ||
        (typeof val === 'number' && !Number.isFinite(val))) throw Error('参数格式错误 ' + key);
    p[key] = val;
  }
  if (!Number.isInteger(p.count) || p.count < 2 || p.count > 500) throw Error('灯数应为 2 至 500 的整数');
  if (!(p.diameter > 0 && p.diameter <= 2000 && p.size >= 0.1 && p.size <= 50 &&
        p.edge >= 0 && p.edge <= 2000 && p.gap >= 0 && p.gap <= 2000 && Math.abs(p.angle) <= 3600)) throw Error('请检查板径、封装尺寸、角度和非负间隙');
  if (shape === 'matrix') {
    if (!(Number.isInteger(p.columns) && p.columns >= 1 && p.columns <= p.count &&
          p.pitch > 0 && p.pitch <= 2000)) throw Error('请检查列数和中心距');
  } else if (p.radius <= 0 || p.radius > 2000) throw Error('半径应在 0 至 2000 mm 之间');
  if (shape === 'spiral' && !(p.inner >= 0 && p.inner < p.radius && p.turns >= 0.1 && p.turns <= 50))
    throw Error('内半径应小于外半径，圈数应在 0.1 至 50 之间');
  return p;
}

// Invert the Archimedean spiral arc length rather than stepping in equal angles.
function path(p) {
  const a = p.angle * TAU / 360, d = p.clockwise ? -1 : 1;
  const points = [];
  if (p.shape === 'matrix') {
    const rows = Math.ceil(p.count / p.columns);
    for (let i=0; i<p.count; i++) {
      const row = Math.floor(i/p.columns), col = i%p.columns;
      const u = ((row%2 ? p.columns-1-col : col) - (p.columns-1)/2)*p.pitch;
      const v = ((rows-1)/2 - row)*p.pitch;
      points.push([u*Math.cos(a)-v*Math.sin(a), u*Math.sin(a)+v*Math.cos(a),
                   a + (row%2)*Math.PI, a-Math.PI/2]);
    }
  } else {
    const b = p.shape==='spiral' ? (p.radius-p.inner)/(TAU*p.turns) : 0;
    const length = r => (r*Math.hypot(r,b)/b + b*Math.asinh(r/b))/2;
    for (let i=0; i<p.count; i++) {
      let r = p.radius, t = a + d*TAU*i/p.count;
      if (b) {
        let lo=p.inner, hi=p.radius;
        const target = length(hi) - (length(hi)-length(lo))*i/(p.count-1);
        for (let j=0; j<48; j++) {
          const mid = (lo+hi)/2;
          if (length(mid)<target) lo=mid;
          else hi=mid;
        }
        r=(lo+hi)/2;
        t=a + d*(p.radius-r)/b;
      }
      const tangent = t + Math.atan2(d*r,-b);
      points.push([r*Math.cos(t), r*Math.sin(t), tangent, tangent+d*Math.PI/2]);
    }
  }
  if (p.reverse) return points.reverse().map(([x,y,t,n])=>[x,y,t+Math.PI,n]);
  return points;
}

// The check-led-chain CSV may quote net names. Only the first two numeric/ref fields are used.
function readRefs(csv) {
  const lines = csv.replace(/^\uFEFF/,'').trimEnd().split(/\r?\n/);
  if (!/^index,ref(,|$)/.test(lines.shift())) throw Error('需要灯序 CSV，前两列应为 index,ref');
  const refs = lines.map((line,i)=>{
    const [idx,ref]=line.split(',');
    if (idx!==String(i) || !/^LED[0-9]+$/.test(ref || '')) throw Error('灯序第 '+(i+2)+' 行有误，应从索引 0 连续编号');
    return ref;
  });
  if (!refs.length || new Set(refs).size!==refs.length) throw Error('灯序为空或位号重复');
  return refs;
}

function layout(raw={}, refs=null) {
  const p=settings(raw);
  if (refs && refs.length!==p.count) throw Error('灯序有 '+refs.length+' 颗，请匹配灯数或取消导入');
  if (refs && (new Set(refs).size!==refs.length || refs.some(id=>!/^LED[0-9]+$/.test(id)))) throw Error('请核对灯珠位号');
  const leds=[], parts=[];
  path(p).forEach(([x,y,t,n],i)=>{
    const name=refs ? refs[i] : 'LED'+(i+1);
    const led={index:i,ref:name,x:round(x),y:round(y),angle:deg(t),w:p.size,h:p.size};
    leds.push(led);
    parts.push(led);
    if (p.caps) {
      const offset=p.size/2+0.4+p.gap+0.15;
      parts.push({index:i,ref:'C'+(i+1),x:round(x+offset*Math.cos(n)),y:round(y+offset*Math.sin(n)),
                  angle:led.angle,w:1.6,h:0.8});
    }
  });
  const boxes = parts.map(q=>{
    const a=q.angle*TAU/360, c=Math.cos(a), s=Math.sin(a);
    const axes=[[c,s],[-s,c]];
    const corners=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([u,v])=>
      [q.x+(u*q.w*c-v*q.h*s)/2,q.y+(u*q.w*s+v*q.h*c)/2]);
    return {axes,corners,rad:Math.hypot(q.w,q.h)/2};
  });
  // Separating axis test for rotated rectangles. Require an axis gap >= requested clearance.
  const warnings=[], bad=new Set();
  function warn(reason,...items) {
    warnings.push(reason);
    items.forEach(q=>bad.add(q.ref));
  }
  let edge=Infinity, nearest=Infinity;
  for (let i=0;i<parts.length;i++) {
    const q=parts[i], box=boxes[i];
    const margin=p.diameter/2-Math.max(...box.corners.map(([x,y])=>Math.hypot(x,y)));
    edge=Math.min(edge,margin);
    if (margin<p.edge-1e-7) warn(q.ref+' 板边余量 '+margin.toFixed(2)+' mm',q);
    for (let j=0;j<i;j++) {
      const v=parts[j], other=boxes[j], dist=Math.hypot(q.x-v.x,q.y-v.y);
      if (q.ref.startsWith('LED') && v.ref.startsWith('LED')) nearest=Math.min(nearest,dist);
      if (dist>box.rad+other.rad+p.gap) continue;
      const separate=[...box.axes,...other.axes].some(([x,y])=>{
        const project=([u,v])=>x*u+y*v;
        const a=box.corners.map(project), b=other.corners.map(project);
        return Math.max(Math.min(...a)-Math.max(...b),Math.min(...b)-Math.max(...a))>=p.gap-1e-7;
      });
      if (!separate) warn(v.ref+' / '+q.ref+' 包络重叠或轴向间隙不足',v,q);
    }
  }
  return {p,leds,parts,edge,nearest,warnings,bad};
}

function table(result) {
  if (result.warnings.length) throw Error('有几何冲突，请先调整参数');
  return 'index,ref,x_mm,y_mm,angle_deg,width_mm,height_mm\n'+result.parts.map(q=>
    [q.index,q.ref,q.x,q.y,q.angle,q.w,q.h].join(',')).join('\n')+'\n';
}

// NODE ENTRY
if (typeof module!=='undefined') module.exports={layout,readRefs,table};
if (typeof require!=='undefined' && require.main===module) {
  const fs=require('node:fs'), file=require('node:path');
  try {
    const [config='{}', folder, chain, ...rest]=process.argv.slice(2);
    if (!folder || rest.length) throw Error('用法：node src/layout.js 参数JSON 新输出目录 [灯序CSV]');
    const raw=JSON.parse(config);
    const refs=chain ? readRefs(fs.readFileSync(chain,'utf8')) : null;
    const r=layout(raw,refs);
    console.log('灯数',r.leds.length,'最小灯心距',r.nearest.toFixed(3),'mm，板边余量',r.edge.toFixed(3),'mm');
    if (r.warnings.length) throw Error(r.warnings.length+' 处冲突。'+r.warnings.slice(0,4).join('，'));
    const script=fs.readFileSync(__filename,'utf8').split('// NODE ENTRY')[0];
    const html=fs.readFileSync(file.join(__dirname,'layout.html'),'utf8')
      .replace('<script src="layout.js"></script>',()=>'<script>'+script+'\nconst initial='+
        JSON.stringify({params:r.p,refs})+';</script>');
    fs.mkdirSync(folder);
    fs.writeFileSync(file.join(folder,'layout.csv'),table(r));
    fs.writeFileSync(file.join(folder,'preview.html'),html);
  } catch (error) {
    console.error(error.message);
    process.exitCode=2;
  }
}
