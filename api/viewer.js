/* View-only file viewer for Rig Maker. Never edits or runs the opened file. */
(function(){
const CDN='https://cdn.jsdelivr.net/npm/';
const EX=CDN+'three@0.128.0/examples/js/';
const loaded={};
const need=src=>loaded[src]||(loaded[src]=new Promise((ok,no)=>{
  const s=document.createElement('script');s.src=src;s.onload=ok;
  s.onerror=()=>{delete loaded[src];s.remove();no(new Error('Could not download a viewer library. Check your internet.'))};
  document.head.appendChild(s)}));

const btn=document.createElement('button');
btn.className='ai';btn.textContent='📂 View file';
document.getElementById('aibar').prepend(btn);

const box=document.createElement('div');
box.style.cssText='position:fixed;inset:0;z-index:100;display:none;flex-direction:column;background:var(--bg);color:var(--fg)';
box.innerHTML='<div style="display:flex;gap:8px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--bd);background:var(--panel)">'
 +'<b class="vn" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">View a file</b>'
 +'<button class="vo pri">Open file</button><button class="vx">Close</button></div>'
 +'<div class="vb" style="flex:1;min-height:0;position:relative;overflow:auto"></div><input type="file" hidden>';
document.body.appendChild(box);
const q=s=>box.querySelector(s),body=q('.vb'),input=q('input'),title=q('.vn');

let stop=null,url=null,job=0;
function clear(){
  if(stop){stop();stop=null}
  if(url){URL.revokeObjectURL(url);url=null}
  body.innerHTML='';
}
function note(t){const p=document.createElement('p');p.style.cssText='padding:16px';p.textContent=t;body.appendChild(p)}
function close(){job++;clear();box.style.display='none';title.textContent='View a file'}

btn.onclick=()=>{box.style.display='flex';clear();note('Press “Open file” or drop any file here. It is only shown, never changed or run.')};
q('.vo').onclick=()=>input.click();
q('.vx').onclick=close;
input.onchange=()=>{show(input.files[0]);input.value=''};
box.addEventListener('dragover',e=>{e.preventDefault();e.stopPropagation()});
box.addEventListener('drop',e=>{e.preventDefault();e.stopPropagation();show(e.dataTransfer.files[0])});
window.addEventListener('keydown',e=>{if(box.style.display=='none')return;e.stopPropagation();if(e.key=='Escape')close()},true);

function media(tag,file,type){
  url=URL.createObjectURL(type?new Blob([file],{type}):file);
  const el=document.createElement(tag);el.src=url;
  if(tag=='video'||tag=='audio')el.controls=true;
  el.style.cssText=tag=='iframe'?'width:100%;height:100%;border:0':'display:block;max-width:100%;max-height:100%;margin:auto';
  el.onerror=()=>note('Your browser cannot show this file.');
  body.appendChild(el);
}
function pre(text){
  const p=document.createElement('pre');
  p.style.cssText='margin:0;padding:16px;font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap;word-break:break-word';
  p.textContent=text;body.appendChild(p);
}
async function textOrHex(file,id){
  const bytes=new Uint8Array(await file.slice(0,1048576).arrayBuffer());
  if(id!=job)return;
  if(!bytes.slice(0,4096).includes(0)){
    if(file.size>bytes.length)note('Large file: showing the first 1 MB.');
    pre(new TextDecoder().decode(bytes));return;
  }
  note('This is a binary file with no preview, so here are its raw bytes (first 16 KB).');
  const rows=[];
  for(let i=0;i<Math.min(bytes.length,16384);i+=16){
    const r=Array.from(bytes.slice(i,i+16));
    rows.push(i.toString(16).padStart(6,'0')+'  '+r.map(b=>b.toString(16).padStart(2,'0')).join(' ').padEnd(48)+' '+r.map(b=>b>31&&b<127?String.fromCharCode(b):'.').join(''));
  }
  pre(rows.join('\n'));
}

async function model(file,ext,id){
  note('Loading 3D model…');
  if(ext=='fbx'){
    await need(CDN+'fflate@0.6.9/umd/index.js');
    await need(EX+'curves/NURBSUtils.js');
    await need(EX+'curves/NURBSCurve.js');
    await need(EX+'loaders/FBXLoader.js');
  }
  if(ext=='obj')await need(EX+'loaders/OBJLoader.js');
  if(ext=='stl')await need(EX+'loaders/STLLoader.js');
  const data=ext=='obj'?await file.text():await file.arrayBuffer();
  let obj,clips=[];
  if(ext=='glb'||ext=='gltf'){
    const g=await new Promise((ok,no)=>new THREE.GLTFLoader().parse(data,'',ok,no));
    obj=g.scene;clips=g.animations;
  }else if(ext=='fbx'){obj=new THREE.FBXLoader().parse(data,'');clips=obj.animations||[]}
  else if(ext=='obj')obj=new THREE.OBJLoader().parse(data);
  else obj=new THREE.Mesh(new THREE.STLLoader().parse(data),new THREE.MeshStandardMaterial({color:0x9aa3af}));
  if(id!=job)return;
  body.innerHTML='';

  const canvas=document.createElement('canvas');
  canvas.style.cssText='width:100%;height:100%;display:block;touch-action:none';
  body.appendChild(canvas);
  const r=new THREE.WebGLRenderer({canvas,antialias:true,alpha:true});
  r.setPixelRatio(Math.min(devicePixelRatio,2));
  r.outputEncoding=THREE.sRGBEncoding;
  const sc=new THREE.Scene();
  sc.add(new THREE.HemisphereLight(0xffffff,0x556677,1));
  const sun=new THREE.DirectionalLight(0xffffff,.8);sun.position.set(2,4,3);sc.add(sun);

  /* hide the file's own lights so every model is lit the same way */
  const extra=[];obj.traverse(o=>{if(o.isLight)extra.push(o)});extra.forEach(o=>o.visible=false);
  const holder=new THREE.Group();holder.add(obj);sc.add(holder);
  holder.updateMatrixWorld(true);
  const bb=new THREE.Box3();obj.traverse(o=>{if(o.isMesh)bb.expandByObject(o)});
  if(bb.isEmpty())bb.setFromObject(obj);
  const size=bb.getSize(new THREE.Vector3()),mid=bb.getCenter(new THREE.Vector3());
  const k=2/(Math.max(size.x,size.y,size.z)||1);
  holder.scale.setScalar(k);holder.position.copy(mid).multiplyScalar(-k);

  const cam=new THREE.PerspectiveCamera(45,1,.01,100);cam.position.set(1.6,1,3);
  const ctl=new THREE.OrbitControls(cam,canvas);
  const mixer=clips.length?new THREE.AnimationMixer(obj):null;
  if(mixer)mixer.clipAction(clips[0]).play();
  const clock=new THREE.Clock();
  let raf;
  (function loop(){
    raf=requestAnimationFrame(loop);
    const w=body.clientWidth,h=body.clientHeight;
    if(canvas.width!=Math.floor(w*r.getPixelRatio())||canvas.height!=Math.floor(h*r.getPixelRatio())){
      r.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix();
    }
    const dt=clock.getDelta();if(mixer)mixer.update(dt);
    ctl.update();r.render(sc,cam);
  })();
  stop=()=>{cancelAnimationFrame(raf);ctl.dispose();r.dispose();r.forceContextLoss()};
}

async function show(file){
  if(!file)return;
  const id=++job;clear();title.textContent=file.name;
  const ext=file.name.split('.').pop().toLowerCase();
  try{
    if(['glb','gltf','fbx','obj','stl'].includes(ext))await model(file,ext,id);
    else if(['png','jpg','jpeg','gif','webp','bmp','svg','ico','avif'].includes(ext))media('img',file,ext=='svg'?'image/svg+xml':'');
    else if(['mp4','webm','mov','m4v'].includes(ext))media('video',file);
    else if(['mp3','wav','ogg','m4a','flac'].includes(ext))media('audio',file);
    else if(ext=='pdf')media('iframe',file,'application/pdf');
    else await textOrHex(file,id);
  }catch(e){
    if(id!=job)return;
    clear();note('Could not show this file: '+(e&&e.message||e));
  }
}
})();
