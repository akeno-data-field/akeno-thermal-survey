'use strict';
const $ = id => document.getElementById(id);
const state = {config:null, presets:[], sessions:[], frame:null, frameReceived:0, status:null, live:null,
               paused:false, busy:false, countdown:null, captureRequest:null, page:'capture', error:null, initializing:true};
const ui = {canvas:$('thermal'), ctx:$('thermal').getContext('2d',{alpha:false}), sessionForm:$('session-form'), presetForm:$('preset-form')};
const storageKey = k => `akeno-${state.config?.mode||'unknown'}-${k}`;
function remembered(k){try{return localStorage.getItem(storageKey(k))||'';}catch(e){return '';}}
function remember(k,v){try{localStorage.setItem(storageKey(k),v);}catch(e){}}
function txt(id,v){$(id).textContent=v;}
function statusMsg(id,text,type=''){const n=$(id);n.textContent=text;n.className='hint'+(type?' '+type:'');}
function safeDate(iso){return iso?iso.replace('T',' ').replace(/\.\d{3}/,''):'—';}
function localDate(){const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
const temp = v => Number.isFinite(v)?v.toFixed(1)+'°':'—';
const dist = v => v==null?'未測定':`${v} m`;
async function api(path,body){
  const controller=new AbortController(); const timer=setTimeout(()=>controller.abort(),8000);
  try{
    const res=await fetch(path,{cache:'no-store',credentials:'same-origin',signal:controller.signal,
      ...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Survey-Client':'1'},body:JSON.stringify(body)})});
    const result=await res.json();if(!res.ok)throw Error(result.error||`HTTP ${res.status}`);return result;
  }finally{clearTimeout(timer);}
}
function setOptions(select, entries, first, selected){
  select.replaceChildren();const blank=document.createElement('option');blank.value='';blank.textContent=first;select.append(blank);
  for(const [id,label] of entries){const o=document.createElement('option');o.value=id;o.textContent=label;select.append(o);}
  select.value=selected||'';if(select.selectedIndex<0)select.value='';
}
function updateLists(){
  const sel=$('preset').value||remembered('preset'), ses=$('session').value||remembered('session');
  setOptions($('preset'),state.presets.filter(p=>!p.archived).map(p=>[p.id,`${p.id}｜${p.name}`]),'計測ポイントを選択',sel);
  setOptions($('edit-preset'),state.presets.map(p=>[p.id,`${p.id}｜${p.name}${p.archived?'（無効）':''}`]),'新規登録',$('edit-preset').value);
  const sessions=[...state.sessions].reverse().map(s=>[s.id,`${s.survey_date}｜${s.name}（${s.time_slot.name}）`]);
  setOptions($('session'),sessions,'セッションを選択',ses);setOptions($('history-session'),sessions,'すべて',$('history-session').value);
  updateSession();updatePreset(false);
}
function currentPreset(){return state.presets.find(p=>p.id===$('preset').value&&!p.archived);}
function currentSession(){return state.sessions.find(s=>s.id===$('session').value);}
function updatePreset(setDistance=true){
  const p=currentPreset();remember('preset',p?.id||'');
  txt('preset-note',p?[p.position&&`位置：${p.position}`,p.direction&&`方向：${p.direction}`,p.distance_m!=null&&`基準距離：${p.distance_m} m`].filter(Boolean).join(' / ')||'立ち位置・方向は未登録。プリセット画面から追記できます。':'計測ポイントを選択してください。');
  if(setDistance)$('distance').value=p?.distance_m??'';
  updateShoot();
}
function updateSession(){const s=currentSession();remember('session',s?.id||'');txt('session-note',s?`${s.survey_date}｜${s.time_slot.name}｜暖房：${s.heating||'未記入'}｜循環：${s.fan||'未記入'}${s.survey_date!==localDate()?'（本日と異なる調査日）':''}`:'調査セッションを作成・選択してください。');updateShoot();}
function setPage(name){
  if(state.busy&&name!=='capture')return;
  state.page=name;document.querySelectorAll('.page').forEach(n=>n.hidden=n.id!==`page-${name}`);
  document.querySelectorAll('.tab').forEach(b=>{const active=b.dataset.page===name;b.classList.toggle('active',active);b.setAttribute('aria-current',active?'page':'false');});
  if(name==='history')loadHistory(); if(name==='system'){pollStatus();pollWifi();}
  window.scrollTo(0,0);
}
function displayRange(){
  let low,high;if($('range').value==='custom'){if($('low').value===''||$('high').value==='')return null;low=Number($('low').value);high=Number($('high').value);}else{[low,high]=$('range').value.split(',').map(Number);}
  return Number.isFinite(low)&&Number.isFinite(high)&&low>=-40&&high<=300&&high-low>=1?[low,high]:null;
}
function frameAge(){return state.frame?(performance.now()-state.frameReceived)/1000+(state.frame.initialAge||0):Infinity;}
function render(){
  const f=state.frame,r=displayRange();if(!f||!r||!state.config){updateShoot();return;}
  const [low,high]=r;txt('legend-low',`${low}°`);txt('legend-high',`${high}°`);
  const image=ui.ctx.createImageData(32,24);const palette=state.config.palette;
  for(let y=0;y<24;y++)for(let x=0;x<32;x++){
    const sx=$('flip-x').checked?31-x:x, sy=$('flip-y').checked?23-y:y, i=sy*32+sx;
    const c=f.valid_mask[i]?palette[Math.min(9,Math.max(0,Math.floor((f.temperature_c[i]-low)/(high-low)*10)))]:state.config.invalid_color;
    image.data.set([...c,255],(y*32+x)*4);
  }
  ui.ctx.putImageData(image,0,0);txt('stat-min',temp(f.stats.min_c));txt('stat-center',temp(f.stats.center_c));txt('stat-max',temp(f.stats.max_c));txt('stat-mean',temp(f.stats.mean_c));
  const seq=f.frame_id.split('-').pop();txt('frame-info',`#${seq} · 32×24 · 有効 ${f.stats.valid_pixels}/768 · 灰色＝無効画素`);
  txt('frame-overlay',`${state.config.mode==='demo'?'DEMO / ':''}${state.paused?'PAUSE':'LIVE'} #${seq}`);updateShoot();
}
function updateShoot(){
  const fresh=state.frame&&frameAge()<15;const eligible=Boolean(state.status?.clock.synced&&currentSession()&&currentPreset()&&displayRange()&&fresh&&!state.error&&state.live?.state==='live');
  $('shoot').disabled=!eligible||state.busy; $('pause').disabled=state.busy;
  for(const id of ['session','preset','range','low','high','flip-x','flip-y','distance','delay','memo','to-session'])$(id).disabled=state.busy;
  $('pause').textContent=state.paused?'ライブ再開':'一時停止';
}
function setPill(id,label,type=''){const el=$(id);el.textContent=label;el.className='pill'+(type?' '+type:'');}
function renderBanner(){
  const n=$('banner');n.classList.toggle('error',Boolean(state.error||state.live?.state==='error'||state.live?.state==='stale'));
  if(state.error)n.textContent=`接続エラー：${state.error}`;
  else if(state.live?.state==='error'||state.live?.state==='stale')n.textContent=`センサー取得異常：${state.live.error||'フレームが古くなっています'}。撮影を停止しています。`;
  else if(state.live?.state==='starting')n.textContent='センサー準備中：初回フレームを除外し、安定した温度画像を待っています。';
  else if(!state.status?.clock.synced)n.textContent='時刻同期前。装置画面でスマートフォンの時刻を同期してください。';
  else if(state.status?.health.undervoltage_now)n.textContent='警告：電圧不足です。電源・USBケーブルを確認してください。';
  else if(state.status?.health.undervoltage_since_boot)n.textContent='注意：起動後に電圧不足が発生しました。電源を確認してください。';
  else if(state.config?.mode==='demo')n.textContent='デモモード：模擬データです。実測とは別の領域に保存されます。';
  else n.textContent='実測モード｜ブラウザを閉じても計測装置は稼働します。';
}
async function pollLive(){
  try{
    const l=await api('/api/live');state.live=l;state.error=null;
    if(!l.frame){state.frame=null;state.paused=false;ui.ctx.clearRect(0,0,32,24);txt('frame-overlay','フレームなし');}
    if(!state.paused&&l.frame){state.frame={...l.frame,initialAge:l.frame_age_s};state.frameReceived=performance.now();render();}
    setPill('live-state',l.state==='live'?(state.paused?'一時停止':'計測中'):l.state==='starting'?'開始待ち':'取得異常',l.state==='live'?'good':l.state==='starting'?'':'bad');
  }catch(e){state.error=e.message||'通信エラー';setPill('live-state','通信切断','bad');}
  renderBanner();updateShoot();
}
function updateHealth(s){
  const h=s.health;const row=(k,v)=>{const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;return [dt,dd];};
  const power=h.undervoltage_now===null?'取得不可':h.undervoltage_now?'電圧不足':h.undervoltage_since_boot?'過去に電圧不足':'正常';
  $('health').replaceChildren(...[
    ['モード',s.mode==='demo'?'デモ':'実測'],['センサー',s.sensor.state],['読取エラー累計',String(s.sensor.total_errors)],['初回除外',String(s.sensor.discarded_first??0)],['準備中の除外',String(s.sensor.warmup_frames??0)],['採用フレーム',String(s.sensor.accepted_frames??0)],['Runtime ID',s.sensor.runtime?.runtime_id??'—'],['Python',s.sensor.runtime?.python??'—'],['Blinka',s.sensor.runtime?.packages?.['Adafruit-Blinka']??'—'],['gpiod',s.sensor.runtime?.packages?.gpiod??'—'],['最終エラー',s.sensor.error||'—'],['電源',power],['get_throttled',h.throttled_hex??'—'],['CPU温度',temp(h.cpu_temp_c)],['稼働時間',h.uptime_s==null?'—':`${(h.uptime_s/3600).toFixed(2)} h`],['空き容量',`${(h.storage_free_bytes/1024**3).toFixed(2)} GiB`]
  ].flatMap(([k,v])=>row(k,v)));
  txt('clock-status',s.clock.synced?`同期済み（ブラウザ基準・未検証） ${safeDate(s.clock.now)}`:'未同期：同期ボタンを押してください。');
  $('shutdown').disabled=!s.allow_shutdown; if(!s.allow_shutdown)statusMsg('shutdown-msg','無効です。READMEのオプション設定を確認してください。');
}
async function pollStatus(){try{state.status=await api('/api/status');updateHealth(state.status);renderBanner();updateShoot();}catch(e){statusMsg('clock-status','装置状態の取得に失敗：'+e.message,'error');}}
async function syncClock(force=false){
  try{const d=new Date();await api('/api/clock',{epoch_ms:d.getTime(),utc_offset_min:-d.getTimezoneOffset(),timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'',force});await pollStatus();}
  catch(e){statusMsg('clock-status','同期失敗：'+e.message,'error');}
}
function makeId(){const a=new Uint8Array(16);crypto.getRandomValues(a);return [...a].map(b=>b.toString(16).padStart(2,'0')).join('');}
function optionalDistance(input){if(input.value==='')return null;if(!input.checkValidity())throw Error('距離は0.01〜100 mで入力してください。');return Number(input.value);}
function captureBody(){
  const p=currentPreset(),s=currentSession(),r=displayRange();if(!p||!s||!r||!state.frame)throw Error('セッション・ポイント・フレームを選択してください。');
  return {request_id:makeId(),frame_id:state.frame.frame_id,preset_id:p.id,preset_revision:p.revision,session_id:s.id,low_c:r[0],high_c:r[1],flip_x:$('flip-x').checked,flip_y:$('flip-y').checked,distance_m:optionalDistance($('distance')),memo:$('memo').value};
}
async function saveShot(body){
  state.busy=true;state.paused=true;state.captureRequest=body;render();updateShoot();statusMsg('capture-msg','保存中…');
  try{
    const r=await api('/api/captures',body);state.captureRequest=null;statusMsg('capture-msg',`保存しました：${safeDate(r.captured_at)}`,'good');
    $('last-shot').hidden=false;$('last-image').src=`/api/captures/${r.capture_id}/thermal.png`;$('last-json').href=`/api/captures/${r.capture_id}/record.json`;
    txt('last-info',`${r.preset.id}｜${r.preset.name} · ${r.session.time_slot.name} · ${safeDate(r.captured_at)} · 平均 ${temp(r.stats.mean_c)}`);$('memo').value='';
  }catch(e){statusMsg('capture-msg',`保存結果を確認できません：${e.message}。履歴を確認してください（自動再送しません）。`,'error');}
  finally{state.busy=false;state.paused=false;$('cancel-shot').hidden=true;render();updateShoot();}
}
async function shoot(){
  if($('shoot').disabled)return;
  try{optionalDistance($('distance'));const delay=Number($('delay').value);if(delay===0){await saveShot(captureBody());return;}
    state.busy=true;state.paused=false;updateShoot();$('cancel-shot').hidden=false;
    let remaining=delay;statusMsg('capture-msg',`${remaining} 秒後に撮影します。`);
    state.countdown=setInterval(()=>{remaining--;if(remaining>0){statusMsg('capture-msg',`${remaining} 秒後に撮影します。`);return;}clearInterval(state.countdown);state.countdown=null;$('cancel-shot').hidden=true;
      if(!state.frame||frameAge()>=15||state.live?.state!=='live'||state.error){state.busy=false;statusMsg('capture-msg','有効なライブフレームがありません。撮影を取り消しました。','error');updateShoot();return;}
      try{saveShot(captureBody());}catch(e){state.busy=false;statusMsg('capture-msg',e.message,'error');updateShoot();}
    },1000);
  }catch(e){statusMsg('capture-msg',e.message,'error');}
}
function cancelShot(){if(state.countdown!==null){clearInterval(state.countdown);state.countdown=null;state.busy=false;$('cancel-shot').hidden=true;statusMsg('capture-msg','タイマーを取り消しました。');updateShoot();}}
async function loadHistory(){
  const sid=$('history-session').value;const query=sid?'?session_id='+encodeURIComponent(sid):'';$('export').href='/api/export.zip'+query;
  try{const data=await api('/api/captures'+query);if(sid!==$('history-session').value)return;txt('history-count',`${data.total}件（最新 ${data.items.length} 件を表示、ZIPには全件収録）`);
    const list=$('history-list');list.replaceChildren();for(const r of data.items){const row=document.createElement('div');row.className='history-card';const img=document.createElement('img');img.loading='lazy';img.src=`/api/captures/${r.capture_id}/thermal.png`;img.alt=r.preset.name+' 温度分布';const col=document.createElement('div');const name=document.createElement('strong');name.textContent=`${r.preset.id}｜${r.preset.name}`;const meta=document.createElement('p');meta.className='meta';meta.textContent=`${safeDate(r.captured_at)} · ${r.session.time_slot.name} · 平均 ${temp(r.stats.mean_c)} · ${dist(r.capture_conditions.distance_m_manual)}`;const memo=document.createElement('p');memo.className='meta';memo.textContent=r.capture_conditions.memo||'';const json=document.createElement('a');json.className='link';json.href=`/api/captures/${r.capture_id}/record.json`;json.textContent='JSON';const png=document.createElement('a');png.className='link';png.href=img.src;png.download=r.capture_id+'.png';png.textContent='PNG';col.append(name,meta,memo,json,png);row.append(img,col);list.append(row);}
  }catch(e){txt('history-count','履歴取得エラー：'+e.message);}
}
function fillPreset(){const p=state.presets.find(v=>v.id===$('edit-preset').value);ui.presetForm.reset();for(const key of ['id','name','area','target','position','direction','distance_m'])ui.presetForm.elements[key].value=p?.[key]??'';ui.presetForm.elements.id.readOnly=Boolean(p);ui.presetForm.elements.archived.checked=p?.archived||false;statusMsg('preset-msg',p?`現在のリビジョン：${p.revision}`:'新規ポイントを登録します。');}
async function reloadPresets(){state.presets=await api('/api/presets');updateLists();}
async function reloadSessions(){state.sessions=await api('/api/sessions');updateLists();}
async function initialize(){
  try{state.config=await api('/api/config');txt('version','v'+state.config.version);setPill('mode',state.config.mode==='demo'?'DEMO':'実測',state.config.mode==='demo'?'demo':'good');
    ui.sessionForm.elements.survey_date.value=localDate();for(const [id,name] of Object.entries(state.config.time_slots)){const o=document.createElement('option');o.value=id;o.textContent=name;ui.sessionForm.elements.time_slot.append(o);}ui.sessionForm.elements.time_slot.value='DAY';
    [state.presets,state.sessions]=await Promise.all([api('/api/presets'),api('/api/sessions')]);updateLists();updatePreset(true);await pollStatus();if(!state.status?.clock.synced)await syncClock(false);state.initializing=false;
  }catch(e){state.error=e.message;renderBanner();txt('banner','初期接続に失敗しました。計測装置への接続を確認してページを再読み込みしてください：'+e.message);return;}
  const liveLoop=async()=>{await pollLive();setTimeout(liveLoop,state.page==='capture'?650:1800);};const statusLoop=async()=>{await pollStatus();if(state.config?.mode==='hardware')await pollWifi();setTimeout(statusLoop,5000);};liveLoop();statusLoop();
}
document.querySelectorAll('.tab').forEach(b=>b.addEventListener('click',()=>setPage(b.dataset.page)));
$('to-session').addEventListener('click',()=>setPage('settings'));
$('session').addEventListener('change',updateSession);$('preset').addEventListener('change',()=>updatePreset(true));
$('range').addEventListener('change',()=>{$('custom-range').hidden=$('range').value!=='custom';render();});for(const id of ['low','high','flip-x','flip-y'])$(id).addEventListener('change',render);
$('pause').addEventListener('click',()=>{state.paused=!state.paused;render();});$('shoot').addEventListener('click',shoot);$('cancel-shot').addEventListener('click',cancelShot);
$('sync-clock').addEventListener('click',()=>{if(confirm('現在の端末時刻を計測装置の基準時刻にしますか？'))syncClock(true);});
$('refresh-history').addEventListener('click',loadHistory);$('history-session').addEventListener('change',loadHistory);$('edit-preset').addEventListener('change',fillPreset);
ui.sessionForm.addEventListener('submit',async e=>{e.preventDefault();const b=Object.fromEntries(new FormData(ui.sessionForm));const button=ui.sessionForm.querySelector('button');button.disabled=true;
  try{const r=await api('/api/sessions',b);await reloadSessions();$('session').value=r.id;updateSession();statusMsg('session-msg','作成しました。','good');setPage('capture');}catch(err){statusMsg('session-msg',err.message,'error');}finally{button.disabled=false;}});
ui.presetForm.addEventListener('submit',async e=>{e.preventDefault();const f=ui.presetForm,b=Object.fromEntries(new FormData(f));const prior=state.presets.find(v=>v.id===$('edit-preset').value);b.expected_revision=prior?.revision||0;b.archived=f.elements.archived.checked;const button=f.querySelector('button');button.disabled=true;
  try{b.distance_m=optionalDistance(f.elements.distance_m);const r=await api('/api/presets',b);await reloadPresets();$('edit-preset').value=r.id;fillPreset();statusMsg('preset-msg',`保存しました（revision ${r.revision}）`,'good');}catch(err){statusMsg('preset-msg',err.message,'error');}finally{button.disabled=false;}});
$('shutdown').addEventListener('click',async()=>{if(!confirm('計測装置を安全に停止しますか？ 撮影中でないことを確認してください。'))return;$('shutdown').disabled=true;statusMsg('shutdown-msg','停止要求を送信中…');try{const r=await api('/api/shutdown',{confirm:'POWEROFF'});statusMsg('shutdown-msg',r.message,'good');}catch(e){statusMsg('shutdown-msg','通信が切断されたか停止要求が失敗しました。装置本体の状態を確認してください：'+e.message,'error');}});

const wifi = {info:null,busy:false,polling:false,waiting:false};
function wifiAddress(host){return host?`http://${host}:${location.port||'80'}/`:'';}
function wifiTarget(w,mode){
  return mode==='ap' ? `${w.ap_ssid} / ${wifiAddress(w.ap_ip)}` : `${w.home_ssid} / ${[wifiAddress(w.home_host),wifiAddress(w.home_ip)].filter(Boolean).join(' または ')}`;
}
function wifiLinks(w,target){
  const host=target==='ap'?w.ap_ip:(w.home_host||w.home_ip);
  $('wifi-links').hidden=!host;
  if(host)$('wifi-next-link').href=wifiAddress(host);
  $('wifi-alt-link').hidden=target!=='home'||!w.home_ip||w.home_ip===host;
  if(w.home_ip)$('wifi-alt-link').href=wifiAddress(w.home_ip);
}
function renderWifi(w){
  wifi.info=w;
  const label=w.enabled?({home:'家庭内Wi-Fi',ap:'アクセスポイント',other:'その他・未接続'}[w.mode]||'不明'):'未設定';
  const rows=[['現在の接続',label]];
  if(w.enabled){rows.push(['装置のIP',w.ip||'未取得'],['家庭内Wi-Fi',w.home_ssid],['APのSSID',w.ap_ssid]);}
  const dl=$('wifi-info');dl.replaceChildren();for(const [k,v] of rows){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;dl.append(dt,dd);}
  $('wifi-warning').hidden=!w.open_ap;txt('wifi-warning',w.open_ap?'注意：このAPはパスワードなしです。信頼できる環境でのみ利用してください。':'');
  const pending=w.phase==='switching'||w.phase==='confirm';
  $('wifi-ap').disabled=!w.enabled||wifi.busy||wifi.waiting||pending||w.mode!=='home';
  $('wifi-home').disabled=!w.enabled||wifi.busy||wifi.waiting||pending||w.mode!=='ap';
  $('wifi-confirm').hidden=!w.can_confirm;$('wifi-confirm').disabled=wifi.busy||!w.can_confirm;
  if(pending){
    wifi.waiting=false;wifiLinks(w,w.target);
    txt('wifi-instructions',`接続先：${wifiTarget(w,w.target)}。新しいWi-Fiに接続し、ページを開き直して「新しい接続を確定する」を押してください。未確定なら自動復帰します。`);
    statusMsg('wifi-msg',`${w.phase==='switching'?'切替中':'確定待ち'}（残り約 ${w.remaining_s} 秒）`);
  }else if(!wifi.waiting||w.phase==='rollback_requested'||w.phase==='expired'){
    wifi.waiting=false;
    $('wifi-links').hidden=true;
    txt('wifi-instructions',w.enabled?`AP：${wifiTarget(w,'ap')}。家庭内：${wifiTarget(w,'home')}。切替後は3分以内に接続を確定してください。`:'対応するLinux環境でWi-Fi切替用ヘルパーを設定してください。');
    const msg={confirmed:'接続を確定しました。',expired:'確定期限が終了しました。現在の接続先を確認してください。',rollback_requested:'切替に失敗したため、元の接続への復帰を要求しました。'}[w.phase];
    statusMsg('wifi-msg',msg||(!w.enabled?w.message||'未設定':''),w.phase==='confirmed'?'good':msg?'error':'');
  }
  // On a newly opened page, bring the pending switch to the user's attention.
  if(w.can_confirm&&state.page!=='system'&&!state.busy&&!wifi.confirmShown){wifi.confirmShown=true;setPage('system');}
}
async function pollWifi(){
  if(wifi.busy||wifi.polling)return;
  wifi.polling=true;
  try{renderWifi(await api('/api/wifi'));}catch(e){
    $('wifi-ap').disabled=true;$('wifi-home').disabled=true;$('wifi-confirm').disabled=true;
    if(!wifi.waiting)statusMsg('wifi-msg','Wi-Fi状態を取得できません：'+e.message,'error');
  }finally{wifi.polling=false;}
}
async function switchWifi(target){
  const w=wifi.info;if(!w?.enabled||wifi.busy||state.busy||wifi.waiting)return;
  const destination=wifiTarget(w,target);
  if(!confirm(`接続先：${destination}\n現在のWi-Fi接続が切れます。新しいWi-Fiへ接続後、3分以内にWeb画面で確定してください。実行しますか？`))return;
  wifi.busy=true;wifi.waiting=true;wifiLinks(w,target);
  $('wifi-ap').disabled=true;$('wifi-home').disabled=true;
  txt('wifi-instructions',`切替先：${destination}。スマートフォンのWi-Fiを切替え、上記のアドレスをブラウザで開き直してください。3分以内に確定しなければ自動復帰します。`);
  statusMsg('wifi-msg','切替を要求しています…');
  try{const next=await api('/api/wifi',{action:'to-'+target,confirm:'WIFI'});renderWifi(next);}
  catch(e){statusMsg('wifi-msg','応答が途切れました。切替が始まっている可能性があります。指定の接続先を確認してください。失敗時は元のWi-Fiに戻ります。','error');}
  finally{wifi.busy=false;setTimeout(()=>{wifi.waiting=false;pollWifi();},185000);}
}
$('wifi-ap').addEventListener('click',()=>switchWifi('ap'));
$('wifi-home').addEventListener('click',()=>switchWifi('home'));
$('wifi-confirm').addEventListener('click',async()=>{
  if(!wifi.info?.can_confirm||wifi.busy)return;
  wifi.busy=true;$('wifi-confirm').disabled=true;
  try{wifi.waiting=false;renderWifi(await api('/api/wifi',{action:'confirm',confirm:'WIFI'}));}
  catch(e){statusMsg('wifi-msg','確定失敗：'+e.message,'error');}
  finally{wifi.busy=false;pollWifi();}
});

initialize();
