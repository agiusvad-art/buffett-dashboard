(() => {
  'use strict';
  const dataset = window.BUFFETT_DASHBOARD_DATA || {meta:{mode:'error',as_of:null}, stocks:[]};
  const state = {query:'', signal:'all', sector:'all', sort:'score-desc'};
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
  const n = (v, digits=1) => Number.isFinite(Number(v)) ? Number(v).toFixed(digits) : '—';
  const pct = (v, digits=1) => Number.isFinite(Number(v)) ? `${(Number(v)*100).toFixed(digits)}%` : '—';
  const multiple = v => Number.isFinite(Number(v)) ? `${Number(v).toFixed(1)}×` : '—';
  const money = v => Number.isFinite(Number(v)) ? new Intl.NumberFormat('en-US',{style:'currency',currency:dataset.meta.currency||'USD',maximumFractionDigits:2}).format(v) : '—';
  const cls = signal => ({'Potential Buy':'buy','Watch':'watch','Hold':'hold','Review / Avoid':'review','Manual Review':'manual'})[signal] || 'review';

  function nextMonday(){const d=new Date();const days=(8-d.getUTCDay())%7||7;d.setUTCDate(d.getUTCDate()+days);return d.toLocaleDateString('en-GB',{day:'2-digit',month:'short',timeZone:'UTC'});}
  function current(){
    const q=state.query.toLowerCase();
    let rows=dataset.stocks.filter(x => (!q || `${x.ticker} ${x.name}`.toLowerCase().includes(q)) && (state.signal==='all'||x.recommendation===state.signal) && (state.sector==='all'||x.sector===state.sector));
    rows.sort((a,b)=> state.sort==='score-desc'?b.overall_score-a.overall_score:state.sort==='mos-desc'?(b.margin_of_safety??-9)-(a.margin_of_safety??-9):state.sort==='quality-desc'?b.scores.quality-a.scores.quality:String(a.ticker).localeCompare(b.ticker));
    return rows;
  }
  function populateSummary(){
    const s=dataset.stocks, buys=s.filter(x=>x.recommendation==='Potential Buy').length;
    const med = arr => {const a=arr.filter(Number.isFinite).sort((x,y)=>x-y); if(!a.length)return null; const m=Math.floor(a.length/2);return a.length%2?a[m]:(a[m-1]+a[m])/2;};
    $('kpiScreened').textContent=s.length;
    $('kpiUniverse').textContent=`${dataset.meta.universe_size||s.length} in universe`;
    $('kpiBuy').textContent=buys;
    $('kpiQuality').textContent=n(med(s.map(x=>Number(x.scores.quality))),0);
    $('kpiMos').textContent=pct(med(s.map(x=>Number(x.margin_of_safety))));
    $('kpiRefresh').textContent=nextMonday();
    $('asOf').textContent=`As of ${dataset.meta.as_of ? new Date(dataset.meta.as_of).toLocaleString('en-GB',{dateStyle:'medium',timeStyle:'short'}) : '—'}`;
    const isDemo=dataset.meta.mode!=='live';
    $('dataStatus').textContent=isDemo?'Illustrative data':`Live · ${dataset.meta.success_count||s.length} refreshed`;
    $('dataStatus').classList.toggle('demo',isDemo);
    $('demoNotice').hidden=!isDemo;
    const sectors=[...new Set(s.map(x=>x.sector).filter(Boolean))].sort();
    $('sectorFilter').insertAdjacentHTML('beforeend',sectors.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join(''));
  }
  function renderTable(){
    const rows=current(); $('emptyState').hidden=rows.length>0;
    $('stockRows').innerHTML=rows.map(x=>{
      const delta=Number(x.score_change); const move=Number.isFinite(delta)?`${delta>0?'+':''}${n(delta,1)}`:'New';
      return `<tr>
        <td><div class="company-cell"><span class="ticker-badge">${esc(x.ticker).slice(0,5)}</span><span><strong>${esc(x.name)}</strong><small>${esc(x.ticker)} · ${esc(x.sector)}</small></span></div></td>
        <td><span class="signal ${cls(x.recommendation)}">${esc(x.recommendation)}</span></td>
        <td><div class="score"><span>${n(x.overall_score,0)}</span><span class="score-bar"><i style="width:${Math.max(0,Math.min(100,x.overall_score))}%"></i></span></div></td>
        <td>${n(x.scores.quality,0)}</td><td>${pct(x.metrics.owner_earnings_yield)}</td>
        <td class="${(x.margin_of_safety??0)>=0?'positive':'negative'}">${pct(x.margin_of_safety)}</td>
        <td class="${delta>0?'positive':delta<0?'negative':'muted'}">${move}</td>
        <td><button class="details-button" data-ticker="${esc(x.ticker)}" aria-label="View ${esc(x.ticker)} rationale">→</button></td></tr>`;
    }).join('');
    $('chartCount').textContent=`${rows.length} companies shown`;
    document.querySelectorAll('.details-button').forEach(b=>b.addEventListener('click',()=>openDrawer(b.dataset.ticker)));
    renderChart(rows);
  }
  function renderChart(rows){
    const host=$('scatterPlot'), W=1120,H=390,p={l:60,r:25,t:28,b:48};
    const x=v=>p.l+(Math.max(0,Math.min(100,v))/100)*(W-p.l-p.r);
    const y=v=>p.t+((.75-Math.max(-.75,Math.min(.75,v)))/1.5)*(H-p.t-p.b);
    const xTicks=[0,25,50,75,100],yTicks=[-.5,-.25,0,.25,.5];
    let svg=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">`;
    xTicks.forEach(t=>svg+=`<line class="grid-line" x1="${x(t)}" y1="${p.t}" x2="${x(t)}" y2="${H-p.b}"/><text class="axis-text" x="${x(t)}" y="${H-22}" text-anchor="middle">${t}</text>`);
    yTicks.forEach(t=>svg+=`<line class="grid-line" x1="${p.l}" y1="${y(t)}" x2="${W-p.r}" y2="${y(t)}"/><text class="axis-text" x="48" y="${y(t)+4}" text-anchor="end">${Math.round(t*100)}%</text>`);
    svg+=`<line class="threshold" x1="${x(75)}" y1="${p.t}" x2="${x(75)}" y2="${H-p.b}"/><line class="threshold" x1="${p.l}" y1="${y(.15)}" x2="${W-p.r}" y2="${y(.15)}"/><text class="zone-label" x="${x(78)}" y="${y(.58)}">PREFERRED ZONE</text><text class="axis-title" x="${(p.l+W-p.r)/2}" y="${H-3}" text-anchor="middle">BUSINESS QUALITY SCORE →</text><text class="axis-title" transform="translate(13 ${(p.t+H-p.b)/2}) rotate(-90)" text-anchor="middle">MARGIN OF SAFETY →</text>`;
    rows.filter(r=>Number.isFinite(r.margin_of_safety)).forEach(r=>{const c={'buy':'#1f5b43','watch':'#b78a3d','hold':'#3d6478','review':'#9f4d43','manual':'#9f4d43'}[cls(r.recommendation)];svg+=`<g data-chart-ticker="${esc(r.ticker)}"><circle class="point" cx="${x(r.scores.quality)}" cy="${y(r.margin_of_safety)}" r="7" fill="${c}"/><text class="point-label" x="${x(r.scores.quality)+10}" y="${y(r.margin_of_safety)+4}">${esc(r.ticker)}</text></g>`});
    host.innerHTML=svg+'</svg>'; host.querySelectorAll('[data-chart-ticker]').forEach(g=>g.addEventListener('click',()=>openDrawer(g.dataset.chartTicker)));
  }
  function openDrawer(ticker){
    const x=dataset.stocks.find(s=>s.ticker===ticker); if(!x)return;
    const rows=[['Business quality',x.scores.quality],['Durability',x.scores.durability],['Balance sheet',x.scores.balance_sheet],['Valuation',x.scores.valuation]];
    const metrics=[['Price',money(x.metrics.price)],['Intrinsic value',money(x.metrics.intrinsic_value)],['ROE',pct(x.metrics.roe)],['FCF margin',pct(x.metrics.fcf_margin)],['FCF conversion',multiple(x.metrics.fcf_conversion)],['Revenue CAGR',pct(x.metrics.revenue_cagr)],['Net debt / FCF',multiple(x.metrics.net_debt_to_fcf)],['Trailing P/E',multiple(x.metrics.trailing_pe)]];
    $('drawerContent').innerHTML=`<span class="drawer-kicker">${esc(x.ticker)} · ${esc(x.sector)}</span><h2 id="drawerTitle">${esc(x.name)}</h2><div class="drawer-sub">Data date ${esc(x.data_date||'—')} · Completeness ${n(x.data_completeness,0)}%</div>
      <div class="drawer-summary"><span class="signal ${cls(x.recommendation)}">${esc(x.recommendation)}</span><p>${esc(x.summary)}</p></div>
      <section class="drawer-section"><h3>Why the model says this</h3><div class="reason-list">${(x.positives||[]).map(r=>`<div class="reason">✓ ${esc(r)}</div>`).join('')}${(x.risks||[]).map(r=>`<div class="reason risk">! ${esc(r)}</div>`).join('')}</div></section>
      <section class="drawer-section"><h3>Score breakdown</h3>${rows.map(r=>`<div class="score-row"><span>${r[0]}</span><div><i style="width:${Math.max(0,Math.min(100,r[1]))}%"></i></div><strong>${n(r[1],0)}</strong></div>`).join('')}</section>
      <section class="drawer-section"><h3>Key evidence</h3><div class="metric-grid">${metrics.map(r=>`<div class="metric"><span>${r[0]}</span><strong>${r[1]}</strong></div>`).join('')}</div></section>
      <section class="drawer-section"><h3>What to verify before acting</h3><p class="drawer-sub">Read the latest annual and quarterly filings; assess competitive advantage, management incentives, cyclicality, material litigation and whether reported capital expenditure is a reasonable maintenance-capex proxy.</p>${x.source_url?`<a class="source-link" href="${esc(x.source_url)}" target="_blank" rel="noopener">Open company filings / investor source ↗</a>`:''}</section>`;
    $('drawerBackdrop').hidden=false; $('detailDrawer').classList.add('open'); $('detailDrawer').setAttribute('aria-hidden','false');
  }
  function closeDrawer(){$('detailDrawer').classList.remove('open');$('detailDrawer').setAttribute('aria-hidden','true');setTimeout(()=>$('drawerBackdrop').hidden=true,240);}
  function exportCsv(){
    const rows=current(), cols=['ticker','name','sector','recommendation','overall_score','quality_score','owner_earnings_yield','margin_of_safety','summary'];
    const q=v=>`"${String(v??'').replace(/"/g,'""')}"`;
    const csv=[cols.join(','),...rows.map(x=>[x.ticker,x.name,x.sector,x.recommendation,x.overall_score,x.scores.quality,x.metrics.owner_earnings_yield,x.margin_of_safety,x.summary].map(q).join(','))].join('\n');
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download=`buffett-screen-${(dataset.meta.as_of||'current').slice(0,10)}.csv`;a.click();URL.revokeObjectURL(a.href);
  }
  [['searchInput','input',e=>state.query=e.target.value],['signalFilter','change',e=>state.signal=e.target.value],['sectorFilter','change',e=>state.sector=e.target.value],['sortSelect','change',e=>state.sort=e.target.value]].forEach(([id,ev,fn])=>$(id).addEventListener(ev,e=>{fn(e);renderTable()}));
  $('exportCsv').addEventListener('click',exportCsv); $('drawerClose').addEventListener('click',closeDrawer); $('drawerBackdrop').addEventListener('click',closeDrawer); document.addEventListener('keydown',e=>{if(e.key==='Escape')closeDrawer()});
  populateSummary(); renderTable();
})();
