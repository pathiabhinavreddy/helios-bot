'use strict';
const $=id=>document.getElementById(id),money=n=>Number(n).toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}),price=n=>Number(n).toLocaleString('en-US',{maximumFractionDigits:Number(n)<1?10:Number(n)<100?6:2}),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let state=null,selected='BTCUSDT',market=null,source='mainnet',marketBusy=false,stateBusy=false;
function text(id,value){$(id).textContent=value}
function tone(id,n){$(id).classList.toggle('mint',n>=0);$(id).classList.toggle('red',n<0)}
function setup(canvas){const d=window.devicePixelRatio||1,r=canvas.getBoundingClientRect();canvas.width=r.width*d;canvas.height=r.height*d;const ctx=canvas.getContext('2d');ctx.scale(d,d);return [ctx,r.width,r.height]}
function chart(id,rows,candles=false){const [ctx,w,h]=setup($(id));if(w<5||h<5)return;ctx.clearRect(0,0,w,h);const l=10,r=68,top=15,b=24,cw=w-l-r,ch=h-top-b;ctx.font='9px -apple-system, sans-serif';if(!rows.length){ctx.fillStyle='#607c90';ctx.textAlign='center';ctx.fillText('Awaiting engine observations',w/2,h/2);return}const values=candles?rows.flatMap(c=>[c.high,c.low,c.trama,c.trend_upper,c.trend_lower].filter(v=>v!=null&&Number.isFinite(v))):rows.map(c=>c.value);let lo=Math.min(...values),hi=Math.max(...values),pad=(hi-lo)*.13||Math.max(hi*.002,.01);lo-=pad;hi+=pad;const y=v=>top+(hi-v)/(hi-lo)*ch,x=i=>l+(i+.5)/rows.length*cw;ctx.textAlign='left';for(let i=0;i<5;i++){const v=lo+(hi-lo)*i/4,yy=y(v);ctx.strokeStyle='#1c2c39';ctx.beginPath();ctx.moveTo(l,yy);ctx.lineTo(w-r+6,yy);ctx.stroke();ctx.fillStyle='#617d92';ctx.fillText(price(v),w-r+12,yy+3)}if(candles){const bw=Math.max(1,Math.min(8,cw/rows.length*.65));rows.forEach((c,i)=>{ctx.strokeStyle=ctx.fillStyle=c.close>=c.open?'#85d6bb':'#d28189';ctx.beginPath();ctx.moveTo(x(i),y(c.high));ctx.lineTo(x(i),y(c.low));ctx.stroke();ctx.fillRect(x(i)-bw/2,y(Math.max(c.open,c.close)),bw,Math.max(1,Math.abs(y(c.open)-y(c.close))))});for(const [field,color]of [['trama','#ff1100'],['trend_upper','#82d5b9'],['trend_lower','#e9909a']]){let pen=false;ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=field==='trama'?2:1.3;rows.forEach((c,i)=>{const v=c[field];if(v==null||!Number.isFinite(v)){pen=false;return}if(pen)ctx.lineTo(x(i),y(v));else ctx.moveTo(x(i),y(v));pen=true});ctx.stroke();ctx.lineWidth=1}rows.forEach((c,i)=>{if(c.upper_break||c.lower_break){ctx.fillStyle=c.upper_break?'#82d5b9':'#e9909a';ctx.textAlign='center';ctx.fillText('B',x(i),c.upper_break?y(c.low)+12:y(c.high)-5)}})}else{ctx.beginPath();rows.forEach((c,i)=>i?ctx.lineTo(x(i),y(c.value)):ctx.moveTo(x(i),y(c.value)));ctx.strokeStyle='#85dfbd';ctx.lineWidth=1.7;ctx.stroke();ctx.lineTo(x(rows.length-1),h-b);ctx.lineTo(x(0),h-b);ctx.closePath();const g=ctx.createLinearGradient(0,top,0,h);g.addColorStop(0,'#85dfbd25');g.addColorStop(1,'#85dfbd00');ctx.fillStyle=g;ctx.fill()}ctx.fillStyle='#617d92';ctx.textAlign='left';const stamp=(a)=>new Date(candles?a.ts:a.ts*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});ctx.fillText(stamp(rows[0]),l,h-6);ctx.textAlign='right';ctx.fillText(stamp(rows[rows.length-1]),w-r,h-6)}
function isDemo(){return (state?.status?.mode||state?.config?.mode)==='demo'}
function quoteFor(symbol){return market?.source===source?market.quotes?.[symbol]:null}
function applyMarket(next){
  if(!next||next.source!==source||next.symbol!==selected)return;
  if(market?.source===source&&market?.symbol===selected&&next.server_time<market.server_time)return;
  market=next;renderMarket();renderScanner();draw();
}
function renderMarket(){
  if(!state)return;
  const signal=state.signals.find(q=>q.symbol===selected);
  if(isDemo()){
    text('price',signal?price(signal.price):'—');text('chart-label',selected+' · synthetic closed-bar price');
    text('mark-price','Synthetic data · no exchange price');text('feed-meta','Accelerated simulation');
    text('source-note','Generated demo candles');text('chart-subtitle','Synthetic 1m history · TRAMA and confirmed trendlines');
    $('market-source').disabled=true;return;
  }
  $('market-source').disabled=false;
  const q=quoteFor(selected),age=q?.last_age_seconds;
  const streaming=market?.source===source&&market?.connected;
  const stale=!q?.last||q.last_stale;
  text('price',q?.last?price(q.last):'—');
  text('chart-label',`${selected} perpetual · LAST · ${source.toUpperCase()}`);
  text('mark-price',`MARK ${q?.mark?price(q.mark):'—'}${q?.mark_stale?' · stale':''}`);
  text('feed-meta',q?.last?`${streaming?'WebSocket':'REST fallback'} · last trade ${Number.isFinite(age)?age.toFixed(1)+'s ago':'age unavailable'}${stale?' · STALE':''}`:'Awaiting selected market feed…');
  $('feed-meta').classList.toggle('stale',stale);
  text('source-note',`${source.toUpperCase()} view · ${(state.status.mode||'').toUpperCase()} orders`);
  text('chart-subtitle','TRAMA + confirmed breaks · entries wait for candle close');
  text('scanner-price-label','LIVE LAST · '+source.toUpperCase());
}
function render(){
  if(!state)return;
  const s=state.status,c=state.config,r=state.risk,active=state.trades.filter(t=>t.status!=='CLOSED');
  const stale=!s.updated||Date.now()/1000-s.updated>180;
  const mode=(s.mode||c.mode||'offline').toUpperCase();
  text('timeframe',c.interval||'1m');text('minimum-rr',c.adaptive_calculator?'Adaptive per trade':`+${((c.take_profit_fraction??.0035)*100).toFixed(3)}% / −${((c.stop_loss_fraction??.00125)*100).toFixed(3)}%`);
  text('exit-policy-values',c.adaptive_calculator?'ATR + structure stop · cost-adjusted target':`TP +${((c.take_profit_fraction??.0035)*100).toFixed(3)}% · SL −${((c.stop_loss_fraction??.00125)*100).toFixed(3)}%`);
  text('mode',mode==='DEMO'?'SYNTHETIC DEMO':mode);
  text('connection',`${stale?'○ Engine stale / stopped':'● Engine connected'} · ${s.updated?new Date(s.updated*1000).toLocaleTimeString():'awaiting heartbeat'}`);
  text('notice',(s.stop_reason||s.halt_reason)?`STOPPED — ${s.stop_reason||s.halt_reason}. Resolve the issue, then use Start; the engine checks account safety before resuming.`:
    s.pause_reason?`WAITING FOR FRESH DATA — ${s.pause_reason}. New entries paused; existing positions and Binance SL/TP retained. Recovery is automatic.`:
    mode==='DEMO'?'SYNTHETIC DEMO · Accelerated generated data and simulated orders.':
    `${mode} · ${s.state||'STARTING'} · Market view: ${source.toUpperCase()} USD-M Futures. ${mode==='TESTNET'?'Orders use TESTNET test funds.':mode==='PAPER'?'Orders are locally simulated.':'Orders use LIVE funds.'} Strategy signals use closed ${c.interval||'1m'} candles from the execution market.`);
  $('notice').classList.toggle('warning',Boolean(s.stop_reason||s.halt_reason||s.pause_reason));
  $('engine-start').disabled=!state.controls?.enabled;
  $('engine-stop').disabled=!state.controls?.enabled;
  const engineCommand=state.controls?.engine_command;
  if(engineCommand?.status==='FAILED')text('engine-action-message',engineCommand.reason);
  else if(engineCommand?.status==='DONE')text('engine-action-message',engineCommand.action==='start'?'Start checks passed':'Entries stopped; SL/TP retained');
  text('equity',r.equity!=null?money(r.equity):'—');text('budget',r.risk_budget!=null?money(r.risk_budget):'—');text('risk-budget-note',c.risk_usdt>0?'Fixed $'+Number(c.risk_usdt).toFixed(2)+' risk · 3% portfolio guard applies':'1.00% of current allocated equity');
  text('daily',r.daily_pnl!=null?(r.daily_pnl>=0?'+':'')+money(r.daily_pnl):'—');tone('daily',r.daily_pnl||0);
  text('exposure',money(active.reduce((a,t)=>a+t.quantity*t.entry,0)));
  text('position-note',`${active.length} open · ${money(state.portfolio?.free_margin||0)} free margin · adaptive ≤${c.leverage||15}×`);
  const dailyEnabled=(c.daily_loss_fraction??.03)>0;
  text('daily-limit',dailyEnabled?`Daily stop · ${money(r.daily_loss_limit??3)} allocated equity loss`:'Daily loss cutoff disabled');
  text('loss-percent',dailyEnabled?((c.daily_loss_fraction??.03)*100).toFixed(2)+'%':'Disabled');text('drawdown',((c.max_drawdown_fraction||.1)*100).toFixed(2)+'%');
  text('notional-cap',((c.max_notional_fraction||1)*100).toFixed(0)+'% equity');text('live-gate',state.live_readiness?.enabled?'Enabled · validation gated':'Locked');
  const readiness=state.live_readiness;
  text('live-reasons',readiness?.enabled?[!readiness.credentials_present?'Live API credentials missing':'',!readiness.validation_passed?'New-strategy validation pending':''].filter(Boolean).join(' · ')||'Eligible for live account preflight':'Live activation is disabled');
  const used=dailyEnabled?Math.max(0,-(r.daily_pnl||0))/(r.daily_loss_limit||3)*100:0;
  $('risk-fill').style.width=Math.min(100,used)+'%';text('loss-used',dailyEnabled?used.toFixed(1)+'% of daily loss allowance used':'Daily P&L tracked without a daily cutoff');
  const profilePrefix=s.entry_profile==='aggressive_today'?'AGGRESSIVE TODAY · expires '+new Date(s.profile_expires_at*1000).toLocaleString('en-IN',{timeZone:'Asia/Calcutta',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' IST · ':'';
  text('entry-policy',profilePrefix+(c.selective_entries?`5m trend · volume ≥${c.min_volume_ratio}× · spread ≤${((c.max_spread_bps||12)/100).toFixed(2)}% · ${Math.round(c.entry_cooldown_seconds/60)}m entry spacing · ${Math.round(c.loss_cooldown_seconds/60)}m post-loss pause`:`TRAMA + new trendline break · added confirmations/cooldowns off · spread entry filter ${c.spread_filter_enabled===false?'off':'on'}`));
  text('scanned',state.signals.length);text('eligible',state.signals.filter(s=>s.side!=='WAIT').length);
  text('closed',state.trades.filter(t=>t.status==='CLOSED'&&t.entry_filled!==false).length);text('scan-count',state.signals.length);
  text('trade-mode',mode+' EXECUTION');text('build','Build '+(s.build||'pending')+(state.controls?.enabled?' · Local manual close enabled':' · Read only'));
  const options=state.signals.map(s=>s.symbol).sort();
  if(options.length){const signature=options.join(',');if($('symbol').dataset.options!==signature){
    $('symbol').innerHTML=options.map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('');
    $('symbol').dataset.options=signature;$('symbol').value=options.includes(selected)?selected:options[0];selected=$('symbol').value;
  }}
  $('trade-rows').innerHTML=state.trades.length?state.trades.map(t=>`<tr><td>${esc(new Date(t.opened*1000).toLocaleString())}</td><td>${esc(t.symbol)} <span class="pill ${t.side.toLowerCase()}">${esc(t.side)}</span> <span class="muted">${t.leverage||2}×</span></td><td>${esc(t.quantity)}</td><td>${price(t.entry)}</td><td>${price(t.stop)} / ${price(t.target)}</td><td class="${t.pnl>=0?'mint':t.pnl<0?'red':''}">${t.pnl!=null?money(t.pnl):'—'}</td><td><span class="pill ${esc(t.status.toLowerCase())}">${esc(t.entry_filled===false?'REJECTED':t.status)}</span></td><td>${t.status==='OPEN'&&state.controls?.enabled?`<button type="button" class="close-trade" data-close="${esc(t.id)}" ${state.controls.commands.some(c=>c.trade_id===t.id)?'disabled':''}>${state.controls.commands.some(c=>c.trade_id===t.id)?'Close requested':'Close at market'}</button>`:'—'}</td></tr>`).join(''):'<tr><td colspan="8" class="empty">No trades. The engine waits for qualified signals.</td></tr>';
  $('events').innerHTML=state.events.length?state.events.map(e=>`<div class="event"><time>${esc(new Date(e.ts*1000).toLocaleTimeString())}</time><span class="level ${esc(e.level)}">${esc(e.level)}</span><span>${esc(e.message)}</span></div>`).join(''):'<p class="empty">No events recorded.</p>';
  if(state.market)applyMarket(state.market);
  renderMarket();renderScanner();draw();
}
function renderScanner(){
  if(!state)return;
  const f=$('filter').value.toUpperCase(),rows=state.signals.filter(s=>s.symbol.includes(f)).sort((a,b)=>b.confidence-a.confidence);
  $('scanner-rows').innerHTML=rows.length?rows.map(s=>{
    const q=quoteFor(s.symbol),display=isDemo()?price(s.price):q?.last?price(q.last):'—';
    const suffix=!isDemo()&&q?.last_stale?' · stale':'';
    return `<tr><td>${esc(s.symbol.replace('USDT',''))}<span class="muted"> / USDT</span></td><td>${display}${suffix}<small class="signal-close">${isDemo()?'Synthetic':state.status.mode+' signal'} close ${price(s.price)}</small></td><td><span class="pill ${esc(s.side.toLowerCase())}">${esc(s.side)}</span></td><td>${s.trama!=null?price(s.trama):'—'}</td><td>${esc(s.trend_bias||'—')}</td><td>${esc(s.breakout||'NONE')}</td><td>${s.planned_target?price(s.planned_target)+' / '+price(s.planned_stop):(state.config.adaptive_calculator?'Calculated per trade':'Fixed on fill')}</td><td>${s.planned_gross_reward_ratio?s.planned_gross_reward_ratio.toFixed(2)+':1':'—'} / ${s.planned_leverage?s.planned_leverage+'×':'—'}</td><td class="reason"><span class="pill">${esc(s.entry_state||'WAITING_SIGNAL')}</span><br>${esc(s.reason)}${s.timeframes?'<br>'+esc(Object.entries(s.timeframes).map(([name,frame])=>name+': '+frame.trend).join(' · ')):''}${s.next_entry_after?'<br>Eligible after '+esc(new Date(s.next_entry_after*1000).toLocaleTimeString()):''}</td></tr>`;
  }).join(''):'<tr><td colspan="9" class="empty">No matching observations.</td></tr>';
}
function draw(){if(state){chart('price-chart',isDemo()?state.candles:(market?.source===source&&market?.symbol===selected?market.candles:[]),true);chart('equity-chart',state.equity)}}
async function refresh(){
  if(stateBusy)return;
  stateBusy=true;
  const chosen=selected,origin=source,controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),15000);
  let next;
  try{
    const response=await fetch('/api/state?symbol='+encodeURIComponent(chosen)+'&source='+origin,{cache:'no-store',signal:controller.signal});
    if(!response.ok)throw new Error('HTTP '+response.status);
    next=await response.json();
  }catch(error){
    text('connection','○ Dashboard connection interrupted');$('notice').classList.add('warning');
    text('notice','Local service request failed ('+(error.name==='AbortError'?'15s timeout':error.message)+'). Retrying automatically; displayed values may be stale.');
    return;
  }finally{clearTimeout(timeout);stateBusy=false;}
  if(chosen!==selected||origin!==source)return;
  state=next;
  try{render();}
  catch(error){
    text('connection','○ Service reachable · display error');$('notice').classList.add('warning');
    text('notice','Dashboard display error: '+error.message+'. Reload the page to load the latest dashboard.');
  }
}
async function refreshMarket(){
  if(marketBusy||!state||isDemo())return;
  marketBusy=true;const chosen=selected,origin=source;
  try{
    const response=await fetch('/api/market?symbol='+encodeURIComponent(chosen)+'&source='+origin);
    if(!response.ok)throw Error();
    const next=await response.json();if(chosen===selected&&origin===source)applyMarket(next);
  }catch{text('feed-meta','Market feed unavailable · values may be stale');$('feed-meta').classList.add('stale');}
  finally{marketBusy=false;}
}
$('symbol').addEventListener('change',()=>{selected=$('symbol').value;market=null;renderMarket();draw();refresh();refreshMarket()});
$('market-source').addEventListener('change',()=>{source=$('market-source').value;market=null;render();refresh();refreshMarket()});
$('filter').addEventListener('input',renderScanner);window.addEventListener('resize',draw);
document.querySelectorAll('.nav-link').forEach(link=>link.addEventListener('click',()=>{document.querySelectorAll('.nav-link').forEach(a=>a.classList.remove('selected'));link.classList.add('selected')}));
refresh();setInterval(refresh,3000);setInterval(refreshMarket,500);

$('trade-rows').addEventListener('click',async event=>{
  const button=event.target.closest('button[data-close]');if(!button)return;
  const trade=state.trades.find(t=>t.id===button.dataset.close);if(!trade||!state.controls?.enabled)return;
  if(!window.confirm(`Close ${trade.symbol} at MARKET on ${state.status.mode.toUpperCase()}? Fees and slippage apply.`))return;
  button.disabled=true;text('trade-action-message','Sending close request…');
  try{
    const response=await fetch('/api/close',{method:'POST',headers:{'Content-Type':'application/json','X-Helios-Token':state.controls.token},body:JSON.stringify({trade_id:trade.id})});
    if(!response.ok)throw new Error(`Close request rejected (${response.status}). Refresh and check engine/activity.`);
    text('trade-action-message','Close queued. The engine will confirm the exit in the trade log.');await refresh();
  }catch(error){text('trade-action-message',error.message);button.disabled=false;}
});

for(const action of ['start','stop'])$('engine-'+action).addEventListener('click',async()=>{
  if(!state.controls?.enabled)return;
  text('engine-action-message',action==='start'?'Checking account before starting…':'Stopping new entries…');
  try{
    const response=await fetch('/api/engine',{method:'POST',headers:{'Content-Type':'application/json','X-Helios-Token':state.controls.token},body:JSON.stringify({action})});
    if(!response.ok)throw new Error(`Engine request rejected (${response.status}); check the engine heartbeat.`);
    text('engine-action-message',action+' queued');await refresh();
  }catch(error){text('engine-action-message',error.message);}
});
