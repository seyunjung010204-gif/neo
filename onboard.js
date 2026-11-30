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

/* ---------------- 시작 화면: 화면을 꽉 채운 NEO가 물방울처럼 줄어 앱 아이콘이 된다 ---------------- */
function splash(){ return new Promise(res0=>{ let done=false; const res=v=>{ if(!done){ done=true; res0(v); } };
  setTimeout(()=>res(document.getElementById('splash')),2600);   // 창이 가려져 애니메이션이 멈춰도 넘어간다
  const s=document.createElement('div'); s.id='splash';
  s.innerHTML=`<div class="sp-fill"><span class="sp-word">${esc(NEO_NAME.toUpperCase())}</span></div>`;
  document.body.appendChild(s);
  const f=s.querySelector('.sp-fill'), w=s.querySelector('.sp-word');
  const rm=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const at='at 50% 30%';
  setTimeout(()=>{
    w.animate([{opacity:1,transform:'scale(1)',filter:'blur(0)'},{opacity:0,transform:'scale(.55)',filter:'blur(6px)'}],{duration:rm?80:420,fill:'forwards',easing:'cubic-bezier(.5,0,.75,0)'});
    const a=f.animate([
      {clipPath:`circle(150% ${at})`},
      {clipPath:`circle(26px ${at})`,offset:.74},
      {clipPath:`circle(39px ${at})`,offset:.86},
      {clipPath:`circle(30px ${at})`,offset:.94},
      {clipPath:`circle(32px ${at})`}],{duration:rm?160:1250,easing:'cubic-bezier(.76,0,.24,1)',fill:'forwards'});
    a.onfinish=()=>res(s);
  }, rm?60:700);
}); }

/* ---------------- 게이트 (로그인·처음 설정) ---------------- */
let gate=null;
function openGate(){ if(gate) return gate; gate=document.createElement('div'); gate.id='gate';
  gate.innerHTML='<div class="g-orb"></div><div class="g-card"></div>'; document.body.appendChild(gate); return gate; }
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
    const rows=[...W.sel].map(id=>{ const a=st.catalog.find(x=>x.id===id); const s=st.status[id]||{};
      const models=(st.models[id]||[]).map(m=>m.name).slice(0,4).join(' · ');
      let act='';
      if(a.kind==='api') act=`<div class="g-key"><input type="password" placeholder="${s.logged_in?'저장됨 (바꾸려면 입력)':'platform.liner.com 에서 만든 API 키'}" data-key="${id}" autocomplete="off"><button class="g-btn sm" data-save="${id}">저장</button></div>`;
      else if(!s.installed) act=`<button class="g-btn sm" data-install="${id}">설치하기</button>`;
      else if(!s.logged_in) act=`<button class="g-btn sm pri" data-login="${id}">내 계정으로 로그인</button>`;
      else act=`<button class="g-btn sm" data-login="${id}">다른 계정으로</button>`;
      return `<div class="g-conn"><i style="background:${COLORS[id]}">${ICON[id]}</i><div class="g-cm"><b>${esc(a.name)}</b>
        <span class="${s.ready?'ok':''}">${s.ready?'연결됨 · '+esc(s.plan_label)+(s.plan==='google'?'':' 요금제'):s.installed||a.kind==='api'?'아직 연결 안 됨':'설치 필요'}</span>
        ${s.note?`<p class="warn">${esc(s.note)}</p>`:''}${s.ready&&models?`<p>쓸 수 있는 모델: ${esc(models)}</p>`:''}</div>${act}</div>`; }).join('');
    c=card(`${dots}<h2>각 AI에 본인 계정으로 로그인해 주세요</h2>
      <p class="g-sub">버튼을 누르면 각 회사의 공식 로그인 창이 열려요. NEO는 비밀번호를 보거나 저장하지 않아요. 로그인을 마치면 이 화면이 저절로 바뀌어요.</p>
      <div class="g-conns">${rows||'<p class="g-sub">고른 온라인 AI가 없어요.</p>'}</div>
      <p class="g-hint">무료 요금제도 쓸 수 있어요 — 그 요금제에서 허용하는 모델과 사고 수준만 보여 드려요. (Claude는 무료 요금제에서 Claude Code를 쓸 수 없어서 Pro 이상이 필요해요)</p>
      ${nav(true,true, [...W.sel].every(id=>(st.status[id]||{}).ready)?'다음':'나중에 하고 다음')}`);
    c.querySelectorAll('[data-login]').forEach(b=>b.onclick=async()=>{ const r=await P('/api/ai/login',{who:b.dataset.login}); if(r.error) toast2(r.error); else toast2('터미널 창에서 로그인을 진행해 주세요'); poll(); });
    c.querySelectorAll('[data-install]').forEach(b=>b.onclick=async()=>{ const r=await P('/api/ai/install',{who:b.dataset.install}); toast2(r.error||'터미널 창에서 설치가 진행돼요. 끝나면 로그인 버튼이 나타나요'); poll(); });
    c.querySelectorAll('[data-save]').forEach(b=>b.onclick=async()=>{ const inp=c.querySelector(`[data-key=${b.dataset.save}]`); await P('/api/ai/liner',{key:inp.value}); toast2('Liner API 키를 저장했어요'); wizard(2,await J('/api/ai/status?fresh=1'),opts); });
    c.querySelector('[data-nav=back]').onclick=()=>wizard(1,null,opts);
    c.querySelector('[data-nav=next]').onclick=()=>{ stopPoll(); wizard(3,null,opts); };
    function poll(){ stopPoll(); let n=0; window.__wp=setInterval(async()=>{ n++; if(!gate||n>150){ stopPoll(); return; }
      const s2=await J('/api/ai/status?fresh=1').catch(()=>null);
      if(s2 && JSON.stringify(s2.status)!==JSON.stringify(st.status)){ stopPoll(); wizard(2,s2,opts); } },4000); }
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
function finish(){ closeGate(); applyNames(); if(window.netCheck) window.netCheck(); if(window.render) try{ window.render(); }catch(e){} }

function applyNames(){ const wm=document.querySelector('.wordmark'); if(wm) wm.textContent=NEO_NAME.toUpperCase(); document.title=NEO_NAME; }
window.NEO_applyNames=applyNames;

/* ---------------- 설정: 계정 · AI 관리 ---------------- */
async function settingsBlock(){
  const panel=$('#setSheet .panel'); if(!panel) return;
  let box=$('#acctBox'); if(!box){ box=document.createElement('div'); box.id='acctBox'; panel.querySelector('h3').after(box); }
  const [me,st]=await Promise.all([J('/api/auth/me').catch(()=>({})),J('/api/ai/status').catch(()=>null)]);
  NEO_ME=me.user||null;
  const leadCur=(st&&st.lead&&st.lead.all)||'auto';
  box.innerHTML=`
    <div class="opt"><span>계정<br><small class="sub2">${NEO_ME?esc(NEO_ME.name)+' · '+esc(NEO_ME.email||NEO_ME.provider):'로그인 안 함 (이 컴퓨터에서만)'}</small></span>
      <span style="display:flex;gap:4px">${NEO_ME?'<button class="pbtn" id="acSync">지금 동기화</button><button class="pbtn" id="acOut">로그아웃</button>':'<button class="pbtn pri" id="acIn">로그인</button>'}</span></div>
    ${NEO_ME?`<div class="opt"><span>내 이름<br><small class="sub2">${esc(NEO_NAME)}가 이 이름으로 불러요</small></span><input id="acName" class="sinput" value="${esc(NEO_ME.name)}" maxlength="40"></div>`:''}
    <div class="opt"><span>AI 이름<br><small class="sub2">기본은 Neo · 원하는 이름으로 불러요</small></span><input id="acAName" class="sinput" value="${esc(NEO_NAME)}" maxlength="20"></div>
    <div class="opt"><span>함께 일하는 AI<br><small class="sub2">${st?st.ais.map(a=>esc((st.catalog.find(x=>x.id===a)||{}).name||a)+((st.status[a]||{}).ready?'':' (연결 필요)')).join(' · ')||'없음':''}</small></span><button class="pbtn" id="acManage">추가·삭제·로그인…</button></div>
    <div class="opt"><span>메인 담당 AI<br><small class="sub2">PPT·보고서·논문·코딩에서 파일을 만드는 AI</small></span><select id="acLead" class="msel" style="width:150px"><option value="auto">자동 (${st?esc((st.catalog.find(a=>a.id===st.lead_auto.code)||{}).name||''):''})</option>${st?st.ais.filter(a=>a!=='liner'&&(st.status[a]||{}).ready).map(a=>`<option value="${a}" ${leadCur===a?'selected':''}>${esc(st.catalog.find(x=>x.id===a).name)}</option>`).join(''):''}</select></div>
    <div class="opt"><span>에이전트가 브라우저도 다루기<br><small class="sub2">Claude in Chrome 확장이 있으면, 작업 중 브라우저를 직접 열고 확인해요</small></span><input type="checkbox" id="acBrowser" class="sw" ${st&&st.agent_browser?'checked':''}></div>
    <div class="opt"><span>로컬 AI<br><small class="sub2">인터넷 없이 쓰는 모델 내려받기·자동 설정</small></span><button class="pbtn" id="acLocal">설정…</button></div>`;
  const on=(id,ev,fn)=>{ const e=$('#'+id); if(e) e[ev]=fn; };
  on('acIn','onclick',()=>{ $('#setSheet').classList.remove('show'); openGate(); authView('login'); });
  on('acOut','onclick',async()=>{ await P('/api/auth/logout'); toast2('로그아웃했어요'); settingsBlock(); });
  on('acSync','onclick',async()=>{ const r=await P('/api/auth/sync'); toast2(r.error||`동기화했어요 · 받음 ${r.down} · 보냄 ${r.up}`); if(window.loadConvs) window.loadConvs(); });
  on('acName','onchange',async e=>{ await P('/api/auth/name',{name:e.target.value}); toast2('이름을 바꿨어요'); });
  on('acAName','onchange',async e=>{ const v=e.target.value.trim()||'Neo'; await P('/api/ai/prefs',{assistant_name:v}); NEO_NAME=v; ls.set('neo_aname',v); applyNames(); toast2('이제 '+yeyo(v).replace(/(예요|이에요)$/,'')+'(이)라고 불러요'); if(window.render) try{window.render()}catch(e){} });
  on('acManage','onclick',async()=>{ $('#setSheet').classList.remove('show'); const s=await J('/api/ai/status'); W.sel=new Set(s.ais); wizard(1,s,{manage:true}); });
  on('acLead','onchange',async e=>{ await P('/api/ai/lead',{task:'all',who:e.target.value==='auto'?null:e.target.value}); toast2('메인 담당을 바꿨어요'); });
  on('acBrowser','onchange',async e=>{ await P('/api/ai/prefs',{agent_browser:e.target.checked}); toast2(e.target.checked?'브라우저 작업 켬':'브라우저 작업 끔'); });
  on('acLocal','onclick',()=>{ $('#setSheet').classList.remove('show'); openGate(); localView('',{manage:true}); });
  // 고르지 않은 AI의 모델 줄은 숨긴다
  if(st) ['claude','codex','gemini','liner'].forEach(k=>{ const r=document.querySelector('#mdl_'+k); if(r) r.closest('.opt').style.display=st.ais.includes(k)?'':'none'; });
}
window.NEO_settingsBlock=settingsBlock;

/* ---------------- 시작 ---------------- */
async function boot(){
  const sp=splash();
  const meP=J('/api/auth/me').catch(()=>null);
  const s=await sp; const me=await meP;
  NEO_ME=me&&me.user||null;
  const offline=ls.get('neo_offline','')==='1';
  let st=null;
  if(NEO_ME||offline){ st=await J('/api/ai/status').catch(()=>null); if(st&&st.assistant_name){ NEO_NAME=st.assistant_name; ls.set('neo_aname',NEO_NAME); } }
  const needAuth = !NEO_ME && !offline && me && me.configured;
  const needWizard = st && !st.configured;
  if(needAuth||needWizard){
    openGate(); s.animate([{opacity:1},{opacity:0}],{duration:200,delay:60,fill:'forwards'}).onfinish=()=>s.remove();
    if(needAuth) authView('login'); else wizard(0,st);
  } else {
    applyNames();
    s.animate([{opacity:1,transform:'scale(1)'},{opacity:0,transform:'scale(1.04)'}],{duration:380,easing:'ease-out',fill:'forwards'}).onfinish=()=>s.remove();
    if(NEO_ME) P('/api/auth/sync').then(r=>{ if(r&&r.down&&window.loadConvs) window.loadConvs(); }).catch(()=>{});
  }
}
document.addEventListener('DOMContentLoaded',()=>{}); boot();
})();
