// Paste into the local renderer's DevTools. Nothing runs until start().
(() => {
  'use strict';
  window.AntigravityLinguaCollector?.stop();
  const attrs = ['placeholder', 'title', 'aria-label', 'alt'];
  const editor = 'input,textarea,[contenteditable]:not([contenteditable="false"])';
  const privateIds = ['agent-response','live-transcript','live-transcript-pane','turn-cards-container','step-plan','agent-message-bubble','user-message','user-message-content','user-message-bubble',
    'teammate-message-bubble','teammate-message-content','artifact-view','artifact-pdf-view',
    'browser-subagent-thinking','side-question-followup-thinking','automation-instructions-markdown',
    'pending-user-messages','queued-messages-card','terminal-surface','terminal-tab-surface',
    'conversation-navigator','conversation-list-sidebar','image-diff-view',
    'comments-modal-section-file-diff','changed-files-card','csv-file-viewer','mcp-app-file-view',
    'open-editor-single','open-editor-multi','markdown-code-block-preview','vcs-commit-message'];
  const blocked = ['script','style','template','noscript','pre','code','kbd','samp','iframe','webview',
    '.xterm','.monaco-diff-editor','diff-view','.d2h-wrapper','.monaco-editor','.cm-editor','.diff','.markdown-body','.prose','[role="log"]',
    '[data-message-id]','[data-message-author-role]','[data-testid*="thinking-collapsible"]',
    '[data-testid*="diff-line"]','[class*="diff-line"]','[data-testid*="diff-content"]',
    ...privateIds.flatMap(id => ['[data-testid="'+id+'"]','.'+id])];
  let selector = blocked.join(','), limit = 180, running = false, observer, audit, seen = new WeakMap();
  let savedDynamic = [];
  const ui = new Map();
  function attachAudit() {
    const next = window.AntigravityLinguaAudit;
    if (running && next && next !== audit && typeof next.exportJson === 'function') {
      next.start({captureText:true,maxSamples:500});
      audit = next;
    }
  }
  function offer(node, el, attr, raw) {
    const text = raw?.trim();
    if (!text || !/[a-z]/i.test(text) || text.length < 2 || text.length > limit ||
        /^(?:[a-z]:[\\/]|\\\\|~[\\/]|\.{1,2}[\\/])/i.test(text) ||
        /^(?:[a-z][a-z\d+.-]*:\/\/|mailto:|data:|file:|\/)\S*$/i.test(text) ||
        /^(?:[\w.~@+-]+[\\/])+\S+$/.test(text) || /^\d{4}-\d\d-\d\d[T ][\d:.+Z-]+$/i.test(text) ||
        (!/\s/.test(text) && /^(?:\d+[smhd])+$/i.test(text)) ||
        (text.length>100 && /[.!?]\s+\S.*[.!?]/.test(text))) return;
    const tag=el.localName, role=el.getAttribute('role') || '';
    const key=JSON.stringify([text,attr,tag,role]);
    let last=seen.get(node);
    if (!last) seen.set(node,last=new Map());
    if (last.get(attr)===key) return;
    last.set(attr,key);
    const row=ui.get(key) || {text,attr,tag,role,count:0};
    row.count++;
    ui.set(key,row);
  }
  function inspect(node) {
    const el=node.nodeType===1 ? node : node.parentElement;
    if (!el || !el.isConnected || el.closest(selector+', [hidden], [aria-hidden="true"]')) return false;
    const editable=el.closest(editor);
    if (editable && (editable!==el || node!==el)) return false;
    const visible=el.checkVisibility ? el.checkVisibility({visibilityProperty:true,opacityProperty:true}) :
      el.getClientRects().length && getComputedStyle(el).visibility==='visible';
    if (visible) {
      if (node===el) {
        for (const attr of attrs) {
          if (!editable || attr!=='alt') offer(node,el,attr,el.getAttribute(attr));
        }
      } else offer(node,el,'text',node.nodeValue);
    }
    return !editable;
  }
  function scan(root) {
    if (!root || !inspect(root) || root.nodeType!==1) return;
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT,{
      acceptNode(n) { return inspect(n) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT; }
    });
    while (walker.nextNode()) { /* filter visits each eligible node */ }
  }
  function scanNow() { attachAudit(); scan(document.body); return stats(); }
  function rows() {
    attachAudit();
    return {schemaVersion:1,exportedAt:new Date().toISOString(),
      dynamic:audit ? JSON.parse(audit.exportJson()).dynamic : savedDynamic,ui:Array.from(ui.values(),r=>({...r}))};
  }
  function stats() { const r=rows(); return {running,ui:r.ui.length,dynamic:r.dynamic.length}; }
  function stop() {
    if (observer) { observer.disconnect(); observer=null; }
    running=false;
    if (audit) { audit.stop(); savedDynamic=JSON.parse(audit.exportJson()).dynamic; audit=null; }
  }
  function start({excludeSelectors=[],maxLength=180}={}) {
    if (!Array.isArray(excludeSelectors) || !Number.isSafeInteger(maxLength) || maxLength<2)
      throw Error('Invalid scan options');
    const next=blocked.concat(excludeSelectors).join(',');
    document.createDocumentFragment().querySelector(next);
    stop(); selector=next; limit=maxLength; ui.clear(); seen=new WeakMap(); savedDynamic=[]; running=true;
    observer=new MutationObserver(records=>{
      attachAudit();
      const roots=new Set();
      for (const r of records) {
        if (r.type==='childList') for (const n of r.addedNodes) roots.add(n);
        else roots.add(r.target);
      }
      for (const n of roots) scan(n);
    });
    observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,
      attributeFilter:[...attrs,'role','hidden','aria-hidden','class','style','open','data-state']});
    return scanNow();
  }
  function exportJson() { return JSON.stringify(rows(),null,2); }
  async function copy() {
    try { await navigator.clipboard.writeText(exportJson()); return true; }
    catch { console.warn('请在 Console 执行 copy(window.AntigravityLinguaCollector.exportJson())，或调用 .download()'); return false; }
  }
  function download() {
    const a=document.createElement('a');
    a.download='lingua-collected.json';
    a.href=URL.createObjectURL(new Blob([exportJson()],{type:'application/json'}));
    a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  window.AntigravityLinguaCollector=Object.freeze({start,stop,scanNow,stats,preview:rows,exportJson,copy,download});
})();
