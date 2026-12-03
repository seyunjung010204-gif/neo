/* NEO — 시작 화면(물방울) · 회원 · 처음 설정(AI 고르기·로그인·로컬) · 설정의 AI 관리 */
(function(){
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const J=(u,o)=>fetch(u,Object.assign({headers:{'Content-Type':'application/json'}},o||{})).then(r=>r.json());
const P=(u,b)=>J(u,{method:'POST',body:JSON.stringify(b||{})});
const ls={get:(k,d)=>{try{return localStorage.getItem(k)??d}catch(e){return d}},set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
const COLORS={claude:'#D97757',codex:'#10A37F',gemini:'#4C8DF6',liner:'#1E6BFF',local:'#8E8E93'};
const ICON={claude:'C',codex:'G',gemini:'✦',liner:'L',local:'⌂'};
window.NEO_ME=null;
window.NEO_NAME=ls.get('neo_aname','Neo');

// 받침에 맞는 '예요/이에요'
window.yeyo=w=>{ w=String(w||''); const c=w.charCodeAt(w.length-1);
  if(c>=0xAC00&&c<=0xD7A3) return (c-0xAC00)%28?w+'이에요':w+'예요';
  return /[aeiouy]$/i.test(w)?w+'예요':w+'이에요'; };

/* ---------------- 시작 화면: NEO 글자가 구슬에 빨려 들어가고, 그 구슬이 메인 화면의 구슬 자리로 날아가 박힌다 ---------------- */
const RM=matchMedia('(prefers-reduced-motion: reduce)').matches;
function splash(){ const L=document.querySelector('#splash.ld'); if(L&&window.NEO_LOAD) return NEO_LOAD.ready().then(()=>L);
  return new Promise(res0=>{ let done=false; const res=v=>{ if(!done){ done=true; res0(v); } };
  const s=document.createElement('div'); s.id='splash';
  const letters=Array.from(NEO_NAME.toUpperCase()).map(ch=>`<span class="sp-l">${ch===' '?'&nbsp;':esc(ch)}</span>`).join('');
  s.innerHTML=`<div class="sp-bg"></div><div class="sp-orb"><div class="neo-orb"><i></i><b></b></div></div><div class="sp-word">${letters}</div>`;
  document.body.appendChild(s);
  setTimeout(()=>res(s),2600);              // 창이 가려져 애니메이션이 멈춰도 넘어간다
  if(RM){ s.querySelector('.sp-word').style.opacity=0; setTimeout(()=>res(s),150); return; }
  const orb=s.querySelector('.sp-orb'), core=orb.querySelector('.neo-orb'), ls=[...s.querySelectorAll('.sp-l')];
  // 1) 글자가 떠오른다
  ls.forEach((l,i)=>l.animate([{opacity:0,transform:'translateY(18px)',filter:'blur(8px)'},{opacity:1,transform:'none',filter:'blur(0)'}],
    {duration:520,delay:i*70,easing:'cubic-bezier(.2,.8,.2,1)',fill:'backwards'}));
  // 2) 가운데에 구슬이 맺힌다
  orb.animate([{transform:'scale(0)',opacity:0},{transform:'scale(1.12)',opacity:1,offset:.7},{transform:'scale(1)',opacity:1}],
    {duration:560,delay:520,easing:'cubic-bezier(.2,.8,.2,1)',fill:'backwards'});
  // 3) 글자가 하나씩 구슬 속으로 빨려 들어간다 (들어갈 때마다 구슬이 숨 쉬듯 커진다)
  setTimeout(()=>{ const ob=orb.getBoundingClientRect(), cx=ob.left+ob.width/2, cy=ob.top+ob.height/2; let left=ls.length;
    ls.forEach((l,i)=>{ const r=l.getBoundingClientRect(), dx=cx-(r.left+r.width/2), dy=cy-(r.top+r.height/2);
      const k=l.animate([{transform:'none',opacity:1,filter:'blur(0)'},
        {transform:`translate(${dx*.55}px,${dy*.55}px) scale(.6) rotate(${dx>0?14:-14}deg)`,opacity:.9,filter:'blur(1px)',offset:.55},
        {transform:`translate(${dx}px,${dy}px) scale(.04)`,opacity:0,filter:'blur(4px)'}],
        {duration:560,delay:i*95,easing:'cubic-bezier(.55,0,.85,.4)',fill:'forwards'});
      k.onfinish=()=>{ core.animate([{transform:'scale(1)',filter:'brightness(1)'},{transform:'scale(1.1)',filter:'brightness(1.45)'},{transform:'scale(1)',filter:'brightness(1)'}],{duration:300,easing:'ease-out'});
        if(--left===0) setTimeout(()=>res(s),220); }; }); }, 900);
}); }
/* 구슬을 target(메인 화면 또는 로그인 화면의 구슬) 자리로 날려 보내 박고, 시작 화면을 걷는다 */
function land(s,target){ if(!s||s._landed) return; s._landed=true;
  const bg=s.querySelector('.sp-bg'), o=s.querySelector('.sp-orb'), w=s.querySelector('.sp-word');
  if(w) w.style.opacity=0; s.querySelectorAll('.ld-ring,.ld-info').forEach(x=>x.style.opacity=0);
  const r=target&&target.getBoundingClientRect();
  if(RM||!o||!r||!r.width){ s.animate([{opacity:1},{opacity:0}],{duration:RM?120:320,fill:'forwards'}).onfinish=()=>s.remove(); return; }
  target.style.visibility='hidden';
  const b=o.getBoundingClientRect(), dx=r.left+r.width/2-(b.left+b.width/2), dy=r.top+r.height/2-(b.top+b.height/2), k=r.width/b.width;
  bg.animate([{opacity:1},{opacity:0}],{duration:620,delay:180,easing:'ease-out',fill:'forwards'});
  const T=(x,y,sx,sy)=>`translate(${x}px,${y}px) scale(${sx},${sy===undefined?sx:sy})`;
  const a=o.animate([{transform:T(0,0,1)},
    {transform:T(dx*.38,dy*.62-26,(1+k)/2*1.04),offset:.45},
    {transform:T(dx,dy,k*1.16,k*.84),offset:.8},
    {transform:T(dx,dy,k*.94,k*1.06),offset:.9},
    {transform:T(dx,dy,k)}],{duration:920,easing:'cubic-bezier(.6,0,.3,1)',fill:'forwards'});
  let fin=false; const end=()=>{ if(fin) return; fin=true; target.style.visibility=''; s.remove();
    target.animate([{boxShadow:'0 0 0 0 rgba(140,120,255,.55)'},{boxShadow:'0 0 0 22px rgba(140,120,255,0)'}],{duration:700,easing:'ease-out'}); };
  a.onfinish=end; setTimeout(end,1600); }

/* ---------------- 게이트 (로그인·처음 설정) ---------------- */
let gate=null;
function openGate(){ if(gate) return gate; gate=document.createElement('div'); gate.id='gate';
  gate.innerHTML='<div class="g-orb neo-orb"><i></i><b></b></div><div class="g-card"></div>'; document.body.appendChild(gate); return gate; }
function card(html){ const c=openGate().querySelector('.g-card'); c.innerHTML=html; c.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'none'}],{duration:280,easing:'ease-out'}); return c; }
function closeGate(){ if(!gate) return; const g=gate; gate=null; g.animate([{opacity:1},{opacity:0}],{duration:260}).onfinish=()=>g.remove(); }
function err(c,msg){ const e=c.querySelector('.g-err'); if(e){ e.textContent=msg||''; e.hidden=!msg; } }

/* ---- 로그인 · 회원가입 ---- */
function authView(tab, note){
  tab=tab||'login';
  const c=card(`
    <h2>${tab==='login'?'NEO에 로그인':'NEO 회원가입'}</h2>
    <p class="g-sub">${tab==='login'?'어느 컴퓨터에서든 같은 계정으로 로그인하면 대화와 설정을 이어서 쓸 수 있어요.':'이름은 NEO가 부를 때 써요.'}</p>
    ${note?`<div class="g-note">${note}</div>`:''}
    <div class="g-social">
      <button class="g-btn soc" data-p="google"><b class="g-g">G</b> Google로 계속</button>
      <button class="g-btn soc" data-p="naver"><b class="g-n">N</b> 네이버로 계속</button>
    </div>
    <div class="g-or"><span>또는 이메일로</span></div>
    <form class="g-form" autocomplete="on">
      ${tab==='signup'?'<input name="name" placeholder="이름 (불러드릴 이름)" autocomplete="name" required maxlength="40">':''}
      <input name="email" type="email" placeholder="이메일" autocomplete="email" required>
      <input name="password" type="password" placeholder="${tab==='signup'?'비밀번호 (8자 이상)':'비밀번호'}" autocomplete="${tab==='signup'?'new-password':'current-password'}" required minlength="${tab==='signup'?8:1}">
      <div class="g-err" hidden></div>
      <button class="g-btn pri" type="submit">${tab==='login'?'로그인':'가입하기'}</button>
    </form>
    <p class="g-alt">${tab==='login'?'처음이신가요? <a data-t="signup">회원가입</a>':'이미 회원이신가요? <a data-t="login">로그인</a>'}</p>
    <p class="g-alt small"><a data-t="offline">인터넷 없이 이 컴퓨터에서만 쓰기</a></p>`);
  c.querySelectorAll('[data-t]').forEach(a=>a.onclick=()=>{ if(a.dataset.t==='offline'){ ls.set('neo_offline','1'); J('/api/ai/status').then(st=>st&&!st.configured?wizard(0,st):finish()).catch(finish); } else authView(a.dataset.t); });
  c.querySelectorAll('.soc').forEach(b=>b.onclick=async()=>{ err(c,''); b.disabled=true;
    const r=await P('/api/auth/oauth',{provider:b.dataset.p}).catch(()=>({error:'NEO 서버에 연결하지 못했어요'}));
    b.disabled=false; if(r.error){ err(c,r.error); return; }
    waitLogin(c,b.dataset.p==='google'?'Google':'네이버'); });
  c.querySelector('form').onsubmit=async e=>{ e.preventDefault(); err(c,''); const f=new FormData(e.target); const btn=e.target.querySelector('button'); btn.disabled=true;
    const body=Object.fromEntries(f.entries());
    const r=await P('/api/auth/'+(tab==='login'?'login':'signup'),body).catch(()=>({error:'NEO 서버에 연결하지 못했어요'}));
    btn.disabled=false;
    if(r.error){ err(c,r.error); return; }
    if(r.confirm){ confirmView(body.email); return; }
    afterLogin(); };
}
function confirmView(email){
  const c=card(`<h2>메일함을 확인해 주세요</h2>
    <p class="g-sub"><b>${esc(email)}</b> 으로 인증 메일을 보냈어요. 메일의 링크를 누른 뒤 아래에서 로그인하면 돼요.</p>
    <div class="g-err" hidden></div>
    <button class="g-btn pri" data-a="login">인증했어요, 로그인하기</button>
    <button class="g-btn" data-a="resend">메일 다시 보내기</button>`);
  c.querySelector('[data-a=login]').onclick=()=>authView('login','인증을 마쳤다면 비밀번호로 로그인해 주세요.');
  c.querySelector('[data-a=resend]').onclick=async()=>{ const r=await P('/api/auth/resend',{email}); err(c,r.error||'다시 보냈어요'); };
}
function waitLogin(c,who){
  const box=document.createElement('div'); box.className='g-wait'; box.innerHTML=`<span class="g-spin"></span>${who} 로그인 창이 브라우저에 열렸어요. 로그인을 마치면 자동으로 넘어가요.`;
  c.querySelector('.g-social').after(box);
  let n=0; const t=setInterval(async()=>{ n++; const r=await J('/api/auth/me').catch(()=>({}));
    if(r.user){ clearInterval(t); afterLogin(); } else if(n>90){ clearInterval(t); box.textContent='시간이 지나 멈췄어요. 다시 눌러 주세요.'; } },2000);
}
async function afterLogin(){
  const r=await J('/api/auth/me').catch(()=>({}));
  NEO_ME=r.user||null;
  card(`<h2>${esc(NEO_ME?NEO_ME.name:'')}님, 반가워요</h2><p class="g-sub"><span class="g-spin"></span>다른 컴퓨터에서 쓰던 대화와 설정을 불러오는 중…</p>`);
  await P('/api/auth/sync').catch(()=>{});
  const st=await J('/api/ai/status').catch(()=>null);
  if(st && st.assistant_name){ NEO_NAME=st.assistant_name; ls.set('neo_aname',NEO_NAME); }
  if(st && !st.configured) return wizard(0,st);
  finish();
}

/* ---- 처음 설정 마법사 ---- */
let W={sel:new Set(), local:false, lead:'auto'};
async function wizard(step, st, opts){
  opts=opts||{};
  st=st||await J('/api/ai/status').catch(()=>null);
  if(!st){ finish(); return; }
  const steps=['이름','AI 고르기','계정 연결','메인 담당','로컬 AI'];
  const dots=`<div class="g-steps">${steps.map((s,i)=>`<i class="${i===step?'on':i<step?'done':''}" title="${s}"></i>`).join('')}</div>`;
  const nav=(back,next,nextLabel)=>`<div class="g-nav">${back?'<button class="g-btn" data-nav="back">이전</button>':'<span></span>'}<button class="g-btn pri" data-nav="next">${nextLabel||'다음'}</button></div>`;
  let c;
  if(step===0){
    const me=NEO_ME?esc(NEO_ME.name)+'님, ':'';
    c=card(`${dots}<h2>${me}저를 뭐라고 부를까요?</h2>
      <p class="g-sub">기본 이름은 Neo예요. 원하는 이름으로 바꿔 부를 수 있어요. 나중에 설정에서도 바꿀 수 있어요.</p>
      <input class="g-in" id="wName" value="${esc(st.assistant_name||'Neo')}" maxlength="20" placeholder="Neo">
      ${nav(false,true)}`);
    c.querySelector('[data-nav=next]').onclick=async()=>{ const v=c.querySelector('#wName').value.trim()||'Neo';
      await P('/api/ai/prefs',{assistant_name:v}); NEO_NAME=v; ls.set('neo_aname',v); wizard(1,null); };
    return;
  }
  if(step===1){
    if(!W.sel.size) (st.ais||[]).forEach(a=>W.sel.add(a));
    const cards=st.catalog.map(a=>{ const s=st.status[a.id]||{}; const on=W.sel.has(a.id);
      const chip=s.ready?`<em class="ok">연결됨 · ${esc(s.plan_label)}</em>`:s.installed&&a.kind==='cli'?'<em>로그인 필요</em>':a.kind==='api'?'<em>API 키 필요</em>':'<em>설치 필요</em>';
      return `<label class="g-ai ${on?'on':''}"><input type="checkbox" value="${a.id}" ${on?'checked':''}><i style="background:${COLORS[a.id]}">${ICON[a.id]}</i>
        <div><b>${esc(a.name)} <small>${esc(a.maker)}</small></b>${chip}<p>${esc(a.desc)}</p></div></label>`; }).join('');
    c=card(`${dots}<h2>함께 일할 AI를 골라 주세요</h2>
      <p class="g-sub">고른 AI는 <b>Nexus</b>에서 항상 모두 함께 일해요. 하나가 막혀도 다른 AI가 이어받아요. 각자 <b>본인 계정</b>으로 로그인하고, 요금제에 맞는 모델만 보여 드려요.</p>
      <div class="g-ais">${cards}
        <label class="g-ai ${W.local?'on':''}"><input type="checkbox" value="local" ${W.local?'checked':''}><i style="background:${COLORS.local}">${ICON.local}</i>
        <div><b>로컬 AI <small>이 컴퓨터에서</small></b><em>인터넷 없이</em><p>인터넷이 끊겨도 이 컴퓨터 안에서 돌아가는 AI예요. 모델을 내려받아야 해서 용량이 필요해요.</p></div></label>
      </div><div class="g-err" hidden></div>${nav(!opts.manage,true)}`);
    c.querySelectorAll('.g-ai input').forEach(i=>i.onchange=()=>{ i.closest('.g-ai').classList.toggle('on',i.checked);
      if(i.value==='local') W.local=i.checked; else i.checked?W.sel.add(i.value):W.sel.delete(i.value); });
    const back=c.querySelector('[data-nav=back]'); if(back) back.onclick=()=>wizard(0,st);
    c.querySelector('[data-nav=next]').onclick=async()=>{ if(!W.sel.size&&!W.local){ err(c,'하나 이상 골라 주세요'); return; }
      await P('/api/ai/choose',{ais:[...W.sel]}); wizard(2,null,opts); };
    return;
  }
  if(step===2){
    const background=st.os==='mac'||st.os==='windows', jobs=st.setup||{};
    const busy=j=>['installing','signing_in'].includes(j.phase);
    const rows=[...W.sel].map(id=>{ const a=st.catalog.find(x=>x.id===id); const s=st.status[id]||{};
      const models=(st.models[id]||[]).map(m=>m.name).slice(0,4).join(' · ');
      let act='';
      const job=jobs[id]||{};
      const showJob=(busy(job)||!s.ready)&&job.message;
      const checkedGemini=id==='gemini'&&background;
      if(a.kind==='api') act=`<div class="g-lact"><div class="g-lnr">${['claude','codex'].filter(w=>(st.status[w]||{}).installed).map(w=>`<button class="g-btn sm ${(s.login||{})[w]?'':'pri'}" data-llogin="${w}">${(s.login||{})[w]?'✓ ':''}${w==='claude'?'Claude':'GPT'}로 라이너 로그인</button>`).join('')}</div><div class="g-key"><input type="password" placeholder="${s.logged_in?'저장됨 (바꾸려면 입력)':'platform.liner.com 에서 만든 API 키'}" data-key="${id}" autocomplete="off"><button class="g-btn sm" data-save="${id}">저장</button></div><small>API 키는 선택 · 넣으면 Liner가 따로 답변도 해요</small></div>`;
      else if(busy(job)) act=`<button class="g-btn sm" disabled aria-busy="true">진행 중</button>`;
      else if(job.phase==='install_failed'||!s.installed) act=`<button class="g-btn sm" data-install="${id}">${background?'설치 후 로그인':'설치하기'}</button>`;
      else if(!s.logged_in) act=`<button class="g-btn sm pri" data-login="${id}">내 계정으로 로그인</button>`;
      else act=`<button class="g-btn sm" data-login="${id}">다른 계정으로</button>`;
      return `<div class="g-conn"><i style="background:${COLORS[id]}">${ICON[id]}</i><div class="g-cm"><b>${esc(a.name)}</b>
        <span class="${s.ready||s.login_any?'ok':''}">${a.kind==='api'?(s.login_any?'라이너 계정 로그인됨 · Claude·GPT가 라이너 논문 검색을 써요'+(s.ready?' · API 키도 있음':''):s.ready?'API 키로 연결됨':'라이너 계정으로 로그인하거나 API 키를 넣어 주세요'):s.ready?'연결됨 · '+esc(s.plan_label)+(s.plan==='google'?'':' 요금제'):s.installed?'아직 연결 안 됨':'설치 필요'}</span>
        ${showJob?`<p aria-live="polite">${esc(job.message)}</p>`:s.note?`<p class="warn">${esc(s.note)}</p>`:''}
        ${showJob&&job.help&&['login_needed','login_failed','install_failed','checking_login'].includes(job.phase)?`<a href="${esc(job.help)}" target="_blank" rel="noopener noreferrer">공식 안내</a>`:''}
        ${checkedGemini?`<p>Gemini를 팀원으로 쓸 때는 Google AI Studio 키를 사용해요. ${st.gemini_team_key?'키 설정을 찾았어요.':'NEO 실행 환경에 GEMINI_API_KEY를 설정해 주세요.'}</p>`:''}
        ${(checkedGemini&&st.gemini_team_key||['claude','codex'].includes(id)&&s.ready)?`<button class="g-btn sm" data-ai-test="${id}">한 문장 연결 시험</button> <span data-test-result="${id}" aria-live="polite"></span>`:''}
        ${s.ready&&models?`<p>쓸 수 있는 모델: ${esc(models)}</p>`:''}</div>${act}</div>`; }).join('');
    c=card(`${dots}<h2>각 AI에 본인 계정으로 로그인해 주세요</h2>
      <p class="g-sub">버튼을 누르면 각 회사의 공식 로그인 창이 열려요. NEO는 비밀번호를 보거나 저장하지 않아요. 로그인을 마치면 이 화면이 저절로 바뀌어요.</p>
      <div class="g-conns">${rows||'<p class="g-sub">고른 온라인 AI가 없어요.</p>'}</div>
      <p class="g-hint">무료 요금제도 쓸 수 있어요 — 그 요금제에서 허용하는 모델과 사고 수준만 보여 드려요. (Claude는 무료 요금제에서 Claude Code를 쓸 수 없어서 Pro 이상이 필요해요)</p>
      ${nav(true,true, [...W.sel].every(id=>(st.status[id]||{}).ready||(st.status[id]||{}).login_any)?'다음':'나중에 하고 다음')}`);
    const connect=async(b,action,who)=>{
      b.disabled=true;
      try{
        const r=await P('/api/ai/'+action,{who});
        if(r.error){ toast2(r.error); b.disabled=false; return; }
        if(r.setup){ wizard(2,{...st,setup:{...jobs,[who]:r.setup}},opts); return; }
        toast2('터미널 창에서 안내를 따라 주세요');
        poll();
      }catch(e){ b.disabled=false; toast2('요청을 완료하지 못했어요. 다시 시도해 주세요'); }
    };
    c.querySelectorAll('[data-login]').forEach(b=>b.onclick=()=>connect(b,'login',b.dataset.login));
    c.querySelectorAll('[data-install]').forEach(b=>b.onclick=()=>connect(b,'install',b.dataset.install));
    c.querySelectorAll('[data-ai-test]').forEach(probe=>probe.onclick=async()=>{
      const who=probe.dataset.aiTest, result=c.querySelector(`[data-test-result="${who}"]`);
      probe.disabled=true; result.textContent='한 문장으로 응답을 확인하는 중이에요…';
      try{
        const r=await P('/api/ai/team-test',{who});
        result.textContent=r.ok?(r.model?'응답 확인 · '+r.model:'응답 확인'):r.error;
      }catch(e){ result.textContent='시험 응답을 확인하지 못했어요.'; }
      finally{ probe.disabled=false; }
    });
    c.querySelectorAll('[data-llogin]').forEach(b=>b.onclick=async()=>{ const r=await P('/api/ai/liner-login',{who:b.dataset.llogin}); if(r.error) toast2(r.error); else toast2('터미널 안내대로 진행하면 브라우저에서 라이너 로그인 창이 열려요'); poll(); });
    c.querySelectorAll('[data-save]').forEach(b=>b.onclick=async()=>{ const inp=c.querySelector(`[data-key=${b.dataset.save}]`); await P('/api/ai/liner',{key:inp.value}); toast2('Liner API 키를 저장했어요'); wizard(2,await J('/api/ai/status?fresh=1'),opts); });
    c.querySelector('[data-nav=back]').onclick=()=>{ stopPoll(); wizard(1,null,opts); };
    c.querySelector('[data-nav=next]').onclick=()=>{ stopPoll(); wizard(3,null,opts); };
    if([...W.sel].some(id=>!(st.status[id]||{}).ready&&['installing','signing_in','login_needed','checking_login'].includes((jobs[id]||{}).phase))) poll();
    function poll(){
      stopPoll(); let n=0, pending=false;
      window.__wp=setInterval(async()=>{
        if(!gate||!c.isConnected||++n>225){ stopPoll(); return; }
        if(pending) return;
        pending=true;
        const s2=await J('/api/ai/status?fresh=1').catch(()=>null);
        pending=false;
        if(c.isConnected&&s2&&JSON.stringify([s2.status,s2.setup])!==JSON.stringify([st.status,st.setup])){
          stopPoll(); wizard(2,s2,opts);
        }
      },4000);
    }
    return;
  }
  if(step===3){
    const ready=[...W.sel].filter(id=>(st.status[id]||{}).ready && id!=='liner');
    const auto=st.lead_auto.code;
    const cur=(st.lead||{}).all||'auto';
    c=card(`${dots}<h2>작업을 이끌 메인 AI</h2>
      <p class="g-sub">PPT·보고서·논문·코딩 같은 작업은 <b>메인 AI</b>가 실제 파일을 만들고, 나머지 AI가 설계·자료 조사·교차 검토를 맡아 함께 완성해요. 검토에서 문제가 나오면 고치고 다시 검토해요 (최대 2번).</p>
      <div class="g-lead">
        <label class="${cur==='auto'?'on':''}"><input type="radio" name="lead" value="auto" ${cur==='auto'?'checked':''}><div><b>자동 (추천)</b><p>요금제와 작업 종류를 보고 골라요 · 지금은 ${esc((st.catalog.find(a=>a.id===auto)||{}).name||'-')}</p></div></label>
        ${ready.map(id=>`<label class="${cur===id?'on':''}"><input type="radio" name="lead" value="${id}" ${cur===id?'checked':''}><div><b>${esc(st.catalog.find(a=>a.id===id).name)}</b><p>${esc(st.status[id].plan_label)}${st.status[id].plan==='google'?'':' 요금제'}</p></div></label>`).join('')}
      </div>
      <p class="g-hint">Liner는 파일을 직접 만들 수 없어서 조사·검토 담당으로 참여해요.</p>
      ${nav(true,true, W.local||opts.manage?'다음':'시작하기')}`);
    c.querySelectorAll('.g-lead input').forEach(i=>i.onchange=()=>c.querySelectorAll('.g-lead label').forEach(l=>l.classList.toggle('on',l.contains(i)&&i.checked)));
    c.querySelector('[data-nav=back]').onclick=()=>wizard(2,null,opts);
    c.querySelector('[data-nav=next]').onclick=async()=>{ const v=c.querySelector('.g-lead input:checked').value;
      await P('/api/ai/lead',{task:'all',who:v==='auto'?null:v});
      if(W.local||opts.manage) wizard(4,null,opts); else done(); };
    return;
  }
  if(step===4){ return localView(dots, opts); }
}

async function localView(dots, opts){
  const c=card(`${dots||''}<h2>로컬 AI</h2><p class="g-sub"><span class="g-spin"></span>이 컴퓨터 사양을 확인하는 중…</p>`);
  const L=await J('/api/local/catalog').catch(()=>null); if(!L){ done(); return; }
  const hw=L.hardware;
  const role={core:'Core · 일상 대화',coder:'Coder · 코딩',deep:'Deep · 깊은 추론',vision:'Vision · 사진 이해'};
  const lm=L.local_models||{};
  const list=L.models.map(m=>{ const have=L.installed.includes(m.id); const pl=L.pulls[m.id];
    const st=have?'<em class="ok">설치됨</em>':pl&&pl.state==='pulling'?`<em>${pl.pct}% 내려받는 중</em>`:pl&&pl.state==='error'?`<em class="warn">${esc(pl.status)}</em>`:
      `<button class="g-btn sm" data-pull="${m.id}" ${m.fits&&L.ollama?'':'disabled'}>내려받기 · ${m.size_gb}GB</button>`;
    return `<div class="g-lm ${m.fits?'':'dim'}"><div><b>${esc(m.name)}</b><p>${esc(m.use)} · 램 ${m.ram}GB 이상${m.fits?'':' — 이 컴퓨터엔 무거워요'}</p></div>${st}</div>`; }).join('');
  const c2=card(`${dots||''}<h2>로컬 AI (인터넷 없이)</h2>
    <p class="g-sub">로컬 AI는 이 컴퓨터 안에서만 돌아가서 인터넷이 끊겨도 쓸 수 있고, 대화가 밖으로 나가지 않아요. 대신 온라인 AI보다 느리고 덜 똑똑해요. 인터넷이 끊기면 하던 작업을 로컬 AI가 자동으로 이어받아요.</p>
    <div class="g-hw">이 컴퓨터: ${esc(hw.os)} ${esc(hw.cpu)} · 램 ${hw.ram_gb}GB · 남은 공간 ${hw.disk_free_gb}GB${hw.apple_silicon?' · Apple 실리콘(빠름)':''}</div>
    ${L.ollama?'':`<div class="g-note">로컬 AI를 돌리는 프로그램(Ollama)이 ${L.ollama_installed?'꺼져 있어요. Ollama 앱을 실행해 주세요.':'아직 없어요.'} ${L.ollama_installed?'':'<button class="g-btn sm" data-ollama>Ollama 설치</button>'}</div>`}
    <div class="g-auto"><button class="g-btn pri" data-auto>연결한 AI에게 맡기기</button><span>사양을 보고 엔진별 모델을 골라 설정해 줘요</span></div>
    <div class="g-pick">${Object.keys(role).map(k=>`<span><small>${role[k]}</small>${esc(lm[k]||'—')}</span>`).join('')}</div>
    <div class="g-reason" hidden></div>
    <div class="g-lms">${list}</div>
    <div class="g-nav"><button class="g-btn" data-nav="back">이전</button><button class="g-btn pri" data-nav="next">${opts&&opts.manage?'완료':'시작하기'}</button></div>`);
  const ol=c2.querySelector('[data-ollama]'); if(ol) ol.onclick=async()=>{ await P('/api/local/install-ollama'); toast2('터미널 창에서 설치가 진행돼요'); };
  c2.querySelector('[data-auto]').onclick=async e=>{ e.target.disabled=true; e.target.textContent='고르는 중…';
    const r=await P('/api/local/auto').catch(()=>({}));
    const rs=c2.querySelector('.g-reason'); rs.hidden=false; rs.textContent=r.reason||'설정했어요';
    c2.querySelector('.g-pick').innerHTML=Object.keys(role).map(k=>`<span><small>${role[k]}</small>${esc((r.local_models||{})[k]||'—')}</span>`).join('');
    const need=[...new Set(Object.values(r.local_models||{}).filter(Boolean))].filter(id=>!L.installed.includes(id));
    if(need.length && L.ollama){ for(const id of need) await P('/api/local/pull',{model:id}); toast2(need.length+'개 모델을 내려받기 시작했어요'); }
    setTimeout(()=>localView(dots,opts),1500); };
  c2.querySelectorAll('[data-pull]').forEach(b=>b.onclick=async()=>{ await P('/api/local/pull',{model:b.dataset.pull}); localView(dots,opts); });
  c2.querySelector('[data-nav=back]').onclick=()=>wizard(3,null,opts);
  c2.querySelector('[data-nav=next]').onclick=done;
  if(Object.values(L.pulls).some(p=>p.state==='pulling')) setTimeout(()=>{ if(gate) localView(dots,opts); },3000);
}

function stopPoll(){ if(window.__wp){ clearInterval(window.__wp); window.__wp=null; } }
function toast2(m){ if(window.toast) window.toast(m); }
function done(){ stopPoll(); finish(); }
function finish(){ closeGate(); applyNames(); if(window.loadConvs) window.loadConvs(); setTimeout(whatsNew,500); setTimeout(modelNews,2500); if(window.netCheck) window.netCheck(); if(window.render) try{ window.render(); }catch(e){} }

function applyNames(){ const wm=document.querySelector('.wordmark'); if(wm) wm.textContent=NEO_NAME.toUpperCase(); document.title=NEO_NAME; }
window.NEO_applyNames=applyNames;

/* ---------------- 설정: 계정 · AI 관리 ---------------- */
async function settingsBlock(){
  const panel=$('#setSheet .panel'); if(!panel) return;
  let box=$('#acctBox'); if(!box){ box=document.createElement('div'); box.id='acctBox'; panel.querySelector('h3').after(box); }
  const placeTop=()=>{ const top=$('#acctTop'); if(top&&box.firstElementChild){ top.innerHTML=''; top.appendChild(box.firstElementChild); } };
  const [me,st]=await Promise.all([J('/api/auth/me').catch(()=>({})),J('/api/ai/status').catch(()=>null)]);
  NEO_ME=me.user||null; setAdmin(me);
  const leadCur=(st&&st.lead&&st.lead.all)||'auto', subCur=(st&&st.lead&&st.lead.sub)||'';
  box.innerHTML=`
    <div class="opt"><span>계정<br><small class="sub2">${NEO_ME?esc(NEO_ME.name)+' · '+esc(NEO_ME.email||NEO_ME.provider):'로그인 안 함 (이 컴퓨터에서만)'}</small></span>
      <span style="display:flex;gap:4px">${NEO_ME?'<button class="pbtn" id="acSync">지금 동기화</button><button class="pbtn" id="acOut">로그아웃</button>':'<button class="pbtn pri" id="acIn">로그인</button>'}</span></div>
    ${NEO_ME?`<div class="opt"><span>내 이름<br><small class="sub2">${esc(NEO_NAME)}가 이 이름으로 불러요</small></span><input id="acName" class="sinput" value="${esc(NEO_ME.name)}" maxlength="40"></div>`:''}
    <div class="opt"><span>AI 이름<br><small class="sub2">기본은 Neo · 원하는 이름으로 불러요</small></span><input id="acAName" class="sinput" value="${esc(NEO_NAME)}" maxlength="20"></div>
    <div class="opt"><span>함께 일하는 AI<br><small class="sub2">${st?st.ais.map(a=>esc((st.catalog.find(x=>x.id===a)||{}).name||a)+((st.status[a]||{}).ready?'':' (연결 필요)')).join(' · ')||'없음':''}</small></span><button class="pbtn" id="acManage">추가·삭제·로그인…</button></div>
    <div class="opt"><span>메인 담당 AI<br><small class="sub2">PPT·보고서·논문·코딩에서 파일을 만드는 AI</small></span><select id="acLead" class="msel" style="width:150px"><option value="auto">자동 (${st?esc((st.catalog.find(a=>a.id===st.lead_auto.code)||{}).name||''):''})</option>${st?st.ais.filter(a=>a!=='liner'&&(st.status[a]||{}).ready).map(a=>`<option value="${a}" ${leadCur===a?'selected':''}>${esc(st.catalog.find(x=>x.id===a).name)}</option>`).join(''):''}</select></div>
    <div class="opt"><span>백업 AI<br><small class="sub2" id="acSubNote">${subNote(st)}</small></span><select id="acSub" class="msel" style="width:150px" ${leadCur==='auto'?'disabled':''}><option value="">없음</option>${st?st.ais.filter(a=>a!=='liner'&&(st.status[a]||{}).ready).map(a=>`<option value="${a}" ${subCur===a?'selected':''} ${leadCur===a?'disabled':''}>${esc(st.catalog.find(x=>x.id===a).name)}</option>`).join(''):''}</select></div>
    <div class="opt"><span>Nexus Eco<br><small class="sub2">끄면 Full: 모든 AI가 한꺼번에 일해요 · 켜면 역할을 나눠 크레딧을 아껴요</small></span><input type="checkbox" id="acEco" class="sw" ${st&&st.eco?'checked':''}></div>
    <div class="opt"><span>할루시네이션 억제<br><small class="sub2">AI들이 서로의 답에서 사실·숫자·출처를 교차 검증하고 틀린 내용을 고쳐요 (조금 느려져요)</small></span><input type="checkbox" id="acFact" class="sw" ${!st||st.fact_check!==false?'checked':''}></div>
    <div class="opt"><span>에이전트가 브라우저도 다루기<br><small class="sub2">Claude·GPT가 NEO 전용 브라우저 창을 직접 열어 클릭·입력·확인해요 (Chrome·Edge 필요 · 결제·전송은 안 함)</small></span><input type="checkbox" id="acBrowser" class="sw" ${st&&st.agent_browser?'checked':''}></div>
    <div class="opt"><span>로컬 AI<br><small class="sub2">인터넷 없이 쓰는 모델 내려받기·자동 설정</small></span><button class="pbtn" id="acLocal">설정…</button></div>`;
  placeTop();   // 계정 줄은 설정 첫 화면에, 나머지(AI 팀)는 'AI 팀 · 이름' 안에
  const on=(id,ev,fn)=>{ const e=$('#'+id); if(e) e[ev]=fn; };
  on('acIn','onclick',()=>{ $('#setSheet').classList.remove('show'); openGate(); authView('login'); });
  on('acOut','onclick',async()=>{ await P('/api/auth/logout'); toast2('로그아웃했어요'); settingsBlock(); });
  on('acSync','onclick',async()=>{ const r=await P('/api/auth/sync'); toast2(r.error||`동기화했어요 · 받음 ${r.down} · 보냄 ${r.up}`); if(window.loadConvs) window.loadConvs(); });
  on('acName','onchange',async e=>{ await P('/api/auth/name',{name:e.target.value}); toast2('이름을 바꿨어요'); });
  on('acAName','onchange',async e=>{ const v=e.target.value.trim()||'Neo'; await P('/api/ai/prefs',{assistant_name:v}); NEO_NAME=v; ls.set('neo_aname',v); applyNames(); toast2('이제 '+yeyo(v).replace(/(예요|이에요)$/,'')+'(이)라고 불러요'); if(window.render) try{window.render()}catch(e){} });
  on('acManage','onclick',async()=>{ $('#setSheet').classList.remove('show'); const s=await J('/api/ai/status'); W.sel=new Set(s.ais); wizard(1,s,{manage:true}); });
  on('acLead','onchange',async e=>{ const v=e.target.value; await P('/api/ai/lead',{task:'all',who:v==='auto'?null:v});
    if(v===subCur) await P('/api/ai/lead',{task:'sub',who:null});
    toast2('메인 담당을 바꿨어요'); if(window.refreshCSet) refreshCSet(); settingsBlock(); });
  on('acSub','onchange',async e=>{ const v=e.target.value; await P('/api/ai/lead',{task:'sub',who:v||null});
    toast2(v?'메인 AI 한도가 다 되면 '+(st.catalog.find(x=>x.id===v)||{}).name+'가 대신 맡아요':'백업 AI를 껐어요'); if(window.refreshCSet) refreshCSet(); settingsBlock(); });
  on('acEco','onchange',async e=>{ await P('/api/ai/prefs',{eco:e.target.checked}); toast2(e.target.checked?'Eco: 역할을 나눠 크레딧을 아껴요':'Full: 모든 AI가 한꺼번에 일해요'); if(window.refreshCSet) try{ refreshCSet(); }catch(_){} });
  on('acFact','onchange',async e=>{ if(!e.target.checked && !confirm('끄면 AI끼리 사실 검증을 하지 않아 답이 빨라지지만, 틀린 내용이 섞일 수 있어요. 끌까요?')){ e.target.checked=true; return; } await P('/api/ai/prefs',{fact_check:e.target.checked}); toast2(e.target.checked?'할루시네이션 억제 켬':'할루시네이션 억제 끔'); });
  on('acBrowser','onchange',async e=>{ await P('/api/ai/prefs',{agent_browser:e.target.checked}); toast2(e.target.checked?'브라우저 작업 켬':'브라우저 작업 끔'); });
  on('acLocal','onclick',()=>{ $('#setSheet').classList.remove('show'); openGate(); localView('',{manage:true}); });
  // 고르지 않은 AI의 모델 줄은 숨긴다
  if(st) ['claude','codex','gemini','liner'].forEach(k=>{ const r=document.querySelector('#mdl_'+k); if(r) r.closest('.opt').style.display=st.ais.includes(k)?'':'none'; });
}
function subNote(st){
  if(!st) return '';
  const ms=st.main_state||{}, nm=id=>esc((st.catalog.find(x=>x.id===id)||{}).name||id);
  if((st.lead||{}).all===undefined||!(st.lead||{}).all) return '메인 담당 AI를 먼저 하나 고르면 쓸 수 있어요';
  if(ms.swapped){ const t=ms.back_at?new Date(ms.back_at*1000).toLocaleString('ko-KR',{...(ms.back_at*1000-Date.now()>432e5?{month:'long',day:'numeric'}:{}),hour:'2-digit',minute:'2-digit'}):'';
    return `<b style="color:var(--accent)">지금 ${nm(ms.sub)}가 메인을 맡는 중</b> · ${nm(ms.main)} 한도가 ${t?t+'쯤 ':''}풀리면 자동으로 돌아와요`; }
  return '메인 AI의 사용량 한도가 다 되면 자동으로 메인을 맡고, 한도가 풀리면 다시 메인 AI로 돌아가요';
}
window.NEO_settingsBlock=settingsBlock;
window.NEO_feedback=t=>feedbackView(t);
window.NEO_openLogin=()=>{ openGate(); authView('login'); };


/* ---------------- 관리자(소유자) 표시 ---------------- */
let ADMIN={admin:false,db:false,dev:false};
function setAdmin(me){ if(!me) return; ADMIN={admin:!!me.admin,db:!!me.db_admin,dev:!!me.dev}; document.body.classList.toggle('is-admin',ADMIN.admin); }

/* ---------------- 공용 모달 ---------------- */
function modal(html,cls){ const m=document.createElement('div'); m.className='nm-back'; m.innerHTML=`<div class="nm ${cls||''}">${html}</div>`;
  document.body.appendChild(m); m.animate([{opacity:0},{opacity:1}],{duration:200});
  m.querySelector('.nm').animate([{transform:'translateY(14px) scale(.98)',opacity:0},{transform:'none',opacity:1}],{duration:320,easing:'cubic-bezier(.2,.8,.2,1)'});
  const close=()=>{ m.animate([{opacity:1},{opacity:0}],{duration:160}).onfinish=()=>m.remove(); };
  m.addEventListener('click',e=>{ if(e.target===m) close(); }); m.querySelectorAll('[data-close]').forEach(b=>b.onclick=close);
  return {el:m.querySelector('.nm'),close}; }
const when=t=>{ const d=new Date(t); return isNaN(d)?'':d.toLocaleDateString('ko-KR',{month:'short',day:'numeric'})+' '+d.toLocaleTimeString('ko-KR',{hour:'2-digit',minute:'2-digit'}); };
const STATUS={new:['새 제보','#8E8E93'],working:['고치는 중','#FF9F0A'],proposed:['수정안 준비됨','#5E5CE6'],applied:['반영됨','#30D158'],rejected:['보류','#FF453A']};
const pill=st=>{ const [t,c]=STATUS[st]||STATUS.new; return `<span class="fb-pill" style="--c:${c}">${t}</span>`; };

/* ---------------- 새 버전 준비됨 → 버튼 하나로 바로 적용 (다시 설치할 필요 없음) ---------------- */
function updateBar(ver){ if(document.getElementById('updBar')) return;
  const b=document.createElement('div'); b.id='updBar';
  b.innerHTML=`<span class="ub-dot"></span><span>새 버전 <b>${esc(ver)}</b> 준비됨</span><button class="ub-go">지금 적용</button><button class="ub-x" title="나중에">✕</button>`;
  document.body.appendChild(b);
  b.querySelector('.ub-x').onclick=()=>b.remove();
  b.querySelector('.ub-go').onclick=async()=>{ b.querySelector('.ub-go').disabled=true; b.querySelector('span:nth-child(2)').textContent='업데이트 적용 중… 잠시만요';
    const r=await P('/api/update/restart').catch(()=>({ok:false}));
    if(!r.ok){ toast2(r.error||'적용하지 못했어요 · 앱을 다시 켜 주세요'); b.remove(); return; }
    for(let i=0;i<80;i++){ await new Promise(z=>setTimeout(z,500));
      const v=await J('/api/version').catch(()=>null); if(v&&v.version===r.version){ location.reload(); return; } }
    toast2('앱을 다시 켜 주세요'); }; }
async function updPoll(){ const r=await J('/api/update/state').catch(()=>null); if(!r) return null;
  const s=r.state||{}, h=document.getElementById('verHint');
  if(h) h.textContent='지금 v'+r.version+(s.checking?' · 확인 중…':s.ready&&s.ready!==r.version?' · 새 버전 v'+s.ready+' 준비됨':s.need_installer?' · 새 설치 파일 필요':s.error?' · 확인 실패: '+s.error:s.latest?(' · 최신이에요'):'');
  if(s.ready&&s.ready!==r.version) updateBar(s.ready);
  return r; }
// 켜자마자 서버가 새 버전을 확인·다운로드 → 처음 몇 분은 자주, 그 뒤엔 10분마다 확인
[8,20,45,90,180,300].forEach(t=>setTimeout(updPoll,t*1000)); setInterval(updPoll,10*60e3);
(function hookUpd(){ const b=document.getElementById('updChk'); if(!b) return setTimeout(hookUpd,1000); updPoll();
  b.onclick=async()=>{ b.disabled=true; b.textContent='확인 중…'; await P('/api/update/check').catch(()=>null);
    let r=null; for(let i=0;i<120;i++){ await new Promise(z=>setTimeout(z,1000)); r=await updPoll(); if(r&&!(r.state||{}).checking&&i>1) break; }
    b.disabled=false; b.textContent='업데이트 확인';
    const s=(r||{}).state||{}; toast2(s.ready&&s.ready!==r.version?'새 버전이 준비됐어요 · 아래 [지금 적용]을 눌러 주세요':s.error?'확인 실패: '+s.error:!s.latest&&!(r||{}).auto?'개발용 사본이라 자동 업데이트를 쓰지 않아요':'이미 최신 버전이에요'); }; })();
(()=>{ const st=document.createElement('style'); st.textContent=`#updBar{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:8000;display:flex;align-items:center;gap:10px;padding:8px 8px 8px 14px;border-radius:14px;background:var(--card,#2c2c2e);color:var(--text);box-shadow:0 10px 30px rgba(0,0,0,.3);font-size:13px;border:.5px solid var(--line,rgba(127,127,127,.25))}
#updBar .ub-dot{width:8px;height:8px;border-radius:50%;background:#30D158}
#updBar .ub-go{height:30px;padding:0 14px;border-radius:9px;border:0;background:linear-gradient(135deg,#5E5CE6,#BF5AF2);color:#fff;font-weight:600;cursor:pointer}
#updBar .ub-x{width:28px;height:28px;border:0;border-radius:8px;background:transparent;color:var(--sub);cursor:pointer}`; document.head.appendChild(st); })();

/* ---------------- 업데이트 내용 (업데이트 후 처음 켰을 때 한 번) ---------------- */
async function whatsNew(){
  const r=await J('/api/update/info').catch(()=>null); if(!r) return;
  if(r.state&&r.state.ready&&r.state.ready!==r.version) updateBar(r.state.ready);
  else if(r.state&&r.state.need_installer) toast2('큰 업데이트가 있어요 · 새 설치 파일로 설치해 주세요');
  const w=r.whatsnew; if(!w||!(w.notes||[]).length) return;
  const ico=t=>/^(새|추가|신규)/.test(t)?['✨','new']:/^(고침|수정|버그)/.test(t)||/고쳤|오류|해결/.test(t)?['🔧','fix']:/생겼|추가/.test(t)?['✨','new']:['⚡','better'];
  const {el}=modal(`
    <div class="neo-orb wn-orb"><i></i><b></b></div>
    <div class="wn-ver">v${esc(w.version||r.version)}</div>
    <h2 class="wn-h">${esc(NEO_NAME)}가 새로워졌어요</h2>
    <ul class="wn-list">${w.notes.map((n,i)=>{ const [e,k]=ico(n); return `<li class="wn-${k}" style="animation-delay:${120+i*70}ms"><b>${e}</b><span>${esc(n)}</span></li>`; }).join('')}</ul>
    <button class="g-btn pri wn-ok" data-close>좋아요</button>`,'wn');
}
window.NEO_whatsNew=whatsNew;

/* ---------------- 새 모델 알림 (요금제에서 쓸 수 있는 것만) ---------------- */
async function modelNews(){
  const r=await J('/api/ai/news').catch(()=>null); const ns=r&&r.news||[]; if(!ns.length||document.querySelector('.nm-back')) return;
  const {el,close}=modal(`
    <div class="neo-orb wn-orb"><i></i><b></b></div>
    <div class="wn-ver">새 모델</div>
    <h2 class="wn-h">새 AI 모델이 나왔어요</h2>
    <ul class="wn-list">${ns.map((n,i)=>`<li class="wn-new" style="animation-delay:${120+i*70}ms"><b>✨</b><span><strong>${esc(n.ai)} · ${esc(n.name)}</strong><br><small>${n.switched?'지금 쓰던 모델보다 새 버전이라 자동으로 바꿨어요':'Nexus 메뉴나 설정에서 고를 수 있어요'} · 내 요금제에서 사용 가능</small></span></li>`).join('')}</ul>
    <button class="g-btn pri wn-ok">확인</button>`,'wn');
  el.querySelector('.wn-ok').onclick=()=>close();
  P('/api/ai/news/seen'); if(window.refreshCSet) try{ refreshCSet(); }catch(_){}
}
setInterval(modelNews,20*60*1000);

/* ---------------- 버그·개선 제보 탭 ---------------- */
async function feedbackView(tab){
  const m=modal(`<div class="fb-head"><h2>버그·개선 제보</h2><button class="fb-x" data-close>✕</button></div><div class="fb-tabs"></div><div class="fb-body"><p class="g-sub"><span class="g-spin"></span>불러오는 중…</p></div>`,'fb');
  const el=m.el, body=el.querySelector('.fb-body');
  const r=await J('/api/feedback').catch(e=>({items:[],error:String(e)}));
  const items=r.items||[]; const isAdmin=!!r.admin;
  tab=tab||(isAdmin?'inbox':'write');
  const tabs=[['write','제보하기'],['mine','내 제보']].concat(isAdmin?[['inbox',`받은 제보 ${items.filter(i=>i.status==='new').length||''}`],['ship','반영·업데이트']]:[]);
  el.querySelector('.fb-tabs').innerHTML=tabs.map(([k,t])=>`<button data-t="${k}" class="${k===tab?'on':''}">${t}</button>`).join('');
  el.querySelectorAll('.fb-tabs button').forEach(b=>b.onclick=()=>{ el.querySelectorAll('.fb-tabs button').forEach(x=>x.classList.toggle('on',x===b)); show(b.dataset.t); });
  const mine=items.filter(i=>NEO_ME&&i.user_id===NEO_ME.id);
  function card(i,admin){ const c=i.context||{};
    return `<div class="fb-item" data-id="${i.id}">
      <div class="fb-top"><span class="fb-kind ${i.kind}">${i.kind==='bug'?'버그':'개선'}</span><b>${esc(i.title)}</b>${pill(i.status)}</div>
      ${i.body?`<p>${esc(i.body)}</p>`:''}
      <div class="fb-meta">${when(i.created_at)} · v${esc(c.version||'?')} · ${esc((c.os||'').split('-')[0])}${i.version_fixed?` · <b>v${esc(i.version_fixed)}에 반영</b>`:''}</div>
      ${i.admin_note&&!admin?`<div class="fb-note">💬 ${esc(i.admin_note)}</div>`:''}
      ${admin?`${(c.errors||[]).length?`<details><summary>최근 오류 ${c.errors.length}개</summary><pre>${esc(c.errors.join('\n'))}</pre></details>`:''}
        <div class="fb-act">
          ${ADMIN.dev?'<button class="g-btn sm pri" data-a="fix">AI로 수정안 만들기</button>':''}
          <select data-a="status">${Object.keys(STATUS).map(k=>`<option value="${k}" ${k===i.status?'selected':''}>${STATUS[k][0]}</option>`).join('')}</select>
          <input data-a="note" placeholder="제보한 사람에게 남길 말" value="${esc(i.admin_note||'')}">
        </div>`:''}
    </div>`; }
  function show(t){
    if(t==='write'){
      body.innerHTML=!NEO_ME?`<div class="g-note">제보는 로그인한 뒤에 보낼 수 있어요. 설정 → 계정에서 로그인해 주세요.</div>`:`
        <div class="seg fb-seg"><button data-k="bug" class="on">🐞 버그</button><button data-k="idea">💡 사용성 개선</button></div>
        <input class="sinput fb-in" id="fbTitle" maxlength="200" placeholder="한 줄로 (예: PPT 만들 때 한글이 깨져요)">
        <textarea class="sinput fb-in" id="fbBody" rows="6" maxlength="8000" placeholder="어떤 상황에서, 무엇을 했더니, 어떻게 됐는지 적어 주세요. 바라는 점도 좋아요."></textarea>
        <label class="fb-chk"><input type="checkbox" id="fbLogs" checked> 앱 버전·운영체제·최근 오류 기록을 함께 보내기 <small>(대화 내용·파일은 보내지 않아요)</small></label>
        <div class="g-err" hidden></div>
        <button class="g-btn pri" id="fbSend">보내기</button>`;
      let k='bug'; body.querySelectorAll('.fb-seg button').forEach(b=>b.onclick=()=>{ k=b.dataset.k; body.querySelectorAll('.fb-seg button').forEach(x=>x.classList.toggle('on',x===b)); });
      const sb=body.querySelector('#fbSend'); if(sb) sb.onclick=async()=>{ sb.disabled=true;
        const r=await P('/api/feedback',{kind:k,title:$('#fbTitle').value,body:$('#fbBody').value,logs:$('#fbLogs').checked}).catch(e=>({error:String(e)}));
        sb.disabled=false; if(!r.ok){ err(body,r.error); return; } toast2('고마워요! 제보를 보냈어요'); m.close(); };
    } else if(t==='mine'){
      body.innerHTML=mine.length?mine.map(i=>card(i,false)).join(''):'<p class="g-sub">아직 보낸 제보가 없어요.</p>';
    } else if(t==='inbox'){
      const list=items.filter(i=>i.status!=='applied');
      body.innerHTML=(r.error?`<div class="g-note">${esc(r.error)}</div>`:'')+(list.length?list.map(i=>card(i,true)).join(''):'<p class="g-sub">처리할 제보가 없어요. 🎉</p>');
      body.querySelectorAll('.fb-item').forEach(row=>{ const id=+row.dataset.id, it=items.find(x=>x.id===id);
        const up=async f=>{ const r=await P('/api/feedback/update',Object.assign({id},f)); if(!r.ok) toast2(r.error); else { Object.assign(it,f); toast2('저장했어요'); } };
        const s=row.querySelector('[data-a=status]'); if(s) s.onchange=()=>up({status:s.value});
        const n=row.querySelector('[data-a=note]'); if(n) n.onchange=()=>up({admin_note:n.value});
        const fx=row.querySelector('[data-a=fix]'); if(fx) fx.onclick=async()=>{
          if(!confirm('Nexus가 NEO 원본 폴더에서 이 제보를 고칩니다.\n바뀐 내용은 대화의 변경 내역에서 확인하고, 마음에 안 들면 되돌릴 수 있어요.\n시작할까요?')) return;
          const r=await P('/api/feedback/fix',{item:it}); if(!r.ok){ toast2(r.error); return; }
          m.close(); window.NEO_startTask&&window.NEO_startTask(r.prompt,r.folder,'code');
          toast2('수정안을 만드는 중 · 끝나면 변경 내역을 보고 제보 탭에서 \'수정안 준비됨\'으로 바꿔 주세요'); };
      });
    } else if(t==='ship'){
      const ready=items.filter(i=>i.status==='proposed'||i.status==='working');
      body.innerHTML=`
        <p class="g-sub">고친 내용을 확인했으면 반영하세요. 새 버전이 GitHub에 올라가고 자동 빌드가 끝나면(약 10분) 모든 사용자의 앱이 스스로 업데이트돼요.</p>
        ${ready.length?`<div class="fb-pick">${ready.map(i=>`<label><input type="checkbox" value="${i.id}" ${i.status==='proposed'?'checked':''}> ${pill(i.status)} ${esc(i.title)}</label>`).join('')}</div>`:'<div class="g-note">수정안이 준비된 제보가 없어도, 직접 고친 내용을 적어 반영할 수 있어요.</div>'}
        <label class="fb-lbl">업데이트 내용 (한 줄에 하나 · 사용자에게 그대로 보여요)</label>
        <textarea class="sinput fb-in" id="shipNotes" rows="5">${ready.filter(i=>i.status==='proposed').map(i=>(i.kind==='bug'?'고침: ':'개선: ')+i.title).join('\n')}</textarea>
        <div class="fb-row"><span>버전</span><select id="shipKind"><option value="patch">작은 수정 (x.x.+1)</option><option value="minor">기능 추가 (x.+1.0)</option><option value="major">큰 변화 (+1.0.0)</option></select></div>
        <div class="g-err" hidden></div>
        <button class="g-btn pri" id="shipGo" ${ADMIN.dev?'':'disabled'}>반영하고 모두에게 업데이트</button>
        ${ADMIN.dev?'':'<p class="g-sub">반영은 소유자 맥의 개발 원본 NEO에서만 할 수 있어요.</p>'}
        <pre class="fb-log" hidden></pre>`;
      const go=body.querySelector('#shipGo'); go.onclick=async()=>{
        const notes=$('#shipNotes').value.split('\n').map(x=>x.trim()).filter(Boolean);
        const ids=[...body.querySelectorAll('.fb-pick input:checked')].map(x=>+x.value);
        if(!notes.length){ err(body,'업데이트 내용을 한 줄 이상 적어 주세요'); return; }
        if(!confirm(`새 버전을 공개 GitHub 저장소에 올려 모든 사용자에게 배포할까요?\n\n${notes.map(n=>'· '+n).join('\n')}`)) return;
        go.disabled=true; go.textContent='올리는 중…'; err(body,'');
        const r=await P('/api/release/apply',{notes,ids,kind:$('#shipKind').value}).catch(e=>({error:String(e)}));
        go.disabled=false; go.textContent='반영하고 모두에게 업데이트';
        if(!r.ok){ err(body,r.error); return; }
        const lg=body.querySelector('.fb-log'); lg.hidden=false; lg.textContent=`✓ v${r.version} 배포 시작\n`+(r.log||[]).join('\n');
        toast2(`v${r.version} 배포를 시작했어요`); ready.filter(i=>ids.includes(i.id)).forEach(i=>i.status='applied'); };
    }
  }
  show(tab);
}
window.NEO_feedback=feedbackView;

/* ---------------- 스타일 ---------------- */
(function(){ const st=document.createElement('style'); st.textContent=`
body:not(.is-admin) .admin-only{display:none!important}
.nm-back{position:fixed;inset:0;z-index:9000;background:rgba(10,10,20,.34);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);display:grid;place-items:center;padding:16px}
.nm{width:min(560px,100%);max-height:86vh;overflow:auto;background:var(--bg,#fff);color:var(--text,#111);border-radius:22px;box-shadow:0 30px 80px rgba(0,0,0,.28);padding:22px 24px}
.fb-head{display:flex;align-items:center;justify-content:space-between}.fb-head h2{margin:0;font-size:20px}
.fb-x{border:0;background:var(--fill2,rgba(0,0,0,.06));width:30px;height:30px;border-radius:50%;cursor:pointer;color:inherit}
.fb-tabs{display:flex;gap:6px;margin:14px 0 12px;flex-wrap:wrap}.fb-tabs button{border:0;background:var(--fill2,rgba(0,0,0,.05));color:inherit;padding:7px 12px;border-radius:999px;cursor:pointer;font-size:13px}
.fb-tabs button.on{background:#5E5CE6;color:#fff}
.fb-in{width:100%;box-sizing:border-box;margin:8px 0;padding:10px 12px;border-radius:12px;font:inherit;font-size:14px;resize:vertical}
.fb-seg{display:flex;gap:6px}.fb-seg button{flex:1;padding:9px;border-radius:12px;border:.5px solid var(--line,rgba(0,0,0,.15));background:transparent;color:inherit;cursor:pointer}
.fb-seg button.on{border-color:#5E5CE6;background:rgba(94,92,230,.1);font-weight:600}
.fb-chk{display:block;font-size:13px;margin:4px 0 12px;color:var(--text2,#666)}
.fb-item{border:.5px solid var(--line,rgba(0,0,0,.12));border-radius:14px;padding:12px 14px;margin:0 0 10px}
.fb-top{display:flex;gap:8px;align-items:center}.fb-top b{flex:1;font-size:14px}
.fb-item p{margin:6px 0;font-size:13.5px;white-space:pre-wrap;color:var(--text2,#444)}
.fb-kind{font-size:11px;padding:2px 7px;border-radius:6px;background:rgba(255,69,58,.12);color:#E0392B}.fb-kind.idea{background:rgba(255,214,10,.18);color:#A07800}
.fb-pill{font-size:11px;padding:2px 8px;border-radius:999px;color:var(--c);background:color-mix(in srgb,var(--c) 14%,transparent);white-space:nowrap}
.fb-meta{font-size:12px;color:var(--text2,#888)}.fb-note{margin-top:6px;font-size:13px;background:var(--fill2,rgba(0,0,0,.04));padding:8px 10px;border-radius:10px}
.fb-act{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;align-items:center}.fb-act select,.fb-act input,.fb-row select{height:30px;border-radius:8px;border:.5px solid var(--line,rgba(0,0,0,.2));background:var(--fill2);color:inherit;padding:0 8px;font-size:13px}
.fb-act input{flex:1;min-width:140px}.g-btn.sm{padding:6px 10px;font-size:13px;width:auto}
.fb-item details{font-size:12px;margin-top:6px}.fb-item pre,.fb-log{white-space:pre-wrap;font-size:11.5px;background:var(--fill2,rgba(0,0,0,.04));padding:8px;border-radius:8px;max-height:160px;overflow:auto}
.fb-pick{display:flex;flex-direction:column;gap:6px;margin:10px 0;font-size:13.5px}.fb-lbl{font-size:13px;font-weight:600;display:block;margin-top:10px}
.fb-row{display:flex;align-items:center;justify-content:space-between;margin:6px 0 14px;font-size:14px}
.nm.wn{width:min(420px,100%);text-align:center;padding:30px 28px 24px;overflow:hidden;position:relative}
.nm .wn-orb{width:84px;height:84px;margin:0 auto 14px}
@keyframes wnFloat{50%{transform:translateY(-6px) scale(1.03)}}
.wn-ver{display:inline-block;font-size:12px;font-weight:600;color:#5E5CE6;background:rgba(94,92,230,.12);padding:3px 10px;border-radius:999px}
.wn-h{margin:10px 0 16px;font-size:21px}
.wn-list{list-style:none;padding:0;margin:0 0 20px;text-align:left;display:flex;flex-direction:column;gap:8px}
.wn-list li{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:14px;background:var(--fill2,rgba(0,0,0,.04));font-size:14px;opacity:0;animation:wnIn .45s cubic-bezier(.2,.8,.2,1) forwards}
.wn-list li b{font-size:16px;line-height:1.2}
@keyframes wnIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.wn-ok{width:100%}
@media (prefers-reduced-motion: reduce){.wn-orb,.wn-list li{animation:none;opacity:1}}
`; document.head.appendChild(st); })();

/* ---------------- 시작 ---------------- */
async function boot(){
  const sp=splash();
  const meP=J('/api/auth/me').catch(()=>null);
  const me=await meP; window.NEO_LOAD&&NEO_LOAD('auth');
  NEO_ME=me&&me.user||null; setAdmin(me);
  const offline=ls.get('neo_offline','')==='1';
  let st=null;
  if(NEO_ME||offline){ st=await J('/api/ai/status').catch(()=>null); if(st&&st.assistant_name){ NEO_NAME=st.assistant_name; ls.set('neo_aname',NEO_NAME); } }
  window.NEO_LOAD&&NEO_LOAD('ai');
  const s=await sp;
  const needAuth = !NEO_ME && !offline && me && me.configured;
  const needWizard = st && !st.configured;
  if(needAuth||needWizard){
    openGate(); if(needAuth) authView('login'); else wizard(0,st);
    land(s, gate&&gate.querySelector('.g-orb'));
  } else {
    applyNames();
    land(s, document.querySelector('#view.home .neo-orb'));
    if(NEO_ME) P('/api/auth/sync').then(r=>{ if(r&&r.down&&window.loadConvs) window.loadConvs(); }).catch(()=>{});
    setTimeout(whatsNew,600); setTimeout(modelNews,2500);
  }
  const fb=$('#fbBtn'); if(fb) fb.onclick=()=>feedbackView();
}
window.NEO_replaySplash=()=>splash().then(s=>land(s,document.querySelector('#view.home .neo-orb')));
document.addEventListener('DOMContentLoaded',()=>{}); boot();
})();
