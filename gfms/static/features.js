/* Account research and gamification. All results originate in authenticated APIs. */
(() => {
  let analyticsData = null, challenges = null, requestId = 0;
  const percent = (value) => value == null ? '—' : `${value.toFixed(2)}%`;
  function chart(history, target) {
    if (!history?.length) {
      $(target).innerHTML = '<div class="chart-empty"><span class="chart-empty-icon">⌁</span><strong>Your performance story starts here.</strong><p>Save a valuation to build your equity curve over time.</p><span>Actual observations. No simulated history.</span></div>'; return;
    }
    const width = 900, height = 205, padding = 35;
    const values = history.map((h) => Number(h.value)), min = Math.min(...values), max = Math.max(...values);
    const spread = Math.max(max - min, max * .005, 1);
    const x = (i) => padding + (values.length === 1 ? .5 : i / (values.length - 1)) * (width - padding * 2);
    const y = (value) => 22 + (max + spread * .2 - value) / (spread * 1.4) * (height - 50);
    const points = values.map((v, i) => `${x(i)},${y(v)}`).join(' ');
    const grid = [35,80,125,170].map((yy) => `<line x1="20" y1="${yy}" x2="880" y2="${yy}" stroke="#2c3931" stroke-dasharray="3 6"/>`).join('');
    $(target).innerHTML = `<div class="chart-summary"><strong>${dollars(values.at(-1))}</strong><span>${history.length} saved day${history.length === 1 ? '' : 's'}</span></div><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Portfolio equity curve from ${history.length} saved daily observations">${grid}${values.length > 1 ? `<polygon points="${x(0)},185 ${points} ${x(values.length-1)},185" fill="#168760" fill-opacity=".12"/><polyline points="${points}" fill="none" stroke="#47b78a" stroke-width="3" stroke-linejoin="round"/>` : ''}${values.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="4" fill="#76d0a9"><title>${escapeHTML(history[i].day)}: ${dollars(v)}</title></circle>`).join('')}</svg><div class="chart-axis"><span>${escapeHTML(history[0].day)}</span><span>${history.length === 1 ? 'One observation · save again on another day' : escapeHTML(history.at(-1).day)}</span></div>`;
  }
  function renderResearch() {
    const data = analyticsData;
    chart(data?.history, '#overview-chart'); chart(data?.history, '#risk-chart');
    $('#risk-return').textContent = percent(data?.observed_return_pct);
    $('#risk-drawdown').textContent = percent(data?.max_drawdown_pct);
    $('#risk-sharpe').textContent = data?.sharpe == null ? '—' : data.sharpe.toFixed(3);
    $('#observation-count').textContent = `${data?.observations || 0} OBSERVATIONS`;
    $('#analytics-method').textContent = data ? `${data.sharpe_reason || 'Sharpe available.'} ${data.methodology}` : 'Sign in and save a valuation. No history is backfilled.';
    const badges = challenges?.badges || [
      {name:'First execution', description:'Complete your first filled order.', xp:100, target:1, progress:0},
      {name:'Full cycle', description:'Complete a sell order after opening a position.', xp:150, target:1, progress:0},
      {name:'Consistent analyst', description:'Save portfolio observations on five different UTC days.', xp:250, target:5, progress:0}];
    $('#challenge-cards').innerHTML = badges.map((badge,i) => `<article class="panel challenge-card ${badge.earned_at ? 'earned' : ''}"><div class="badge-emblem">${['↗','⇄','◇','◎','⌖'][i] || '◇'}</div><span class="pill">${badge.earned_at ? 'EARNED' : 'IN PROGRESS'}</span><h2>${escapeHTML(badge.name)}</h2><p>${escapeHTML(badge.description)}</p><p>${escapeHTML(badge.lesson || "Sign in to load this guided lesson.")}</p><p><strong>Next action:</strong> ${escapeHTML(badge.action || "Connect your account to begin.")}</p><p role="status">${escapeHTML(badge.feedback || "No verified progress yet.")}</p><a class="button secondary small" href="#${escapeHTML(badge.view || "overview")}">Open workspace ↗</a><progress max="${badge.target}" value="${badge.earned_at ? badge.target : badge.progress}"></progress><div class="challenge-foot"><span>${badge.earned_at ? 'Completed' : `${badge.progress} / ${badge.target}`}</span><strong>+${badge.xp} XP</strong></div></article>`).join('');
    const xp = challenges?.xp || 0, level = challenges?.level || 1;
    $('#xp-value').textContent = `${xp} XP`; $('#level-number').textContent = `LEVEL ${level}`;
    $('#xp-progress').value = xp % 250; $('#xp-next').textContent = `${250 - xp % 250} XP to level ${level+1}`;
    $('#league-toggle').textContent = challenges?.league_alias ? 'Leave league' : 'Join league ↗';
  }
  async function loadFeatures() {
    const id = ++requestId, generation = state.generation;
    if (!state.token) { analyticsData = null; challenges = null; renderResearch(); $('#league-table').innerHTML = '<div class="empty">Sign in to view the practice league.</div>'; return; }
    try {
      const [a,c] = await Promise.all([api('/analytics'), api('/challenges/evaluate', {method:'POST'})]);
      if (id !== requestId || generation !== state.generation) return;
      analyticsData = a; challenges = c; renderResearch();
      if (state.view === 'league') await loadLeague();
    } catch (error) { if (generation === state.generation) errorAt('#global-error', error.message); }
  }
  async function loadLeague() {
    if (!state.token) return;
    const generation = state.generation;
    try {
      const data = await api('/leaderboard');
      if (generation !== state.generation) return;
      $('#league-table').classList.remove('empty');
      $('#league-table').innerHTML = data.items.length ? table(['RANK','TRADER','SHARPE','OBSERVATIONS','ELIGIBILITY'], data.items.map((row) => [
        row.rank || '—', `${escapeHTML(row.alias.slice(0,15))}${row.is_you ? ' <span class="pill">YOU</span>' : ''}`, row.sharpe == null ? '—' : row.sharpe.toFixed(3), row.observations,
        row.rank ? '<span class="positive">Eligible</span>' : escapeHTML(row.reason),
      ])) : '<div class="empty"><span class="empty-icon">≋</span><strong>The field is open.</strong><p>Join the practice league to share your observed score.</p></div>';
    } catch (error) { if (generation === state.generation) errorAt('#global-error', error.message); }
  }
  $$('.capture-snapshot').forEach((button) => button.addEventListener('click', async () => {
    if (!state.token) { openAuth(); return; }
    const generation = state.generation;
    $$('.capture-snapshot').forEach((b) => b.disabled = true);
    try { await api('/analytics/snapshots', {method:'POST'}); if (generation !== state.generation) return; await loadFeatures(); if (generation !== state.generation) return; notice('Valuation saved. Today’s latest observation is now on your equity curve.'); }
    catch (error) { if (generation !== state.generation) return; errorAt('#global-error', error.code === 'INCOMPLETE_VALUATION' ? 'Cannot save a valuation with stale or unavailable quotes.' : error.message); }
    finally { $$('.capture-snapshot').forEach((b) => b.disabled = false); }
  }));
  $('#options-form').addEventListener('submit', async (event) => {
    event.preventDefault(); if (!state.token) { openAuth(); return; }
    const body = Object.fromEntries([...new FormData(event.target)].map(([k,v]) => [k,Number(v)]));
    const button = event.target.querySelector('button'); button.disabled = true; errorAt('#options-error');
    const generation = state.generation;
    try {
      const data = await api('/options/calculate', {method:'POST', body:JSON.stringify(body)});
      if (generation !== state.generation) return;
      $('#option-results').classList.remove('empty');
      $('#option-results').innerHTML = `<div class="option-prices"><div><span>EUROPEAN CALL</span><strong>${dollars(data.call.price)}</strong></div><div><span>EUROPEAN PUT</span><strong>${dollars(data.put.price)}</strong></div></div>` + table(['GREEK','CALL','PUT'], [['Delta',data.call.delta.toFixed(6),data.put.delta.toFixed(6)],['Gamma',data.call.gamma.toFixed(6),data.put.gamma.toFixed(6)]]);
    } catch (error) { if (generation === state.generation) errorAt('#options-error', error.message); }
    finally { button.disabled = false; }
  });
  $('#league-toggle').addEventListener('click', async () => {
    if (!state.token) { openAuth(); return; }
    $('#league-toggle').disabled = true;
    try { await api('/leaderboard/join', {method: challenges?.league_alias ? 'DELETE' : 'POST'}); await loadFeatures(); await loadLeague(); }
    catch (error) { errorAt('#global-error', error.message); }
    finally { $('#league-toggle').disabled = false; }
  });
  window.addEventListener('gfms:signout', () => {
    requestId++; analyticsData = null; challenges = null;
    $('#option-results').classList.add('empty');
    $('#option-results').textContent = 'Sign in to calculate theoretical option values.';
    errorAt('#options-error');
    renderResearch();
  });
  window.addEventListener('gfms:refresh', loadFeatures);
  window.addEventListener('gfms:view', () => { if (state.view === 'league') loadLeague(); });
  renderResearch();
})();
