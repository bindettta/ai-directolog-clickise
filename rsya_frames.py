"""Offline four-format image framing tool for Clickise."""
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
<div id="status" role="status"></div><canvas hidden id="source" style="max-width:420px;cursor:crosshair"></canvas></header>
<section></section><script>
const byId=id=>document.getElementById(id), source=byId('source'), grid=document.querySelector('section');
const ratios=[[16,9],[4,3],[1,1],[3,4]];
let frames=[],photo;
function center(x=.5,y=.5){for(const f of frames){f.x=x;f.y=y;f.zoom.value=1;f.draw()}}
function show(im){
 photo=im;grid.replaceChildren();frames=[];
 const W=im.naturalWidth,H=im.naturalHeight;
 source.hidden=false;source.width=Math.min(800,W);source.height=source.width*H/W;
 source.getContext('2d').drawImage(im,0,0,source.width,source.height);
 source.onclick=e=>center(e.offsetX/source.clientWidth,e.offsetY/source.clientHeight);
 for(const [a,b] of ratios){
  const box=document.createElement('article');grid.append(box);
  box.innerHTML='<b>'+a+' : '+b+'</b><p></p><canvas></canvas><label>Масштаб <input type="range" min="1" max="3" step=".01" value="1"></label><a>Скачать JPEG</a>';
  const c=box.querySelector('canvas'),link=box.querySelector('a'),zoom=box.querySelector('input');
  const f={zoom,draw(){
   const k=Math.min(W/a,H/b)/zoom.value,w=k*a,h=k*b;
   const left=Math.max(0,Math.min(W-w,f.x*W-w/2)),top=Math.max(0,Math.min(H-h,f.y*H-h/2));
   f.x=(left+w/2)/W;f.y=(top+h/2)/H;
   const unit=Math.max(a===16?68:0,Math.ceil(480/Math.min(a,b)),Math.floor(Math.min(k,1920/Math.max(a,b))));
   c.width=a*unit;c.height=b*unit;
   c.getContext('2d').drawImage(im,left,top,w,h,0,0,c.width,c.height);
   box.querySelector('p').textContent=c.width+' × '+c.height+(unit>k?' · увеличено':'');
   link.download='rsya-'+a+'x'+b+'.jpg';
   link.onclick=()=>{link.href=c.toDataURL('image/jpeg',.91)};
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
</script></html>"""
