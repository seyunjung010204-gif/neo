/* NEO 설정 창(큰 창 · 왼쪽 카테고리) + 기능·컴퓨터 사용·음성·브라우저·고급·계정과 기기·단축키·피드백
   + 채팅 안 차트/다이어그램 · 아티팩트 미리보기 · 읽어 주기/받아쓰기 · 화면 공유 · 다른 AI로 전환 제안 */
(function(){
const $=s=>document.querySelector(s), E=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const J=(u,o)=>fetch(u,Object.assign({headers:{'Content-Type':'application/json'}},o||{})).then(r=>r.json());
const POST=(u,b)=>J(u,{method:'POST',body:JSON.stringify(b||{})});
let PS={};                                   // 서버 설정 사본
const get=(k,d)=>PS[k]===undefined?d:PS[k];
async function setp(k,v,msg){ PS[k]=v; await POST('/api/settings',{[k]:v}); if(msg) toast(msg); if(window.CSET) CSET[k]=v; }
async function loadPS(){ try{ PS=await J('/api/settings'); }catch(e){ PS={}; } return PS; }
loadPS();
const sw=(id,on)=>`<input type="checkbox" class="sw" id="${id}" ${on?'checked':''}>`;
const row=(title,desc,ctl,cls)=>`<div class="opt ${cls||''}"><span>${title}${desc?`<br><small class="psub">${desc}</small>`:''}</span>${ctl}</div>`;
const sel=(id,opts,cur)=>`<select class="msel psel" id="${id}">${opts.map(([v,t])=>`<option value="${E(v)}" ${String(v)===String(cur)?'selected':''}>${E(t)}</option>`).join('')}</select>`;
const bindSw=(box,id,key,on,off,confirmOff)=>{ const el=box.querySelector('#'+id); if(el) el.onchange=async()=>{ if(!el.checked&&confirmOff&&!confirm(confirmOff)){ el.checked=true; return; } await setp(key,el.checked,el.checked?on:off); }; };
const ago=t=>{ if(!t) return '기록 없음'; const s=Date.now()/1000-t; return s<90?'지금 사용 중':s<3600?Math.round(s/60)+'분 전':s<86400?Math.round(s/3600)+'시간 전':Math.round(s/86400)+'일 전'; };
const when=t=>t?new Date(t*1000).toLocaleString('ko-KR',{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';

/* ---------------- 설정 창: 크게 · 뒤 흐리게 · 왼쪽 카테고리 ---------------- */
const NAV=[
  ['main','일반','gear'],['devices','계정 · 기기','laptop'],['team','AI 팀 · 이름','people'],['ai','AI 모델 · 사고 정도','cpu'],
  ['tools','지침 · 기억 · 예약','note'],['leo','LEO','leo'],['features','기능','spark'],['computer','컴퓨터 사용','cursor'],['voice','음성','wave'],
  ['browser','브라우저 · 사이트 권한','globe'],['advanced','고급','sliders'],['conn','위치 · 지도 · 연결','pin'],
  ['remote','리모트 컨트롤','remote'],['data','데이터 · 백업','box'],['keys','단축키','kbd'],['feedback','피드백 · 버그 제보','bug']];
const NI={gear:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  laptop:'<rect x="4" y="5" width="16" height="11" rx="1.5"/><path d="M2 19h20"/>',people:'<circle cx="9" cy="8" r="3.2"/><path d="M3 20a6 6 0 0 1 12 0"/><circle cx="17" cy="9" r="2.4"/><path d="M15.5 14.2A5 5 0 0 1 21 19"/>',
  cpu:'<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',note:'<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
  spark:'<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 16l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/>',
  cursor:'<path d="M5 3l14 7-6 2-2 6z"/>',wave:'<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2"/>',globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  sliders:'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  pin:'<path d="M12 21s7-6.2 7-12a7 7 0 0 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="9" r="2.5"/>',remote:'<rect x="7" y="2" width="10" height="20" rx="2.5"/><path d="M11 18h2"/>',
  box:'<path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M3 7l9 4 9-4M12 11v10"/>',kbd:'<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  bug:'<rect x="8" y="7" width="8" height="12" rx="4"/><path d="M12 7V4M9 4l1.5 2M15 4l-1.5 2M4 12h4M16 12h4M5 18l3-2M19 18l-3-2M5 7l3 2M19 7l-3 2"/>'};
NI.leo='<circle cx="12" cy="12" r="8"/><circle cx="9.5" cy="11" r=".8"/><circle cx="14.5" cy="11" r=".8"/><path d="M9.5 15c1.5 1 3.5 1 5 0M5 7 3 4M19 7l2-3"/>';
const nsvg=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${NI[k]||''}</svg>`;

function buildShell(){ const sh=$('#setSheet'), panel=sh&&sh.querySelector('.panel'); if(!panel||panel.classList.contains('big')) return;
  panel.classList.add('big');
  const body=document.createElement('div'); body.className='sbd';
  [...panel.children].forEach(ch=>body.appendChild(ch));
  const nav=document.createElement('nav'); nav.className='snl';
  nav.innerHTML='<div class="snl-h">설정</div>'+NAV.map(([k,t,i])=>`<button data-k="${k}">${nsvg(i)}<span>${t}</span></button>`).join('');
  panel.append(nav,body);
  const x=document.createElement('button'); x.className='sclose'; x.title='닫기 (Esc)'; x.innerHTML='✕'; x.onclick=()=>sh.classList.remove('show'); panel.appendChild(x);
  nav.querySelectorAll('button').forEach(b=>b.onclick=()=>setPage(b.dataset.k));
  sh.addEventListener('click',e=>{ if(e.target===sh) sh.classList.remove('show'); });
  // 새 카테고리 페이지 자리
  NAV.forEach(([k,t])=>{ if(!sh.querySelector(`.spage[data-pg="${k}"]`)){ const pg=document.createElement('div'); pg.className='spage'; pg.dataset.pg=k; pg.dataset.title=t; pg.innerHTML='<div class="pbox"></div>'; body.insertBefore(pg,body.querySelector('.prow')); } });
}
buildShell();
const _setPage=window.setPage;
window.setPage=function(pg){ buildShell(); _setPage(pg); const sh=$('#setSheet');
  sh.querySelectorAll('.snl button').forEach(b=>b.classList.toggle('on',b.dataset.k===pg));
  $('#setTitle').textContent=(NAV.find(n=>n[0]===pg)||[0,'설정'])[1]; const bd=sh.querySelector('.sbd'); if(bd) bd.scrollTop=0;
  const box=sh.querySelector(`.spage[data-pg="${pg}"] .pbox`); if(box&&PAGES[pg]) loadPS().then(()=>PAGES[pg](box)); };
// 'AI 팀' 페이지 안의 계정 줄이 첫 화면으로 가는 기존 동작은 그대로

/* ---------------- 페이지들 ---------------- */
const PAGES={};
PAGES.features=box=>{
  box.innerHTML=`  ${row('아티팩트','AI가 만든 웹페이지·문서·이미지·PDF를 채팅 옆 별도 창에서 바로 열어요.',sw('fArt',get('feat_artifacts',true)))}
  ${row('채팅 내 차트 및 다이어그램','AI가 채팅 안에서 바로 차트와 다이어그램(흐름도·순서도·마인드맵)을 그릴 수 있어요.',sw('fChart',get('feat_charts',true)))}
  ${row('파일 생성 및 편집','문서·스프레드시트·프레젠테이션·PDF·데이터 보고서처럼 내려받을 수 있는 파일을 만들고 고쳐요. 꺼도 코드 작업 폴더의 파일 수정은 계속돼요.',sw('fFile',get('feat_files',true)))}
  <div class="psubgrp ${get('feat_files',true)?'':'dim'}">
  ${row('파일 생성 중 인터넷 사용','기본으로 없는 도구가 필요하면 AI가 내려받아 써요(pip·npm 등). 온라인 접속에는 보안 위험이 따르니 결과를 꼭 확인하세요.',sw('fNet',get('feat_files_net',true)))}
  ${row('허용된 웹사이트',get('site_default','allow')==='block'?`허용한 사이트 ${Object.values(get('site_rules',{})).filter(v=>v!=='block').length}곳만`:'모든 웹사이트'+(Object.values(get('site_rules',{})).some(v=>v==='block')?' (차단 목록 제외)':''),'<button class="pbtn" id="fSites">관리</button>')}
  </div>
  ${row('디자인 시스템','디자인·프레젠테이션·프로토타입·웹페이지를 만들 때 쓸 색상·글꼴·컴포넌트 규칙이에요. 모든 AI가 따라요.','<button class="pbtn" id="fDs">관리</button>')}
  ${row('코딩 시험 채점 환경','Docker는 AI가 만든 코드를 내 작업 폴더와 분리해서 실행하는 도구예요. 학습 → Nexus 코딩 시험의 자동 채점을 사용할 때만 필요해요.','<button class="pbtn" id="fDocker">Docker 설정</button>')}`;
  bindSw(box,'fArt','feat_artifacts','아티팩트 창을 켰어요','아티팩트 창을 껐어요');
  bindSw(box,'fChart','feat_charts','채팅 안 차트·다이어그램을 켰어요','차트·다이어그램을 껐어요');
  box.querySelector('#fFile').onchange=async e=>{ await setp('feat_files',e.target.checked,e.target.checked?'파일 생성을 켰어요':'파일 생성을 껐어요'); PAGES.features(box); };
  bindSw(box,'fNet','feat_files_net','파일 만들 때 인터넷 사용을 허용했어요','파일 만들 때 인터넷을 쓰지 않아요');
  box.querySelector('#fSites').onclick=()=>setPage('browser');
  box.querySelector('#fDs').onclick=()=>designSheet(()=>PAGES.features(box));
  box.querySelector('#fDocker').onclick=dockerSheet; };

function dockerSheet(){
  const urls={
    windows:'https://docs.docker.com/desktop/setup/install/windows-install/',
    mac:'https://docs.docker.com/desktop/setup/install/mac-install/',
    linux:'https://docs.docker.com/desktop/setup/install/linux/',
  };
  const m=mini(`<h3>Docker와 코딩 시험 채점</h3>
    <p class="psub">Docker는 코드를 별도 공간에서 실행하는 도구예요. NEO는 AI가 만든 코드를 그 안에서 돌려 실제 출력이 기대 출력과 같은지 확인해요. 채점 중에는 인터넷과 내 작업 폴더에 접근할 수 없어요.</p>
    <p class="psub">코딩 시험을 쓸 때만 Docker Desktop을 설치하고 실행해 주세요. 설치에는 저장 공간이 필요하고, 언어별 채점 이미지는 아래에서 원하는 것만 받을 수 있어요.</p>
    <p><a id="dockerInstall" href="https://www.docker.com/products/docker-desktop/" target="_blank" rel="noopener noreferrer">Docker Desktop 공식 설치</a></p>
    <label class="pl" for="dockerLang">준비할 채점 언어</label>
    ${sel('dockerLang',[['python','Python 3'],['javascript','JavaScript (Node.js)']],'python')}
    <p class="psub" id="dockerStatus" role="status">준비 상태를 확인하는 중이에요…</p>
    <div class="prow"><button class="pbtn" id="dockerRefresh">다시 확인</button>
    <button class="pbtn primary" id="dockerPrepare" disabled>채점 이미지 받기</button><button class="pbtn" data-x>닫기</button></div>`);
  const status=m.querySelector('#dockerStatus'), lang=m.querySelector('#dockerLang'), guide=m.querySelector('#dockerInstall');
  const refresh=m.querySelector('#dockerRefresh'), pull=m.querySelector('#dockerPrepare');
  let state=null, busy=false;
  const show=()=>{
    if(!state||busy) return;
    if(urls[state.platform]) guide.href=urls[state.platform];
    const tag=lang.value==='python'?'python:3.12-slim':'node:22-bookworm-slim';
    const ready=!!(state.images||{})[lang.value];
    status.textContent=state.ready?(ready?tag+' 준비됐어요.':tag+' 이미지를 받으면 채점할 수 있어요.'):(state.error||'Docker 상태를 확인하지 못했어요.');
    pull.disabled=!state.ready||ready;
  };
  const inspect=async()=>{
    if(busy) return;
    busy=true; pull.disabled=true; refresh.disabled=true;
    status.textContent='준비 상태를 확인하는 중이에요…';
    try{ state=await J('/api/coding-exam/docker'); }
    catch(e){ state={ready:false,error:'Docker 상태를 확인하지 못했어요.'}; }
    finally{ busy=false; refresh.disabled=false; show(); }
  };
  lang.onchange=show; refresh.onclick=inspect;
  pull.onclick=async()=>{
    if(busy||!state||!state.ready) return;
    busy=true; pull.disabled=true; refresh.disabled=true; lang.disabled=true;
    status.textContent='공식 채점 이미지를 받는 중이에요…';
    try{
      const result=await POST('/api/coding-exam/docker-image',{language:lang.value});
      if(result.error){ status.textContent=result.error; pull.disabled=false; return; }
      state=await J('/api/coding-exam/docker');
      busy=false; show();
    }catch(e){ status.textContent='채점 이미지 다운로드를 확인하지 못했어요.'; pull.disabled=false; }
    finally{ busy=false; refresh.disabled=false; lang.disabled=false; }
  };
  inspect();
}

function designSheet(done){ const ds=Object.assign({name:'',colors:'',fonts:'',notes:''},get('design_system',{}));
  const m=mini(`<h3>디자인 시스템</h3><p class="psub">비워 두면 AI가 알아서 골라요. 예: 색상 “주색 #5E5CE6, 배경 #0F0F12, 강조 #FF6FB5” · 글꼴 “Pretendard, 제목 Bold”</p>
   <label class="pl">이름</label><input id="dsN" value="${E(ds.name)}" placeholder="예: 우리 학회 스타일">
   <label class="pl">색상</label><textarea id="dsC" rows="2" placeholder="주색·보조색·배경·글자색">${E(ds.colors)}</textarea>
   <label class="pl">글꼴</label><input id="dsF" value="${E(ds.fonts)}" placeholder="제목·본문 글꼴">
   <label class="pl">컴포넌트·규칙</label><textarea id="dsT" rows="4" placeholder="버튼은 둥근 모서리 10px, 카드 그림자 약하게, 슬라이드는 16:9, 로고는 오른쪽 위…">${E(ds.notes)}</textarea>
   <div class="prow"><button class="pbtn" data-x>취소</button><button class="pbtn pri" id="dsS">저장</button></div>`);
  m.el.querySelector('#dsS').onclick=async()=>{ await setp('design_system',{name:m.v('#dsN'),colors:m.v('#dsC'),fonts:m.v('#dsF'),notes:m.v('#dsT')},'디자인 시스템을 저장했어요'); m.close(); done&&done(); }; }
function mini(html){ const b=document.createElement('div'); b.className='pmini'; b.innerHTML=`<div class="pmini-p">${html}</div>`; document.body.appendChild(b);
  const close=()=>b.remove(); b.onclick=e=>{ if(e.target===b) close(); }; b.querySelectorAll('[data-x]').forEach(x=>x.onclick=close);
  return {el:b,close,v:s=>(b.querySelector(s).value||'').trim()}; }

PAGES.leo=async box=>{ box.innerHTML='<p class="psub">불러오는 중…</p>'; const v=await J('/api/leo').catch(()=>({}))||{}; const t=v.tools||{}, ts=v.tasks||[];
  box.innerHTML=`<p class="psub">항상 켜져 있는 개인 에이전트예요. 맡긴 할 일을 정해진 시각에 처리해 LEO 대화에 보고해요 (NEO가 켜져 있을 때).</p>
   <div class="sgrp">모습</div>
   ${row('이름','',`<input id="lN" value="${E(v.name||'LEO')}" style="width:160px">`)}
   ${row('아이콘 · 색','',`<span style="display:flex;gap:8px;align-items:center"><input id="lE" value="${E(v.emoji||'🦁')}" style="width:60px"><input id="lC" type="color" value="${E(v.color||'#8B5CF6')}" style="width:50px;height:32px;padding:2px"></span>`)}
   <div class="sgrp">연결한 도구</div>
   ${row('브라우저','',sw('lB',t.browser))}
   ${row('컴퓨터 사용','설정 → 컴퓨터 사용도 켜져 있어야 해요',sw('lM',t.computer))}
   ${row('GitHub','',sw('lG',t.github))}
   <div class="sgrp">LEO에게 바라는 점</div>
   <textarea id="lA" rows="3" style="width:100%" placeholder="예: 아침엔 짧게, 수업·과제 일정 위주로 챙겨 줘">${E(v.about||'')}</textarea>
   <div class="sgrp">맡긴 할 일 ${ts.length?ts.length+'개':''}</div>
   ${ts.length?ts.map(x=>`<div class="opt"><span>⏰ ${E(x.title||String(x.prompt||'').slice(0,30))}<br><small class="psub">${E(x.every==='interval'?(x.minutes+'분마다'):((x.every==='weekly'?'매주 ':'매일 ')+(x.time||'')))}</small></span></div>`).join(''):'<p class="psub">아직 없어요. LEO 대화에서 “매일 아침 9시에 오늘 일정 정리해 줘”처럼 말하면 등록할 수 있어요.</p>'}
   <div class="prow" style="justify-content:flex-end;margin-top:14px"><button class="pbtn" id="lGo">LEO 대화 열기</button><button class="pbtn pri" id="lS">저장</button></div>`;
  const q=s=>box.querySelector(s);
  q('#lS').onclick=async()=>{ const r=await POST('/api/leo',{name:q('#lN').value.trim()||'LEO',emoji:q('#lE').value.trim()||'🦁',color:q('#lC').value,about:q('#lA').value,
    tools:{browser:q('#lB').checked,computer:q('#lM').checked,github:q('#lG').checked}}); window.NEO_leoSaved&&NEO_leoSaved(r); toast('LEO 설정을 저장했어요'); };
  q('#lGo').onclick=()=>{ $('#setSheet').classList.remove('show'); window.openLeo&&openLeo(); }; };
PAGES.computer=box=>{ const den=get('cu_denied',[])||[], mac=/Mac/.test(navigator.platform);
  box.innerHTML=`  ${row('컴퓨터 사용 활성화','허용하면 AI가 화면을 보고 마우스·키보드로 이 컴퓨터의 앱을 다룰 수 있어요. 결제·전송·비밀번호 입력은 하지 않아요.'+(mac?' 처음에는 맥 시스템 설정 → 개인정보 보호 및 보안 → <b>손쉬운 사용</b>과 <b>화면 기록</b>에서 NEO를 허용해야 해요.':''),sw('cuOn',get('cu_on',false)))}
  <div class="psubgrp ${get('cu_on',false)?'':'dim'}">
  ${row('작업이 끝나면 숨긴 앱 다시 보이기','AI가 화면을 다루는 동안 숨긴 앱을, 작업을 마치면 원래대로 보이게 해요.',sw('cuRe',get('cu_restore',true)))}
  ${row('거부된 앱','여기 있는 앱은 AI가 열거나 클릭·입력하지 않아요. AI는 허용된 앱을 통해 간접적으로 영향을 줄 수는 있어요.',`<span class="padd"><input id="cuIn" placeholder="앱 이름 (예: 카카오톡)"><button class="pbtn" id="cuAdd">앱 추가</button></span>`)}
  <div class="pchips">${den.length?den.map((d,i)=>`<span class="pchip">${E(d)}<b data-i="${i}">✕</b></span>`).join(''):'<span class="psub">거부된 앱이 없어요. 앱을 추가하면 그 앱에 대한 AI의 요청을 자동으로 거부해요.</span>'}</div>
  </div>
  <div class="sgrp">AI의 작업 환경</div>
  ${row('에이전트 브라우저','Claude·GPT가 NEO 전용 브라우저 창을 열어 클릭·입력·확인해요 (평소 쓰는 브라우저 로그인은 건드리지 않아요).',sw('cuBr',!!get('agent_browser',false)))}
  ${row('기본 브라우저','AI가 온라인에서 작업할 때 쓰는 브라우저예요.',sel('cuBp',[['','자동 (설치된 것 중)'],['chrome','Chrome'],['edge','Microsoft Edge'],['brave','Brave']],get('browser_pref','')))}`;
  box.querySelector('#cuOn').onchange=async e=>{ if(e.target.checked&&!confirm('AI가 이 컴퓨터의 화면·마우스·키보드를 다룰 수 있게 할까요?\n작업 중에는 화면을 지켜봐 주세요. 언제든 여기서 끌 수 있어요.')){ e.target.checked=false; return; }
    await setp('cu_on',e.target.checked,e.target.checked?'컴퓨터 사용을 켰어요':'컴퓨터 사용을 껐어요'); PAGES.computer(box); };
  bindSw(box,'cuRe','cu_restore','작업이 끝나면 숨긴 앱을 다시 보여요','숨긴 앱을 그대로 둬요');
  const add=async()=>{ const v=box.querySelector('#cuIn').value.trim(); if(!v) return; await setp('cu_denied',[...new Set(den.concat([v]))],`‘${v}’를 거부된 앱에 넣었어요`); PAGES.computer(box); };
  box.querySelector('#cuAdd').onclick=add; box.querySelector('#cuIn').onkeydown=e=>{ if(e.key==='Enter') add(); };
  box.querySelectorAll('.pchip b').forEach(b=>b.onclick=async()=>{ await setp('cu_denied',den.filter((_,i)=>i!==+b.dataset.i)); PAGES.computer(box); });
  box.querySelector('#cuBr').onchange=async e=>{ await POST('/api/ai/prefs',{agent_browser:e.target.checked}); PS.agent_browser=e.target.checked; toast(e.target.checked?'에이전트 브라우저를 켰어요':'에이전트 브라우저를 껐어요'); };
  box.querySelector('#cuBp').onchange=e=>setp('browser_pref',e.target.value,'기본 브라우저를 바꿨어요'); };

const LANGS=[['ko-KR','한국어'],['en-US','English (US)'],['en-GB','English (UK)'],['ja-JP','日本語'],['zh-CN','中文'],['es-ES','Español'],['fr-FR','Français'],['de-DE','Deutsch']];
const RATES=[['0.8','느리게'],['1','보통'],['1.2','빠르게'],['1.5','아주 빠르게']];
const voices=lang=>(window.speechSynthesis?speechSynthesis.getVoices():[]).filter(v=>v.lang.replace('_','-').startsWith(lang.slice(0,2)));
PAGES.voice=box=>{ const lang=get('voice_lang','ko-KR'), vs=voices(lang);
  box.innerHTML=`  ${row('음성 언어','받아쓰기(마이크)와 읽어 주기에 쓰는 언어예요.',sel('vLang',LANGS,lang))}
  ${row('스타일','읽어 줄 때의 목소리예요.',sel('vName',[['','기본 목소리']].concat(vs.map(v=>[v.name,v.name.replace(/\s*\(.*\)$/,'')])),get('voice_name','')))}
  ${row('속도','',sel('vRate',RATES,String(get('voice_rate',1))))}
  ${row('미리 듣기','','<button class="pbtn" id="vTry">▶ 들어 보기</button>')}
  <p class="psub" style="margin-top:12px">답변 아래 <b>읽어 주기</b> 버튼, 입력창의 <b>마이크</b> 버튼으로 써요.</p>`;
  box.querySelector('#vLang').onchange=async e=>{ await setp('voice_lang',e.target.value,'음성 언어를 바꿨어요'); PAGES.voice(box); };
  box.querySelector('#vName').onchange=e=>setp('voice_name',e.target.value,'목소리를 바꿨어요');
  box.querySelector('#vRate').onchange=e=>setp('voice_rate',+e.target.value,'속도를 바꿨어요');
  box.querySelector('#vTry').onclick=()=>speak('안녕하세요. 이 목소리로 답변을 읽어 드릴게요.');
  if(window.speechSynthesis&&!vs.length) speechSynthesis.onvoiceschanged=()=>{ if(box.isConnected&&box.closest('.spage.on')) PAGES.voice(box); }; };

PAGES.browser=box=>{ const rules=get('site_rules',{})||{}, keys=Object.keys(rules);
  box.innerHTML=`<div class="sgrp">NEO 브라우저</div>
  ${row('에이전트 브라우저','AI가 NEO 전용 브라우저 창으로 웹에서 직접 작업해요.',sw('brOn',!!get('agent_browser',false)))}
  <div class="sgrp">사이트 권한 <small class="psub">— NEO 브라우저와 AI의 웹 페이지 가져오기(WebFetch)에 적용돼요</small></div>
  ${row('모든 사이트 기본값','AI가 기본적으로 모든 사이트에서 작업할지 정해요.',sel('brDef',[['allow','모든 사이트 허용'],['block','허용한 사이트만']],get('site_default','allow')))}
  ${row('사이트 추가','',`<span class="padd"><input id="brIn" placeholder="예: naver.com"><select class="msel" id="brAct"><option value="allow">허용</option><option value="block">차단</option></select><button class="pbtn" id="brAdd">추가</button></span>`)}
  <div class="plist">${keys.length?keys.map(k=>`<div class="pli"><span class="pdom">${E(k)}</span><span class="ptag ${rules[k]==='block'?'no':'ok'}">${rules[k]==='block'?'차단':'허용'}</span><button class="pbtn" data-d="${E(k)}">삭제</button></div>`).join(''):'<p class="psub">사이트별 규칙이 없어요.</p>'}</div>`;
  box.querySelector('#brOn').onchange=async e=>{ await POST('/api/ai/prefs',{agent_browser:e.target.checked}); PS.agent_browser=e.target.checked; toast(e.target.checked?'에이전트 브라우저를 켰어요':'에이전트 브라우저를 껐어요'); };
  box.querySelector('#brDef').onchange=e=>setp('site_default',e.target.value,e.target.value==='block'?'허용한 사이트에서만 작업해요':'모든 사이트에서 작업해요');
  const add=async()=>{ let d=box.querySelector('#brIn').value.trim().toLowerCase().replace(/^https?:\/\//,'').replace(/\/.*$/,'').replace(/^www\./,''); if(!d) return;
    await setp('site_rules',Object.assign({},rules,{[d]:box.querySelector('#brAct').value}),`${d} 규칙을 추가했어요`); PAGES.browser(box); };
  box.querySelector('#brAdd').onclick=add; box.querySelector('#brIn').onkeydown=e=>{ if(e.key==='Enter') add(); };
  box.querySelectorAll('.pli button').forEach(b=>b.onclick=async()=>{ const r=Object.assign({},rules); delete r[b.dataset.d]; await setp('site_rules',r); PAGES.browser(box); }); };

PAGES.advanced=box=>{
  box.innerHTML=`  ${row('새 채팅의 커넥터','NEO 도구(브라우저·컴퓨터 사용)를 언제 준비할지 정해요. 필요할 때만 붙이면 더 빠르고 사용량이 적어요.',sel('adConn',[['need','채팅에 필요할 때만'],['always','항상']],get('conn_mode','need')))}
  ${row('커넥터 추천','꺼진 기능이 있으면 도움이 될 때 AI가 켜 보라고 제안해요.',sw('adSug',get('conn_suggest',true)))}
  ${row('메시지가 막히면 다른 AI로 전환','한 AI의 안전장치가 메시지를 막아 답을 거절하면, 다른 AI(Claude·GPT·Gemini)로 바꿔 계속 진행해요. 꺼 두면 그 자리에서 멈춰요.',sw('adSw',get('flag_switch',true)))}
  <div class="psubgrp ${get('flag_switch',true)?'':'dim'}">
  ${row('이 컴퓨터에서는 묻지 않고 전환','켜면 묻지 않고 바로 바꿔요. 끄면 “○○로 계속” 버튼을 먼저 보여 드려요.',sw('adNo',get('flag_noask',true)))}</div>`;
  box.querySelector('#adConn').onchange=e=>setp('conn_mode',e.target.value,e.target.value==='always'?'도구를 항상 준비해요':'필요할 때만 도구를 붙여요');
  bindSw(box,'adSug','conn_suggest','커넥터 추천을 켰어요','커넥터 추천을 껐어요');
  box.querySelector('#adSw').onchange=async e=>{ await setp('flag_switch',e.target.checked,e.target.checked?'막히면 다른 AI로 바꿔요':'막히면 그 자리에서 멈춰요'); PAGES.advanced(box); };
  bindSw(box,'adNo','flag_noask','묻지 않고 바로 바꿔요','바꾸기 전에 먼저 물어봐요');
  const AN={claude:'Claude',codex:'ChatGPT',gemini:'Gemini',liner:'Liner'}, bx=document.createElement('div'); box.appendChild(bx);
  const drawB=bl=>{ const ks=Object.keys(bl||{}); bx.innerHTML=`<div class="sgrp">요금제 때문에 목록에서 빠진 모델</div>
    <p class="psub">내 요금제에서 거절된 모델은 자동으로 목록에서 빠져요. 요금제를 올리면 저절로 다시 나타나고, 추가 크레딧을 샀다면 여기서 바로 되돌릴 수 있어요.</p>
    <div class="plist">${ks.length?ks.map(w=>bl[w].map(m=>`<div class="pli"><span class="pdom">${E(AN[w]||w)} · ${E(m)}</span><button class="pbtn" data-w="${E(w)}" data-m="${E(m)}">다시 보이기</button></div>`).join('')).join(''):'<p class="psub">빠진 모델이 없어요.</p>'}</div>`;
    bx.querySelectorAll('button[data-m]').forEach(b=>b.onclick=async()=>{ const r=await POST('/api/models/unblock',{who:b.dataset.w,model:b.dataset.m}); toast(b.dataset.m+' 모델을 다시 목록에 넣었어요 · 쓸 수 없으면 다시 빠져요'); window.initModelSel&&initModelSel(); drawB(r); }); };
  J('/api/models/blocked').then(drawB).catch(()=>drawB({})); };

const OSI={Mac:'',Windows:'⊞',Linux:'🐧'};
PAGES.devices=async box=>{ box.innerHTML='<p class="psub">불러오는 중…</p>';
  const [me,dv]=await Promise.all([J('/api/auth/me').catch(()=>({})),J('/api/devices').catch(()=>({list:[]}))]); const u=me.user;
  const list=(dv.list||[]).slice().sort((a,b)=>(b.me-a.me)||((b.seen||0)-(a.seen||0)));
  box.innerHTML=`<div class="sgrp">내 계정</div>
  ${row(u?E(u.name||'NEO 사용자'):'로그인 안 함',u?E(u.email||u.provider||''):'로그인하면 여러 기기에서 대화·프로젝트가 이어져요', u?'<button class="pbtn" id="dvOutAll">이 기기에서 로그아웃</button>':'<button class="pbtn pri" id="dvIn">로그인</button>')}
  <div class="sgrp">NEO가 연결된 기기 <small class="psub">· 같은 계정으로 로그인한 컴퓨터</small></div>
  ${!u?'<p class="psub">로그인하면 연결된 기기를 볼 수 있어요.</p>':list.map(d=>{ const live=d.seen&&Date.now()/1000-d.seen<420&&d.signed_in!==false; return `
    <div class="pdev ${d.signout_req?'out':''}"><div class="pdi">${d.os==='Mac'?'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="4" y="5" width="16" height="11" rx="1.5"/><path d="M2 19h20"/></svg>':'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/></svg>'}<i class="${live?'on':''}"></i></div>
      <div class="pdm"><b>${E(d.name||'이름 없는 기기')}${d.me?' <span class="ptag ok">이 기기</span>':''}${d.trusted===false?' <span class="ptag no">신뢰 안 함</span>':' <span class="ptag tr">신뢰함</span>'}</b>
        <span>${E(d.os||'')}${d.version?' · NEO v'+E(d.version):''}${d.where?' · 📍 '+E(d.where):''}</span>
        <span>${d.signout_req?'로그아웃 요청됨 · 다음 확인 때 로그아웃돼요':(live?'지금 연결됨':'마지막 연결 '+ago(d.seen))+(d.seen?' ('+when(d.seen)+')':'')}${d.first?' · 처음 로그인 '+when(d.first):''}${d.remote?' · 리모트 컨트롤 켬':''}</span></div>
      <div class="pda"><button class="pbtn" data-tr="${E(d.id)}" data-on="${d.trusted===false?1:0}">${d.trusted===false?'신뢰하기':'신뢰 해제'}</button>
        ${d.signout_req?`<button class="pbtn" data-fg="${E(d.id)}">목록에서 지우기</button>`:`<button class="pbtn warn" data-out="${E(d.id)}" data-me="${d.me?1:0}">로그아웃</button>`}</div></div>`; }).join('')}
  <p class="psub" style="margin-top:10px">신뢰하지 않는 기기는 휴대폰 리모트 컨트롤 명령을 받지 않아요. 다른 기기의 로그아웃은 그 기기가 다음에 확인할 때(최대 5분, 꺼져 있으면 켜질 때) 적용돼요.</p>`;
  const re=()=>PAGES.devices(box);
  const io=box.querySelector('#dvIn'); if(io) io.onclick=()=>{ $('#setSheet').classList.remove('show'); window.NEO_openLogin&&NEO_openLogin(); };
  const oa=box.querySelector('#dvOutAll'); if(oa) oa.onclick=async()=>{ if(!confirm('이 기기에서 로그아웃할까요? 다른 기기는 그대로예요.')) return; await POST('/api/auth/logout'); toast('로그아웃했어요'); re(); };
  box.querySelectorAll('[data-out]').forEach(b=>b.onclick=async()=>{ const meDev=b.dataset.me==='1'; if(!confirm(meDev?'이 기기에서 로그아웃할까요?':'이 기기를 계정에서 로그아웃시킬까요?')) return;
    const r=await POST('/api/devices/signout',{id:b.dataset.out}); toast(r.ok?(r.now?'로그아웃했어요':'로그아웃을 요청했어요'):(r.error||'실패했어요')); re(); });
  box.querySelectorAll('[data-tr]').forEach(b=>b.onclick=async()=>{ const r=await POST('/api/devices/trust',{id:b.dataset.tr,on:b.dataset.on==='1'}); toast(r.ok?(b.dataset.on==='1'?'신뢰하는 기기로 표시했어요':'신뢰를 해제했어요'):(r.error||'실패했어요')); re(); });
  box.querySelectorAll('[data-fg]').forEach(b=>b.onclick=async()=>{ await POST('/api/devices/forget',{id:b.dataset.fg}); re(); }); };

const MAC=/Mac/.test(navigator.platform), K=MAC?'⌘':'Ctrl', SH=MAC?'⇧':'Shift';
const KEYS=[['대화',[[[K,'N'],'새 채팅'],[[K,'K'],'새 채팅 (빠르게)'],[[K,'F'],'대화 검색 (사이드바 검색칸으로)'],[[K,'1'],'채팅 모드'],[[K,'2'],'코드(작업) 모드'],[[K,SH,'S'],'사이드바 접기·펴기'],[[K,SH,'O'],'작업 폴더 고르기'],[['Esc'],'창·메뉴 닫기, 옆 창에 있으면 그 창 닫기']]],
  ['입력창',[[['Enter'],'보내기'],[[SH,'Enter'],'줄 바꾸기'],[['Tab'],'(빈 입력창) 추천된 다음 질문 채우기'],[['/'],'명령어 메뉴 (/compact 등) · ↑↓로 고르고 Enter'],[['@'],'작업 폴더의 파일 넣기 · ↑↓·Enter'],[['Ctrl','C'],'터미널 창에서 실행 중인 명령 멈추기']]],
  ['채팅 ⋯ 메뉴가 열려 있을 때',[[['P'],'고정'],[['R'],'이름 바꾸기'],[['F'],'포크'],[['C'],'링크 복사'],[['M'],'기억 관리'],[['A'],'보관'],[['D'],'삭제']]],
  ['사이드바',[[['더블클릭'],'채팅 이름 바로 바꾸기'],[['마우스 올리기 → ✕'],'채팅 바로 삭제']]],
  ['설정',[[['Esc'],'카테고리 페이지에서 첫 화면으로, 한 번 더 누르면 닫기']]]];
PAGES.keys=box=>{ box.innerHTML=KEYS.map(([g,l])=>`<div class="sgrp">${g}</div>`+l.map(([ks,d])=>`<div class="opt pkey"><span>${d}</span><span class="kbds">${ks.map(k=>`<kbd>${E(k)}</kbd>`).join('<i>+</i>')}</span></div>`).join('')).join('')
  +`<p class="psub" style="margin-top:12px">${MAC?'윈도우에서는 ⌘ 대신 Ctrl을 눌러요.':'맥에서는 Ctrl 대신 ⌘를 눌러요.'}</p>`; };

PAGES.feedback=box=>{ box.innerHTML=`  <p class="psub">불편한 점이나 고장 난 곳을 알려 주시면 고쳐서 다음 업데이트에 넣어요. 제보에는 NEO 버전과 운영체제만 같이 보내요 (대화 내용은 보내지 않아요).</p>
  <div class="pfb"><button data-t="write" data-k="bug"><b>🐞 버그 제보</b><span>작동하지 않거나 이상한 곳</span></button>
   <button data-t="write" data-k="idea"><b>💡 개선 제안</b><span>있으면 좋을 기능·바꿨으면 하는 점</span></button>
   <button data-t="mine"><b>📋 내 제보</b><span>보낸 제보와 처리 상태 보기</span></button></div>`;
  box.querySelectorAll('.pfb button').forEach(b=>b.onclick=()=>{ $('#setSheet').classList.remove('show'); const fb=$('#fbBtn'); if(b.dataset.t==='write'&&fb) fb.click(); else if(window.NEO_feedback) NEO_feedback(b.dataset.t); else fb&&fb.click(); }); };

/* ---------------- 읽어 주기 · 받아쓰기 ---------------- */
function speak(text){ if(!window.speechSynthesis){ toast('이 화면에서는 읽어 주기를 쓸 수 없어요'); return; }
  speechSynthesis.cancel(); const t=String(text||'').replace(/```[\s\S]*?```/g,' 코드 생략 ').replace(/[#*_>`|]/g,' ').replace(/\s+/g,' ').slice(0,6000);
  const u=new SpeechSynthesisUtterance(t); u.lang=get('voice_lang','ko-KR'); u.rate=+get('voice_rate',1)||1;
  const v=speechSynthesis.getVoices().find(x=>x.name===get('voice_name','')); if(v) u.voice=v; speechSynthesis.speak(u); }
window.NEO_speak=speak;
const _msgEl=window.msgEl;
if(_msgEl) window.msgEl=function(m,i,side){ const d=_msgEl(m,i,side); if(m.role==='assistant'&&m.content){ const acts=d.querySelector('.acts'); if(acts){ const b=document.createElement('button'); b.className='act'; b.innerHTML='<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/></svg>읽어 주기';
  b.onclick=()=>{ if(window.speechSynthesis&&speechSynthesis.speaking){ speechSynthesis.cancel(); return; } speak(m.content); }; acts.insertBefore(b,acts.children[1]||null); } } return d; };
let REC=null;
function dictate(ta,btn){ const R=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!R){ toast(MAC?'받아쓰기: 맥 키보드의 🎤(받아쓰기) 키나 Fn 두 번을 눌러 주세요':'받아쓰기: Windows 키 + H 를 눌러 주세요'); ta.focus(); return; }
  if(REC){ REC.stop(); return; }
  REC=new R(); REC.lang=get('voice_lang','ko-KR'); REC.interimResults=true; REC.continuous=true; const base=ta.value?ta.value+' ':'';
  REC.onresult=e=>{ let s=''; for(const r of e.results) s+=r[0].transcript; ta.value=base+s; ta.dispatchEvent(new Event('input')); };
  REC.onerror=e=>{ toast(e.error==='not-allowed'?'마이크 권한을 허용해 주세요':'받아쓰기를 하지 못했어요 ('+e.error+')'); };
  REC.onend=()=>{ REC=null; btn.classList.remove('rec'); }; REC.start(); btn.classList.add('rec'); }

/* ---------------- 화면 공유 (Nexus 세 AI가 같은 화면 보기) ---------------- */
window.NEO_SCREEN=false;
function screenBtnState(){ document.querySelectorAll('.pscr').forEach(b=>{ b.classList.toggle('on',NEO_SCREEN); b.title=NEO_SCREEN?'화면 공유 중 — 보낼 때마다 지금 화면을 AI들이 함께 봐요 (눌러서 끄기)':'화면 공유 — 보낼 때마다 지금 화면을 찍어 AI들(Nexus면 세 AI 모두)이 함께 봐요'; });
  let pill=$('#scrPill'); if(NEO_SCREEN&&!pill){ pill=document.createElement('div'); pill.id='scrPill'; pill.innerHTML='<i></i>화면 공유 중 <b>끄기</b>'; pill.querySelector('b').onclick=()=>{ NEO_SCREEN=false; screenBtnState(); }; document.body.appendChild(pill); }
  if(!NEO_SCREEN&&pill) pill.remove(); }
function decorateComposer(c){ const crow=c.querySelector('.crow'); if(!crow||crow.dataset.px) return; crow.dataset.px=1; const send=crow.querySelector('.send'), ta=crow.querySelector('textarea');
  const mk=(cls,title,svg,fn)=>{ const b=document.createElement('button'); b.className='circ '+cls; b.title=title; b.innerHTML=svg; b.onclick=fn; crow.insertBefore(b,send); return b; };
  const mic=mk('pmic','받아쓰기 (음성으로 입력)','<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',()=>dictate(ta,mic));
  mk('pscr','','<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M9 10l3-3 3 3M12 7v6"/></svg>',()=>{ NEO_SCREEN=!NEO_SCREEN; screenBtnState(); toast(NEO_SCREEN?'화면 공유를 켰어요 · 보낼 때마다 지금 화면을 함께 봐요':'화면 공유를 껐어요'); });
  screenBtnState(); }
new MutationObserver(()=>document.querySelectorAll('.composer').forEach(decorateComposer)).observe(document.body,{childList:true,subtree:true});
document.querySelectorAll('.composer').forEach(decorateComposer);

/* ---------------- 채팅 안 차트 · 다이어그램 · LEO 할 일 ---------------- */
let MM=null;
function mermaidLib(){ if(!MM) MM=new Promise((ok,no)=>{ const s=document.createElement('script'); s.src='https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js'; s.onload=()=>{ const dark=matchMedia('(prefers-color-scheme: dark)').matches&&document.documentElement.dataset.theme!=='light'||document.documentElement.dataset.theme==='dark';
  mermaid.initialize({startOnLoad:false,theme:dark?'dark':'neutral',securityLevel:'strict',fontFamily:'-apple-system,"Segoe UI",sans-serif'}); ok(window.mermaid); }; s.onerror=no; document.head.appendChild(s); }); return MM; }
const PAL=['#7C6CFF','#FF6FB5','#40C8E0','#FF9F0A','#30D158','#D97757','#4C8DF6','#BF5AF2'];
function chartSVG(c){ const L=c.labels||[], S=(c.series||[]).filter(s=>Array.isArray(s.data)), W=620,H=300,P={l:48,r:16,t:30,b:46};
  if(!S.length) throw 0; const all=S.flatMap(s=>s.data.map(Number)).filter(x=>!isNaN(x)); const max=Math.max(0,...all), min=Math.min(0,...all), rng=(max-min)||1;
  const t=c.title?`<text x="${W/2}" y="18" text-anchor="middle" class="ct">${E(c.title)}</text>`:'';
  if(c.type==='pie'){ const d=S[0].data.map(Number), sum=d.reduce((a,b)=>a+Math.max(0,b),0)||1; let a=-Math.PI/2; const cx=200,cy=165,r=110;
    const segs=d.map((v,i)=>{ const a2=a+Math.max(0,v)/sum*Math.PI*2, large=a2-a>Math.PI?1:0, p=`M${cx},${cy}L${cx+r*Math.cos(a)},${cy+r*Math.sin(a)}A${r},${r} 0 ${large} 1 ${cx+r*Math.cos(a2)},${cy+r*Math.sin(a2)}Z`; a=a2; return `<path d="${p}" fill="${PAL[i%8]}"><title>${E(L[i])}: ${v}${E(c.unit||'')}</title></path>`; }).join('');
    const leg=d.map((v,i)=>`<rect x="350" y="${60+i*22}" width="11" height="11" rx="3" fill="${PAL[i%8]}"/><text x="368" y="${70+i*22}" class="cl">${E(L[i])} · ${v}${E(c.unit||'')} (${Math.round(Math.max(0,v)/sum*100)}%)</text>`).join('');
    return `<svg viewBox="0 0 ${W} ${H+30}" class="pchart">${t}${segs}${leg}</svg>`; }
  const iw=W-P.l-P.r, ih=H-P.t-P.b, y=v=>P.t+ih-(v-min)/rng*ih, n=Math.max(1,L.length||S[0].data.length);
  let g=''; for(let k=0;k<=4;k++){ const v=min+rng*k/4; g+=`<line x1="${P.l}" x2="${W-P.r}" y1="${y(v)}" y2="${y(v)}" class="cg"/><text x="${P.l-6}" y="${y(v)+4}" text-anchor="end" class="cl">${+v.toFixed(2)}</text>`; }
  const bw=iw/n, xl=L.map((l,i)=>`<text x="${P.l+bw*i+bw/2}" y="${H-P.b+16}" text-anchor="middle" class="cl">${E(String(l).slice(0,10))}</text>`).join('');
  let marks='';
  if(c.type==='line') S.forEach((s,si)=>{ const pts=s.data.map((v,i)=>`${P.l+bw*i+bw/2},${y(+v)}`); marks+=`<polyline points="${pts.join(' ')}" fill="none" stroke="${PAL[si%8]}" stroke-width="2.5" stroke-linejoin="round"/>`+s.data.map((v,i)=>`<circle cx="${P.l+bw*i+bw/2}" cy="${y(+v)}" r="3.5" fill="${PAL[si%8]}"><title>${E(s.name||'')} ${E(L[i])}: ${v}${E(c.unit||'')}</title></circle>`).join(''); });
  else { const gw=bw*.72/S.length; S.forEach((s,si)=>s.data.forEach((v,i)=>{ const x=P.l+bw*i+bw*.14+gw*si, y0=y(Math.max(0,+v)), y1=y(Math.min(0,+v)); marks+=`<rect x="${x}" y="${y0}" width="${Math.max(2,gw-3)}" height="${Math.max(1,y1-y0)}" rx="3" fill="${PAL[si%8]}"><title>${E(s.name||'')} ${E(L[i])}: ${v}${E(c.unit||'')}</title></rect>`; })); }
  const leg=S.length>1?S.map((s,i)=>`<rect x="${P.l+i*110}" y="${H+8}" width="11" height="11" rx="3" fill="${PAL[i%8]}"/><text x="${P.l+i*110+16}" y="${H+18}" class="cl">${E(s.name||'')}</text>`).join(''):'';
  return `<svg viewBox="0 0 ${W} ${H+(leg?26:0)}" class="pchart">${t}${g}${marks}${xl}${leg}${c.unit?`<text x="${P.l}" y="${P.t-8}" class="cl">(${E(c.unit)})</text>`:''}</svg>`; }
let MMN=0;
async function hydrateBlocks(){ for(const cb of document.querySelectorAll('.cb:not([data-px])')){ const lang=(cb.querySelector('.ch span')||{}).textContent||''; const code=(cb.querySelector('code')||{}).textContent||'';
  if(!/^(mermaid|chart|leo-task)$/i.test(lang)) { cb.dataset.px=1; continue; }
  const msg=cb.closest('.msg'); if(msg&&msg.classList.contains('last')&&window.busy) continue;      // 다 받은 뒤에 그린다
  cb.dataset.px=1;
  try{
    if(/^chart$/i.test(lang)){ if(get('feat_charts',true)===false) continue; const w=document.createElement('div'); w.className='pviz'; w.innerHTML=chartSVG(JSON.parse(code)); cb.replaceWith(w); w.appendChild(srcToggle(code,'chart')); }
    else if(/^mermaid$/i.test(lang)){ if(get('feat_charts',true)===false) continue; const M=await mermaidLib(); const {svg}=await M.render('pmm'+(++MMN),code); const w=document.createElement('div'); w.className='pviz'; w.innerHTML=svg; cb.replaceWith(w); w.appendChild(srcToggle(code,'mermaid')); }
    else { const t=JSON.parse(code); const w=document.createElement('div'); w.className='pleo';
      const every={daily:'매일 '+(t.time||''),weekly:'매주 '+(t.days||[]).map(d=>'월화수목금토일'[d]).join('·')+' '+(t.time||''),interval:(t.minutes||60)+'분마다'}[t.every]||'';
      w.innerHTML=`<div class="pleo-h">🦁 LEO에게 맡길 할 일</div><b>${E(t.title||'할 일')}</b><span>${E(every)}</span><p>${E(t.prompt||'')}</p><div><button class="pbtn pri">할 일로 등록</button><button class="pbtn">괜찮아요</button></div>`;
      const [ok,no]=w.querySelectorAll('button'); ok.onclick=async()=>{ const r=await POST('/api/schedules',{task:{title:t.title,prompt:t.prompt,every:t.every||'daily',time:t.time||'09:00',days:t.days||[0,1,2,3,4],minutes:t.minutes||60,model:'cloud:meeting',enabled:true,leo:true}});
        if(r.ok===false){ toast(r.error||'등록하지 못했어요'); return; } w.innerHTML=`<div class="pleo-h">🦁 LEO가 맡았어요</div><b>${E(t.title||'')}</b><span>${E(every)} · 결과는 LEO 대화에 올라와요</span>`; };
      no.onclick=()=>w.remove(); cb.replaceWith(w); }
  }catch(e){ /* 그리지 못하면 코드 그대로 둔다 */ } } }
function srcToggle(code,lang){ const b=document.createElement('button'); b.className='pvsrc'; b.textContent='코드 보기'; b.onclick=()=>{ let p=b.nextSibling; if(p&&p.tagName==='PRE'){ p.remove(); b.textContent='코드 보기'; return; } p=document.createElement('pre'); p.textContent=code; b.after(p); b.textContent='코드 숨기기'; }; return b; }
let HB=0; new MutationObserver(()=>{ clearTimeout(HB); HB=setTimeout(hydrateBlocks,250); }).observe(document.body,{childList:true,subtree:true});

/* ---------------- 아티팩트 창 (만든 파일을 채팅 옆에서 바로) ---------------- */
const PREV=/\.(html?|svg|pdf|png|jpe?g|gif|webp|md|txt|csv|json)$/i;
function openArtifact(f){ let a=$('#artPane'); if(!a){ a=document.createElement('aside'); a.id='artPane'; a.innerHTML='<div class="ap-h"><b></b><span class="cp-sp"></span><button class="cp-b ap-open">열기</button><button class="cp-b ap-x" title="닫기">✕</button></div><div class="ap-b"></div><div class="ap-grip"></div>'; document.body.appendChild(a);
    a.querySelector('.ap-x').onclick=()=>{ a.remove(); document.body.classList.remove('has-art'); };
    const g=a.querySelector('.ap-grip'); g.onmousedown=e=>{ e.preventDefault(); const mv=ev=>{ a.style.width=Math.max(320,Math.min(window.innerWidth*.7,window.innerWidth-ev.clientX))+'px'; }; const up=()=>{ removeEventListener('mousemove',mv); removeEventListener('mouseup',up); }; addEventListener('mousemove',mv); addEventListener('mouseup',up); }; }
  document.body.classList.add('has-art'); const base=f.name.split('/').pop(); a.querySelector('.ap-h b').textContent=base;
  a.querySelector('.ap-open').onclick=()=>POST('/api/open',f.path?{path:f.path}:{conv:f.url.split('/')[2],name:f.name});
  const b=a.querySelector('.ap-b'), ext=base.split('.').pop().toLowerCase(), u=f.url+(f.url.includes('?')?'&':'?')+'t='+Date.now();
  if(/^(png|jpe?g|gif|webp)$/.test(ext)) b.innerHTML=`<div class="ap-img"><img src="${u}"></div>`;
  else if(/^(md|txt|csv|json)$/.test(ext)) fetch(u).then(r=>r.text()).then(t=>{ b.innerHTML=ext==='md'&&window.md?`<div class="ap-md">${md(t)}</div>`:`<pre class="ap-pre">${E(t)}</pre>`; });
  else b.innerHTML=`<iframe src="${u}" sandbox="allow-scripts allow-forms allow-popups allow-modals"></iframe>`; }
window.NEO_openArtifact=openArtifact;
const _wsfx=window.wsFileExtras;
window.wsFileExtras=function(c,row,f){ if(_wsfx) _wsfx(c,row,f); if(get('feat_artifacts',true)===false||!PREV.test(f.name)) return;
  const fa=row.querySelector('.fa'); if(!fa||fa.querySelector('.ap-btn')) return; const b=document.createElement('button'); b.className='ap-btn'; b.textContent='미리보기'; b.onclick=()=>openArtifact(f); fa.insertBefore(b,fa.firstChild);
  const msg=c.closest&&c.closest('.msg'); if(/\.html?$/i.test(f.name)&&window.busy&&!$('#artPane')) setTimeout(()=>openArtifact(f),300); };

/* ---------------- 다른 AI로 전환 제안 (묻고 전환) ---------------- */
const _wsEvent=window.wsEvent;
window.wsEvent=function(C,j){ if(_wsEvent) _wsEvent(C,j); if(j&&j.switch_offer){ const o=j.switch_offer; setTimeout(()=>{ const last=[...document.querySelectorAll('.msg.ai')].pop(); if(!last||last.querySelector('.pswitch')) return;
  const w=document.createElement('div'); w.className='pswitch'; w.innerHTML=`<span>이 AI가 요청을 거절했어요.</span><button class="pbtn pri">${E(o.name)}로 계속</button>`;
  w.querySelector('button').onclick=()=>{ w.remove(); const map={claude:'cloud:claude',codex:'cloud:codex',gemini:'cloud:gemini'}; if(window.setModel&&map[o.to]) setModel(map[o.to]); const ta=document.querySelector('.composer textarea'); if(ta){ ta.value='방금 요청을 이어서 해 줘'; ta.dispatchEvent(new Event('input')); window.submit&&submit(); } };
  last.appendChild(w); },400); } };
})();
