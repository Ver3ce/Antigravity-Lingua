module.exports=function install(E,authorize,origin,store,lexicon){
  const channel='lingua:local', windows=new Map(), words=new Set(lexicon);
  let watcher,timer;
  function allowed(event){
    try{return authorize(event)===true && new URL(event.senderFrame.url).origin===origin()}
    catch{return false}
  }
  function publish(kind){
    for(const [wc,frame] of windows){
      if(wc.isDestroyed()||frame!==wc.mainFrame||!allowed({sender:wc,senderFrame:frame})){windows.delete(wc);continue}
      frame.send('lingua:signal',kind);
    }
  }
  E.ipcMain.handle(channel,(event,op,arg)=>{
    if(!allowed(event))throw Error('仅允许本地客户端主窗口操作');
    if(op==='state'){
      windows.set(event.sender,event.senderFrame);
      const s=store.run('read');
      if(!watcher){
        watcher=require('node:fs').watch(store.dir,(_type,name)=>{
          if(!['user-overrides.json','user-inbox.json'].includes(String(name)))return;
          clearTimeout(timer);timer=setTimeout(()=>publish('changed'),120);
        });
        watcher.unref();
      }
      return {overrides:s.overrides,count:s.inbox.filter(r=>r.status==='pending').length};
    }
    if(op==='copy'){E.clipboard.writeText(store.run('prompt'));return true}
    if(op!=='capture')throw Error('操作不受支持');
    const row=store.clean(arg);
    if(row.source==='ui'&&!words.has(row.text))throw Error('无法确认官方界面来源');
    const s=store.run('capture',{...row,...(arg.zh===undefined?{}:{zh:arg.zh})});
    return s.inbox.filter(r=>r.status==='pending').length;
  });
  E.app.on('lingua-toggle',(_target)=>{
    const targets=[...windows].filter(([wc,f])=>!wc.isDestroyed()&&wc.mainFrame===f&&allowed({sender:wc,senderFrame:f}));
    const active=_target?targets.find(([wc])=>wc===_target):targets.find(([wc])=>wc.isFocused())||targets.at(-1);
    if(active)active[1].send('lingua:signal','toggle');
  });
};
