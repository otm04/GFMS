"use strict";
(() => {
  function timing() {
    const q = state.quotes[$('#order-symbol').value];
    $('#quote-timing').textContent = q ? `Quote timestamp: ${date(q.market_timestamp)} · Fetched: ${date(q.fetched_at)} · ${quoteIsStale(q) ? 'STALE — market execution blocked' : 'Fresh'} (maximum age ${state.quoteMaxAge}s).` : 'Quote: unavailable. Select a supported asset and refresh.';
  }
  let busy = false;
  async function session() {
    if (!state.token || busy) return;
    const generation = state.generation;
    busy = true;
    try {
      const result = await api('/market-status');
      if (generation !== state.generation) return;
      $('#trading-session').textContent = `US trading session: ${result.state.toUpperCase()} · Checked ${date(result.checked_at)}. ${result.detail}`;
    } catch (_) { if (generation === state.generation) $('#trading-session').textContent = 'US session: UNKNOWN. Status could not be checked; execution still requires a fresh quote.'; }
    finally { busy = false; }
  }
  window.addEventListener('gfms:ticket', timing);
  window.addEventListener('gfms:refresh', session);
  window.addEventListener('gfms:signout', () => { $('#trading-session').textContent = 'Session status: sign in to check.'; timing(); });
  setInterval(() => { if (!document.hidden) { renderTicket(); session(); } }, 15000);
  timing(); session();
  function chart(symbol) {
    symbol = symbol.trim().toUpperCase();
    if (!/^[A-Z0-9_]+:[A-Z0-9_.!&/-]+$/.test(symbol)) { $('#global-chart-status').textContent = 'Use an exchange:symbol, for example CSEMA:MASI.'; return; }
    chartSymbol = symbol;
    $('#chart-symbol-label').textContent = symbol;
    $('#global-chart-symbol').value = symbol;
    $('#market-chart').src = 'https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=en&symbol=' + encodeURIComponent(symbol) + '#' + encodeURIComponent(JSON.stringify({autosize:true,symbol,interval:'D',timezone:'Etc/UTC',theme:'dark',style:'1',allow_symbol_change:true,hide_volume:false,backgroundColor:'#101410',width:'100%',height:'100%'}));
    $('#global-chart-link').href = 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(symbol);
    $('#global-chart-status').textContent = `${symbol} requested. Provider coverage and delays apply. This does not change the order ticket.`;
  }
  $('#chart-market').addEventListener('change', e => chart(e.target.value));
  $('#global-chart-form').addEventListener('submit', e => { e.preventDefault(); chart($('#global-chart-symbol').value); });
})();
