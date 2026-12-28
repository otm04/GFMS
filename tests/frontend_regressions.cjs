const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map();
function element(selector) {
  if (!elements.has(selector)) elements.set(selector, {value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,
    classList:{add(){},remove(){},toggle(){}},addEventListener(){},querySelectorAll(){return []},
    style:{},setAttribute(){},add(){},scrollIntoView(){},showModal(){},close(){}});
  return elements.get(selector);
}
const context = vm.createContext({console, Intl, Date, Number, String, Map, Object, Error, Promise, Math, JSON,
  AbortSignal, setTimeout, clearTimeout, setInterval(){}, Event:class{},
  document:{querySelector:element,querySelectorAll:()=>[]},
  window:{addEventListener(){},dispatchEvent(){}}, history:{replaceState(){}}, location:{hash:''},
  fetch:async()=>({ok:true,status:200,json:async()=>({status:'ok',market_provider:'demo'})})});
vm.runInContext(fs.readFileSync('gfms/static/app.js','utf8').replace('render(); switchView(location.hash.slice(1)); health();',''),context);
function run(code){return vm.runInContext(code,context)}
run("state.token='session';state.portfolio={cash_balance:'1000',holdings:[]};state.quotes.AAPL={price:'100',market_timestamp:Date.now()/1000,stale:false};");
element('#order-symbol').value='AAPL';element('#quantity').value='1';
run('renderTicket()');assert.equal(element('#submit-order').disabled,false);
run("state.side='SELL';renderTicket()");assert.equal(element('#submit-order').disabled,true);assert.match(element('#order-status').textContent,/own 0/);
run("state.side='BUY';state.quotes.AAPL.market_timestamp-=121;renderTicket()");assert.match(element('#order-status').textContent,/Trading paused/);
run("state.quotes.AAPL.market_timestamp=Date.now()/1000;state.portfolio.cash_balance='1';renderTicket()");assert.match(element('#order-status').textContent,/buying power/);
run("state.pendingOrder={key:'pending'};renderTicket()");assert.equal(element('#submit-order').disabled,false);
element('#order-type').value='LIMIT';element('#trigger-price').value='90';
run("state.pendingOrder=null;state.side='BUY';state.quotes.AAPL.market_timestamp-=121;renderTicket()");assert.equal(element('#submit-order').disabled,false);
element('#order-type').value='STOP';run('renderTicket()');assert.match(element('#order-status').textContent,/Stop-loss/);
element('#order-type').value='MARKET';
(async()=>{
  let respond;
  context.fetch=()=>new Promise(resolve=>respond=resolve);
  const pending=run("api('/auth/me').catch(()=>null)");
  run("state.token='new-session'");
  respond({ok:false,status:401,json:async()=>({error:{code:'INVALID_SESSION'}})});
  await pending;assert.equal(run('state.token'),'new-session');
  vm.runInContext(fs.readFileSync('gfms/static/markets.js','utf8'),context);
  const responses={};context.pendingResponses=responses;
  run("api=(path)=>new Promise(resolve=>pendingResponses[path]=resolve)");
  element('#market-search-input').value='NVDA';element('#ticket-search').value='TSLA';
  const first=run("searchMarkets('#market-search-input','#market-search-results')");
  const second=run("searchMarkets('#ticket-search','#ticket-search-results')");
  responses['/markets/search?q=TSLA']({items:[],total:0});await second;
  responses['/markets/search?q=NVDA']({items:[],total:0});await first;
  assert.match(element('#market-search-results').innerHTML,/No supported matches/);
  assert.match(element('#ticket-search-results').innerHTML,/No supported matches/);
  run("api=async()=>({price:'150',market_timestamp:Date.now()/1000,stale:false});state.portfolio={cash_balance:'1000',holdings:[]}");
  element('#order-symbol').value='NVDA';
  await run('loadSelectedMarket()');
  assert.match(element('#market-chart').src,/\?locale=en&symbol=NVDA#/);
  console.log('Frontend regression checks passed: freshness, funds, holdings, safe retry, session isolation, independent search.');
})().catch(error=>{console.error(error);process.exitCode=1});
