'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'), os=require('node:os'), path=require('node:path');
const {spawnSync}=require('node:child_process');
const {Script}=require('node:vm');
const {layout,readRefs,table}=require('../src/layout.js');
const radius=q=>Math.hypot(q.x,q.y);
const near=(a,b,tolerance=1e-4)=>assert.ok(Math.abs(a-b)<tolerance, a+' vs '+b);

test('40 灯螺旋的相邻弧长相等，预留电容且不越界',()=>{
  const r=layout();
  assert.deepEqual(r.warnings,[]);
  assert.equal(r.parts.length,80);
  assert.equal(r.leds.length,40);
  near(radius(r.leds[0]),35);
  near(radius(r.leds.at(-1)),5);
  const b=30/(2*Math.PI*2.9);
  const s=x=>(x*Math.hypot(x,b)/b+b*Math.asinh(x/b))/2;
  for(let i=1;i<40;i++) near(s(radius(r.leds[i-1]))-s(radius(r.leds[i])),(s(35)-s(5))/39,0.0004);
  assert.ok(r.edge>=1 && r.nearest>8);
  assert.equal(table(r).trim().split('\n').length,81);
});

test('圆环变径和镜像时弦长、角度和板边余量随之改变',()=>{
  const a=layout({shape:'ring',caps:false});
  const b=layout({shape:'ring',radius:34,clockwise:false});
  assert.equal(a.parts.length,24);
  assert.deepEqual(b.warnings,[]);
  near(a.nearest,80*Math.sin(Math.PI/24));
  near(b.nearest,68*Math.sin(Math.PI/24));
  assert.ok(b.edge>a.edge && a.leds[1].x>0 && b.leds[1].x<0);
  near(b.leds[0].angle,180);
});

test('矩阵按蛇形走线，反向路径仍从索引 0 开始',()=>{
  const p={shape:'matrix',count:8,columns:3};
  const a=layout(p), b=layout({...p,reverse:true});
  assert.deepEqual(a.warnings,[]);
  assert.deepEqual(a.leds.map(q=>q.x),[-10,0,10,10,0,-10,-10,0]);
  assert.equal(b.leds[0].index,0);
  assert.equal(b.leds[0].x,a.leds.at(-1).x);
  assert.equal(b.leds[0].y,a.leds.at(-1).y);
});

test('灯序文件只决定位号，不复制旧坐标',()=>{
  const ids=readRefs('\uFEFFindex,ref,din,dout,x,y\r\n0,LED8,PA8,N1,999,1\r\n1,LED4,N1,,1,2\r\n');
  const r=layout({shape:'ring',count:2},ids);
  assert.deepEqual(r.leds.map(q=>q.ref),['LED8','LED4']);
  near(radius(r.leds[0]),40);
  assert.throws(()=>layout({},ids));
  assert.throws(()=>readRefs('index,ref\n0,LED1\n1,LED1'));
  assert.throws(()=>readRefs('index,ref\n2,LED1'));
  assert.throws(()=>readRefs('index,ref\n0,<script>'));
});

test('重叠、板外和去耦电容干涉均禁止导出',()=>{
  for(const p of [{count:60},{shape:'ring',diameter:80},{shape:'matrix',pitch:6}]) {
    const r=layout(p);
    assert.ok(r.warnings.length && r.bad.size);
    assert.throws(()=>table(r));
  }
  assert.equal(layout({shape:'matrix',pitch:6,caps:false}).warnings.length,0);
});

test('不接受非整数灯数、跨形状参数或不合法半径',()=>{
  for(const p of [{count:3.5},{count:0},{shape:'spiral',inner:35},{shape:'bad'},
      {shape:'matrix',turns:2},{gap:NaN},{turns:0},{angle:Infinity},{shape:'matrix',columns:0}])
    assert.throws(()=>layout(p));
});

test('命令行生成自包含页面，冲突时不落盘，不覆盖旧目录',t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'led-test-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const target=path.join(dir,'预览 sample');
  const run=p=>spawnSync(process.execPath,[path.resolve(__dirname,'../src/layout.js'),JSON.stringify(p),target],{encoding:'utf8'});
  assert.equal(run({count:60}).status,2);
  assert.ok(!fs.existsSync(target));
  assert.equal(run({}).status,0);
  const html=fs.readFileSync(path.join(target,'preview.html'),'utf8');
  assert.ok(!html.includes('<script src='));
  const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(scripts.length,2);
  new Script(scripts.map(m=>m[1]).join('\n'));
  assert.equal(run({shape:'matrix'}).status,2);
  assert.equal(fs.readFileSync(path.join(target,'layout.csv'),'utf8'),table(layout()));
});
