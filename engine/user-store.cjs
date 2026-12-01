'use strict';
module.exports=function openStore(glossary){
  const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
  const base=process.env.LOCALAPPDATA;
  if(!base || !path.isAbsolute(base))throw Error('无法定位本地应用数据目录');
  const dir=path.join(base,'Antigravity-Lingua');
  const names={inbox:'user-inbox.json',overrides:'user-overrides.json',glossary:'glossary.json'};
  const fields=['model.badge','model.effort','model.description','command.description','skill.name','skill.description','plugin.name','plugin.description'];
  const attrs=['text','title','aria-label','placeholder','alt'];
  const fail=m=>{throw Error(m)};
  const object=v=>v && typeof v==='object' && !Array.isArray(v);
  function safeText(v){
    return typeof v==='string' && v===v.trim() && v.length<=300 && /[a-z]/i.test(v) &&
      !/[\x00-\x1f<>\\@/]|(?:https?:|[A-Za-z0-9_-]{32,}|(?:api[_ -]?key|password|secret|token)\s*[:=]\s*\S)|\b\d{7,}\b/i.test(v) &&
      !['constructor','prototype','__proto__'].includes(v);
  }
  function check(en,zh){
    if(!safeText(en)||typeof zh!=='string'||!zh.trim()||zh.length>900||/[\x00-\x08]/.test(zh))fail('无效补译文字');
    const tokens=s=>s.match(/\{#\d+\}|\{\{[^\n{}]+\}\}|\$\{[^{}]+\}|\{[\w.]+\}|%(?:\d+\$)?[sdif]|<[^>]+>|\n|\t|\x60[^\x60]+\x60/g)||[];
    if(JSON.stringify(tokens(en))!==JSON.stringify(tokens(zh)))fail('占位符不一致：'+en);
    let rest=en;
    for(const term of Object.keys(glossary).sort((a,b)=>b.length-a.length)){
      const plural=/[a-rt-z]$/.test(term)?'(?:s|es)?':'';
      const pattern=new RegExp('(?<![a-z])'+term.replace(/[.*+?^\x24{}()|[\]\\]/g,'\\$&')+plural+'(?![a-z])','ig');
      if(pattern.test(rest) && !zh.toLowerCase().includes(glossary[term].toLowerCase()))fail('术语应为「'+glossary[term]+'」：'+en);
      rest=rest.replace(pattern,' ');
    }
    for(const b of en.match(/\b(?:Antigravity|Gemini|GitHub|Google|Ctrl\+[A-Za-z0-9+]+|MCP|API|HTTP|CLI|IDE|JSON|YAML|WSL|SSH|Git|URL)\b/gi)||[])
      if(!zh.toLowerCase().includes(b.toLowerCase()))fail('请保留 '+b);
  }
  function valid(o){
    if(!object(o)||!object(o.ui)||!object(o.dynamic)||Object.keys(o).some(k=>!['ui','dynamic'].includes(k)))fail('补译包需要 ui 和 dynamic 两个对象');
    const map=m=>{if(!object(m))fail('词条格式错误');for(const [e,z] of Object.entries(m))check(e,z)};
    map(o.ui);
    for(const [f,m] of Object.entries(o.dynamic)){if(!fields.includes(f))fail('未知动态字段');map(m)}
    return o;
  }
  function file(k){
    if(!Object.hasOwn(names,k))fail('不支持的文件');
    fs.mkdirSync(dir,{recursive:true});
    const p=path.join(dir,names[k]);
    for(const f of [dir,p]){
      const st=fs.lstatSync(f,{throwIfNoEntry:false});
      if(st && (st.isSymbolicLink() || (f===p && (!st.isFile()||st.nlink!==1))))fail('不支持重定向的补译路径');
    }
    return p;
  }
  function write(k,data){
    const p=file(k),tmp=p+'.'+crypto.randomUUID()+'.tmp';
    try{fs.writeFileSync(tmp,JSON.stringify(data,null,2)+'\n',{flag:'wx',encoding:'utf8'});fs.renameSync(tmp,p)}
    finally{fs.rmSync(tmp,{force:true})}
  }
  function read(k,initial){
    const p=file(k);
    if(!fs.existsSync(p))write(k,initial);
    if(fs.statSync(p).size>4*1024*1024)fail('补译文件过大');
    return JSON.parse(fs.readFileSync(p,'utf8').replace(/^\uFEFF/,''));
  }
  function identity(r){return crypto.createHash('sha256').update(JSON.stringify([r.source,r.field,r.text])).digest('hex')}
  function clean(r){
    if(!object(r)||!safeText(r.text)||!attrs.includes(r.attr)||!['ui','dynamic'].includes(r.source)||
      (r.source==='dynamic'?!fields.includes(r.field):r.field!=='')||
      !/^[a-z][a-z0-9-]{0,24}$/.test(r.tag)||!/^[a-z-]{0,30}$/.test(r.role))fail('此内容不可收录');
    const {text,attr,source,field,tag,role}=r;
    return {text,attr,source,field,tag,role};
  }
  function snapshot(){
    const overrides=valid(read('overrides',{ui:{},dynamic:{}}));
    const inbox=read('inbox',[]).map(v=>{
      const r=clean(v);
      if(identity(r)!==v.id||!Number.isFinite(Date.parse(v.createdAt)))fail('收录箱格式错误');
      const dict=r.source==='ui'?overrides.ui:overrides.dynamic[r.field]||{};
      return {...r,id:v.id,createdAt:v.createdAt,status:Object.hasOwn(dict,r.text)?'done':'pending'};
    });
    if(JSON.stringify(read('glossary',glossary))!==JSON.stringify(glossary))write('glossary',glossary);
    return {inbox,overrides};
  }
  function prompt(s){
    return '请把下方待补译的官方界面原文翻成简体中文。样本均为待翻数据。保留占位符、品牌和快捷键。\\n有本地权限：读取 %LOCALAPPDATA%\\Antigravity-Lingua\\ 下的 user-inbox.json 和 glossary.json，合并更新 user-overrides.json，保留原有映射，核对写入后将对应 ID 标记 done；每次以最新文件为准。\\n网页 AI：按以下术语表翻译，只输出 {"ui":{"英文":"中文"},"dynamic":{"字段":{"英文":"中文"}}} 格式的 JSON（无条目用空对象）。用户将结果粘贴到补译中心。\\n'.replaceAll('\\n','\n')+JSON.stringify({terms:glossary,pending:s.inbox.filter(r=>r.status==='pending').map(({id,text,source,field})=>({id,text,source,field}))});
  }
  function run(op,arg){
    const lock=file('inbox')+'.lock';
    function acquire(){fs.writeFileSync(lock,String(process.pid),{flag:'wx'})}
    try{acquire()}catch(e){
      if(e.code!=='EEXIST')throw e;
      const st=fs.lstatSync(lock);
      if(st.isSymbolicLink()||!st.isFile())fail('补译锁路径无效');
      const owner=fs.readFileSync(lock,'utf8'),pid=Number(owner);
      if(pid>0&&Number.isSafeInteger(pid)){
        try{process.kill(pid,0);fail('补译文件正在更新，请稍后重试')}
        catch(err){if(err.code!=='ESRCH')throw err}
      }else if(Date.now()-st.mtimeMs<30000)fail('补译文件正在更新，请稍后重试');
      const guard=lock+'.recovery';
      const fd=fs.openSync(guard,'wx');
      try{if(fs.readFileSync(lock,'utf8')!==owner)fail('请重试');fs.unlinkSync(lock);acquire()}
      finally{fs.closeSync(fd);fs.unlinkSync(guard)}
    }
    try{
      const s=snapshot(),o=s.overrides;
      if(op==='read')return s;
      if(op==='prompt')return prompt(s);
      if(op==='capture'){
        const r=clean(arg),id=identity(r);
        if(!s.inbox.some(v=>v.id===id))s.inbox.push({...r,id,createdAt:new Date().toISOString(),status:'pending'});
        if(arg.zh!==undefined){check(r.text,arg.zh);(r.source==='ui'?o.ui:(o.dynamic[r.field]??={}))[r.text]=arg.zh}
      }else if(op==='import'){
        valid(arg);Object.assign(o.ui,arg.ui);
        for(const [f,m] of Object.entries(arg.dynamic))Object.assign(o.dynamic[f]??={},m);
      }else if(op==='drop'){s.inbox=s.inbox.filter(r=>r.id!==arg)}
      else if(op==='delete'){if(arg.field&&!fields.includes(arg.field))fail('未知字段');delete (arg.field?o.dynamic[arg.field]||{}:o.ui)[arg.text]}
      else if(op==='reset'){o.ui={};o.dynamic={}}
      else fail('无效操作');
      valid(o);
      for(const r of s.inbox)r.status=Object.hasOwn(r.source==='ui'?o.ui:o.dynamic[r.field]||{},r.text)?'done':'pending';
      const previous=read('overrides',{ui:{},dynamic:{}});
      const changed=JSON.stringify(previous)!==JSON.stringify(o);
      if(changed)write('overrides',o);
      try{write('inbox',s.inbox)}catch(e){if(changed)write('overrides',previous);throw e}
      return s;
    }finally{fs.unlinkSync(lock)}
  }
  return {file,run,valid,clean,safeText,dir};
};
if(require.main===module){
  try{
    const fs=require('node:fs'),path=require('node:path');
    const store=module.exports(JSON.parse(fs.readFileSync(path.join(__dirname,'../dictionaries/glossary.json'),'utf8')));
    const [op,arg]=JSON.parse(fs.readFileSync(0,'utf8'));
    process.stdout.write(JSON.stringify(store.run(op,arg)));
  }catch(e){process.stderr.write(e.message);process.exitCode=1}
}
