module.exports=function installPicker(E,words,baked){
  const installed=Symbol.for('AntigravityLingua.pickerInstalled');
  if(globalThis[installed])return;
  globalThis[installed]=true;
  const bridge=E.contextBridge, ipc=E.ipcRenderer, call=(op,arg)=>ipc.invoke('lingua:local',op,arg);
  const publicUI=new Set(words), dynamic=new Map(), listeners=new Set();
  const protectedAreas=['pre','code','samp','iframe','webview','.xterm','.monaco-editor','.cm-editor','.markdown-body','.prose',
    '[role="log"]','[data-message-id]','[data-message-author-role]','[data-testid*="message-bubble"]',
    '[data-testid*="message-content"]','[data-testid*="thinking"]','[data-testid*="artifact-view"]',
    '[data-testid*="diff"]','[data-testid*="terminal"]','[data-testid*="transcript"]',
    '[data-lingua-field="private"]','[data-lingua-plugin="private"]','[data-testid="model-selector-custom-item"]',
    ...['agent-response','conversation-view','turn-cards-container','user-message','queued-messages-card','artifact-card',
      'artifact-pdf-view','changed-files-card','open-editor-single','open-editor-multi','conversation-list-sidebar',
      'mcp-app-file-view','csv-file-viewer','step-plan','automation-instructions-markdown'].map(s=>'[data-testid="'+s+'"]')].join(',');
  const editable='input,textarea,[contenteditable]:not([contenteditable="false"])';
  const controls='button,label,option,select,summary,h1,h2,h3,h4,[role="option"],[role="menuitem"],[role="tooltip"],[role="tab"],[role="dialog"],[data-testid*="settings"],[data-testid="mode-option-developer"],[data-testid="mode-option-non-technical"]';
  const mapFields=new Set(['model.badge','model.description','model.effort','skill.name','skill.description','plugin.name','plugin.description','command.description']);
  let overrides=baked,count=0,host,shadow,outline,tip,bar,card,badge,note,selected=[],observer;
  const originals=new WeakMap();
  const safe=t=>typeof t==='string'&&t.length<=300&&/[A-Za-z]/.test(t)&&!/[<>\\/@\x00-\x1f]|[A-Za-z0-9_-]{32,}|(?:secret|token|password|key)\s*[:=]|\d{7,}/i.test(t);
  bridge.exposeInMainWorld('linguaDisplay',{
    subscribe(fn){listeners.add(fn);fn(overrides.dynamic)},
    official(f,t){if(mapFields.has(f)&&safe(t)&&dynamic.size<2048)dynamic.set(t,f)}
  });
  function slots(el){
    if(!el?.closest||el===host||el.closest(protectedAreas))return [];
    const edit=el.closest(editable);
    if(edit&&edit!==el)return [];
    const result=[];
    function offer(node,attr,value){
      if(!value)return;
      const memory=originals.get(node)?.get(attr);
      const text=(memory?.last===value?memory.text:value.trim());
      if(!safe(text))return;
      let field=el.closest('[data-lingua-field]')?.dataset.linguaField||dynamic.get(text)||'';
      if(field.startsWith('model.')&&!el.closest('[data-testid^="model-selector-"],[role="tooltip"]'))return;
      if(field.startsWith('skill.')&&!el.closest('[data-lingua-field]'))return;
      if(field.startsWith('plugin.')&&!el.closest('[data-lingua-plugin="builtin"]'))return;
      if(field==='command.description'&&!el.closest('[role="option"],[role="menuitem"]'))return;
      if(!field&&!publicUI.has(text))return;
      if(!field&&attr==='text'&&!el.closest(controls)&&!el.closest('[data-testid*="model"],[data-testid*="skill"],[data-testid*="plugin"],[data-testid*="command"]'))return;
      result.push({node,el,attr,text,field,source:field?'dynamic':'ui',tag:el.localName,role:el.getAttribute('role')||''});
    }
    if(!edit)for(const node of el.childNodes)if(node.nodeType===3)offer(node,'text',node.data);
    for(const attr of ['placeholder','title','aria-label','alt'])if(!edit||attr!=='alt')offer(el,attr,el.getAttribute(attr));
    return result;
  }
  function update(el){
    for(const s of slots(el)){
      const dict=s.field?overrides.dynamic[s.field]:overrides.ui;
      const value=s.attr==='text'?s.node.data:s.el.getAttribute(s.attr);
      const prior=originals.get(s.node)?.get(s.attr);
      const raw=prior?.last===value?prior.raw:value;
      const next=dict&&Object.hasOwn(dict,s.text)?raw.replace(s.text,()=>dict[s.text]):raw;
      if(value===next)continue;
      let record=originals.get(s.node);
      if(!record)originals.set(s.node,record=new Map());
      record.set(s.attr,{raw,text:s.text,last:next});
      if(s.attr==='text')s.node.data=next;else s.el.setAttribute(s.attr,next);
    }
  }
  function scan(el){
    if(!el||el.nodeType!==1||el===host||el.closest(protectedAreas))return;
    update(el);
    const walker=document.createTreeWalker(el,NodeFilter.SHOW_ELEMENT,{acceptNode:n=>
      n===host||n.matches(protectedAreas)||n.parentElement?.closest(editable)?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});
    while(walker.nextNode())update(walker.currentNode);
  }
  function hot(next){
    overrides=next;
    for(const fn of listeners)fn(next.dynamic);
    if(!document.body)return;
    const needed=Object.keys(next.ui).length||Object.values(next.dynamic).some(m=>Object.keys(m).length);
    if(observer||needed)scan(document.body);
    if(!needed){observer?.disconnect();observer=null;return}
    if(observer)return;
    observer=new MutationObserver(records=>{
      const roots=new Set();
      for(const r of records){
        if(r.type==='childList'){for(const n of r.addedNodes)roots.add(n.nodeType===3?n.parentElement:n)}
        else roots.add(r.target.nodeType===3?r.target.parentElement:r.target);
      }
      for(const root of roots)scan(root);
    });
    observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['placeholder','title','aria-label','alt']});
  }
  async function refresh(){
    try{const s=await call('state');count=s.count;hot(s.overrides);if(badge)badge.textContent='待补译 '+count}
    catch(e){if(note)note.textContent=e.message}
  }
  function make(parent,tag,text){
    const n=document.createElement(tag);if(text)n.textContent=text;parent.append(n);return n;
  }
  function button(parent,text,fn){
    const b=make(parent,'button',text);b.onclick=e=>{if(e.isTrusted)Promise.resolve().then(fn).catch(err=>note.textContent=err.message)};return b;
  }
  function hit(e){
    const el=e.target;
    if(!el?.closest||el===host||el.closest(protectedAreas))return [];
    const direct=slots(el);
    const layout=el.closest('[data-testid="mode-option-developer"],[data-testid="mode-option-non-technical"]');
    if(layout){
      const texts=Array.from(layout.querySelectorAll('span,div')).flatMap(slots).filter(s=>s.attr==='text');
      return [...direct,...texts.filter(s=>!direct.some(d=>d.node===s.node && d.attr===s.attr))];
    }
    return direct.length?direct:slots(el.closest('button,[role="option"],[role="menuitem"]'));
  }
  function move(e){
    if(e.target===host||card.childNodes.length)return;
    const list=hit(e),r=e.target.getBoundingClientRect?.();
    if(!r)return;
    Object.assign(outline.style,{left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px',borderColor:list.length?'#42c7ad':'#f06a70'});
    tip.textContent=list.length?list[0].text+' · '+list[0].attr:'对话/代码区受保护，或无法确认官方来源，不可拾取';
  }
  function pick(e){
    if(!e.isTrusted||e.target===host||e.button===2&&!e.altKey||e.button===1)return;
    if(e.type==='contextmenu'&&!e.altKey)return;
    e.preventDefault();e.stopImmediatePropagation();
    if(e.type!=='pointerdown'&&e.type!=='contextmenu')return;
    const list=hit(e);if(!list.length){tip.textContent='对话/代码区受保护，或无法确认官方来源，不可拾取';return;}
    selected=list;card.replaceChildren();
    const select=make(card,'select');
    for(const s of list)make(select,'option',s.attr+' · '+s.text);
    const input=make(card,'input');input.placeholder='填写简体中文';
    const save=async manual=>{
      const {node,el,...row}=selected[select.selectedIndex];
      if(manual&&!input.value.trim())throw Error('请先填写中文');
      if(manual)row.zh=input.value.trim();
      count=await call('capture',row);await refresh();
      note.textContent=manual?'译文已保存':'已收录（共 '+count+' 条）';card.replaceChildren();
    };
    button(card,'自己填中文并立即生效',()=>save(true));button(card,'收录待 AI 翻译',()=>save(false));
    button(card,'取消',()=>card.replaceChildren());
  }

  function closeOnEscape(e){
    if(e.isTrusted && !e.repeat && e.key==='Escape'){
      e.preventDefault();e.stopImmediatePropagation();toggle();
    }
  }
  function toggle(){
    if(!document.body)return;
    const events=['pointerdown','mousedown','mouseup','pointerup','click','contextmenu'];
    if(host){
      window.removeEventListener('pointermove',move,true);for(const t of events)window.removeEventListener(t,pick,true);
      window.removeEventListener('keydown',closeOnEscape,true);
      host.remove();host=badge=note=shadow=bar=card=outline=tip=null;selected=[];

      return;
    }

    window.addEventListener('keydown',closeOnEscape,true);
    host=document.createElement('div');host.style.cssText='all:initial;position:fixed;inset:0;z-index:2147483647;pointer-events:none';
    shadow=host.attachShadow({mode:'closed'});document.documentElement.append(host);
    make(shadow,'style','*{box-sizing:border-box}section{font:14px/1.55 "Microsoft YaHei",sans-serif;background:#15384c;color:white;padding:10px 14px;pointer-events:auto;-webkit-app-region:no-drag;max-width:min(860px,96vw);margin:6px auto;border-radius:9px}button,select,input{font:inherit;margin:3px;padding:4px 8px}select{max-width:95%}aside{position:fixed;border:2px dashed;pointer-events:none}small{display:block;overflow-wrap:anywhere}');
    bar=make(shadow,'section','已开启“指哪译哪”模式：悬停预览，点击收录漏译；按住 Alt+右键 可抓取下拉菜单/悬浮提示；按 Esc 退出 ');
    badge=make(bar,'b','待补译 '+count);button(bar,'一键复制给 AI 补译',async()=>{await call('copy');note.textContent='已复制，请粘贴给 AI'});
    button(bar,'退出',toggle);tip=make(bar,'small');note=make(bar,'small');card=make(bar,'div');outline=make(shadow,'aside');
    window.addEventListener('pointermove',move,true);for(const t of events)window.addEventListener(t,pick,true);
    refresh();
  }
  ipc.on('lingua:signal',(_e,kind)=>kind==='toggle'?toggle():refresh());
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',refresh,{once:true});else refresh();
};
