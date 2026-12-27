// Shared bits for every page: the nav links added after the first four pages (papers, deals, nodes, search)
// and the RSS links. Each page sets <html lang> when its language changes; this follows it.
(function(){
 const N={papers:['每日论文','今日の論文','Daily Papers'],deals:['免费额度','無料枠・特典','Free credits'],nodes:['免费节点','無料ノード','Free nodes'],search:['搜索·订阅','検索・購読','Search & RSS']};
 const H={papers:'papers.html',deals:'deals.html',nodes:'nodes.html',search:'search.html'};
 const li=()=>{const l=(document.documentElement.lang||'').toLowerCase();return l.startsWith('zh')?0:l.startsWith('ja')?1:2};
 const code=()=>['zh','ja','en'][li()];
 function nav(){
  const box=document.querySelector('nav.nav');if(!box)return;
  for(const k of ['papers','deals','nodes','search']){
   let a=box.querySelector(`a[data-nav="${k}"]`);
   if(!a){a=document.createElement('a');a.dataset.nav=k;box.appendChild(a);if(location.pathname.endsWith('/'+H[k]))a.setAttribute('aria-current','page')}
   if(a.textContent!==N[k][li()])a.textContent=N[k][li()];
   const h=H[k]+'#'+code();if(a.getAttribute('href')!==h)a.setAttribute('href',h);
  }
  // keep the papers link right after the model board, before contests
  const con=box.querySelector('#navCon'),pap=box.querySelector('a[data-nav="papers"]');
  if(con&&pap&&pap.nextElementSibling!==con)box.insertBefore(pap,con);
 }
 function rss(){
  const l=code();
  for(const [k,t] of [['tech','AI Tech Daily'],['papers','Daily AI Papers'],['models','New AI models']]){
   const href=`feeds/${k}-${l}.xml`;
   let e=document.head.querySelector(`link[data-rss="${k}"]`);
   if(!e){e=document.createElement('link');e.rel='alternate';e.type='application/rss+xml';e.dataset.rss=k;document.head.appendChild(e)}
   if(e.getAttribute('href')!==href){e.setAttribute('href',href);e.title=t}
  }
 }
 const run=()=>{nav();rss()};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',run);else run();
 new MutationObserver(run).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
})();
