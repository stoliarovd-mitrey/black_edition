const $=s=>document.querySelector(s);
const $$=s=>Array.from(document.querySelectorAll(s));
$('#open').onclick=()=>$('#contact').showModal();
$('#credits').onclick=()=>$('#sources').showModal();
$$('dialog').forEach(d=>{
  d.querySelector('button').onclick=()=>d.close();
  d.onclick=e=>{if(e.target===d&&!d.matches(':hover'))d.close()};
});
const details=$$('.magnify img');
let selected=0;
const dots=$$('[data-part]');
function select(i){
  selected=(i+4)%4;
  dots.forEach((d,k)=>d.setAttribute('aria-pressed',selected===k));
  $$('.info>div').forEach((p,k)=>p.hidden=selected!==k);
  details.forEach((image,k)=>image.classList.toggle('active',selected===k));
  $('.controls b').textContent='0'+(selected+1);
}
dots.forEach((b,i)=>b.onclick=()=>select(i));
$$('.controls button').forEach((b,i)=>b.onclick=()=>select(selected+(i?1:-1)));
$('.design').onkeydown=e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){select(selected+(e.key==='ArrowRight'?1:-1));if(e.target.hasAttribute('data-part'))dots[selected].focus()}};
let start;
$('.magnify').addEventListener('touchstart',e=>start=e.touches[0].clientX,{passive:true});
$('.magnify').addEventListener('touchend',e=>{const delta=e.changedTouches[0].clientX-start;if(Math.abs(delta)>32)select(selected+(delta<0?1:-1))},{passive:true});

// Play the hero once per visit. Only an explicit replay leaves the final still.
const film=$('#nutcracker-film'), hero=$('.hero'), intro=$('.intro');
const replay=$('.replay'), snow=$('.hero-snow');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const portrait=matchMedia('(max-aspect-ratio: 6/5)');
let visible=false,still=reduced.matches,frameId,previous=-1;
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
  const tagline=fade(t,7.94,8.68);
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
function populateSnow(){
  const count=Math.round(Math.min(160,Math.max(36,hero.clientWidth*hero.clientHeight/10500)));
  if(count===snow.childElementCount)return;
  const flakes=document.createDocumentFragment();
  for(let i=0;i<count;i++){
    const flake=document.createElement('i');
    const depth=Math.random()**2;
    flake.style.left=Math.random()*100+'%';
    flake.style.width=3+depth*7+'px';
    flake.style.opacity=.4+Math.random()*.52;
    flake.style.setProperty('--drift',(Math.random()-.4)*54+'px');
    flake.style.animationDuration=hero.clientHeight/(31+depth*55)+'s';
    flake.style.animationDelay=-Math.random()*30+'s';
    flakes.append(flake);
  }
  snow.replaceChildren(flakes);
}
function showStill(){
  still=true;
  cancelAnimationFrame(frameId);
  film.pause();
  film.parentElement.classList.remove('ready');
  hero.classList.add('still');
  replay.hidden=false;
  const label=film.ended ? (replay.dataset.replay || 'Повторить видео') : (replay.dataset.play || 'Воспроизвести видео');
  replay.title=label;
  replay.setAttribute('aria-label',label);
  if(!reduced.matches)populateSnow();
  sync();
}
function sync(){
  const active=visible&&!document.hidden;
  hero.classList.toggle('snowing',still&&active&&!reduced.matches);
  if(still||!active){film.pause();return}
  if(film.ended){showStill();return}
  film.play().catch(error=>{if(error.name!=='AbortError')showStill()});
}
film.muted=true;
film.addEventListener('playing',()=>{
  if(still||film.paused)return;
  film.parentElement.classList.add('ready');
  refreshFrame();
});
film.addEventListener('seeked',compose);
film.addEventListener('ended',showStill);
film.addEventListener('error',showStill);
replay.addEventListener('click',()=>{
  still=false;
  replay.hidden=true;
  hero.classList.remove('still','snowing');
  if(film.error)film.load();
  film.currentTime=0;
  sync();
});
document.addEventListener('visibilitychange',sync);
reduced.addEventListener('change',showStill);
new ResizeObserver(()=>{
  if(!still)refreshFrame();
  else if(!reduced.matches)populateSnow();
}).observe(hero);
new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;sync()}).observe(hero);
if(still)showStill();

// Let the two looping scenes play only while in view.
function observeLoop(video, fallback){
  let inView=false;
  const connection=navigator.connection;
  function canPlay(){
    return inView && !document.hidden && !reduced.matches && !connection?.saveData;
  }
  function restore(){fallback?.classList.remove('playing')}
  function update(){
    if(!canPlay()){
      video.pause();
      if(reduced.matches || connection?.saveData)restore();
      return;
    }
    video.play().catch(error=>{if(error.name!=='AbortError')restore()});
  }
  video.muted=true;
  video.addEventListener('playing',()=>{
    if(canPlay() && !video.paused)fallback?.classList.add('playing');
  });
  video.addEventListener('error',restore);
  new IntersectionObserver(([entry])=>{
    inView=entry.isIntersecting;
    update();
  }).observe(video);
  document.addEventListener('visibilitychange',update);
  reduced.addEventListener('change',update);
  connection?.addEventListener('change',update);
}
observeLoop($('.ballet'),$('.concept .art'));
observeLoop($('.wish-film'));
