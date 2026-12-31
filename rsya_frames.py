"""Offline four-format image framing tool for Clickise."""
from creative_specs import GUIDE, SIZES
import json
PAGE = r"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Кадры для РСЯ · Clickise</title>
<style>
body{max-width:1150px;margin:auto;padding:24px;background:#eff4f4;color:#123238;font:16px/1.5 system-ui}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr));gap:16px;margin-top:20px}
article,header{background:white;border-radius:16px;padding:18px}canvas{width:100%;display:block;touch-action:none;cursor:move;border-radius:9px}
a,button,input::file-selector-button{background:#09695e;color:white;border:0;border-radius:8px;padding:10px;display:inline-block;text-decoration:none;cursor:pointer}
input{max-width:100%;accent-color:#09695e}label{display:block;margin:10px 0}h1{line-height:1.15}
</style><header><b>CLICKISE / РСЯ</b><h1>Одно фото в четырёх форматах</h1>
<p>Выберите фото и нажмите на главный объект в оригинале. Для точной настройки перетащите изображение внутри любого кадра.</p>
<input id="file" type="file" accept="image/jpeg,image/png,image/webp"> <button id="reset">По центру</button>
<p>Фото остаётся на устройстве. Скачайте нужные JPEG для загрузки в Директ. Настройки смарт-центров в кабинете не меняются.</p>
<p>__GUIDE__</p><div id="status" role="status"></div><div id="tools" hidden><label><input id="mark" type="checkbox"> Выделять текст и логотипы</label>
<p>Обведите каждую надпись, логотип и водяной знак на оригинале пальцем или мышью. Процент рассчитывается по вашим прямоугольникам. Разметка в JPEG не попадёт.</p>
<button id="undo">Отменить выделение</button> <button id="clear">Очистить разметку</button>
<p id="count"></p></div><canvas hidden id="source" style="max-width:420px;cursor:crosshair"></canvas></header>
<section></section><script>
const byId=id=>document.getElementById(id), source=byId('source'), grid=document.querySelector('section');
const sizes=__SIZES__;
let frames=[],photo,marks=[];
function coverage(left,top,w,h){
 const visible=marks.map(([x,y,r,b])=>[Math.max(x,left),Math.max(y,top),Math.min(r,left+w),Math.min(b,top+h)])
  .filter(([x,y,r,b])=>x<r&&y<b);
 const xs=[...new Set(visible.flatMap(v=>[v[0],v[2]]))].sort((a,b)=>a-b);
 let area=0;
 for(let i=1;i<xs.length;i++){
  const strip=visible.filter(v=>v[0]<xs[i]&&v[2]>xs[i-1]).sort((a,b)=>a[1]-b[1]);
  let end=0;
  for(const [,y,,b] of strip){
   area+=(xs[i]-xs[i-1])*Math.max(0,b-Math.max(y,end));
   end=Math.max(end,b);
  }
 }
 const cut=marks.some(([x,y,r,b])=>x<left-.001||y<top-.001||r>left+w+.001||b>top+h+.001);
 return {percent:100*area/(w*h),cut};
}
function center(x=.5,y=.5){for(const f of frames){f.x=x;f.y=y;f.zoom.value=1;f.draw()}}
function show(im){
 photo=im;grid.replaceChildren();frames=[];
 const W=im.naturalWidth,H=im.naturalHeight;
 marks=[];byId("tools").hidden=false;byId("mark").checked=false;source.hidden=false;source.width=Math.min(800,W);source.height=source.width*H/W;
 const ctx=source.getContext('2d');
 function paint(list=marks){
  ctx.clearRect(0,0,source.width,source.height);
  ctx.drawImage(im,0,0,source.width,source.height);
  ctx.fillStyle='#ffae0044';ctx.strokeStyle='#ff5600';ctx.lineWidth=3;
  for(const [x,y,r,b] of list){
   const rect=[x*source.width/W,y*source.height/H,(r-x)*source.width/W,(b-y)*source.height/H];
   ctx.fillRect(...rect);ctx.strokeRect(...rect);
  }
  byId('count').textContent='Выделено областей — '+marks.length;
 }
 function update(){paint();frames.forEach(f=>f.draw())}
 byId('undo').onclick=()=>{marks.pop();update()};
 byId('clear').onclick=()=>{marks=[];update()};
 const point=e=>{
  const rect=source.getBoundingClientRect();
  return [W*Math.min(1,Math.max(0,(e.clientX-rect.left)/rect.width)),H*Math.min(1,Math.max(0,(e.clientY-rect.top)/rect.height))];
 };
 source.onpointerdown=e=>{
  if(!e.isPrimary)return;
  const [x,y]=point(e);
  if(!byId('mark').checked)return center(x/W,y/H);
  source.setPointerCapture(e.pointerId);
  const region=m=>{
   const [r,b]=point(m);
   return [Math.min(x,r),Math.min(y,b),Math.max(x,r),Math.max(y,b)];
  };
  source.onpointermove=m=>{if(m.pointerId===e.pointerId)paint([...marks,region(m)])};
  source.onpointerup=m=>{
   if(m.pointerId!==e.pointerId)return;
   const v=region(m);
   if(v[2]>v[0]&&v[3]>v[1])marks.push(v);
   update();
  };
  source.onlostpointercapture=()=>{source.onpointermove=source.onpointerup=null;paint()};
 };
 paint();
 for(const [ratio,[width,height]] of Object.entries(sizes)){
  const [a,b]=ratio.split(":").map(Number);
  const box=document.createElement('article');grid.append(box);
  box.innerHTML='<b>'+a+' : '+b+'</b><p></p><div role="status"></div><canvas></canvas><label>Масштаб <input type="range" min="1" max="3" step=".01" value="1"></label><a>Скачать JPEG</a>';
  const c=box.querySelector('canvas'),link=box.querySelector('a'),zoom=box.querySelector('input');
  const f={zoom,draw(){
   const k=Math.min(W/a,H/b)/zoom.value,w=k*a,h=k*b;
   const left=Math.max(0,Math.min(W-w,f.x*W-w/2)),top=Math.max(0,Math.min(H-h,f.y*H-h/2));
   f.x=(left+w/2)/W;f.y=(top+h/2)/H;
   const unit=width/a;
   c.width=width;c.height=height;
   c.getContext('2d').fillStyle='#fff';c.getContext('2d').fillRect(0,0,width,height);
   c.getContext('2d').drawImage(im,left,top,w,h,0,0,c.width,c.height);
   box.querySelector('p').textContent=c.width+' × '+c.height+(unit>k?' · увеличено, проверьте резкость':'');
   const result=box.querySelector('div'),{percent,cut}=coverage(left,top,w,h);
   const over=percent>20.000001;
   result.style.color=over||cut?'#a13206':'#09695e';
   result.textContent=marks.length?'Разметка · '+percent.toFixed(2).replace('.',',')+'%'+
    (over?' · выше рекомендации 20%':' · в пределах 20%')+
    (cut?' · часть разметки за кадром':''):'Площадь текста не проверена';
   link.download='rsya-'+a+'x'+b+'.jpg';
   link.href='#';
   link.onclick=e=>{
    for(const quality of [.94,.88,.8,.7]){
     const url=c.toDataURL('image/jpeg',quality);
     if(url.startsWith('data:image/jpeg;') && url.length*3/4<=4000000){
      link.href=url;return;
     }
    }
    e.preventDefault();byId('status').textContent='Не удалось подготовить JPEG до 4 МБ.';
   };
   c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);let x=e.clientX,y=e.clientY;
    c.onpointermove=m=>{f.x+=(x-m.clientX)*w/c.clientWidth/W;f.y+=(y-m.clientY)*h/c.clientHeight/H;x=m.clientX;y=m.clientY;f.draw()}};
   c.onlostpointercapture=()=>c.onpointermove=null;
  }};
  zoom.oninput=()=>f.draw();frames.push(f)
 }
 center()
}
byId('reset').onclick=()=>center();
byId('file').onchange=async e=>{
 const file=e.target.files[0];if(!file)return;
 const im=new Image();im.src=URL.createObjectURL(file);
 try{await im.decode();show(im);byId('status').textContent=''}
 catch{byId('status').textContent='Не удалось открыть фото. Выберите JPEG, PNG или WebP.'}
 finally{URL.revokeObjectURL(im.src)}
};
</script></html>""".replace("__SIZES__",json.dumps(SIZES)).replace("__GUIDE__",GUIDE)
