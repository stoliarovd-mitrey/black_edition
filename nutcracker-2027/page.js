const $=s=>document.querySelector(s);
const $$=s=>Array.from(document.querySelectorAll(s));
function menu(open){
  $('#menu').classList.toggle('active',open);
  $('#toggle').setAttribute('aria-expanded',open);
}
$('#toggle').onclick=()=>menu(!$('#menu').classList.contains('active'));
document.addEventListener('click',e=>{if(!e.target.closest('#toggle'))menu(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('#menu').classList.contains('active')){menu(false);$('#toggle').focus()}});
$('#open').onclick=()=>$('#contact').showModal();
$('#credits').onclick=()=>$('#sources').showModal();
$$('dialog').forEach(d=>{
  d.querySelector('button').onclick=()=>d.close();
  d.onclick=e=>{if(e.target===d&&!d.matches(':hover'))d.close()};
});
const points=[[46,54],[61,63],[55,23],[59,40]];
let selected=0;
const dots=$$('[data-part]');
function select(i){
  selected=(i+4)%4;
  dots.forEach((d,k)=>d.setAttribute('aria-pressed',selected===k));
  $$('.info>div').forEach((p,k)=>p.hidden=selected!==k);
  const [x,y]=points[selected];
  $('.magnify img').style.transform='translate(-'+x+'%,-'+y+'%)';
  $('.controls b').textContent='0'+(selected+1);
}
dots.forEach((b,i)=>b.onclick=()=>select(i));
$$('.controls button').forEach((b,i)=>b.onclick=()=>select(selected+(i?1:-1)));
$('.design').onkeydown=e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){select(selected+(e.key==='ArrowRight'?1:-1));if(e.target.hasAttribute('data-part'))dots[selected].focus()}};
let start;
$('.magnify').addEventListener('touchstart',e=>start=e.touches[0].clientX,{passive:true});
$('.magnify').addEventListener('touchend',e=>{const delta=e.changedTouches[0].clientX-start;if(Math.abs(delta)>32)select(selected+(delta<0?1:-1))},{passive:true});
// The snowfall is decorative. Stop painting when the cover is off screen.
const canvas=$('canvas'),ctx=canvas.getContext('2d'),motion=$('.motion');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let paused=reduced.matches,visible=true,w,h,flakes=[],timer,time=0,last=0;
function size(){
  w=canvas.clientWidth;h=canvas.clientHeight;
  const ratio=Math.min(2,window.devicePixelRatio||1);
  canvas.width=w*ratio; canvas.height=h*ratio;ctx.scale(ratio,ratio);
  flakes=Array.from({length:Math.min(680,Math.floor(w*h/2200))},()=>[Math.random(),Math.random(),.32+Math.pow(Math.random(),4)*1.8,Math.random()*10,Math.random()<.27]);
  paint();
}
function paint(){
  ctx.clearRect(0,0,w,h);
  for(let [a,b,r,p,gold] of flakes){
    const x=a*w+Math.sin(time*.4+p)*10,y=(b*h+time*(3+5*r))%h;
    ctx.fillStyle=gold?'#ffda8f':'#e4f3ff';
    ctx.globalAlpha=(.43+.29*Math.sin(time*1.2+p))*(r>1.9?.68:1);
    ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
    if(gold&&r>1.2){
      ctx.globalAlpha*=.25;
      ctx.beginPath();ctx.arc(x,y,r*2.2,0,Math.PI*2);ctx.fill();
    }
  }
}
function frame(now){
  if(now-last>=33){time+=Math.min((now-last)/1000,.07);last=now;paint()}
  timer=requestAnimationFrame(frame);
}
const film=$('#nutcracker-film');
film.muted=true;
film.addEventListener('playing',()=>film.parentElement.classList.add('ready'));
film.addEventListener('error',()=>film.parentElement.classList.remove('ready'));
function sync(){
  cancelAnimationFrame(timer);
  motion.classList.toggle('off',paused);
  motion.title=paused?'Воспроизвести видео и снег':'Приостановить видео и снег';
  motion.setAttribute('aria-label',motion.title);
  if(!paused&&visible&&!document.hidden){
    timer=requestAnimationFrame(frame);
    film.play().catch(error=>{
      if(error.name==='NotAllowedError' && !paused){paused=true;sync()}
    });
  }else film.pause();
}
motion.onclick=()=>{paused=!paused;sync()};
document.addEventListener('visibilitychange',sync);
reduced.onchange=()=>{paused=reduced.matches;sync()};
new ResizeObserver(size).observe(canvas);
new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;sync()}).observe(film);
size();sync();
