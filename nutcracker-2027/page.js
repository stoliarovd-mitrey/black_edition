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

// Keep the moving subject in frame on narrow screens. The soft background
// extends the live edges of the shot behind the copy on tall displays.
const film=$('#nutcracker-film'),motion=$('.motion'),hero=$('.hero');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const portrait=matchMedia('(max-aspect-ratio: 6/5), (max-width: 760px) and (orientation: portrait)');
const canvas=$('.hero-film canvas'),ctx=canvas.getContext('2d',{alpha:false});
let paused=reduced.matches,visible=true,frameId,previous=-1;
const track=[[0,.395],[1,.446],[1.55,.45],[2.2,.407],[3,.365],[4.25,.275],[5,.265],[5.7,.28],[6.2,.335],[6.6,.40],[7.35,.49],[8,.50],[10.1,.50]];
function compose(){
  if(film.readyState<2)return;
  const t=film.currentTime;
  let x=.50;
  if(portrait.matches){
    const i=track.findIndex(p=>p[0]>t);
    if(i>0){
      const [a,x0]=track[i-1],[b,x1]=track[i];
      x=x0+(x1-x0)*(t-a)/(b-a);
    }
    const width=film.clientWidth,extra=film.clientHeight*16/9-width;
    const pos=extra>0?x+(x-.5)*width/extra:.5;
    film.style.objectPosition=Math.min(1,Math.max(0,pos))*100+'% 50%';
    ctx.drawImage(film,0,0,canvas.width,canvas.height);
  }else film.style.removeProperty('object-position');
}
function follow(){
  if(film.paused||!visible||document.hidden||!portrait.matches)return;
  if(previous!==film.currentTime){compose();previous=film.currentTime}
  frameId=requestAnimationFrame(follow);
}
function refreshFrame(){
  cancelAnimationFrame(frameId);
  compose();follow();
}
film.muted=true;
film.addEventListener('playing',()=>{film.parentElement.classList.add('ready');refreshFrame()});
film.addEventListener('seeked',compose);
film.addEventListener('error',()=>{film.parentElement.classList.remove('ready');motion.hidden=true});
function sync(){
  motion.classList.toggle('off',paused);
  motion.title=paused?'Воспроизвести видео':'Приостановить видео';
  motion.setAttribute('aria-label',motion.title);
  if(!paused&&visible&&!document.hidden){
    film.play().catch(error=>{
      if(error.name==='NotAllowedError'&&!paused){paused=true;sync()}
    });
  }else film.pause();
}
motion.onclick=()=>{paused=!paused;sync()};
document.addEventListener('visibilitychange',sync);
reduced.onchange=()=>{paused=reduced.matches;sync()};
new ResizeObserver(refreshFrame).observe(hero);
new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;sync()}).observe(hero);
sync();
