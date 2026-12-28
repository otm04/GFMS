'use strict';
let chartSymbol = 'AAPL';
const marketSearchVersions = new Map();
let marketSelectionVersion = 0;
async function loadSelectedMarket() {
  const symbol = $('#order-symbol').value, generation = state.generation;
  if (!symbol || !state.token) return false;
  if (symbol !== chartSymbol) {
    chartSymbol = symbol;
    $('#market-chart').src = `https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=en&symbol=${encodeURIComponent(symbol)}#` + encodeURIComponent(JSON.stringify({autosize:true,symbol,interval:'D',timezone:'Etc/UTC',theme:'dark',style:'1',allow_symbol_change:true,hide_volume:false,backgroundColor:'#101410',width:'100%',height:'100%'}));
    $('#chart-symbol-label').textContent = symbol;
  }
  try {
    const quote = await api(`/quotes/${encodeURIComponent(symbol)}`);
    if (generation !== state.generation) return false;
    state.quotes[symbol] = quote;
    renderWatchlist(); renderTicket();
    return true;
  } catch (error) {
    if (generation === state.generation) {
      delete state.quotes[symbol];
      if ($('#order-symbol').value === symbol) errorAt('#order-error', error.message);
      renderWatchlist(); renderTicket();
    }
    return false;
  }
}
async function searchMarkets(inputSelector, resultsSelector, showChart = false) {
  if (!state.token) { openAuth(); return; }
  const version = (marketSearchVersions.get(resultsSelector) || 0) + 1, generation = state.generation;
  marketSearchVersions.set(resultsSelector, version);
  const target = $(resultsSelector);
  const query = $(inputSelector).value.trim();
  if (!query) { target.textContent = 'Enter a company name or ticker symbol.'; return; }
  target.textContent = 'Searching the US stock and ETF catalog…';
  try {
    const data = await api(`/markets/search?q=${encodeURIComponent(query)}`, {timeoutMs: 35000});
    if (version !== marketSearchVersions.get(resultsSelector) || generation !== state.generation) return;
    target.innerHTML = data.items.length ? data.items.map((asset) => `<button type="button" class="watch-row" data-discovery="${escapeHTML(asset.symbol)}"><span class="stock-identity"><strong>${escapeHTML(asset.symbol)}</strong><small>${escapeHTML(asset.name)} · ${escapeHTML(asset.type)}</small></span><span>Chart & trade ↗</span></button>`).join('') + `<p class="muted">Showing ${data.items.length} of ${data.total} matches. Refine your search for more specific results.</p>` : '<p class="muted">No supported matches. Try a US stock or ETF symbol. Discovery requires Finnhub mode.</p>';
    target.querySelectorAll('[data-discovery]').forEach(button => button.addEventListener('click', async () => {
      if (state.submitting || state.pendingOrder) { notice('Finish the pending order before selecting another asset.'); return; }
      if (generation !== state.generation) return;
      const selectionVersion = ++marketSelectionVersion;
      button.disabled = true;
      try {
        const asset = await api(`/markets/assets/${encodeURIComponent(button.dataset.discovery)}`, {method:'POST', timeoutMs:35000});
        if (generation !== state.generation || selectionVersion !== marketSelectionVersion || state.submitting || state.pendingOrder) return;
        if (!state.assets.some(a => a.symbol === asset.symbol)) {
          state.assets.push(asset);
          $('#order-symbol').add(new Option(`${asset.symbol} · ${asset.name}`, asset.symbol));
        }
        $('#order-symbol').value = asset.symbol;
        errorAt('#order-error'); renderWatchlist(); renderTicket();
        const loaded = await loadSelectedMarket();
        if (generation !== state.generation || selectionVersion !== marketSelectionVersion) return;
        if (showChart) $('#market-chart').scrollIntoView({behavior:'smooth',block:'center'});
        else target.textContent = `${asset.symbol} selected. ${loaded ? 'Its quote is loaded below.' : 'Quote unavailable; use Refresh data to retry.'}`;
      } catch(error) { if (generation === state.generation) notice(error.message); }
      finally { button.disabled = false; }
    }));
  } catch(error) { if (version === marketSearchVersions.get(resultsSelector) && generation === state.generation) target.textContent = error.message; }
 }
$('#market-search-form').addEventListener('submit', event => {
  event.preventDefault(); searchMarkets('#market-search-input', '#market-search-results', true);
});
$('#ticket-search-button').addEventListener('click', () => searchMarkets('#ticket-search', '#ticket-search-results'));
$('#ticket-search').addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); searchMarkets('#ticket-search', '#ticket-search-results'); }
});

window.addEventListener('gfms:signout', () => {
  marketSelectionVersion++;
  $('#ticket-search').value = ''; $('#market-search-input').value = '';
  $('#ticket-search-results').textContent = '';
  $('#market-search-results').textContent = 'Sign in to search US stocks and ETFs.';
});
