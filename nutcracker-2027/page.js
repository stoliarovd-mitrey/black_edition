const $=s=>document.querySelector(s);
const $$=s=>Array.from(document.querySelectorAll(s));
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

// Time the titles to the footage, including after seeking or looping.
const film=$('#nutcracker-film'), hero=$('.hero'), intro=$('.intro');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const portrait=matchMedia('(max-aspect-ratio: 6/5)');
let visible=true,frameId,previous=-1;
const track=[[0,.395],[1,.446],[1.55,.45],[2.2,.407],[3,.365],[4.25,.275],[5,.265],[5.7,.28],[6.2,.335],[6.6,.40],[7.35,.49],[8,.50],[10.1,.50]];
function fade(time,start,end){
  const x=Math.min(1,Math.max(0,(time-start)/(end-start)));
  return x*x*(3-2*x);
}
function compose(){
  if(film.readyState<2)return;
  const t=film.currentTime;
  // Leave the jump unobstructed, then reveal the tagline as the glow subsides.
  const title=1-fade(t,5.15,5.9)+fade(t,7.72,8.36);
  const tagline=fade(t,7.94,8.68)*(1-fade(t,9.62,10));
  intro.style.setProperty('--title',title);
  intro.style.setProperty('--line-two',tagline);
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
  }else{
    // Leave room for the raised sabre, then frame the phone as it enters.
    film.style.objectPosition='50% '+(25+30*fade(t,1.55,3.2))+'%';
  }
}
function follow(){
  if(film.paused||!visible||document.hidden)return;
  if(previous!==film.currentTime){compose();previous=film.currentTime}
  frameId=requestAnimationFrame(follow);
}
function refreshFrame(){
  cancelAnimationFrame(frameId);
  compose();follow();
}
film.muted=true;
film.addEventListener('playing',()=>{
  if(reduced.matches){showPoster();return}
  if(film.paused)return;
  film.parentElement.classList.add('ready');
  refreshFrame();
});
film.addEventListener('seeked',compose);
function showPoster(){
  cancelAnimationFrame(frameId);
  film.pause();
  film.parentElement.classList.remove('ready');
}
function sync(){
  if(reduced.matches){showPoster();return}
  if(!visible||document.hidden){film.pause();return}
  film.play().catch(error=>{if(error.name!=='AbortError')showPoster()});
}
film.addEventListener('error',showPoster);
document.addEventListener('visibilitychange',sync);
reduced.onchange=sync;
new ResizeObserver(refreshFrame).observe(hero);
new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;sync()}).observe(hero);
sync();

// Keep the second film idle until the greeting scrolls into view.
const wishFilm=$('.wish-film');
let wishVisible=false;
function syncWish(){
  if(!wishVisible || document.hidden || reduced.matches || navigator.connection?.saveData){
    wishFilm.pause();
    return;
  }
  wishFilm.play().catch(()=>{}); // The poster remains visible if autoplay is blocked.
}
new IntersectionObserver(([entry])=>{
  wishVisible=entry.isIntersecting;
  syncWish();
}).observe(wishFilm);
document.addEventListener('visibilitychange',syncWish);
reduced.addEventListener('change',syncWish);
