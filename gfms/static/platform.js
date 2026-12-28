/* Instructor controls and isolated simulation workspaces. Tokens stay in memory. */
(() => {
  let socket = null, socketToken = null, reconnect = null, workspaceRows = [], offset = 0;
  let workspacePending = null, loading = false, workspaceRequest = 0, lastSymbols = "", lastOrders = "";
  const liveSymbols = () => [...new Set([$('#order-symbol').value,...state.assets.map(a=>a.symbol)].filter(Boolean))].slice(0,8);
  function subscribe() { const symbols=liveSymbols(), key=JSON.stringify(symbols); if (socket?.readyState === 1 && key !== lastSymbols) { socket.send(JSON.stringify({symbols})); lastSymbols=key; } }
  const html = escapeHTML;
  const summary = (p) => `<p><strong>Workspace capital: ${dollars(p.total_value)}</strong> · Cash ${dollars(p.cash_balance)} · ${html(p.market_provider)}${p.clock ? ` · Simulation time ${new Date(p.clock*1000).toISOString().replace("T"," ").replace(".000Z"," UTC")}` : ''}</p>${!p.valuation_complete ? '<p class="negative">Incomplete valuation: stale or missing recorded prices.</p>' : ''}`;
  async function act(button, action) {
    if (!state.token) { openAuth(); return; }
    const generation = state.generation;
    button.disabled = true;
    try { await action(generation); }
    catch (e) { if (generation === state.generation) errorAt('#global-error', e.message); }
    finally { button.disabled = false; }
  }
  const current = (generation) => generation === state.generation && !!state.token;
  async function lists() {
    if (!state.token || loading) return;
    loading = true; const generation = state.generation;
    try {
      const [competitions, datasets, accounts] = await Promise.all([api('/competitions'), api('/replay/datasets'), api('/workspaces')]);
      if (!current(generation)) return;
      workspaceRows = accounts;
      $('#competition-list').innerHTML = competitions.length ? competitions.map(c => `<article class="workspace-card"><strong>${html(c.name)}</strong><p>${dollars(c.initial_cash)} · ${html(c.allowed_symbols.join(', ') || 'All enabled assets')}</p><small>${date(c.starts_at)} — ${date(c.ends_at)}</small><button class="button secondary small" data-join="${html(c.id)}" ${Date.now()/1000 >= c.ends_at ? 'disabled' : ''}>${c.account_id ? 'Open workspace' : 'Join competition'}</button></article>`).join('') : '<p>No competitions created yet.</p>';
      $('#dataset-list').innerHTML = datasets.length ? datasets.map(d => `<article class="workspace-card"><strong>${html(d.name)}</strong><p>${html(d.source)}</p><button class="button secondary small" data-replay="${html(d.id)}">Start new replay</button></article>`).join('') : '<p>No historical datasets imported yet.</p>';
      const selected = $('#workspace-select').value;
      $('#workspace-select').innerHTML = '<option value="">Choose a workspace</option>' + accounts.filter(a => a.scope !== 'personal').map(a => `<option value="${html(a.id)}">${html(a.scope.startsWith('competition:') ? (competitions.find(c => a.scope === 'competition:'+c.id)?.name || 'Competition') : 'Replay '+a.scope.slice(-8))}</option>`).join('');
      $('#workspace-select').value = selected;
      $$('[data-join]').forEach(b => b.onclick = () => act(b, async g => {
        const result = await api(`/competitions/${b.dataset.join}/join`, {method:'POST'});
        if (!current(g)) return; await lists(); if (!current(g)) return;
        $('#workspace-select').value = result.account_id; await loadWorkspace();
      }));
      $$('[data-replay]').forEach(b => b.onclick = () => act(b, async g => {
        const result = await api(`/replay/datasets/${b.dataset.replay}/runs`, {method:'POST'});
        if (!current(g)) return; await lists(); if (!current(g)) return;
        $('#workspace-select').value = result.account_id; await loadWorkspace();
      }));
    } finally { loading = false; }
  }
  async function loadWorkspace() {
    const id = $('#workspace-select').value, generation = state.generation, request = ++workspaceRequest;
    $('#workspace-summary').textContent = ''; $('#workspace-orders').textContent = '';
    $('#competition-ranking').textContent = ''; $('#replay-advance').hidden = true;
    if (!id || !state.token) return;
    const p = await api(`/workspaces/${id}`);
    if (!current(generation) || request !== workspaceRequest) return;
    $('#workspace-summary').innerHTML = summary(p) + table(['ASSET','SHARES','MARK','DELTA (SHARES)','GAMMA'], p.holdings.map(h => [html(h.symbol),h.quantity,dollars(h.price),h.delta_shares,h.gamma]));
    $('#replay-advance').hidden = !p.clock;
    $('#workspace-note').textContent = p.clock ? `Recorded symbols: ${p.symbols.join(', ')}. Only quotes at or before the simulation clock are used. Advance manually; orders need a fresh recorded quote at that time.` : 'Competition trading follows the instructor’s dates and asset rules. Capital is isolated from your personal portfolio.';
    $('#workspace-orders').innerHTML = table(['ASSET','SIDE / TYPE','QTY','STATUS','ACTION'], p.orders.map(o => [html(o.symbol),html(o.side+' / '+o.type),o.quantity,html(o.status+(o.rejection_code ? ' · '+o.rejection_code : '')),o.status === 'OPEN' ? `<button class="text-button" data-cancel="${html(o.id)}">Cancel</button>` : '—']));
    const scope = workspaceRows.find(a => a.id === id)?.scope;
    if (scope?.startsWith('competition:')) {
      const ranks = await api(`/competitions/${scope.split(':')[1]}/leaderboard`);
      if (!current(generation) || request !== workspaceRequest) return;
      $('#competition-ranking').innerHTML = `<h3>Competition Sharpe ranking ${ranks.length === 0 ? '— NO PARTICIPANTS' : ranks[0]?.final ? '— FINAL' : '— PROVISIONAL'}</h3><p>${ranks[0]?.final ? 'Frozen at the competition deadline. Later prices do not change these standings.' : 'Ranks can change until the competition ends.'} Participants without sufficient eligible history remain unranked.</p>` + table(['RANK','TRADER','SHARPE / ELIGIBILITY'],ranks.map(r => [r.rank || '—',html(r.alias)+(r.is_you ? ' (you)' : ''),r.sharpe == null ? html(r.reason) : r.sharpe.toFixed(3)]));
    }
  }
  async function admin() {
    const generation = state.generation;
    const allowed = !!state.user?.is_admin;
    $('#admin-nav').hidden = !allowed; $('#admin-content').hidden = !allowed;
    $('#admin-message').textContent = allowed ? 'Changes apply immediately. Administrator roles are managed by the local operator.' : 'Administrator access required.';
    if (!allowed || state.view !== 'admin') return;
    const [users, assets, audit] = await Promise.all([api(`/admin/users?offset=${offset}`), api(`/admin/assets?offset=${offset}`), api('/admin/audit')]);
    if (!current(generation)) return;
    $('#admin-users').innerHTML = users.map(u => `<div class="admin-row"><span>${html(u.email)}${u.is_admin ? ' · ADMIN' : ''}</span><button class="button secondary small" data-user="${html(u.id)}" data-active="${!u.active}" ${u.is_admin ? 'disabled' : ''}>${u.active ? 'Disable' : 'Enable'}</button></div>`).join('') || '<p>No users on this page.</p>';
    $('#admin-assets').innerHTML = assets.map(a => `<div class="admin-row"><span>${html(a.symbol)} · ${html(a.name)}</span><button class="button secondary small" data-asset="${html(a.symbol)}" data-active="${!a.active}">${a.active ? 'Disable' : 'Enable'}</button></div>`).join('') || '<p>No assets on this page.</p>';
    $('#admin-audit').innerHTML = table(['TIME','ACTION','TARGET'],audit.map(a => [date(a.created_at),html(a.action),html(a.target)]));
    $$('[data-user], [data-asset]').forEach(b => b.onclick = () => act(b, async g => {
      await api(`/admin/${b.dataset.user ? 'users/'+b.dataset.user : 'assets/'+b.dataset.asset}`,{method:'PATCH',body:JSON.stringify({active:b.dataset.active === 'true'})});
      if (current(g)) await admin();
    }));
  }
  $('#admin-prev').onclick = () => { offset = Math.max(0,offset-100); admin().catch(e => errorAt('#global-error',e.message)); };
  $('#admin-next').onclick = () => { offset += 100; admin().catch(e => errorAt('#global-error',e.message)); };
  $('#workspace-select').onchange = () => { loadWorkspace().catch(e => errorAt('#global-error',e.message)); };
  $('#workspace-refresh').onclick = () => act($('#workspace-refresh'),loadWorkspace);
  $('#replay-advance').onclick = () => act($('#replay-advance'),async g => {
    await api(`/workspaces/${$('#workspace-select').value}/advance`,{method:'POST'});
    if (current(g)) await loadWorkspace();
  });
  $('#workspace-order').onsubmit = e => {
    e.preventDefault(); const button=e.target.querySelector('button');
    act(button,async g => {
      const account = $('#workspace-select').value;
      if (!account) throw new Error('Choose a workspace first.');
      const body=Object.fromEntries(new FormData(e.target)); body.quantity=Number(body.quantity);
      body.trigger_price=body.type === 'MARKET' ? null : body.trigger_price;
      workspacePending ||= {account, body, key:crypto.randomUUID()};
      try {
        const result=await api(`/workspaces/${workspacePending.account}/orders`,{method:'POST',headers:{'Idempotency-Key':workspacePending.key},body:JSON.stringify(workspacePending.body)});
        if (!current(g)) return;
        workspacePending=null; notice(`Workspace order: ${result.status}${result.rejection_code ? ' · '+result.rejection_code : ''}`);
        await loadWorkspace();
      } catch(err) { if (err.code) workspacePending=null; throw err; }
      finally { if (current(g)) { button.textContent=workspacePending ? 'Retry pending workspace order' : 'Submit workspace order'; $('#workspace-select').disabled=!!workspacePending; } }
    });
  };
  document.addEventListener('click', e => {
    const b=e.target.closest('[data-cancel]'); if (!b) return;
    act(b,async g => { await api(`/orders/${b.dataset.cancel}/cancel`,{method:'POST'}); if (current(g)) { await loadActivity(); await loadWorkspace(); } });
  });
  $('#competition-form').onsubmit=e => {
    e.preventDefault(); act(e.target.querySelector('button'),async g => {
      const f=Object.fromEntries(new FormData(e.target));
      await api('/admin/competitions',{method:'POST',body:JSON.stringify({name:f.name,initial_cash:f.initial_cash,allowed_symbols:f.symbols.split(',').map(s=>s.trim().toUpperCase()).filter(Boolean),starts_at:Math.floor(new Date(f.starts).getTime()/1000),ends_at:Math.floor(new Date(f.ends).getTime()/1000)})});
      if (current(g)) { notice('Competition created.'); await admin(); }
    });
  };
  $('#replay-import').onsubmit=e => {
    e.preventDefault(); act(e.target.querySelector('button'),async g => {
      const file=$('#replay-file').files[0]; if (!file || file.size>2000000) throw new Error('Choose a JSON file smaller than 2 MB.');
      const body=JSON.parse(await file.text()); if (!current(g)) return;
      await api('/admin/replay/datasets',{method:'POST',body:JSON.stringify(body)});
      if (current(g)) { notice('Historical dataset imported.'); await admin(); }
    });
  };
  $('#order-symbol').addEventListener('change',subscribe);
  $('#order-type').onchange=renderTicket; $('#trigger-price').oninput=renderTicket;
  function live() {
    if (!state.token || socketToken === state.token) return;
    if (socket) socket.close();
    socketToken=state.token;
    const generation=state.generation, ws=new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/live`);
    socket=ws; $('#live-status').textContent='Live updates: connecting';
    ws.onopen=()=> { if (current(generation)) { const symbols=liveSymbols(); lastSymbols=JSON.stringify(symbols); ws.send(JSON.stringify({token:state.token,symbols})); } else ws.close(); };
    ws.onmessage=async e=> {
      if (!current(generation) || socket!==ws) return;
      const data=JSON.parse(e.data);
      if (data.type!=='update') return;
      const fingerprint=JSON.stringify(data.orders.map(o=>[o.id,o.status]));
      if (fingerprint !== lastOrders) {
        try { const trades=await api('/trades?limit=5'); if (!current(generation) || socket!==ws) return; state.trades=trades.items; lastOrders=fingerprint; } catch { /* Next push retries. */ }
      }
      if (!current(generation) || socket!==ws) return;
      state.portfolio=data.portfolio;
      data.quotes.forEach(q=>state.quotes[q.symbol]=q);
      $('#live-status').textContent=`Server update ${new Date(data.timestamp*1000).toLocaleTimeString()}`;
      render();
    };
    ws.onclose=e=> { if (socket!==ws) return; if (e.code===1008 && current(generation)) { resetSession(); openAuth(); return; } socket=null; socketToken=null; $('#live-status').textContent='Live updates: disconnected'; if (current(generation)) reconnect=setTimeout(live,5000); };
  }
  window.addEventListener('gfms:refresh',()=> { $('#equity-exposure').innerHTML=state.portfolio?.holdings.length ? table(['UNDERLYING','SHARES','DELTA (SHARES)','GAMMA'],state.portfolio.holdings.map(h=>[html(h.symbol),h.quantity,h.delta_shares,h.gamma])) : '<div class="empty">No equity positions.</div>'; $('#admin-nav').hidden=!state.user?.is_admin; live(); subscribe(); if (state.view === 'workspaces' && !workspaceRows.length) lists().catch(e=>errorAt('#global-error',e.message)); if (state.view === 'admin' && $('#admin-content').hidden) admin().catch(e=>errorAt('#global-error',e.message)); });
  window.addEventListener('gfms:view',()=> { const work=state.view==='workspaces' ? lists() : admin(); work.catch(e=>errorAt('#global-error',e.message)); });
  window.addEventListener('gfms:signout',()=> {
    clearTimeout(reconnect); socketToken=null; const old=socket; socket=null; old?.close(); workspaceRequest++;
    workspaceRows=[]; workspacePending=null; lastOrders=""; $('#workspace-select').disabled=false;
    $('#workspace-select').innerHTML='<option value="">Choose a workspace</option>';
    ['#admin-users','#admin-assets','#admin-audit','#workspace-summary','#workspace-orders','#competition-ranking'].forEach(s=>$(s).textContent='');
    $('#competition-list').textContent='Sign in to view competitions.'; $('#dataset-list').textContent='Sign in to view datasets.';
    $('#admin-content').hidden=true; $('#admin-nav').hidden=true; $('#replay-advance').hidden=true; $('#live-status').textContent='Live updates: sign in';
  });
})();
