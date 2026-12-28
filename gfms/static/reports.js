"use strict";
(() => {
  const button = document.querySelector('#export-trades');
  button.addEventListener('click', async () => {
    if (!state.token) { openAuth(); return; }
    const generation = state.generation;
    button.disabled = true;
    button.textContent = 'Preparing download…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch('/api/reports/trades.csv', {
        headers: {Authorization: `Bearer ${state.token}`}, signal: controller.signal
      });
      if (!response.ok) throw new Error(response.status === 401 ? 'Session expired. Sign in again.' : 'Export unavailable. Please retry.');
      const blob = await response.blob();
      if (generation !== state.generation) return;
      const url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = 'gfms-trades.csv';
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      notice('Personal-account trade history downloaded. Times are UTC.');
    } catch (error) {
      if (generation === state.generation) notice(error.name === 'AbortError' ? 'Export timed out. Please retry.' : error.message);
    } finally {
      clearTimeout(timeout); button.disabled = false; button.textContent = 'Download trades CSV';
    }
  });
})();
