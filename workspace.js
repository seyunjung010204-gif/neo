/* NEO 작업 공간: 왼쪽 메뉴(프로젝트·고정·섹션·그룹/정렬), ⋯ 메뉴, 오른쪽 정보 패널(환경·컨텍스트·계정 사용량·결과물),
   프로젝트 설정·기억, GitHub 바로 연결, 기기 표시, 리모트 컨트롤(PC 쪽). index.html 뒤에 불러온다. */
(function(){
const WS = window.WS = {
  proj: store.get('ws_proj',''), projects: [], sections: [], device: null, live: {}, limits: null, limitsAt: 0,
  group: store.get('ws_group','date'), sort: store.get('ws_sort','updated'), showArch: false,
  fold: JSON.parse(store.get('ws_fold','{}')||'{}'), info: store.get('ws_info','1')!=='0'
};
const saveFold=()=>store.set('ws_fold',JSON.stringify(WS.fold));
const jget=async u=>{ try{ return await (await api(u)).json(); }catch(e){ return null; } };
const jp=async(u,b)=>{ try{ return await (await api(u,{method:'POST',body:JSON.stringify(b||{})})).json(); }catch(e){ return {error:String(e)}; } };
const ago=ts=>{ const s=Math.max(0,Math.round(ts-Date.now()/1000)); if(s<60) return '곧'; const h=Math.floor(s/3600), m=Math.round((s%3600)/60);
  return h>=48? Math.round(h/24)+'일 후' : h? `${h}시간 ${m}분 후` : `${m}분 후`; };
const resetAt=ts=>{ const d=new Date(ts*1000), now=new Date(); const same=d.toDateString()===now.toDateString();
  return (same?'':`${d.getMonth()+1}/${d.getDate()} `)+d.toLocaleTimeString('ko-KR',{hour:'numeric',minute:'2-digit'}); };

/* ---------- AI 아이콘 ---------- */
const MKEY={'cloud:meeting':'nexus','cloud:claude':'claude','cloud:codex':'codex','cloud:gemini':'gemini','cloud:liner':'liner'};
function aiKeys(c){ const out=[]; (c.ais||[]).forEach(a=>{ const k=MKEY[a]||WHO_KEY[a]||a; if(k&&!out.includes(k)) out.push(k); });
  if(!out.length&&c.model){ out.push(MKEY[c.model]||'local'); } return out; }
function aiIcon(keys,big){ if(!keys.length) return '';
  const nx=keys.includes('nexus'), mem=keys.filter(k=>k!=='nexus'&&AIW[k]);
  const one=k=>{ const a=AIW[k]; return a?`<i class="wsai" style="background:${a.c}" title="${a.n}">${a.i}</i>`:`<i class="wsai" style="background:#8E8E93" title="로컬 AI">L</i>`; };
  if(nx) return `<span class="wsais${big?' big':''}" title="Nexus${mem.length?' · '+mem.map(k=>AIW[k].n).join('·'):''}"><i class="wsai nx">N</i>${mem.map(k=>`<b style="background:${AIW[k].c}"></b>`).join('')}</span>`;
  return `<span class="wsais${big?' big':''}">${(big?keys:keys.slice(0,1)).map(one).join('')}${!big&&keys.length>1?`<b class="more">+${keys.length-1}</b>`:''}</span>`; }

/* ---------- 데이터 ---------- */
async function loadMeta(){ const j=await jget('/api/projects'); if(j){ WS.projects=j.projects||[]; WS.sections=j.sections||[]; }
  WS.device=WS.device||await jget('/api/device'); window.DEVICE=WS.device; }
const proj=id=>WS.projects.find(p=>p.id===id);
window.NEO_proj=C=>proj(C&&C.project!==undefined?C.project:WS.proj);   // 이 채팅이 속한(새 채팅이면 속하게 될) 프로젝트
window.NEO_saveProj=p=>saveProj(p);
async function setMeta(id,patch){ await jp('/api/conv-meta',Object.assign({id},patch)); if(conv&&conv.id===id) Object.assign(conv,patch); await loadConvs(); }
async function saveProj(p){ const r=await jp('/api/projects',p); await loadMeta(); renderConvs(); return r&&r.project; }
async function saveSections(){ await jp('/api/sections',{sections:WS.sections}); }

/* 대화 저장 직전: 참여 AI·기기·작업 파일 기록 */
window.wsBeforeSave=c=>{ const s=new Set(c.ais||[]); if(c.model) s.add(c.model);
  (c.messages||[]).forEach(m=>(m.parts||[]).forEach(p=>{ if(p.type==='tool'&&p.name==='agent'&&p.args&&p.args.who) s.add(WHO_KEY[p.args.who]||p.args.who); }));
  c.ais=[...s].slice(0,8); if(!c.device&&WS.device) c.device=WS.device; if(WS.proj&&c.project===undefined&&!c.side) c.project=WS.proj; };
/* 답변 중 이벤트: 지금 어떤 파일을 어디서 고치는지 */
window.wsEvent=(C,j)=>{ const L=WS.live[C.id]||(WS.live[C.id]={});
  if(j.tool_start){ const a=j.tool_start.args||{}; const f=a.path||a.file||'';
    const act={write_file:'만드는 중',edit_file:'고치는 중',read_file:'읽는 중',run_python:'실행 중',run_command:'명령 실행 중',agent:'작업 중',web_search:'검색 중',list_files:'둘러보는 중'}[j.tool_start.name]||'작업 중';
    L.file=f||L.file||''; L.act=(a.who?a.who+' · ':'')+act; L.t=Date.now(); }
  if(j.agent_step&&typeof j.agent_step.text==='string'){ const m=j.agent_step.text.match(/([\w\-./가-힣]+\.(?:py|js|ts|tsx|jsx|html|css|md|json|java|kt|swift|c|cpp|go|rs|sql|txt|csv|xlsx|pptx|docx|pdf))/); if(m){ L.file=m[1]; L.act='작업 중'; } }
  if(j.checkpoint&&j.checkpoint.files){ C.files=(C.files||[]).concat(j.checkpoint.files.map(f=>f.path)).filter((x,i,a)=>a.indexOf(x)===i).slice(-30); }
  if(j.done) delete WS.live[C.id];
  clearTimeout(WS._lt); WS._lt=setTimeout(()=>{ renderConvs(); drawInfo(); },400); };

/* ---------- 왼쪽 메뉴 ---------- */
const side=$('.side');
side.querySelector('.searchbox').classList.add('ws-hide');
const XI={leo:'<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="8.5" stroke-dasharray="2.5 3"/></svg>',
  image:'<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="1.8"/><path d="M21 16l-5-5-9 9"/></svg>',
  study:'<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c3 2.5 9 2.5 12 0v-5M22 9v6"/></svg>'};
const nav=document.createElement('nav'); nav.className='wsnav';
nav.innerHTML=[['new','i-new','새로 만들기'],['leo','','LEO'],['search','i-search','검색'],['image','','이미지'],['study','','학습'],['projects','i-proj','프로젝트'],['artifacts','i-art','아티팩트'],
  ['sched','i-clock','예약됨'],['plugins','i-plug','플러그인'],['cloud','i-cloud','클라우드']]
  .map(([k,i,t])=>`<button data-nav="${k}">${i?`<svg class="i"><use href="#${i}"/></svg>`:XI[k]}<span>${t}</span>${k==='cloud'?'<em id="wsCloudDot"></em>':''}${k==='leo'?'<em id="leoDot"></em>':''}</button>`).join('');
side.querySelector('.searchbox').before(nav);
nav.onclick=e=>{ const b=e.target.closest('button'); if(!b) return; const k=b.dataset.nav;
  if(k==='new'){ newChat(); }
  if(k==='leo') openLeo();
  if(k==='image') openImages();
  if(k==='study'){ newChat(); window.NEO_NEXT={study:true}; render(); setTimeout(()=>{ const ta=document.querySelector('.composer textarea'); if(ta){ ta.placeholder='무엇을 공부할까요? 예: 회귀분석 개념, 이번 주 과제 범위'; ta.focus(); } },50); }
  if(k==='search'){ const sb=side.querySelector('.searchbox'); sb.classList.toggle('ws-hide'); if(!sb.classList.contains('ws-hide')) $('#search').focus(); else { $('#search').value=''; renderConvs(); } }
  if(k==='projects') openProjects();
  if(k==='artifacts') openArtifacts();
  if(k==='sched') openSched();
  if(k==='plugins') openPlugins();
  if(k==='cloud') openCloud(); };
$('#search').addEventListener('keydown',e=>{ if(e.key==='Escape'){ $('#search').value=''; side.querySelector('.searchbox').classList.add('ws-hide'); renderConvs(); }
  const m=$('#search').value.match(/neo:\/\/chat\/([\w-]+)/); if(e.key==='Enter'&&m){ openConv(m[1]); $('#search').value=''; renderConvs(); } });

/* 계정 칸 (왼쪽 아래) */
const foot=side.querySelector('.side-foot'); const acct=document.createElement('button'); acct.className='wsacct'; acct.title='설정·계정';
acct.innerHTML='<i class="wsav">N</i><span class="wsan">NEO</span>'; foot.prepend(acct);
acct.onclick=()=>$('#setBtn').click();
async function drawAcct(){ const me=((await jget('/api/auth/me'))||{}).user; const n=(me&&(me.name||(me.email||'').split('@')[0]))||(CSET&&CSET.user_name)||'로그인 안 됨';
  acct.querySelector('.wsav').textContent=(n[0]||'N').toUpperCase(); acct.querySelector('.wsan').textContent=n; }

function rowConv(c){ const d=document.createElement('div'); const run=RUNS[c.id], L=WS.live[c.id];
  d.className='conv wsrow'+(conv&&conv.id===c.id?' active':'')+(run?' running':''); d.dataset.id=c.id;
  const git=c.git&&c.git.repo, other=c.device&&c.device.id&&WS.device&&c.device.id!==WS.device.id;
  const badges=aiIcon(aiKeys(c))+(git?`<span class="wsb" title="GitHub ${esc(c.git.repo)}${c.git.branch?' · '+esc(c.git.branch):''}"><svg class="i"><use href="#i-branch"/></svg></span>`:'')
    +(c.folder?`<span class="wsb${other?' far':''}" title="${other?'다른 기기':'이 기기'}: ${esc((c.device&&c.device.name)||(WS.device&&WS.device.name)||'')}&#10;${esc(c.folder)}"><svg class="i"><use href="#i-${(c.device&&c.device.os)==='Windows'?'pc':'laptop'}"/></svg></span>`:'')
    +(c.has_memory?'<span class="wsb" title="이 채팅만의 기억이 있어요">◆</span>':'');
  let sub;
  if(run&&L&&L.file) sub=`<span class="wslive">${esc(L.act||'작업 중')} · ${esc(L.file.split(/[\\/]/).pop())}</span>`;
  else if(git) sub=`${esc(c.git.repo)}${c.git.branch?' · '+esc(c.git.branch):''}`;
  else if(c.folder) sub=esc(prettyPath(c.folder).replace(/\/$/,'').split('/').slice(-2).join('/'));
  else sub=esc(shortDate(c.updated)+'  '+(c.preview||''));
  d.innerHTML=`<div class="ct"></div><span class="wsbadges">${badges}</span><button class="x" title="삭제">✕</button><button class="wsdots" title="더 보기">⋯</button>`;
  const ct=d.querySelector('.ct'); ct.textContent=c.title||'새 기록';
  d.title=(c.title||'새 기록')+'\n'+sub.replace(/<[^>]+>/g,'').replace(/&amp;/g,'&').replace(/&lt;/g,'<').replace(/&gt;/g,'>')+'\n(더블클릭해서 이름 바꾸기)';
  ct.ondblclick=e=>{ e.stopPropagation(); clearTimeout(d._t); inlineRename(ct,c); };
  d.querySelector('.x').onclick=async e=>{ e.stopPropagation(); if(!confirm('이 기록을 삭제할까요?')) return;
    await api('/api/conversations/'+c.id,{method:'DELETE'}); if(conv&&conv.id===c.id) newChat(); loadConvs(); };
  d.onclick=e=>{ if(e.target.closest('.wsdots,.x')||ct.isContentEditable) return; if(e.detail>1) return; clearTimeout(d._t); d._t=setTimeout(()=>openConv(c.id),200); };
  d.oncontextmenu=e=>{ e.preventDefault(); convMenu(c,d.querySelector('.wsdots')); };
  d.querySelector('.wsdots').onclick=e=>{ e.stopPropagation(); convMenu(c,e.currentTarget); };
  return d; }

function inlineRename(ct,c){ const old=c.title||''; ct.contentEditable='true'; ct.focus(); const r=document.createRange(); r.selectNodeContents(ct); const sl=getSelection(); sl.removeAllRanges(); sl.addRange(r);
  let done=false; const fin=async ok=>{ if(done) return; done=true; ct.removeAttribute('contenteditable'); const v=ct.textContent.trim();
    if(ok&&v&&v!==old){ await setMeta(c.id,{title:v.slice(0,80)}); toast('이름을 바꿨어요'); } else ct.textContent=old; };
  ct.onkeydown=e=>{ if(e.key==='Enter'&&!e.isComposing){ e.preventDefault(); fin(true); } if(e.key==='Escape'){ e.preventDefault(); fin(false); } e.stopPropagation(); };
  ct.onblur=()=>fin(true); }
window.wsInlineRename=inlineRename;

function rowProj(p,list){ const d=document.createElement('div'); d.className='conv wsrow wsproj'+(WS.proj===p.id?' active':'');
  const keys=[...new Set(list.filter(c=>c.project===p.id).flatMap(aiKeys))];
  d.innerHTML=`<div class="ct"><svg class="i wspi"><use href="#i-proj"/></svg><span></span></div><span class="wsbadges">${aiIcon(keys)}</span><button class="wsdots" title="더 보기">⋯</button>`;
  d.querySelector('.ct span').textContent=p.name||'프로젝트';
  d.onclick=e=>{ if(e.target.closest('.wsdots')) return; enterProj(p.id); };
  d.oncontextmenu=e=>{ e.preventDefault(); projMenu(p,d.querySelector('.wsdots')); };
  d.querySelector('.wsdots').onclick=e=>{ e.stopPropagation(); projMenu(p,e.currentTarget); };
  return d; }

function head(el,key,label,tools){ const h=document.createElement('div'); h.className='grp wshead'+(WS.fold[key]?' fold':'');
  h.innerHTML=`<button class="wsht"><span>${esc(label)}</span><span class="car">▾</span></button>${tools||''}`;
  h.querySelector('.wsht').onclick=()=>{ WS.fold[key]=!WS.fold[key]; saveFold(); renderConvs(); }; el.appendChild(h); return !WS.fold[key]; }

function enterProj(id){ WS.proj=id; store.set('ws_proj',id); newChat(); renderConvs(); }
function leaveProj(){ WS.proj=''; store.set('ws_proj',''); renderConvs(); render(); }

window.renderConvs=function(){
  const q=$('#search').value.trim().toLowerCase(), el=$('#convs'); el.innerHTML='';
  if(q) side.querySelector('.searchbox').classList.remove('ws-hide');
  let list=convList.filter(c=>(c.kind||'chat')===kind&&c.id!=='leo');
  if(q) list=list.filter(c=>(c.title+' '+(c.preview||'')+' '+(c.folder||'')).toLowerCase().includes(q));
  const arch=list.filter(c=>c.archived); list=list.filter(c=>!c.archived);
  const sorter=WS.sort==='name'?(a,b)=>(a.title||'').localeCompare(b.title||'','ko'):(a,b)=>b.updated-a.updated;
  // 프로젝트 안
  if(WS.proj){ const p=proj(WS.proj); if(!p){ WS.proj=''; return renderConvs(); }
    const h=document.createElement('div'); h.className='wsphead';
    h.innerHTML=`<button class="wsback" title="모든 기록으로">‹</button><svg class="i"><use href="#i-proj"/></svg><b></b><button class="wsdots" title="프로젝트 설정">⋯</button>`;
    h.querySelector('b').textContent=p.name; h.querySelector('.wsback').onclick=leaveProj;
    h.querySelector('.wsdots').onclick=e=>{ e.stopPropagation(); projMenu(p,e.currentTarget); };
    el.appendChild(h);
    if(p.desc){ const ds=document.createElement('div'); ds.className='wspdesc'; ds.textContent=p.desc; el.appendChild(ds); }
    const mine=list.filter(c=>c.project===p.id).sort(sorter);
    mine.forEach(c=>el.appendChild(rowConv(c)));
    if(!mine.length){ el.insertAdjacentHTML('beforeend','<div class="grp" style="font-weight:400">이 프로젝트의 첫 채팅을 시작해 보세요</div>'); }
    return; }
  // 고정됨
  const pinP=WS.projects.filter(p=>p.pinned&&!p.archived).sort((a,b)=>(a.order||0)-(b.order||0));
  const pinC=list.filter(c=>c.pinned).sort((a,b)=>(b.pinned||0)-(a.pinned||0));
  if((pinP.length||pinC.length)&&head(el,'pin','고정됨')){ pinP.forEach(p=>el.appendChild(rowProj(p,convList))); pinC.forEach(c=>el.appendChild(rowConv(c))); }
  // 프로젝트
  const projs=WS.projects.filter(p=>!p.pinned&&!p.archived).sort((a,b)=>(a.order||0)-(b.order||0)||(b.updated||0)-(a.updated||0));
  if(head(el,'proj','프로젝트',`<button class="wsadd" title="새 프로젝트">＋</button>`)){
    projs.slice(0,WS.fold.projAll?99:6).forEach(p=>el.appendChild(rowProj(p,convList)));
    if(projs.length>6){ const m=document.createElement('button'); m.className='wsmore'; m.textContent=WS.fold.projAll?'접기':`프로젝트 ${projs.length-6}개 더 보기`; m.onclick=()=>{ WS.fold.projAll=!WS.fold.projAll; saveFold(); renderConvs(); }; el.appendChild(m); }
    if(!WS.projects.filter(p=>!p.archived).length) el.insertAdjacentHTML('beforeend','<div class="wsempty">채팅을 주제별로 묶고, 지침·기억을 따로 둘 수 있어요</div>'); }
  const add=el.querySelector('.wsadd'); if(add) add.onclick=e=>{ e.stopPropagation(); editProj(null); };
  const rest=list.filter(c=>!c.pinned&&!c.project);
  // 섹션
  WS.sections.forEach(s=>{ const items=rest.filter(c=>c.section===s.id).sort(sorter);
    const t=`<button class="wsadd wssec" title="섹션 메뉴">⋯</button>`;
    if(head(el,'s_'+s.id,s.name,t)) items.forEach(c=>el.appendChild(rowConv(c)));
    el.lastChild&&el.querySelectorAll('.wssec').forEach(b=>{ if(!b.onclick) b.onclick=e=>{ e.stopPropagation(); secMenu(s,b); }; }); });
  // 최근 항목 (그룹·정렬)
  const rec=rest.filter(c=>!WS.sections.some(s=>s.id===c.section)).sort(sorter);
  const gl={date:'날짜',project:'프로젝트',folder:'폴더',device:'기기',none:'없음'}[WS.group];
  if(head(el,'recent','최근 항목',`<button class="wsadd wsgs" title="그룹·정렬 (지금: ${gl})">⇅</button>`)){
    let last=null; const gkey=c=>WS.group==='date'?groupOf(c.updated):WS.group==='folder'?(c.git&&c.git.repo)||(c.folder?prettyPath(c.folder).replace(/\/$/,'').split('/').pop():'폴더 없음')
      :WS.group==='device'?((c.device&&c.device.name)||'알 수 없음'):WS.group==='project'?'프로젝트 없음':'';
    let arr=rec; if(WS.group==='folder'||WS.group==='device'){ const ord={}; arr.forEach(c=>{ const k=gkey(c); ord[k]=Math.max(ord[k]||0,c.updated); }); arr=[...arr].sort((a,b)=>(ord[gkey(b)]-ord[gkey(a)])||sorter(a,b)); }
    arr.forEach(c=>{ const g=gkey(c); if(g&&g!==last){ const h=document.createElement('div'); h.className='grp wssub'; h.textContent=g; el.appendChild(h); last=g; } el.appendChild(rowConv(c)); });
    if(!arr.length) el.insertAdjacentHTML('beforeend',`<div class="grp" style="font-weight:400">${q?'검색 결과 없음':'아직 기록이 없어요'}</div>`); }
  el.querySelector('.wsgs').onclick=e=>{ e.stopPropagation(); groupMenu(e.currentTarget); };
  // 보관됨
  const archP=WS.projects.filter(p=>p.archived);
  if(arch.length||archP.length){ const b=document.createElement('button'); b.className='wsmore'; b.textContent=WS.showArch?'보관함 닫기':`보관됨 (${arch.length+archP.length})`;
    b.onclick=()=>{ WS.showArch=!WS.showArch; renderConvs(); }; el.appendChild(b);
    if(WS.showArch){ archP.forEach(p=>el.appendChild(rowProj(p,convList))); arch.sort(sorter).forEach(c=>el.appendChild(rowConv(c))); } }
};

/* ---------- 팝업 메뉴 ---------- */
function popMenu(anchor,items,sub){ closeMenus(sub); const m=document.createElement('div'); m.className='wsmenu'+(sub?' sub':''); m.dataset.sub=sub?'1':'';
  items.forEach(it=>{ if(it==='-'){ m.insertAdjacentHTML('beforeend','<div class="msep"></div>'); return; }
    const b=document.createElement('button'); b.className='wsmi'+(it.danger?' danger':'')+(it.dis?' dis':'');
    b.innerHTML=`<span>${esc(it.t)}</span>${it.sub?'<b>›</b>':it.k?`<kbd>${it.k}</kbd>`:''}`;
    b.onclick=e=>{ e.stopPropagation(); if(it.dis) return; if(it.sub){ popMenu(b,it.sub(),true); return; } closeMenus(); it.fn&&it.fn(); };
    if(it.sub) b.onmouseenter=()=>popMenu(b,it.sub(),true);
    else if(!sub) b.onmouseenter=()=>closeMenus(true);
    m.appendChild(b); });
  document.body.appendChild(m); const r=anchor.getBoundingClientRect();
  let x=sub?r.right+4:r.left, y=sub?r.top-5:r.bottom+4;
  if(x+m.offsetWidth>innerWidth-8) x=sub?r.left-m.offsetWidth-4:innerWidth-m.offsetWidth-8;
  if(y+m.offsetHeight>innerHeight-8) y=Math.max(8,innerHeight-m.offsetHeight-8);
  m.style.left=x+'px'; m.style.top=y+'px';
  if(!sub){ m._keys=items.filter(i=>i&&i.k).reduce((o,i)=>(o[i.k.toLowerCase()]=i,o),{}); WS.menu=m; }
  return m; }
function closeMenus(onlySub){ document.querySelectorAll(onlySub?'.wsmenu.sub':'.wsmenu').forEach(x=>x.remove()); if(!onlySub) WS.menu=null; }
document.addEventListener('click',e=>{ if(!e.target.closest('.wsmenu')) closeMenus(); });
document.addEventListener('keydown',e=>{ if(!WS.menu) return; if(e.key==='Escape'){ closeMenus(); return; }
  const it=WS.menu._keys&&WS.menu._keys[e.key.toLowerCase()]; if(it&&!e.metaKey&&!e.ctrlKey&&!/INPUT|TEXTAREA/.test(document.activeElement.tagName)){ e.preventDefault(); closeMenus(); it.fn&&it.fn(); } },true);

async function full(id){ return RUNS[id]?RUNS[id].conv:await jget('/api/conversations/'+id); }
function convMenu(c,anchor){
  const pinned=!!c.pinned;
  popMenu(anchor,[
    {t:'다음에서 열기',sub:()=>[
      {t:'메인 화면',fn:()=>openConv(c.id)},
      {t:'서브 에이전트 창 (나란히)',fn:async()=>{ const f=await full(c.id); if(!f) return; PANES.sub.conv=f; if(!PORDER.includes('sub')) openPane('sub'); else renderPane('sub'); }},
      ...(c.folder?[{t:(navigator.userAgent.includes('Windows')?'탐색기':'Finder')+'에서 폴더',fn:()=>api('/api/open',{method:'POST',body:JSON.stringify({path:c.folder})})}]:[]),
      '-',
      ...TARGETS.map(([k,n])=>({t:n+' 앱에서 이어가기',fn:async()=>{ toast('인수인계 메모를 만드는 중…'); const r=await jp('/api/handoff',{conv:c.id,target:k,web:false}); toast(r.ok?`메모를 복사했어요 → ${r.opened}에서 붙여넣기`:(r.error||'실패했어요')); }}))]},
    '-',
    {t:pinned?'고정 해제':'고정',k:'P',fn:()=>setMeta(c.id,{pinned:pinned?0:Date.now()/1000})},
    {t:'이름 변경',k:'R',fn:()=>{ const n=prompt('새 이름',c.title||''); if(n&&n.trim()) setMeta(c.id,{title:n.trim().slice(0,80)}); }},
    {t:'포크',k:'F',fn:async()=>{ const r=await jp('/api/conv-fork',{id:c.id}); if(r.id){ await loadConvs(); openConv(r.id); toast('복제본을 만들었어요 — 여기서 다르게 이어가 보세요'); } }},
    {t:'공유',sub:()=>[
      {t:'마크다운(.md)으로 저장',fn:async()=>{ const f=await full(c.id); const keep=conv; conv=f; exportConv(); conv=keep; }},
      {t:'대화 내용 복사',fn:async()=>{ const f=await full(c.id); const md=(f.messages||[]).filter(m=>!m.compactNote).map(m=>(m.role==='user'?'나: '+(m.display||m.content):'AI: '+(m.content||''))).join('\n\n'); await navigator.clipboard.writeText(md); toast('대화 내용을 복사했어요'); }}]},
    {t:'링크 복사',k:'C',fn:async()=>{ await navigator.clipboard.writeText('neo://chat/'+c.id); toast('링크를 복사했어요 — 검색 칸에 붙여넣으면 바로 열려요'); }},
    '-',
    {t:'섹션으로 이동',sub:()=>[...WS.sections.map(s=>({t:(c.section===s.id?'✓ ':'')+s.name,fn:()=>setMeta(c.id,{section:s.id,project:''})})),
      ...(WS.sections.length?['-']:[]),{t:'새 섹션…',fn:async()=>{ const n=prompt('섹션 이름'); if(!n) return; const s={id:'s'+Date.now().toString(36),name:n.trim().slice(0,40)}; WS.sections.push(s); await saveSections(); setMeta(c.id,{section:s.id,project:''}); }},
      ...(c.section?[{t:'섹션에서 빼기',fn:()=>setMeta(c.id,{section:''})}]:[])]},
    {t:'프로젝트로 이동',sub:()=>[...WS.projects.filter(p=>!p.archived).map(p=>({t:(c.project===p.id?'✓ ':'')+p.name,fn:()=>setMeta(c.id,{project:p.id,section:''})})),
      ...(WS.projects.length?['-']:[]),{t:'새 프로젝트…',fn:async()=>{ const p=await editProj(null); if(p) setMeta(c.id,{project:p.id,section:''}); }},
      ...(c.project?[{t:'프로젝트에서 빼기',fn:()=>setMeta(c.id,{project:''})}]:[])]},
    {t:'기억 관리…',k:'M',fn:()=>editMemory('conv',c)},
    '-',
    {t:c.archived?'보관 해제':'보관',k:'A',fn:()=>setMeta(c.id,{archived:!c.archived})},
    {t:'삭제',k:'D',danger:true,fn:async()=>{ if(!confirm(`‘${c.title||'이 기록'}’을 삭제할까요? 되돌릴 수 없어요.`)) return;
      await api('/api/conversations/'+c.id,{method:'DELETE'}); if(conv&&conv.id===c.id) newChat(); loadConvs(); }}]); }

function projMenu(p,anchor){ const vis=WS.projects.filter(x=>!x.archived&&!!x.pinned===!!p.pinned).sort((a,b)=>(a.order||0)-(b.order||0)); const i=vis.indexOf(p);
  const move=async d=>{ const j=i+d; if(j<0||j>=vis.length) return; vis.splice(j,0,vis.splice(i,1)[0]); for(let k=0;k<vis.length;k++){ vis[k].order=k; await jp('/api/projects',{id:vis[k].id,order:k}); } await loadMeta(); renderConvs(); };
  popMenu(anchor,[
    {t:'열기',fn:()=>enterProj(p.id)},
    {t:'이 프로젝트에서 새 채팅',fn:()=>{ enterProj(p.id); }},
    '-',
    {t:p.pinned?'고정 해제':'고정',k:'P',fn:()=>saveProj({id:p.id,pinned:!p.pinned})},
    {t:'순서 변경',sub:()=>[{t:'위로',dis:i<=0,fn:()=>move(-1)},{t:'아래로',dis:i>=vis.length-1,fn:()=>move(1)},{t:'맨 위로',dis:i<=0,fn:()=>move(-i)}]},
    {t:'세부사항 수정…',k:'E',fn:()=>editProj(p)},
    {t:'기억 관리…',k:'M',fn:()=>editMemory('proj',p)},
    '-',
    {t:p.archived?'보관 해제':'보관',k:'A',fn:()=>{ saveProj({id:p.id,archived:!p.archived}); if(WS.proj===p.id) leaveProj(); }},
    {t:'삭제',k:'D',danger:true,fn:async()=>{ if(!confirm(`프로젝트 ‘${p.name}’을 삭제할까요?\n안의 채팅은 지우지 않고 ‘최근 항목’으로 옮겨요.`)) return;
      await jp('/api/projects/delete',{id:p.id}); if(WS.proj===p.id) leaveProj(); await loadMeta(); loadConvs(); }}]); }

function secMenu(s,anchor){ popMenu(anchor,[
  {t:'이름 변경',fn:async()=>{ const n=prompt('섹션 이름',s.name); if(n){ s.name=n.trim().slice(0,40); await saveSections(); renderConvs(); } }},
  {t:'위로',fn:async()=>{ const i=WS.sections.indexOf(s); if(i>0){ WS.sections.splice(i-1,0,WS.sections.splice(i,1)[0]); await saveSections(); renderConvs(); } }},
  {t:'섹션 삭제 (채팅은 남김)',danger:true,fn:async()=>{ WS.sections=WS.sections.filter(x=>x!==s); await saveSections();
    for(const c of convList.filter(c=>c.section===s.id)) await jp('/api/conv-meta',{id:c.id,section:''}); loadConvs(); }}]); }

function groupMenu(anchor){ const ck=(a,b)=>(a===b?'✓ ':'');
  popMenu(anchor,[
    ...[['date','날짜별'],['folder','폴더·저장소별'],['device','기기별'],['none','묶지 않기']].map(([k,t])=>({t:ck(WS.group,k)+'그룹: '+t,fn:()=>{ WS.group=k; store.set('ws_group',k); renderConvs(); }})),
    '-',
    ...[['updated','최근 수정 순'],['name','이름 순']].map(([k,t])=>({t:ck(WS.sort,k)+'정렬: '+t,fn:()=>{ WS.sort=k; store.set('ws_sort',k); renderConvs(); }})),
    '-',
    {t:'새 섹션 만들기…',fn:async()=>{ const n=prompt('섹션 이름 (예: 수업, 캡스톤)'); if(!n) return; WS.sections.push({id:'s'+Date.now().toString(36),name:n.trim().slice(0,40)}); await saveSections(); renderConvs(); }},
    {t:WS.showArch?'보관함 숨기기':'보관함 보기',fn:()=>{ WS.showArch=!WS.showArch; renderConvs(); }}]); }

/* ---------- 시트(모달) ---------- */
function sheet(title,html,wide){ const s=document.createElement('div'); s.className='sheet show wssheet';
  s.innerHTML=`<div class="panel" style="width:min(${wide||560}px,94vw)"><div class="shead"><h3></h3><button class="pbtn wsx" style="margin-left:auto">닫기</button></div><div class="wsbody">${html}</div></div>`;
  s.querySelector('h3').textContent=title; const close=()=>s.remove();
  s.querySelector('.wsx').onclick=close; s.onclick=e=>{ if(e.target===s) close(); };
  s.addEventListener('keydown',e=>{ if(e.key==='Escape') close(); }); document.body.appendChild(s); s.close=close; return s; }

async function editProj(p){ const isNew=!p; p=p||{name:'',desc:'',instructions:'',memory:'',share_memory:true,folder:''};
  return new Promise(ok=>{
  const s=sheet(isNew?'새 프로젝트':'프로젝트 세부사항',`
    <label class="wsf">이름<input id="pjName" maxlength="60" placeholder="예: 캡스톤 디자인"></label>
    <label class="wsf">설명<textarea id="pjDesc" rows="2" placeholder="이 프로젝트가 무엇인지 (AI도 참고해요)"></textarea></label>
    <label class="wsf">프로젝트 지침<textarea id="pjIns" rows="5" placeholder="이 프로젝트의 모든 채팅에서 AI가 따를 규칙 (예: 보고서는 표로, 한국어 존댓말)"></textarea></label>
    <label class="wsf">프로젝트 기억<textarea id="pjMem" rows="4" placeholder="이 프로젝트에서 AI가 기억할 사실 (한 줄에 하나)"></textarea></label>
    <label class="wsck"><input type="checkbox" id="pjShare"> 프로젝트 안 채팅끼리 기억 공유 <small>각 채팅의 ‘이 채팅만의 기억’을 다른 채팅도 참고해요</small></label>
    <label class="wsf">작업 폴더 <small>비워 두면 폴더 없이</small><div style="display:flex;gap:6px"><input id="pjFolder" placeholder="~/Desktop/프로젝트" style="flex:1"><button class="pbtn" id="pjGh">GitHub에서…</button></div></label>
    <div class="wsrowbtn"><button class="pbtn" id="pjCancel">취소</button><button class="pbtn primary" id="pjOk">${isNew?'만들기':'저장'}</button></div>`);
  const $s=q=>s.querySelector(q);
  $s('#pjName').value=p.name||''; $s('#pjDesc').value=p.desc||''; $s('#pjIns').value=p.instructions||''; $s('#pjMem').value=p.memory||'';
  $s('#pjShare').checked=p.share_memory!==false; $s('#pjFolder').value=p.folder?prettyPath(p.folder):'';
  $s('#pjGh').onclick=()=>pickRepo(f=>{ $s('#pjFolder').value=prettyPath(f); });
  $s('#pjCancel').onclick=()=>{ s.close(); ok(null); };
  $s('#pjOk').onclick=async()=>{ const name=$s('#pjName').value.trim(); if(!name){ $s('#pjName').focus(); return; }
    const r=await saveProj({id:p.id,name,desc:$s('#pjDesc').value.trim(),instructions:$s('#pjIns').value,memory:$s('#pjMem').value,
      share_memory:$s('#pjShare').checked,folder:$s('#pjFolder').value.trim()});
    s.close(); if(isNew&&r){ toast('프로젝트를 만들었어요'); } ok(r); };
  setTimeout(()=>$s('#pjName').focus(),30); }); }

async function editMemory(type,o){ let cur='', title;
  if(type==='conv'){ const f=await full(o.id); cur=(f&&f.memory)||''; title='이 채팅만의 기억 — '+(o.title||''); }
  else { cur=o.memory||''; title='프로젝트 기억 — '+o.name; }
  const s=sheet(title,`<p class="wshint">${type==='conv'?'이 채팅에서만 AI가 기억할 내용이에요. 다른 채팅에는 영향이 없어요 (프로젝트에서 ‘기억 공유’를 켜면 같은 프로젝트 채팅끼리는 함께 봐요).':'이 프로젝트의 모든 채팅에서 AI가 기억할 내용이에요.'} 전체 기억은 설정 → 지침·기억에서 관리해요.</p>
    <textarea id="memTa" rows="10" style="width:100%" placeholder="- 한 줄에 하나씩"></textarea>
    <div class="wsrowbtn"><button class="pbtn" id="memClr">비우기</button><span style="flex:1"></span><button class="pbtn" id="memNo">취소</button><button class="pbtn primary" id="memOk">저장</button></div>`);
  const ta=s.querySelector('#memTa'); ta.value=cur; ta.focus();
  s.querySelector('#memClr').onclick=()=>{ ta.value=''; ta.focus(); };
  s.querySelector('#memNo').onclick=()=>s.close();
  s.querySelector('#memOk').onclick=async()=>{ if(type==='conv') await setMeta(o.id,{memory:ta.value.trim()}); else await saveProj({id:o.id,memory:ta.value.trim()}); s.close(); toast('기억을 저장했어요'); drawInfo(); }; }

async function openProjects(){ await loadMeta();
  const s=sheet('프로젝트',`<div class="wsrowbtn" style="margin:0 0 10px"><input id="pjQ" placeholder="프로젝트 검색" style="flex:1"><button class="pbtn primary" id="pjNew">＋ 새 프로젝트</button></div><div id="pjList"></div>`,620);
  const draw=()=>{ const q=s.querySelector('#pjQ').value.trim().toLowerCase(); const box=s.querySelector('#pjList');
    const ps=WS.projects.filter(p=>!q||(p.name+' '+(p.desc||'')).toLowerCase().includes(q));
    box.innerHTML=ps.length?'':'<div class="wshint">아직 프로젝트가 없어요. 관련 채팅을 한곳에 모으고 지침·기억을 따로 둘 수 있어요.</div>';
    ps.forEach(p=>{ const n=convList.filter(c=>c.project===p.id).length; const d=document.createElement('div'); d.className='wscard';
      d.innerHTML=`<div><b></b>${p.pinned?' <small>📌</small>':''}${p.archived?' <small>(보관됨)</small>':''}<div class="wshint"></div></div><span class="wshint">채팅 ${n}개</span><button class="wsdots">⋯</button>`;
      d.querySelector('b').textContent=p.name; d.querySelector('div .wshint').textContent=p.desc||'';
      d.onclick=e=>{ if(e.target.closest('.wsdots')) return; s.close(); enterProj(p.id); };
      d.querySelector('.wsdots').onclick=e=>{ e.stopPropagation(); projMenu(p,e.currentTarget); };
      box.appendChild(d); }); };
  s.querySelector('#pjQ').oninput=draw; s.querySelector('#pjNew').onclick=async()=>{ const p=await editProj(null); if(p){ s.close(); enterProj(p.id); } }; draw(); }

async function openArtifacts(){ const s=sheet('아티팩트 · 만든 파일','<div class="wshint">불러오는 중…</div>',680); const list=await jget('/api/artifacts')||[];
  const body=s.querySelector('.wsbody'); if(!list.length){ body.innerHTML='<div class="wshint">아직 AI가 만든 파일이 없어요. “PPT 만들어줘”, “엑셀로 정리해줘”처럼 요청해 보세요.</div>'; return; }
  body.innerHTML='<input id="arQ" placeholder="파일 이름 검색" style="width:100%;margin-bottom:8px"><div id="arList"></div>';
  const draw=()=>{ const q=body.querySelector('#arQ').value.trim().toLowerCase(); const box=body.querySelector('#arList'); box.innerHTML='';
    list.filter(a=>!q||(a.name+a.title).toLowerCase().includes(q)).forEach(a=>{ const d=document.createElement('div'); d.className='wscard';
      const ext=(a.name.split('.').pop()||'').toUpperCase().slice(0,4);
      d.innerHTML=`<i class="wsext">${esc(ext)}</i><div style="min-width:0;flex:1"><b></b><div class="wshint"></div></div><button class="pbtn wsop">열기</button><button class="pbtn wscv">대화</button>`;
      d.querySelector('b').textContent=a.name; d.querySelector('.wshint').textContent=(a.title||'')+' · '+shortDate(a.updated);
      d.querySelector('.wsop').onclick=()=>api('/api/open',{method:'POST',body:JSON.stringify(a.path?{path:a.path}:{conv:a.conv,name:a.name})});
      d.querySelector('.wscv').onclick=()=>{ s.close(); setKind(a.kind||'chat',true); openConv(a.conv); };
      box.appendChild(d); }); };
  body.querySelector('#arQ').oninput=draw; draw(); }

async function openPlugins(){ const s=sheet('플러그인 · 스킬 · 명령어','<div class="wshint">불러오는 중…</div>',640);
  const cmds=await jget('/api/commands?folder='+encodeURIComponent(folder||''))||[]; const sk=SKILLS||[];
  const body=s.querySelector('.wsbody');
  body.innerHTML=`<div class="sgrp" style="margin-top:0">스킬 <small style="font-weight:400">— 누르면 지금 대화에 적용돼요</small></div><div id="plSk"></div>
    <div class="sgrp">내 명령어 <small style="font-weight:400">— 입력창에 / 를 치면 써요 (~/.claude/commands · ~/.codex/prompts · ~/.gemini/commands)</small></div><div id="plCmd"></div>
    <div class="sgrp">기본 / 명령어</div><div class="wshint">${SLASH.map(x=>'/'+x[0]).join('  ')}</div>`;
  const a=body.querySelector('#plSk'); if(!sk.length) a.innerHTML='<div class="wshint">설치된 스킬이 없어요</div>';
  sk.forEach(k=>{ const d=document.createElement('div'); d.className='wscard'; d.innerHTML=`<div style="flex:1;min-width:0"><b></b><div class="wshint"></div></div><button class="pbtn">${mode===k.dir?'사용 중':'사용'}</button>`;
    d.querySelector('b').textContent=k.name||k.dir; d.querySelector('.wshint').textContent=(k.desc||k.description||'').slice(0,120);
    d.querySelector('button').onclick=()=>{ setMode(k.dir); s.close(); toast('스킬 적용: '+(k.name||k.dir)); }; a.appendChild(d); });
  const b=body.querySelector('#plCmd'); if(!cmds.length) b.innerHTML='<div class="wshint">아직 직접 만든 명령어가 없어요. 위 폴더에 .md(.toml) 파일을 두면 나타나요.</div>';
  cmds.forEach(c=>{ const d=document.createElement('div'); d.className='wscard'; d.innerHTML=`<div style="flex:1;min-width:0"><b></b><div class="wshint"></div></div><small class="wshint"></small>`;
    d.querySelector('b').textContent='/'+c.name; d.querySelector('div .wshint').textContent=c.desc||''; d.querySelector('small').textContent=c.src||''; b.appendChild(d); }); }

async function openCloud(){ const s=sheet('클라우드 · 기기','<div class="wshint">불러오는 중…</div>',600); const dv=await jget('/api/devices')||{list:[]};
  const rc=await jget('/api/remote')||{}; const body=s.querySelector('.wsbody');
  if(!dv.login){ body.innerHTML='<p class="wshint">NEO 계정에 로그인하면 대화·프로젝트가 클라우드에 저장되고, 같은 계정의 다른 컴퓨터·노트북·휴대폰에서 이어서 볼 수 있어요.</p><button class="pbtn primary" id="clLogin">로그인하러 가기</button>';
    body.querySelector('#clLogin').onclick=()=>{ s.close(); $('#setBtn').click(); }; return; }
  body.innerHTML=`<div class="opt"><span>클라우드 동기화<br><small class="wshint">대화·프로젝트·설정을 계정에 저장하고 다른 기기와 맞춰요</small></span><button class="pbtn primary" id="clSync">지금 동기화</button></div>
    <div class="sgrp">이 계정의 기기</div><div id="clDev"></div>
    <div class="opt"><span>리모트 컨트롤<br><small class="wshint">${rc.on?'켜짐 · 연결된 휴대폰 '+(rc.paired||[]).length+'대':'꺼짐'}</small></span><button class="pbtn" id="clRc">설정…</button></div>`;
  const box=body.querySelector('#clDev');
  dv.list.forEach(d=>{ const e=document.createElement('div'); e.className='wscard';
    e.innerHTML=`<svg class="i"><use href="#i-${d.os==='Windows'?'pc':'laptop'}"/></svg><div style="flex:1"><b></b>${d.me?' <small>(이 기기)</small>':''}<div class="wshint">${esc(d.os||'')}${d.version?' · NEO '+esc(d.version):''}${d.seen?' · '+shortDate(d.seen)+' 접속':''}${d.remote?' · 리모트 켜짐':''}</div></div>`;
    e.querySelector('b').textContent=d.name||'기기'; box.appendChild(e); });
  body.querySelector('#clSync').onclick=async e=>{ e.target.textContent='동기화 중…'; const r=await jp('/api/auth/sync',{});
    e.target.textContent='지금 동기화'; toast(r.error?r.error:`받음 ${r.down||0} · 올림 ${r.up||0}${r.projects?' · 프로젝트 '+r.projects:''}`); await loadMeta(); loadConvs(); };
  body.querySelector('#clRc').onclick=()=>{ s.close(); $('#setBtn').click(); setTimeout(()=>setPage('remote'),50); }; }

/* ---------- GitHub 저장소 바로 연결 ---------- */
async function pickRepo(done){ const s=sheet('GitHub 저장소 연결','<div class="wshint">내 저장소를 불러오는 중…</div>',600); const r=await jget('/api/github/repos')||{};
  const body=s.querySelector('.wsbody');
  body.innerHTML=`<p class="wshint">저장소를 고르면 이 컴퓨터의 ‘NEO Projects’ 폴더로 받아서(이미 있으면 최신으로 맞춰서) 작업 폴더로 연결해요. 바뀐 내용은 git으로 관리돼요.</p>
    <div class="wsrowbtn" style="margin:0 0 8px"><input id="ghQ" placeholder="${r.ok?'저장소 검색 또는 owner/name 입력':'owner/name 입력'}" style="flex:1"><button class="pbtn primary" id="ghGo">연결</button></div><div id="ghList">${r.ok?'':`<div class="merr">${esc(r.error||'목록을 못 불러왔어요')}</div>`}</div>`;
  const go=async repo=>{ body.querySelector('#ghGo').textContent='받는 중…'; const x=await jp('/api/github/clone',{repo}); body.querySelector('#ghGo').textContent='연결';
    if(!x.ok){ toast(x.error||'실패했어요'); return; } s.close(); toast((x.existed?'최신으로 맞췄어요: ':'받았어요: ')+repo); done(x.folder,repo); };
  const draw=()=>{ const q=body.querySelector('#ghQ').value.trim().toLowerCase(), box=body.querySelector('#ghList'); if(!r.ok) return; box.innerHTML='';
    (r.repos||[]).filter(x=>!q||x.nameWithOwner.toLowerCase().includes(q)).slice(0,40).forEach(x=>{ const d=document.createElement('div'); d.className='wscard';
      d.innerHTML=`<svg class="i"><use href="#i-branch"/></svg><div style="flex:1;min-width:0"><b></b>${x.isPrivate?' <small>비공개</small>':''}<div class="wshint"></div></div>`;
      d.querySelector('b').textContent=x.nameWithOwner; d.querySelector('.wshint').textContent=x.description||''; d.onclick=()=>go(x.nameWithOwner); box.appendChild(d); }); };
  body.querySelector('#ghQ').oninput=draw; body.querySelector('#ghGo').onclick=()=>{ const v=body.querySelector('#ghQ').value.trim().replace(/^https?:\/\/github\.com\//,'').replace(/\.git$/,''); if(v.includes('/')) go(v); else toast('owner/name 형식으로 적어 주세요'); }; draw(); }
window.wsPickRepo=()=>pickRepo((f,repo)=>{ setFolder(f); if(kind!=='code') setKind('code'); });
// 작업 폴더 고르는 줄 옆에 GitHub 버튼
const _drawFolder=drawFolder; window.drawFolder=function(){ _drawFolder(); if(!composer) return; const bar=composer.querySelector('.folderbar');
  if(bar&&kind==='code'&&!bar.querySelector('.wsgh')){ const b=document.createElement('button'); b.className='fpick wsgh'; b.innerHTML='<svg class="i"><use href="#i-branch"/></svg>GitHub';
    b.title='GitHub 저장소를 바로 연결해서 작업'; b.onclick=e=>{ e.stopPropagation(); wsPickRepo(); }; bar.appendChild(b); } };

/* ---------- 오른쪽 정보 패널 ---------- */
const info=document.createElement('aside'); info.className='wsinfo'; info.id='wsInfo'; $('#app').appendChild(info);
const ib=document.createElement('button'); ib.className='chipbtn'; ib.id='infoBtn'; ib.title='정보 패널 — 환경·컨텍스트·계정 사용량·결과물';
ib.innerHTML='<svg class="i"><use href="#i-panel"/></svg>'; ib.title='환경 패널 켜기·끄기 — 환경·컨텍스트·계정 사용량·결과물'; $('#termBtn').after(ib);
ib.onclick=()=>{ WS.info=!WS.info; store.set('ws_info',WS.info?'1':'0'); infoLayout(); };
window.infoLayout=function(){ const show=WS.info&&!PORDER.length&&innerWidth>=1080; $('#app').classList.toggle('wsinfo-on',show); ib.classList.toggle('on',WS.info&&!PORDER.length); if(show) drawInfo(); };
new MutationObserver(()=>{ if(!info.querySelector('.wsinfo-x')&&info.firstChild){ const x=document.createElement('button'); x.className='wsinfo-x'; x.title='환경 패널 닫기 (위쪽 아이콘으로 다시 켜기)'; x.innerHTML='✕'; x.onclick=()=>{ WS.info=false; store.set('ws_info','0'); infoLayout(); }; info.prepend(x); } }).observe(info,{childList:true});
addEventListener('resize',()=>{ clearTimeout(WS._rz); WS._rz=setTimeout(infoLayout,150); });

function bar(pct,cls){ pct=Math.max(0,Math.min(100,pct||0)); const c=pct>=90?'var(--red)':pct>=70?'var(--orange)':'var(--accent)';
  return `<div class="wsbar ${cls||''}"><i style="width:${pct}%;background:${c}"></i></div>`; }
async function loadLimits(force){ if(!force&&WS.limits&&Date.now()-WS.limitsAt<90000) return WS.limits;
  WS.limits=await jget('/api/limits'+(force?'?force=1':'')); WS.limitsAt=Date.now(); return WS.limits; }
function limitsHTML(L,compact,only){ if(!L) return '<div class="wshint">불러오는 중…</div>';
  return [['claude','Claude'],['codex','ChatGPT'],['gemini','Gemini']].filter(([k])=>!only||only.includes(k)).map(([k,n])=>{ const x=L[k]||{}; const a=AIW[k];
    const hd=`<div class="wslh"><i class="wsai" style="background:${a.c}">${a.i}</i><b>${n}</b>${x.plan?`<small>${esc(x.plan)}</small>`:''}</div>`;
    if(!x.ok) return hd+`<div class="wshint">${esc(x.why||'정보 없음')}</div>`;
    return hd+(x.rows||[]).slice(0,compact?3:8).map(r=>`<div class="wslr"><span>${esc(r.name)}</span><span>${r.used}% 사용</span></div>${bar(r.used)}<div class="wshint sm">${r.reset?`${ago(r.reset)} 초기화 (${resetAt(r.reset)})`:'초기화 시각 정보 없음'}</div>`).join('')
      +((x.extra||[]).length?`<div class="wshint">${x.extra.map(esc).join(' · ')}</div>`:'')+(x.note?`<div class="wshint sm">${esc(x.note)}</div>`:''); }).join('<div class="wsgap"></div>'); }

async function drawInfo(){ if(!$('#app').classList.contains('wsinfo-on')) return;
  const C=conv; let keys=model?[MKEY[model]||'local']:[]; if(C){ const t=Object.assign({},C,{ais:[...(C.ais||[])]}); wsBeforeSave(t); keys=aiKeys(t); if(keys.includes('nexus')) keys=['nexus',...keys.filter(k=>k!=='nexus')]; }
  const fd=(C&&C.folder)||folder, L=C&&WS.live[C.id];
  const lst=C&&convList.find(x=>x.id===C.id); const git=lst&&lst.git;
  const dv=(C&&C.device)||WS.device||{}; const other=WS.device&&dv.id&&dv.id!==WS.device.id;
  const chars=C?(C.messages||[]).reduce((n,m)=>n+(m.content||'').length,0)+(C.compact||'').length:0; const tok=Math.round(chars/2.6), win=200000; const pct=tok/win*100;
  const nx=keys.includes('nexus'); const mem=nx?(keys.filter(k=>WIN[k]).length?keys.filter(k=>WIN[k]):['claude','codex','gemini']):keys.filter(k=>WIN[k]);
  const lkeys=nx||!mem.length?null:mem; WS._lk=lkeys;
  const ctxRows=(mem.length?mem:['claude']).map(k=>({k:mem.length>1||nx?k:'',n:(AIW[k]||{}).n,w:WIN[k],p:tok/WIN[k]*100}));
  const files=[]; if(C){ const base=MKEY[C.model]||''; (C.messages||[]).forEach((m,mi)=>{ let who=base==='nexus'?'':base;
    (m.parts||[]).forEach(p=>{ if(p.type==='tool'&&p.name==='agent'&&p.args&&p.args.who) who=WHO_KEY[p.args.who]||who;
      if(p.type==='badge'){ const b=(p.text||'').match(/(Claude|ChatGPT|GPT|Gemini)(?:가|이|로)/); if(b) who=WHO_KEY[b[1]]||who; }
      const fl=(p.files||[]).concat(p.type==='checkpoint'?(p.files||[]).filter(f=>f.status!=='deleted').map(f=>({path:f.path,name:f.path.split(/[\\/]/).pop()})):[]);
      (p.type==='checkpoint'?fl.slice((p.files||[]).length):fl).forEach(f=>{ const id=f.url||f.path; const o=files.find(x=>(x.url||x.path)===id); if(o) o.who=who||o.who; else files.push(Object.assign({who,mi},f)); }); }); }); }
  const rc=WS.rc||{};
  const pj=C&&C.project?proj(C.project):(WS.proj?proj(WS.proj):null);
  info.innerHTML=`
   <div class="wsis"><div class="wsit">환경</div>
     <div class="wsirow"><svg class="i"><use href="#i-${dv.os==='Windows'?'pc':'laptop'}"/></svg><span>${esc(dv.name||'이 기기')}${other?' <small>(다른 기기에서 시작)</small>':' <small>(이 기기)</small>'}</span></div>
     <div class="wsirow"><svg class="i"><use href="#i-remote"/></svg><span>Remote Control</span><button class="wslink" id="wsRc">${rc.on?'켜짐':'꺼짐'} ›</button></div>
     ${pj?`<div class="wsirow"><svg class="i"><use href="#i-proj"/></svg><span>${esc(pj.name)}</span><button class="wslink" id="wsPj">설정 ›</button></div>`:''}
   </div>
   <div class="wsis"><div class="wsit">작업 위치</div>
     ${fd?`<div class="wsirow" title="${esc(fd)}"><svg class="i"><use href="#i-folder"/></svg><span class="wsell">${esc(prettyPath(fd))}</span></div>`:'<div class="wshint">작업 폴더 없음 · 대화 전용</div>'}
     ${git&&git.repo?`<div class="wsirow"><svg class="i"><use href="#i-branch"/></svg><span>${esc(git.repo)}${git.branch?' · '+esc(git.branch):''}</span></div>`:''}
     ${L&&L.file?`<div class="wsirow live"><svg class="i"><use href="#i-edit"/></svg><span class="wsell">${esc(L.act||'작업 중')} · ${esc(L.file)}</span></div>`:''}
   </div>
   <div class="wsis"><div class="wsit">참여 중인 AI</div>
     <div class="wsirow">${aiIcon(keys,true)||'<span class="wshint">아직 없음</span>'}<span class="wshint">${keys.map(k=>k==='nexus'?'Nexus':(AIW[k]||{n:'로컬'}).n).join(' · ')}</span></div>
     ${C&&RUNS[C.id]?'<div class="wshint live">● 지금 답하는 중</div>':''}
   </div>
   <div class="wsis"><div class="wsit">컨텍스트${nx?' · AI별':''}</div>
     ${ctxRows.map(r=>`<div class="wsctx">${r.k?`<div class="wslh">${aiIcon([r.k])}<b>${r.n}</b></div>`:''}<div class="wslr"><span>${r.p<1&&tok?'1':Math.round(r.p)}% 사용됨</span><span>${fmtTok(tok)} / ${fmtTok(r.w)}</span></div>${bar(r.p)}</div>`).join('')}
     <div class="wshint sm">${C&&C.compactAt?'요약됨 · ':''}길어지면 /compact 로 요약해서 이어가요</div>
   </div>
   <div class="wsis"><div class="wsit">계정 사용량 <button class="wslink" id="wsLim" title="새로 고침">↻</button></div><div id="wsLimBox">${limitsHTML(WS.limits,true,lkeys)}</div></div>
   ${files.length?`<div class="wsis"><div class="wsit">결과물${nx?' · 만든 AI':''}</div>${files.slice(-10).reverse().map((f,i)=>`<div class="wsfw"><button class="wsfile" data-i="${i}"><svg class="i"><use href="#i-file"/></svg><span class="wsell">${esc(f.name||(f.path||'').split(/[\\/]/).pop())}</span>${f.who?aiIcon([f.who]):''}<span class="wsredo" title="${f.who?(AIW[f.who]||{n:''}).n+'에게 ':''}다시 작업시키기">↻ 다시</span></button></div>`).join('')}</div>`:''}
   ${C?`<div class="wsis"><div class="wsit">이 채팅의 기억 <button class="wslink" id="wsMem">편집 ›</button></div><div class="wshint">${esc((C.memory||'').slice(0,160))||'없음 — 이 채팅에서만 기억할 내용을 적어 둘 수 있어요'}</div></div>`:''}`;
  const fl=files.slice(-10).reverse(); info.querySelectorAll('.wsfile').forEach(b=>b.onclick=e=>{ const f=fl[+b.dataset.i];
    if(e.target.closest('.wsredo')){ redoBox(b.parentElement,f); return; }
    api('/api/open',{method:'POST',body:JSON.stringify(f.path?{path:f.path}:{conv:C.id,name:f.name})}); });
  const g=id=>info.querySelector(id);
  g('#wsRc').onclick=()=>{ $('#setBtn').click(); setTimeout(()=>setPage('remote'),50); };
  if(g('#wsPj')) g('#wsPj').onclick=()=>editProj(pj);
  if(g('#wsMem')) g('#wsMem').onclick=()=>editMemory('conv',C);
  g('#wsLim').onclick=async()=>{ g('#wsLimBox').innerHTML='<div class="wshint">새로 읽는 중…</div>'; await loadLimits(true); drawInfo(); };
  if(!WS.limits||Date.now()-WS.limitsAt>90000){ loadLimits().then(()=>{ const b=info.querySelector('#wsLimBox'); if(b) b.innerHTML=limitsHTML(WS.limits,true,WS._lk); }); } }
window.drawInfo=drawInfo;
/* 채팅 안 파일 카드: 만든 AI 아이콘 + 다시 작업(아래 입력창) */
window.wsFileExtras=(card,row,f)=>{ const fa=row.querySelector('.fa'); if(!fa) return;
  if(f.who&&AIW[f.who]){ const t=document.createElement('span'); t.className='wsfwho'; t.title=AIW[f.who].n+'가 만들었어요'; t.innerHTML=aiIcon([f.who]); row.querySelector('.nm b').after(t); }
  const b=document.createElement('button'); b.textContent='다시 작업'; b.title=(f.who&&AIW[f.who]?AIW[f.who].n+'에게 ':'')+'고칠 내용을 적어 다시 맡기기';
  b.onclick=e=>{ e.stopPropagation(); redoBox(card,Object.assign({},f,{name:(f.name||'').split('/').pop()})); }; fa.prepend(b); };
const WIN={claude:200000,codex:400000,gemini:1000000,liner:128000};
const fmtTok=n=>n>=10000?(n/10000).toFixed(n>=100000?0:1).replace(/\.0$/,'')+'만':n>=1000?(n/1000).toFixed(1).replace(/\.0$/,'')+'천':String(n);
/* 결과물 다시 작업: 바로 아래 입력창 → 만든 AI(Nexus면 그 AI가 실행 담당)에게 고칠 내용을 보낸다 */
function redoBox(wrap,f){ const open=wrap.querySelector('.wsredobox'); document.querySelectorAll('.wsredobox').forEach(x=>x.remove()); if(open) return;
  const name=f.name||(f.path||'').split(/[\\/]/).pop(), who=f.who&&AIW[f.who]?f.who:'';
  const box=document.createElement('div'); box.className='wsredobox';
  box.innerHTML=`<textarea rows="3" placeholder="${esc(name)}을(를) 어떻게 바꿀까요? 예: 표 색을 파랗게, 3쪽 내용 줄이기"></textarea>
    <div class="wsrowbtn"><span class="wshint" style="flex:1">${who?aiIcon([who])+' '+AIW[who].n+'가 다시 작업해요':'같은 AI가 다시 작업해요'}</span><button class="pbtn wsrc">취소</button><button class="pbtn primary wsrg">보내기</button></div>`;
  wrap.appendChild(box); const ta=box.querySelector('textarea'); ta.focus();
  const go=()=>{ const t=ta.value.trim(); if(!t){ ta.focus(); return; } if(!conv){ return; } if(RUNS[conv.id]){ toast('지금 답하는 중이에요. 끝난 뒤에 보내 주세요'); return; }
    if(who) conv._lead=who;
    composer.ta.value=`[다시 작업] ${name}${f.path?' ('+f.path+')':''}\n이 결과물을 아래 요청대로 고쳐 같은 파일에 다시 저장해줘${who?' — 처음 만든 '+AIW[who].n+'가 맡아서':''}.\n\n${t}`;
    box.remove(); submit(); };
  box.querySelector('.wsrg').onclick=go; box.querySelector('.wsrc').onclick=()=>box.remove();
  ta.onkeydown=e=>{ if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){ e.preventDefault(); go(); } if(e.key==='Escape') box.remove(); }; }

/* 사용량 창: NEO 안의 횟수가 아니라 계정 한도를 보여 준다 */
window.openUsage=async function(){ $('#setSheet').classList.remove('show');
  const s=sheet('AI 사용량 · 계정 한도',`<p class="wshint">각 회사 계정에 할당된 사용 한도예요 (NEO 밖에서 쓴 양도 포함). 초기화 시각이 지나면 다시 채워져요.</p><div id="usL">${limitsHTML(null)}</div>
    <div class="wsrowbtn"><span style="flex:1"></span><button class="pbtn" id="usR">새로 고침</button></div>`,560);
  const draw=async f=>{ s.querySelector('#usL').innerHTML=limitsHTML(await loadLimits(f),false); }; s.querySelector('#usR').onclick=()=>{ s.querySelector('#usL').innerHTML='<div class="wshint">새로 읽는 중…</div>'; draw(true); }; draw(false); };
const ub=document.querySelector('#useBtn'); if(ub){ ub.onclick=()=>openUsage(); const sm=ub.parentElement.querySelector('small'); if(sm) sm.textContent='Claude·ChatGPT·Gemini 계정 한도와 초기화 시각'; }

/* ---------- 리모트 컨트롤 (설정 페이지) ---------- */
async function drawRemote(){ const box=$('#rcBox'); if(!box) return; const r=await jget('/api/remote')||{}; WS.rc=r;
  box.innerHTML=`<div class="opt"><span>리모트 컨트롤<br><small class="wshint">휴대폰에서 이 컴퓨터의 NEO(Nexus 포함)로 모든 채팅·프로젝트를 이어서 쓸 수 있어요. 이 컴퓨터가 켜져 있고 NEO가 열려 있어야 해요.</small></span><input type="checkbox" class="sw" id="rcOn"></div>
    ${r.login?'':'<div class="merr">같은 NEO 계정으로 로그인해야 쓸 수 있어요. 먼저 설정 첫 화면에서 로그인해 주세요.</div>'}
    <div class="opt"><span>이 기기 이름<br><small class="wshint">휴대폰과 채팅 목록에 이 이름으로 보여요</small></span><input id="rcName" style="width:170px;height:28px;border-radius:7px;border:.5px solid var(--line);background:var(--fill);padding:0 8px"></div>
    <div id="rcMore"></div>`;
  box.querySelector('#rcOn').checked=!!r.on; box.querySelector('#rcOn').disabled=!r.login;
  box.querySelector('#rcName').value=(r.device&&r.device.name)||'';
  box.querySelector('#rcName').onchange=async e=>{ await jp('/api/settings',{device_name:e.target.value.trim().slice(0,40)}); WS.device=await jget('/api/device'); window.DEVICE=WS.device; toast('기기 이름을 바꿨어요'); };
  box.querySelector('#rcOn').onchange=async e=>{ await jp('/api/remote',{on:e.target.checked}); drawRemote(); };
  const more=box.querySelector('#rcMore'); if(!r.on) return;
  more.innerHTML=`<div class="sgrp">1. 휴대폰 앱 받기</div>
    <div class="wsrowbtn" style="justify-content:flex-start"><button class="pbtn" data-os="ios">iPhone</button><button class="pbtn" data-os="android">Android</button></div><div id="rcDl" class="wshint"></div>
    <div class="sgrp">2. 휴대폰 연결 (인증)</div>
    <p class="wshint">휴대폰 앱에서 같은 계정으로 로그인한 뒤, 아래 6자리 코드를 입력해야 연결돼요. 코드는 10분 동안만 쓸 수 있고 한 번 쓰면 사라져요.</p>
    <div class="wsrowbtn" style="justify-content:flex-start"><button class="pbtn primary" id="rcPair">${r.code?'새 코드 만들기':'연결 코드 만들기'}</button><b class="wscode" id="rcCode">${r.code?r.code.replace(/(\d{3})/,'$1 '):''}</b></div>
    <div class="sgrp">연결된 휴대폰</div><div id="rcList">${(r.paired||[]).length?'':'<div class="wshint">아직 없어요</div>'}</div>
    ${r.err?`<div class="wshint">연결 확인 중 문제: ${esc(r.err)}</div>`:''}`;
  more.querySelectorAll('[data-os]').forEach(b=>b.onclick=()=>{ more.querySelector('#rcDl').innerHTML=b.dataset.os==='ios'
      ?'iPhone 앱은 준비 중이에요. 나오면 이 자리에 App Store(또는 TestFlight) 링크가 생겨요.'
      :'Android 앱(APK)은 준비 중이에요. 나오면 이 자리에 다운로드 링크가 생겨요.'; });
  more.querySelector('#rcPair').onclick=async()=>{ const x=await jp('/api/remote/pair',{}); if(x.error){ toast(x.error); return; } drawRemote(); };
  const ls=more.querySelector('#rcList'); (r.paired||[]).forEach(p=>{ const d=document.createElement('div'); d.className='wscard';
    d.innerHTML=`<svg class="i"><use href="#i-phone"/></svg><div style="flex:1"><b></b><div class="wshint">${esc(p.platform||'')} · ${shortDate(p.at)} 연결</div></div><button class="pbtn">연결 해제</button>`;
    d.querySelector('b').textContent=p.name; d.querySelector('button').onclick=async()=>{ if(!confirm(p.name+' 연결을 끊을까요?')) return; await jp('/api/remote/unpair',{id:p.id}); drawRemote(); }; ls.appendChild(d); });
  clearTimeout(WS._rct); if(r.code) WS._rct=setTimeout(()=>{ if($('#setSheet').classList.contains('show')) drawRemote(); },5000); }
const _setPage=setPage; window.setPage=function(pg){ _setPage(pg); if(pg==='remote') drawRemote(); };
document.querySelectorAll('#setSheet .snav').forEach(b=>b.onclick=()=>setPage(b.dataset.go));

/* 휴대폰에서 온 요청을 이 컴퓨터에서 실행 (페어링된 휴대폰만 서버에서 걸러져 들어온다) */
async function rcPoll(){ try{ const r=await jget('/api/remote'); WS.rc=r||{};
  if(r&&r.on){ const inbox=await jget('/api/remote/inbox')||[];
    for(const it of inbox){ if(it.conv&&convList.some(c=>c.id===it.conv)){ await openConv(it.conv); } else { if(it.project) { WS.proj=it.project; } newChat(); }
      if(conv&&RUNS[conv.id]){ toast('휴대폰 요청: 이 대화가 아직 답하는 중이라 건너뛰었어요'); continue; }
      composer.ta.value=it.text; submit(); toast('📱 휴대폰에서 보낸 요청을 실행해요'); } } }catch(e){} }
setInterval(rcPoll,4000);

/* ---------- 시작 ---------- */
(async()=>{ await loadMeta(); renderConvs(); drawAcct(); infoLayout(); rcPoll(); })();
const _render=render; window.render=function(){ _render(); drawInfo(); if(WS.proj&&!conv){ const p=proj(WS.proj), v=$('#view'); const h=v&&v.querySelector('.home');
  if(p&&h&&!v.querySelector('.wsprojtag')){ const t=document.createElement('div'); t.className='wsprojtag'; t.innerHTML=`<svg class="i"><use href="#i-proj"/></svg><b></b><span>이 프로젝트의 지침·기억이 적용돼요</span><button class="pbtn">설정</button>`;
    t.querySelector('b').textContent=p.name; t.querySelector('button').onclick=()=>editProj(p); h.prepend(t); } } };
const _sm=setModel; window.setModel=function(m,q){ _sm(m,q); drawInfo(); };
const _open=openConv; window.openConv=async function(id){ await _open(id); const c=convList.find(x=>x.id===id); if(c&&c.project&&WS.proj&&WS.proj!==c.project){ WS.proj=c.project; store.set('ws_proj',c.project); renderConvs(); } };
})();

/* ---------- LEO · 이미지 · 학습 ---------- */
(function(){
const jget=async u=>{ try{ return await (await api(u)).json(); }catch(e){ return null; } };
const jp=async(u,b)=>{ try{ return await (await api(u,{method:'POST',body:JSON.stringify(b||{})})).json(); }catch(e){ return {error:String(e)}; } };
let LEO=null;
async function leoInfo(seen){ try{ LEO=await jget('/api/leo'+(seen?'?seen=1':'')); }catch(e){} const d=document.getElementById('leoDot'); if(d) d.className=LEO&&LEO.unread?'wsdot':''; return LEO; }
window.openLeo=async function(){ await leoInfo(true); await openConv('leo'); };
setInterval(async()=>{ const was=LEO&&LEO.unread; await leoInfo(); if(LEO&&LEO.unread&&!was&&!(conv&&conv.id==='leo')) toast((LEO.emoji||'🦁')+' '+(LEO.name||'LEO')+'가 할 일을 마치고 보고했어요'); },60000);
leoInfo();
function leoEdit(){ const v=LEO||{}; const t=v.tools||{};
  const b=document.createElement('div'); b.className='pmini'; b.innerHTML=`<div class="pmini-p"><h3>${esc(v.name||'LEO')} 설정</h3>
   <p class="psub">항상 켜져 있는 개인 에이전트예요. 맡긴 할 일을 정해진 시각에 처리해 이 대화에 보고해요 (NEO가 켜져 있을 때).</p>
   <label class="pl">이름</label><input id="lN" value="${esc(v.name||'LEO')}">
   <label class="pl">모습</label><div style="display:flex;gap:8px;align-items:center"><input id="lE" value="${esc(v.emoji||'🦁')}" style="width:70px"><input id="lC" type="color" value="${esc(v.color||'#8B5CF6')}" style="width:60px;height:34px;padding:2px"></div>
   <label class="pl">연결한 도구</label>
   <div class="opt"><span>브라우저</span><input type="checkbox" class="sw" id="lB" ${t.browser?'checked':''}></div>
   <div class="opt"><span>컴퓨터 사용<br><small class="psub">설정 → 컴퓨터 사용도 켜져 있어야 해요</small></span><input type="checkbox" class="sw" id="lM" ${t.computer?'checked':''}></div>
   <div class="opt"><span>GitHub</span><input type="checkbox" class="sw" id="lG" ${t.github?'checked':''}></div>
   <label class="pl">LEO에게 바라는 점</label><textarea id="lA" rows="3" placeholder="예: 아침엔 짧게, 수업·과제 일정 위주로 챙겨 줘">${esc(v.about||'')}</textarea>
   <div class="prow"><button class="pbtn" data-x>취소</button><button class="pbtn pri" id="lS">저장</button></div></div>`;
  document.body.appendChild(b); b.onclick=e=>{ if(e.target===b) b.remove(); }; b.querySelector('[data-x]').onclick=()=>b.remove();
  b.querySelector('#lS').onclick=async()=>{ const q=s=>b.querySelector(s); LEO=Object.assign(LEO||{},await jp('/api/leo',{name:q('#lN').value.trim()||'LEO',emoji:q('#lE').value.trim()||'🦁',color:q('#lC').value,about:q('#lA').value,
    tools:{browser:q('#lB').checked,computer:q('#lM').checked,github:q('#lG').checked}})); b.remove(); toast('저장했어요 · 다음부터는 설정 → LEO에서 바꿀 수 있어요'); const o=document.querySelector('.leohd'); if(o) o.remove(); deco(); }; }
window.NEO_leoSaved=v=>{ LEO=Object.assign(LEO||{},v); const o=document.querySelector('.leohd'); if(o) o.remove(); deco(); };
window.NEO_leo=()=>LEO;

window.NEO_openCodingExam=(prefill='',retry=false)=>{
  if(document.querySelector('#codingExamDialog')) return;
  const dialog=document.createElement('div');
  dialog.id='codingExamDialog'; dialog.className='pmini';
  dialog.innerHTML=`<form class="pmini-p" role="dialog" aria-modal="true" aria-labelledby="codingExamTitle">
    <h3 id="codingExamTitle">AI 코딩 시험</h3>
    <p class="psub">메인이 먼저 풀고 통과하면 끝나요. 실패하면 Eco 한 명, 그래도 실패하면 나머지 팀원이 Full로 검토해요.</p>
    <label class="pl" for="examProblem">문제</label>
    <textarea id="examProblem" rows="5" maxlength="24000" required placeholder="문제와 입력·출력 조건을 붙여 넣어 주세요"></textarea>
    <label class="pl" for="examLanguage">제출 언어</label>
    <select id="examLanguage" class="nx-sel"><option value="python">Python 3</option><option value="javascript">JavaScript (Node.js)</option></select>
    <p class="psub">채점 입력과 기대 출력은 AI에 보내지 않아요. 자동 채점에는 로컬 Docker가 필요해요.</p>
    <button type="button" class="pbtn" data-exam-settings>Docker 설정 열기</button>
    <div data-exam-cases></div>
    <p class="psub" role="status" data-exam-status></p>
    <div class="prow"><button type="button" class="pbtn" data-exam-add>사례 추가</button>
      <button type="button" class="pbtn" data-exam-close>취소</button><button class="pbtn primary" type="submit">풀이 시작</button></div>
  </form>`;
  const form=dialog.querySelector('form'), problem=form.querySelector('#examProblem'), language=form.querySelector('#examLanguage');
  const list=form.querySelector('[data-exam-cases]'), status=form.querySelector('[data-exam-status]');
  const add=form.querySelector('[data-exam-add]'), returnFocus=document.activeElement;
  const close=()=>{ dialog.remove(); if(returnFocus&&returnFocus.isConnected) returnFocus.focus(); };
  problem.value=prefill||(composer&&composer.ta.value)||'';
  status.textContent=retry?'재실행할 채점 사례를 입력해 주세요.':'필요한 로컬 이미지 · python:3.12-slim';
  const refreshCases=()=>{
    Array.from(list.children).forEach((row,i)=>{
      row.querySelector('legend').textContent='사례 '+(i+1);
      row.querySelector('button').disabled=list.children.length===1;
    });
    add.disabled=list.children.length>=8;
  };
  const addCase=()=>{
    if(list.children.length>=8) return;
    const row=document.createElement('fieldset');
    row.innerHTML='<legend></legend><label>입력<textarea rows="2" maxlength="8192"></textarea></label>'
      +'<label>기대 출력<textarea rows="2" maxlength="8192"></textarea></label>'
      +'<button type="button" class="pbtn">사례 삭제</button>';
    row.querySelector('button').onclick=()=>{ row.remove(); refreshCases(); };
    list.appendChild(row); refreshCases();
  };
  form.querySelector('[data-exam-close]').onclick=close;
  form.querySelector('[data-exam-settings]').onclick=()=>{
    // Keep the problem and cases open while the user prepares Docker.
    const settings=document.getElementById('setSheet');
    if(settings){ settings.classList.add('show'); setPage('features'); }
  };
  language.onchange=()=>{status.textContent='필요한 로컬 이미지 · '+(language.value==='python'?'python:3.12-slim':'node:22-bookworm-slim');};
  add.onclick=addCase;
  dialog.addEventListener('click',e=>{ if(e.target===dialog) close(); });
  dialog.addEventListener('keydown',e=>{ if(e.key==='Escape'){ e.preventDefault(); close(); } });
  form.onsubmit=e=>{
    e.preventDefault();
    if(!problem.value.trim()){ status.textContent='시험 문제를 입력해 주세요.'; return; }
    const cases=Array.from(list.children).map(row=>{
      const [input,expected]=row.querySelectorAll('textarea');
      return {input:input.value,expected:expected.value};
    });
    if(cases.every(c=>!c.input&&!c.expected)&&!confirm('입력과 기대 출력이 모두 비어 있어요. 빈 출력을 채점할까요?')) return;
    if(window.NEO_submitCodingExam(problem.value.trim(),{language:language.value,cases})) close();
  };
  addCase(); document.body.appendChild(dialog); problem.focus();
};
function deco(){ const v=document.getElementById('view'); if(!v) return;
  if(conv&&conv.id==='leo'&&LEO&&!LEO.setup&&!v.querySelector('.leohd')){ const h=document.createElement('div'); h.className='leohd'; h.style.setProperty('--lc',LEO.color||'#8B5CF6');
    const ts=LEO.tasks||[]; h.innerHTML=`<div class="leoav">${esc(LEO.emoji||'🦁')}</div><div class="lm"><b>${esc(LEO.name||'LEO')}</b><span>항상 켜져 있는 개인 에이전트 · 할 일을 맡기면 정해진 시각에 처리하고 여기서 보고해요</span>
      <div class="leotasks">${ts.length?ts.map(x=>`<i>⏰ ${esc(x.title||x.prompt.slice(0,20))}</i>`).join(''):'<i>맡긴 할 일 없음 · “매일 아침 9시에 오늘 일정 정리해 줘”처럼 말해 보세요</i>'}</div></div><button class="pbtn">설정</button>`;
    h.querySelector('button').onclick=leoEdit; (v.querySelector('.home')||v).prepend(h); }
  if(conv&&conv.id==='leo'&&LEO&&LEO.setup) leoHome(v);
  const st=(conv&&conv.study)||(!conv&&window.NEO_NEXT&&NEO_NEXT.study);
  if(st&&!v.querySelector('.wsstudy')){ const p=document.createElement('div'); p.style.textAlign='center'; p.innerHTML='<span class="wsstudy">🎓 학습 모드 <button type="button" data-coding-exam>AI 코딩 시험</button>'+(conv?'':' <button type="button" data-study-off>끄기</button>')+'</span>';
    p.querySelector('[data-coding-exam]').onclick=()=>window.NEO_openCodingExam();
    const b=p.querySelector('[data-study-off]'); if(b) b.onclick=()=>{ window.NEO_NEXT=null; render(); }; (v.querySelector('.home')||v).prepend(p); } }
function leoHome(v){ const ts=LEO.tasks||[], empty=v.classList.contains('home');
  if(!v.querySelector('.leobar')){ const h=document.createElement('div'); h.className='leobar'+(empty?' big':''); h.style.setProperty('--lc',LEO.color||'#8B5CF6');
    h.innerHTML=`<div class="leoav">${esc(LEO.emoji||'🦁')}</div><div class="lm"><b>${esc(LEO.name||'LEO')}</b><span>${ts.length?'맡긴 할 일 '+ts.length+'개 · 정해진 시각에 처리하고 여기서 보고해요':'항상 켜져 있는 개인 에이전트 · 할 일을 맡기면 정해진 시각에 처리해요'}</span></div><button class="pbtn" title="LEO 설정">설정</button>`;
    h.querySelector('button').onclick=()=>{ document.getElementById('setSheet').classList.add('show'); setPage('leo'); };
    (empty?v:v).prepend(h); }
  if(empty&&!v.querySelector('.leoex')){
    v.querySelectorAll('.neo-orb,.hello,.dayrow,.lede,.quick').forEach(x=>x.style.display='none');
    const ta=document.querySelector('.composer textarea'); if(ta) ta.placeholder=(LEO.name||'LEO')+'에게 맡길 일을 말해 보세요';
    const ex=document.createElement('div'); ex.className='leoex';
    const items=['매일 아침 9시에 오늘 날씨와 일정 정리해 줘','매주 월요일 아침에 이번 주 과제 마감 알려 줘','1시간마다 내 GitHub 저장소에 새 이슈 있는지 봐 줘','지금 뭘 해 줄 수 있는지 알려 줘'];
    ex.innerHTML=(ts.length?`<div class="leotasks">${ts.map(x=>`<i>⏰ ${esc(x.title||String(x.prompt||'').slice(0,24))}</i>`).join('')}</div>`:'')+items.map(t=>`<button>${esc(t)}</button>`).join('');
    ex.querySelectorAll('button').forEach(b=>b.onclick=()=>{ const ta=document.querySelector('.composer textarea'); if(!ta) return; ta.value=b.textContent; ta.dispatchEvent(new Event('input')); ta.focus(); });
    const c=v.querySelector('.composer'); c?c.after(ex):v.appendChild(ex); } }
let DQ=0; new MutationObserver(()=>{ if(DQ) return; DQ=setTimeout(()=>{ DQ=0; deco(); },30); }).observe(document.getElementById('view'),{childList:true,subtree:true});
const _r=window.render; window.render=function(){ _r.apply(this,arguments); deco(); };

window.openImages=async function(){ const a=await jget('/api/artifacts')||[]; const imgs=(Array.isArray(a)?a:(a.items||[])).filter(f=>/\.(png|jpe?g|webp|gif)$/i.test(f.name||f.path||'')).slice(0,120);
  const b=document.createElement('div'); b.className='pmini'; b.innerHTML=`<div class="pmini-p" style="width:min(760px,94vw)"><h3>이미지</h3><p class="psub">만들고 싶은 이미지를 적으면 이미지 생성이 되는 AI(GPT·Gemini)가 그려요.</p>
   <div style="display:flex;gap:8px;margin-top:10px"><input id="imP" placeholder="예: 비 오는 서울 밤거리, 수채화 느낌" style="flex:1"><button class="pbtn pri" id="imGo">만들기</button></div>
   <div class="sgrp" style="margin-top:16px">만든 이미지 ${imgs.length?imgs.length+'개':''}</div>
   <div class="imgg">${imgs.length?imgs.map(f=>`<button data-u="${esc(f.url||'')}" title="${esc(f.name||'')}"><img loading="lazy" src="${esc(f.url||'')}"></button>`).join(''):'<p class="psub">아직 만든 이미지가 없어요.</p>'}</div></div>`;
  document.body.appendChild(b); b.onclick=e=>{ if(e.target===b) b.remove(); };
  b.querySelectorAll('.imgg button').forEach(x=>x.onclick=()=>{ const f=imgs.find(i=>i.url===x.dataset.u); b.remove(); window.NEO_openArtifact?NEO_openArtifact(f):window.open(x.dataset.u); });
  const go=()=>{ const v=b.querySelector('#imP').value.trim(); if(!v) return; b.remove(); newChat(); const ta=document.querySelector('.composer textarea'); ta.value='이미지를 만들어 줘: '+v; ta.dispatchEvent(new Event('input')); submit(); };
  b.querySelector('#imGo').onclick=go; b.querySelector('#imP').onkeydown=e=>{ if(e.key==='Enter'&&!e.isComposing) go(); }; setTimeout(()=>b.querySelector('#imP').focus(),50); };
})();
window.NEO_LOAD&&NEO_LOAD('ws');
