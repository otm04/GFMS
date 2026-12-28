'use strict';
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const state = {token: null, user: null, portfolio: null, assets: [], quotes: {}, trades: [],
  side: 'BUY', view: 'overview', authMode: 'login', activity: 'orders', page: 0,
  provider: 'demo', quoteMaxAge: 120, loading: false, submitting: false, pendingOrder: null, generation: 0};
const dollars = (value) => value == null ? '—' : new Intl.NumberFormat('en-US',
  {style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2}).format(Number(value));
const signed = (value) => value == null ? '—' : (Number(value) > 0 ? '+' : '') + dollars(value);
const date = (value) => new Date(value * 1000).toLocaleString('en-US',
  {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'});
const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g,
  (char) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
const messages = {
  OUTSIDE_TRADING_SESSION: 'Valuations are saved during US regular trading sessions. Sharpe uses completed sessions with a valuation in the final hour.',
  ADMIN_REQUIRED: 'Administrator access is required.', ACCOUNT_DISABLED: 'This account is disabled. Contact the administrator.',
  COMPETITION_CLOSED: 'This competition is not open for trading.', COMPETITION_ASSET_RESTRICTED: 'This asset is outside the competition rules.',
  REPLAY_COMPLETE: 'You have reached the final recorded timestamp.', REPLAY_CLOCK_CHANGED: 'The simulation advanced during this request. Try again.',
  REGISTER_DATASET_ASSETS_FIRST: 'Load the dataset symbols using market search before importing.',
  CANNOT_DISABLE_ADMIN: 'Administrator accounts cannot be disabled from this screen.',

  CATALOG_UNAVAILABLE: 'The stock catalog is temporarily unavailable. Try again shortly.',
  EMAIL_ALREADY_REGISTERED: 'An account with this email already exists. Sign in instead.',
  INVALID_CREDENTIALS: 'The email or password is incorrect.',
  INVALID_SESSION: 'Your session has expired. Please sign in again.',
  AUTHENTICATION_REQUIRED: 'Sign in to access your account.',
  INSUFFICIENT_FUNDS: 'Insufficient buying power for this order.',
  INSUFFICIENT_SHARES: 'Insufficient shares available to sell.',
  STALE_QUOTE: 'The reference quote is stale. Refresh prices before trading.',
  MARKET_DATA_UNAVAILABLE: 'Market data is unavailable. Please try again later.',
  ASSET_NOT_AVAILABLE: 'This asset is not available for trading.',
  IDEMPOTENCY_CONFLICT: 'This request conflicts with a previous order. Refresh your account.',
};

async function api(path, options = {}) {
  const headers = {'Content-Type': 'application/json', ...options.headers};
  const requestToken = state.token;
  if (requestToken) headers.Authorization = `Bearer ${requestToken}`;
  const {timeoutMs = 15000, ...fetchOptions} = options;
  let response;
  try { response = await fetch(`/api${path}`, {...fetchOptions, headers, signal: AbortSignal.timeout(timeoutMs)}); }
  catch { throw new Error('Connection interrupted. Check that the local server is running and try again.'); }
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const code = data?.error?.code;
    if ((response.status === 401 || code === 'ACCOUNT_DISABLED') && requestToken && state.token === requestToken) { resetSession(); openAuth('login'); }
    const error = new Error(messages[code] || (code === 'VALIDATION_ERROR'
      ? (data.error.fields || []).map((field) => field.message).join(' · ')
      : `Request failed (${response.status}). Please try again.`));
    error.code = code;
    throw error;
  }
  return data;
}
function notice(message) {
  $('#toast').textContent = message; $('#toast').hidden = false;
  clearTimeout(notice.timer); notice.timer = setTimeout(() => { $('#toast').hidden = true; }, 5500);
}
function errorAt(selector, message = '') {
  $(selector).textContent = message; $(selector).hidden = !message;
}
async function health() {
  try {
    const data = await api('/health'); state.provider = data.market_provider;
    state.quoteMaxAge = data.quote_max_age_seconds || 120;
    $('#connection').classList.remove('offline'); $('#connection').innerHTML = '<i></i> System connected';
    $('#mode-label').textContent = data.market_provider === 'demo' ? 'DEMO ENVIRONMENT' : 'PAPER TRADING';
    $('#mode-description').textContent = data.market_provider === 'demo'
      ? 'Synthetic reference prices · Virtual capital' : 'Finnhub quotes · Virtual capital';
  } catch {
    $('#connection').classList.add('offline'); $('#connection').innerHTML = '<i></i> Server offline';
    $('#mode-description').textContent = 'Server unavailable. Start the backend and refresh.';
  }
}
function openAuth(mode = 'login') {
  state.authMode = mode;
  const register = mode === 'register';
  $('#auth-title').textContent = register ? 'Your next move.' : 'Welcome back.';
  $('#auth-description').textContent = register
    ? 'Create a trading account with $100,000 in virtual capital.'
    : 'Sign in to manage your portfolio and execute trades.';
  $('#auth-submit').textContent = register ? 'Create trading account ↗' : 'Sign in to GFMS ↗';
  $('#password').autocomplete = register ? 'new-password' : 'current-password';
  $('#password-hint').hidden = !register;
  $$('[data-auth]').forEach((b) => b.classList.toggle('active', b.dataset.auth === mode));
  errorAt('#auth-error');
  if (!$('#auth-dialog').open) $('#auth-dialog').showModal();
}
function resetSession() {
  state.generation++; state.token = null; state.user = null; state.portfolio = null;
  state.assets = []; state.quotes = {}; state.trades = []; state.pendingOrder = null;
  state.page = 0; state.side = 'BUY';
  $('#quantity').value = '1'; $('#asset-search').value = '';
  $('#signin').hidden = false; $('#signout').hidden = true;
  $('#profile-name').textContent = 'Guest workspace'; $('#profile-subtitle').textContent = 'Sign in to trade';
  $('#avatar').textContent = 'G'; $('#last-update').textContent = 'Awaiting account connection';
  $('#order-symbol').innerHTML = '<option value="">Select an asset</option>';
  $('#order-symbol').disabled = true;
  errorAt('#global-error'); errorAt('#order-error');
  window.dispatchEvent(new Event('gfms:signout'));
  render();
}
$('#signin').addEventListener('click', () => openAuth());
$('#close-auth').addEventListener('click', () => $('#auth-dialog').close());
$$('[data-auth]').forEach((b) => b.addEventListener('click', () => openAuth(b.dataset.auth)));
$('#auth-form').addEventListener('submit', async (event) => {
  event.preventDefault(); errorAt('#auth-error');
  const submit = $('#auth-submit'); submit.disabled = true;
  const registration = state.authMode === 'register';
  const credentials = {email: $('#email').value.trim(), password: $('#password').value};
  try {
    if (registration) await api('/auth/register', {method: 'POST', body: JSON.stringify(credentials)});
    const login = await api('/auth/login', {method: 'POST', body: JSON.stringify(credentials)});
    state.token = login.access_token; state.generation++;
    state.user = await api('/auth/me');
    $('#auth-dialog').close(); $('#password').value = '';
    $('#signin').hidden = true; $('#signout').hidden = false;
    $('#profile-name').textContent = state.user.email.split('@')[0];
    $('#profile-subtitle').textContent = 'Individual account';
    $('#avatar').textContent = state.user.email[0].toUpperCase();
    notice(registration ? 'Account opened. $100,000 in virtual capital is available.' : 'Workspace connected.');
    await refresh();
  } catch (error) { errorAt('#auth-error', error.message); }
  finally { submit.disabled = false; }
});
$('#signout').addEventListener('click', async () => {
  try { await api('/auth/logout', {method: 'POST'}); resetSession(); notice('Signed out.'); }
  catch (error) { errorAt('#global-error', error.message); }
});

async function refresh() {
  if (state.loading) return;
  state.loading = true; $('#refresh').disabled = true; errorAt('#global-error');
  const generation = state.generation;
  try {
    await health();
    if (!state.token || generation !== state.generation) return;
    const [assets, portfolio, trades] = await Promise.all([
      api('/assets'), api('/portfolio'), api('/trades?limit=5'),
    ]);
    if (generation !== state.generation) return;
    state.assets = assets; state.portfolio = portfolio; state.trades = trades.items;
    const quotedAssets = assets.slice(0, 8);
    const quotes = await Promise.allSettled(quotedAssets.map((a) => api(`/quotes/${encodeURIComponent(a.symbol)}`)));
    if (generation !== state.generation) return;
    state.quotes = Object.fromEntries(quotedAssets.map((a, i) => [a.symbol,
      quotes[i].status === 'fulfilled' ? quotes[i].value : null]));
    const selected = $('#order-symbol').value;
    $('#order-symbol').innerHTML = assets.map((a) => `<option value="${escapeHTML(a.symbol)}">${escapeHTML(a.symbol)} · ${escapeHTML(a.name)}</option>`).join('');
    if (assets.some((a) => a.symbol === selected)) $('#order-symbol').value = selected;
    if (typeof loadSelectedMarket === 'function') await loadSelectedMarket();
    if (generation !== state.generation) return;
    $('#order-symbol').disabled = false;
    $('#last-update').textContent = `Last refreshed ${new Date().toLocaleTimeString('en-US', {hour: '2-digit', minute: '2-digit', second: '2-digit'})}`;
    render();
    if (!portfolio.valuation_complete) errorAt('#global-error', 'Portfolio valuation is incomplete. One or more holdings have stale or unavailable prices.');
  } catch (error) { if (generation === state.generation) errorAt('#global-error', error.message); }
  finally { state.loading = false; $('#refresh').disabled = false; }
}
$('#refresh').addEventListener('click', refresh);
function render() {
  const p = state.portfolio;
  $('#total-value').textContent = dollars(p?.total_value);
  $('#cash-value').textContent = dollars(p?.cash_balance);
  for (const [selector, value] of [['#unrealized-value', p?.unrealized_pnl], ['#realized-value', p?.realized_pnl]]) {
    $(selector).textContent = signed(value);
    $(selector).classList.toggle('positive', value != null && Number(value) >= 0);
    $(selector).classList.toggle('negative', Number(value) < 0);
  }
  $('#total-caption').textContent = p ? (p.valuation_complete ? 'Cash + marked-to-market holdings' : 'Valuation incomplete') : 'Sign in to view your account';
  renderWatchlist(); renderTicket(); renderAllocation(); renderRecent(); renderPositions();
  if (state.view === 'activity') loadActivity();
  window.dispatchEvent(new Event('gfms:refresh'));
}
function renderWatchlist() {
  const query = $('#asset-search').value.toLowerCase();
  const assets = state.assets.filter((a) => `${a.symbol} ${a.name}`.toLowerCase().includes(query));
  if (!state.token || !assets.length) {
    $('#watchlist').innerHTML = `<div class="empty compact"><span class="empty-icon">⌁</span><strong>${state.token ? 'No matching assets' : 'Your market, in focus'}</strong><p>${state.token ? 'Try another symbol or company name.' : 'Sign in to access reference quotes and execute orders.'}</p>${!state.token ? '<button class="text-button" id="watch-signin">Connect account ↗</button>' : ''}</div>`;
    $('#watch-signin')?.addEventListener('click', () => openAuth()); return;
  }
  $('#watchlist').innerHTML = assets.map((a) => {
    const q = state.quotes[a.symbol];
    return `<button class="watch-row ${$('#order-symbol').value === a.symbol ? 'selected' : ''}" data-symbol="${escapeHTML(a.symbol)}"><span class="stock-icon ${a.symbol.toLowerCase()}">${escapeHTML(a.name[0])}</span><span class="stock-identity"><strong>${escapeHTML(a.symbol)}</strong><small>${escapeHTML(a.name)} · USD</small></span><span class="quote-number"><strong>${dollars(q?.price)}</strong><small>${!q ? 'Select to load quote' : quoteIsStale(q) ? `Last quote · ${date(q.market_timestamp)}` : q.provider === 'demo' ? 'Synthetic quote' : date(q.market_timestamp)}</small></span><span class="watch-chevron">↗</span></button>`;
  }).join('');
  $$('[data-symbol]').forEach((button) => button.addEventListener('click', () => {
    if (state.submitting || state.pendingOrder) return;
    $('#order-symbol').value = button.dataset.symbol; renderWatchlist(); renderTicket();
    if (typeof loadSelectedMarket === 'function') loadSelectedMarket();
  }));
}
$('#asset-search').addEventListener('input', renderWatchlist);
$('#order-symbol').addEventListener('change', () => { errorAt('#order-error'); renderWatchlist(); renderTicket(); if (typeof loadSelectedMarket === 'function') loadSelectedMarket(); });
$('#quantity').addEventListener('input', () => { errorAt('#order-error'); renderTicket(); });
$$('[data-side]').forEach((b) => b.addEventListener('click', () => {
  if (state.submitting || state.pendingOrder) return;
  state.side = b.dataset.side; errorAt('#order-error'); renderTicket();
}));
function quoteIsStale(q) {
  const age = Date.now() / 1000 - q.market_timestamp;
  return q.stale || age < 0 || age > state.quoteMaxAge;
}
function renderTicket() {
  const symbol = $('#order-symbol').value, q = state.quotes[symbol];
  const quantity = Number($('#quantity').value);
  const owned = state.portfolio?.holdings.find((p) => p.symbol === symbol)?.quantity || 0;
  const busy = state.submitting || !!state.pendingOrder;
  $('#order-symbol').disabled = !state.token || busy;
  $('#quantity').disabled = busy;
  const type = $('#order-type')?.value || 'MARKET';
  if ($('#order-type')) $('#order-type').disabled = busy;
  if ($('#trigger-price')) { $('#trigger-price').disabled = busy; $('#trigger-price').hidden = type === 'MARKET'; $('#trigger-label').hidden = type === 'MARKET'; }
  $$('[data-side]').forEach((b) => { b.classList.toggle('selected', b.dataset.side === state.side); b.disabled = busy; });
  $('#ticket-price').textContent = dollars(q?.price);
  $('#estimated').textContent = q && Number.isInteger(quantity) && quantity > 0 ? dollars(Number(q.price) * quantity) : '—';
  $('#available-type').textContent = state.side === 'BUY' ? 'cash' : 'shares';
  $('#available').textContent = state.side === 'BUY' ? dollars(state.portfolio?.cash_balance) : `${owned} shares`;
  const button = $('#submit-order');
  button.classList.toggle('sell', state.side === 'SELL');
  button.textContent = !state.token ? 'Sign in to trade ↗' : state.submitting ? 'Submitting…'
    : state.pendingOrder ? 'Retry pending order ↗' : `${state.side === 'BUY' ? 'Buy' : 'Sell'} ${symbol || 'shares'} ↗`;
  let reason = '';
  if (state.token && !busy) {
    if (!symbol) reason = 'Search for a stock or ETF to select an asset.';
    else if (type !== 'MARKET' && !(Number($('#trigger-price').value) > 0)) reason = 'Enter a positive trigger price.';
    else if (type === 'STOP' && state.side !== 'SELL') reason = 'Stop-loss orders sell shares you already own.';
    else if (type === 'MARKET' && !q) reason = 'No quote available. Select the asset or refresh to retry.';
    else if (type === 'MARKET' && quoteIsStale(q)) reason = `Trading paused: last quote ${date(q.market_timestamp)}. A quote within ${state.quoteMaxAge} seconds is required. Closed markets or delayed data may prevent trading.`;
    else if (!Number.isInteger(quantity) || quantity < 1 || quantity > 1000000) reason = 'Enter a whole-share quantity between 1 and 1,000,000.';
    else if (state.side === 'SELL' && quantity > owned) reason = `You own ${owned} ${symbol} shares. You cannot sell more than you own.`;
    else if (type === 'MARKET' && state.side === 'BUY' && quantity * Number(q.price) > Number(state.portfolio?.cash_balance || 0)) reason = 'Insufficient buying power for this quantity.';
  }
  if (!state.token) reason = 'Sign in to place a simulated order.';
  else if (state.submitting) reason = 'Submitting your order. Please wait for confirmation.';
  else if (state.pendingOrder) reason = 'The previous response is uncertain. Retry the same order to avoid duplicates.';
  $('#order-status').textContent = reason;
  $('#order-status').hidden = !reason;
  button.disabled = state.submitting || (!!state.token && !state.pendingOrder && !!reason);
  window.dispatchEvent(new Event('gfms:ticket')); 
}
$('#order-form').addEventListener('submit', async (event) => {
  event.preventDefault(); if (!state.token) { openAuth(); return; }
  if (state.submitting) return;
  const type = $('#order-type')?.value || 'MARKET';
  const body = {symbol: $('#order-symbol').value, side: state.side, quantity: Number($('#quantity').value), type, trigger_price: type === 'MARKET' ? null : $('#trigger-price').value};
  if (!state.pendingOrder && (!Number.isInteger(body.quantity) || body.quantity < 1 || body.quantity > 1000000)) {
    errorAt('#order-error', 'Enter a whole-share quantity between 1 and 1,000,000.'); return;
  }
  // Keep the exact request and key after an ambiguous network failure.
  // Retrying resolves the existing order instead of risking another execution.
  state.pendingOrder ||= {key: crypto.randomUUID(), body};
  const pending = state.pendingOrder;
  const generation = state.generation;
  state.submitting = true; errorAt('#order-error'); renderTicket();
  try {
    const result = await api('/orders', {method: 'POST', headers: {'Idempotency-Key': pending.key}, body: JSON.stringify(pending.body)});
    if (generation !== state.generation) return;
    state.pendingOrder = null;
    if (result.status === 'REJECTED') errorAt('#order-error', messages[result.rejection_code] || 'Order rejected.');
    else if (result.status === 'OPEN') notice('Order queued. It will be checked against fresh quotes while GFMS is running.');
    else notice(`${result.side === 'BUY' ? 'Bought' : 'Sold'} ${result.quantity} ${result.symbol} at ${dollars(result.execution_price)}. Order filled.`);
    await refresh();
  } catch (error) {
    if (generation !== state.generation) return;
    if (error.code) state.pendingOrder = null;
    errorAt('#order-error', error.message + (state.pendingOrder ? ' Use Retry pending order to safely retrieve or complete this request.' : ''));
  } finally { state.submitting = false; renderTicket(); }
});
const allocationColors = ['#168760', '#75b698', '#b5aa76', '#51785e'];
function renderAllocation() {
  const p = state.portfolio;
  $('#allocation-count').textContent = p ? p.holdings.length : '—';
  const donut = $('#allocation-donut');
  if (!p || !p.valuation_complete || Number(p.total_value) <= 0) {
    donut.style.background = '#2b3525';
    $('#allocation-legend').innerHTML = `<p class="muted">${p ? 'Allocation unavailable until all positions have valid quotes.' : 'Connect your account to view cash and equity exposure.'}</p>`; return;
  }
  const entries = [['Cash', Number(p.cash_balance)], ...p.holdings.map((h) => [h.symbol, Number(h.market_value)])];
  let offset = 0;
  const stops = entries.map(([_, value], i) => { const start = offset; offset += value / Number(p.total_value) * 100; return `${allocationColors[i % 4]} ${start}% ${offset}%`; });
  donut.style.background = `conic-gradient(${stops.join(',')})`;
  $('#allocation-legend').innerHTML = entries.map(([name, value], i) => `<div class="legend-row"><span><i class="legend-dot" style="background:${allocationColors[i % 4]}"></i>${escapeHTML(name)}</span><strong>${(value / Number(p.total_value) * 100).toFixed(1)}%</strong></div>`).join('');
}
function renderRecent() {
  if (!state.trades.length) {
    $('#recent-trades').innerHTML = '<div class="empty"><span class="empty-icon">⇄</span><strong>No executions yet</strong><p>Your filled orders will appear here.</p></div>'; return;
  }
  $('#recent-trades').innerHTML = state.trades.map((t) => `<div class="recent-row"><span class="side-badge ${t.side === 'SELL' ? 'sell' : ''}">${escapeHTML(t.side)}</span><div class="trade-detail"><span class="trade-symbol">${escapeHTML(t.symbol)}</span><small>${t.quantity} shares at ${dollars(t.price)}</small></div><div class="trade-value">${dollars(Number(t.price) * t.quantity)}<small>${date(t.executed_at)}</small></div></div>`).join('');
}
function table(headers, rows) {
  return `<div class="table-scroll"><table><thead><tr>${headers.map((h) => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function renderPositions() {
  const positions = state.portfolio?.holdings || [];
  $('#position-count').textContent = `${positions.length} POSITION${positions.length === 1 ? '' : 'S'}`;
  $('#positions-table').innerHTML = positions.length ? table(['ASSET', 'QUANTITY', 'AVG. COST', 'MARK', 'MARKET VALUE', 'UNREALIZED P&L'], positions.map((p) => [
    `<strong>${escapeHTML(p.symbol)}</strong><small>USD</small>`, p.quantity.toLocaleString('en-US'), dollars(p.average_cost),
    `${dollars(p.price)}${p.valuation_warning ? '<small class="negative">Stale / unavailable</small>' : ''}`, dollars(p.market_value),
    `<span class="${Number(p.unrealized_pnl) < 0 ? 'negative' : 'positive'}">${signed(p.unrealized_pnl)}</span>`,
  ])) : '<div class="empty"><span class="empty-icon">▥</span><strong>No open positions</strong><p>Execute a buy order to establish a position.</p><button id="go-trade" class="text-button">Open trading workspace ↗</button></div>';
  $('#go-trade')?.addEventListener('click', () => switchView('overview'));
}
let activityRequest = 0;
async function loadActivity() {
  const request = ++activityRequest;
  $('#prev-page').disabled = true; $('#next-page').disabled = true;
  if (!state.token) { $('#activity-table').innerHTML = '<div class="empty">Sign in to view your account activity.</div>'; return; }
  $('#activity-table').innerHTML = '<div class="empty">Loading activity…</div>';
  const kind = state.activity, page = state.page, generation = state.generation;
  try {
    const path = kind === 'ledger' ? 'account/ledger' : kind;
    const data = await api(`/${path}?limit=10&offset=${page * 10}`);
    if (request !== activityRequest || generation !== state.generation) return;
    $('#page-label').textContent = `Page ${page + 1}`;
    $('#prev-page').disabled = page === 0; $('#next-page').disabled = data.items.length < 10;
    if (!data.items.length) { $('#activity-table').innerHTML = '<div class="empty">No activity on this page.</div>'; return; }
    if (kind === 'orders') $('#activity-table').innerHTML = table(['TIME', 'ASSET', 'SIDE', 'QTY', 'FILL PRICE', 'STATUS'], data.items.map((o) => [
      date(o.created_at), escapeHTML(o.symbol), escapeHTML(o.side)+' / '+escapeHTML(o.type || 'MARKET'), o.quantity, dollars(o.execution_price),
      `<span class="${o.status === 'FILLED' ? 'positive' : 'negative'}">${escapeHTML(o.status)}</span>${o.status === 'OPEN' ? `<button class="text-button" data-cancel="${escapeHTML(o.id)}">Cancel</button>` : ''}${o.rejection_code ? `<small>${escapeHTML(messages[o.rejection_code] || o.rejection_code)}</small>` : ''}`,
    ]));
    else if (kind === 'trades') $('#activity-table').innerHTML = table(['TIME', 'ASSET', 'SIDE', 'QTY', 'PRICE', 'REALIZED P&L'], data.items.map((t) => [
      date(t.executed_at), escapeHTML(t.symbol), escapeHTML(t.side), t.quantity, dollars(t.price), signed(t.realized_pnl),
    ]));
    else $('#activity-table').innerHTML = table(['TIME', 'ENTRY', 'AMOUNT'], data.items.map((e) => [date(e.created_at), escapeHTML(e.type.replaceAll('_', ' ')), `<span class="${Number(e.amount) < 0 ? 'negative' : 'positive'}">${signed(e.amount)}</span>`]));
  } catch (error) {
    if (request === activityRequest) $('#activity-table').innerHTML = `<div class="empty negative">${escapeHTML(error.message)}</div>`;
  }
}
function switchView(view) {
  if (!['overview', 'positions', 'activity', 'analytics', 'options', 'challenges', 'league', 'workspaces', 'admin'].includes(view)) view = 'overview';
  state.view = view;
  const names = {overview: ['Portfolio overview', 'Your capital, positions, and next move. All in one place.', 'Overview'], positions: ['Your portfolio', 'Monitor open positions, cost basis, and market exposure.', 'Portfolio'], activity: ['Account activity', 'A complete record of your orders, executions, and cash movements.', 'Activity']};
  Object.assign(names, {workspaces:['Competitions & Replay','Separate capital, transparent rules, and historical scenarios.','Workspaces'], admin:['Administration','Manage participants, assets, and learning environments.','Administration'], analytics:['Risk & Analytics','Measure performance beyond the headline return.','Analytics'], options:['Options Lab','Explore theoretical value and price sensitivity.','Options Lab'], challenges:['Trading challenges','A track record built through execution and consistent analysis.','Challenges'], league:['Leaderboard','Your observed performance, in perspective.','Leaderboard']});
  $('#page-title').innerHTML = `${names[view][0]}<span>.</span>`;
  $('#page-description').textContent = names[view][1]; $('#breadcrumb-title').textContent = names[view][2];
  $$('.view').forEach((section) => { section.hidden = section.id !== `${view}-view`; });
  $$('.nav-item').forEach((b) => { b.classList.toggle('active', b.dataset.view === view); b.setAttribute('aria-current', b.dataset.view === view ? 'page' : 'false'); });
  history.replaceState(null, '', `#${view}`);
  if (view === 'activity') loadActivity();
  if (view === 'positions') renderPositions();
  window.dispatchEvent(new Event('gfms:view'));
}
$$('[data-view]').forEach((b) => b.addEventListener('click', () => switchView(b.dataset.view)));
$$('[data-activity]').forEach((b) => b.addEventListener('click', () => {
  state.activity = b.dataset.activity; state.page = 0;
  $$('[data-activity]').forEach((tab) => tab.classList.toggle('active', tab === b)); loadActivity();
}));
$('#prev-page').addEventListener('click', () => { state.page = Math.max(0, state.page - 1); loadActivity(); });
$('#next-page').addEventListener('click', () => { state.page++; loadActivity(); });
window.addEventListener('hashchange', () => switchView(location.hash.slice(1)));
// Tokens remain in memory; reload requires login. No persistent browser token storage.
render(); switchView(location.hash.slice(1)); health();

// Re-evaluate quote age even when the user leaves the ticket open.
setInterval(() => { if (state.token) { renderTicket(); renderWatchlist(); } }, 15000);
