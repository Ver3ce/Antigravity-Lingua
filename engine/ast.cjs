'use strict';
// The portable build carries its own Node runtime and that runtime's Acorn.
const fs = require('node:fs');
const path = require('node:path');
const acorn = require('internal/deps/acorn/acorn/dist/acorn');
const config = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const sandbox = fs.realpathSync(path.dirname(path.resolve(process.argv[2])));
function inSandbox(filename) {
  const abs = fs.existsSync(filename) ? fs.realpathSync(filename) :
    path.join(fs.realpathSync(path.dirname(filename)), path.basename(filename));
  const relative = path.relative(sandbox, abs);
  if (!relative || relative.startsWith('..'+path.sep) || relative==='..' || path.isAbsolute(relative))
    throw Error('分析与实验产物只能位于 .sandbox/work');
}
inSandbox(config.report);
for (const file of config.files) inSandbox(file.path);
const dictionary = config.words || {};
const slots = new Set(('label title placeholder description tooltip aria-label aria-description aria-placeholder emptyText emptyMessage message header subtitle helperText text buttonText actionLabel primaryLabel secondaryLabel cancelLabel confirmLabel loadingText defaultMessage caption alt detail heading name displayName children').split(' '));
const reported = [];
const publicLabels = new Set();
const changed = [];
const launchSites = [];
const frames = [];
const hooks = [];
const extraSlots='ariaLabel ariaDescription buttonLabel emptyStateText emptyStateTitle emptyStateDescription loadingLabel errorText tooltipText confirmText cancelText headingText successMessage searchPlaceholder inputPlaceholder linkText doneText body'.split(' ');
for(const p of extraSlots)slots.add(p);
const name = n => n?.name ?? n?.value;
function prop(n) { return n?.type === 'MemberExpression' && !n.computed ? name(n.property) : ''; }
function parse(src) {
  const opts = {ecmaVersion:'latest', allowHashBang:true};
  try { return acorn.parse(src, {...opts, sourceType:'script'}); }
  catch { return acorn.parse(src, {...opts, sourceType:'module'}); }
}
function visit(node, parents, fn) {
  fn(node, parents);
  parents.push(node);
  for (const x of Object.values(node)) {
    if (Array.isArray(x)) { for (const c of x) if (c?.type) visit(c, parents, fn); }
    else if (x?.type) visit(x, parents, fn);
  }
  parents.pop();
}
function propName(n) { return n?.type === 'Property' && !n.computed ? name(n.key) : ''; }
function react(n) { return n?.type === 'CallExpression' && ['createElement','jsx','jsxs'].includes(prop(n.callee)); }
const blockedTags = new Set(['code','pre','samp','kbd','script','style','textarea','option']);
const keys = n=>new Set((n?.properties||[]).map(propName));
const hasKeys = (n,...ks)=>ks.every(k=>keys(n).has(k));
function textSlot(node, parents, file) {
  if(parents.some(p=>react(p) && (blockedTags.has(name(p.arguments[0])) || p.arguments[1]?.properties?.some(x=>['contentEditable','dangerouslySetInnerHTML'].includes(propName(x))))))return;
  let child = node;
  let fields = [];
  for (let i=parents.length-1; i>=0; i--) {
    const p=parents[i];
    if (p.type==='ConditionalExpression' && child!==p.test ||
        p.type==='LogicalExpression' && child===p.right ||
        p.type==='ParenthesizedExpression') { child=p; continue; }
    if (p.type==='BinaryExpression' && p.operator==='+' && p.left.type==='Literal' && typeof p.left.value==='string') { child=p; continue; }
    if (p.type==='Property' && p.value===child && slots.has(propName(p))) {
      fields.push(propName(p));child=p;continue;
    }
    if (p.type==='Property' && p.value===child && propName(p)==='buttons') { fields.push('buttons');child=p;continue; }
    if (p.type==='ObjectExpression' && ['$typeName','properties','enum','definitionPath','inputSchema','uri','modelFacingText'].some(k=>keys(p).has(k))) return;
    if (['ObjectExpression','ArrayExpression'].includes(p.type)) {child=p;continue;}
    if (react(p)) {
      if (blockedTags.has(name(p.arguments[0])) || p.arguments[0]===child) return;
      if (fields.length===0 && p.arguments.indexOf(child)>=2) return 'children';
      if (fields.length===1 && p.arguments[1]===child && fields[0]!=='name') return fields[0];
      return;
    }
    if (file.kind==='shell' && fields.length===1 && !['name','text','children'].includes(fields[0]) &&
        (['MenuItem','Notification','showMessageBox','showMessageBoxSync','showOpenDialog','showSaveDialog','buildFromTemplate','showSheet'].includes(prop(p.callee)) ||
        (p.type==='VariableDeclarator' && file.nativeOptions?.has(name(p.id))))) return 'native.'+fields[0];
    if (file.kind==='shell' && p.type==='CallExpression' && ['setToolTip','setTitle','setMessage','setButtonLabel'].includes(prop(p.callee)) && p.arguments[0]===child) return 'native.'+prop(p.callee);
    // Standalone object fields need individual review before activation.
    if (fields.length===1 && !['name','text','message','children','detail','body'].includes(fields[0])) return 'metadata.'+fields[0];
    return;
  }
}
function readText(n) {
  if (n.type==='Literal' && typeof n.value==='string') return n.value;
  if (n.type==='TemplateLiteral') return n.quasis.map((q,i)=>q.value.cooked+(i<n.expressions.length?'{#'+i+'}':'')).join('');
}
function translate(n, target, src) {
  if (n.type==='Literal') return JSON.stringify(target);
  const positions=[...target.matchAll(/\{#(\d+)\}/g)];
  if (positions.length!==n.expressions.length || positions.some((m,i)=>Number(m[1])!==i)) throw Error('Template placeholders differ');
  let out='`', start=0;
  const esc=s=>s.replaceAll('\\','\\\\').replaceAll('`','\\`').replaceAll('${','\\${');
  for(const [i,m] of positions.entries()){
    out+=esc(target.slice(start,m.index))+'${'+src.slice(n.expressions[i].start,n.expressions[i].end)+'}';
    start=m.index+m[0].length;
  }
  return out+esc(target.slice(start))+'`';
}
function scanFile(file) {
  const src=fs.readFileSync(file.path,'utf8');
  const ast=parse(src), edits=[];
  const slice=n=>src.slice(n.start,n.end);
  const add=(n,value)=>edits.push([n.start,n.end,value]);
  const dynamic=(n,field,guard='true')=>{
    hooks.push({file:file.id,field});
    if(config.dynamic) add(n,'__agLinguaDisplay('+JSON.stringify(field)+',('+slice(n)+'),('+guard+'))');
  };
  const isFn=n=>['FunctionDeclaration','ArrowFunctionExpression','FunctionExpression'].includes(n.type);
  const enumRoot=(n,member)=>{
    const found=new Set();
    visit(n,[],x=>{if(prop(x)===member && x.object.type==='Identifier')found.add(name(x.object));});
    return found.size===1?[...found][0]:null;
  };
  const skillEnum=file.kind==='web' && src.includes('DiscoveryCategory') ? enumRoot(ast,'DiscoveryCategory') : null;
  const slashEnum=file.kind==='web' && src.includes('SlashCommandType') ? enumRoot(ast,'SlashCommandType') : null;
  let useRuntime=false, useMenu=false;
  const feedbackTables=new Map();
  if(config.feedback && file.kind==='web' && src.includes('feedback-steps-hint')){
    visit(ast,[],n=>{
      if(n.type!=='VariableDeclarator' || n.id.type!=='Identifier' || n.init?.type!=='ObjectExpression')return;
      if(!hasKeys(n.init,'bug-report','feature-request','auth-and-billing','remote-control-issue','general-feedback'))return;
      const labels=n.init.properties.map(p=>p.value?.value).filter(v=>typeof v==='string' && Object.hasOwn(config.feedback,v));
      if(labels.length)feedbackTables.set(n.id.name,Object.fromEntries(labels.map(v=>[v,config.feedback[v]])));
    });
  }
  file.nativeOptions=new Set();
  if(file.kind==='shell') visit(ast,[],n=>{
    if (n.type==='CallExpression' && ['showMessageBox','showMessageBoxSync','showOpenDialog','showSaveDialog'].includes(prop(n.callee))) {
      const arg=n.arguments.at(-1); if(arg?.type==='Identifier') file.nativeOptions.add(name(arg));
    }
  });
  visit(ast,[],(n,parents)=>{
    if(config.appearance && file.kind==='web' && react(n)){
      const props=n.arguments[1], get=k=>props?.properties?.find(p=>propName(p)===k)?.value;
      const resolver=get('resolveOptionToString');
      if(get('settingKey')?.value==='contrast' && resolver?.type==='Identifier'){
        const map=JSON.stringify(config.appearance.contrast);
        add(resolver,'v=>{const label='+slice(resolver)+'(v),m='+map+';return Object.hasOwn(m,label)?m[label]:label}');
        hooks.push({file:file.id,field:'appearance.contrast'});
      }
      const label=get('displayResolver'), tooltip=get('getOptionTooltip');
      const guard=tooltip?.body?.body?.[0]?.test;
      if(label?.type==='ArrowFunctionExpression' && label.params[0]?.type==='Identifier' &&
         label.body.type==='Identifier' && label.params[0].name===label.body.name &&
         guard?.callee?.object?.name==='Object' && prop(guard.callee)==='hasOwn' &&
         guard.arguments[1]?.name===tooltip.params[0]?.name && tooltip.params[0]?.name===label.body.name &&
         get('resolveOptionToTrailing') && slice(get('resolveOptionToTrailing')).includes('"theme-preset-plugin-icon"')){
        const v=label.body.name, map=JSON.stringify(config.appearance.theme);
        add(label.body,'('+slice(guard)+'?'+v+':((m)=>Object.hasOwn(m,'+v+')?m['+v+']:'+v+')('+map+'))');
        hooks.push({file:file.id,field:'appearance.theme'});
      }
    }
    if(feedbackTables.size && react(n)){
      const textarea=n.arguments[0]?.value==='textarea';
      const placeholder=textarea && n.arguments[1]?.properties?.find(p=>propName(p)==='placeholder')?.value;
      const slot=placeholder || (n.arguments[0]?.value==='span' && n.arguments[2]);
      if(slot?.type==='MemberExpression' && slot.computed && feedbackTables.has(name(slot.object))){
        add(slot,'((v,m)=>Object.hasOwn(m,v)?m[v]:v)('+slice(slot)+','+JSON.stringify(feedbackTables.get(name(slot.object)))+')');
        hooks.push({file:file.id,field:textarea?'feedback.placeholder':'feedback.label'});
      }else if(placeholder?.value==='Please list the steps to reproduce the issue'){
        add(placeholder,JSON.stringify(config.feedback[placeholder.value]));
        hooks.push({file:file.id,field:'feedback.steps'});
      }
    }
    if(config.swarm && n.type==='CallExpression' && prop(n.callee.expressions?.at(-1))==='pluginResponse' &&
       n.arguments.length===3 && src.includes("protocol.handle('plugin'") && src.includes('extensionAuthorities.get(')){
      add(n,'('+require('./swarm-view.cjs')+')('+slice(n)+','+slice(n.arguments[2])+','+JSON.stringify(config.swarm)+')');
    }
    if(config.home && file.kind==='web'){
      if(react(n) && n.arguments[0]?.value==='span' && prop(n.arguments[2])==='label' &&
         parents.some(p=>react(p)&&p.arguments[1]?.properties?.some(x=>propName(x)==='data-testid'&&x.value?.quasis?.[0]?.value.cooked==='suggested-action-row-'))){
        const v=n.arguments[2];add(v,'((s,m)=>Object.hasOwn(m,s)?m[s]:s)('+slice(v)+','+JSON.stringify(config.home)+')');
      }
      if(n.type==='ObjectExpression' && hasKeys(n,'sidecarId','title','path','url','entrypoint','titleBarStyle')){
        const id=n.properties.find(p=>propName(p)==='sidecarId').value;
        const v=n.properties.find(p=>propName(p)==='title').value;
        if(prop(id)==='sidecarId' && id.object.type==='Identifier' && v.type==='LogicalExpression'){
          add(v,'((s,c)=>s==="Swarm" && c?.env && Object.hasOwn(c.env,"SWARM_OVERVIEW") && Object.hasOwn(c.env,"SWARM_GRAPH_TAB")?"智能体集群":s)('+slice(v)+','+slice(id.object)+'.config)');
        }
      }
      if(n.type==='TemplateLiteral' && n.quasis[1]?.value.cooked===' pinned ' && prop(n.expressions[0])==='pinnedCount' &&
         n.expressions[1]?.consequent?.value==='conversation' && n.expressions[1]?.alternate?.value==='conversations'){
        add(n,'('+slice(n.expressions[0])+'+" 个置顶对话")');
      }
      if(n.type==='ConditionalExpression' && n.consequent.value==='Workspaces' && n.alternate.value==='Projects' &&
         parents.at(-1)?.type==='VariableDeclarator' && parents.at(-2)?.declarations?.some(d=>d.init?.type==='TemplateLiteral'||d.init?.consequent?.quasis?.some(q=>q.value.cooked.includes('(Archived)')))){
        add(n.consequent,'"工作区"');add(n.alternate,'"项目"');
      }
      if(n.type==='Literal' && ['Message subagent, @ to mention','Ask anything, @ to mention',', / for actions'].includes(n.value)){
        const fn=parents.findLast(isFn);
        if(fn && fn.end-fn.start<700 && slice(fn).includes('inputPlaceholder') && slice(fn).includes('supportsWorkflows')){
          add(n,JSON.stringify({'Message subagent, @ to mention':'给子智能体发消息，输入 @ 提及','Ask anything, @ to mention':'输入问题，按 @ 提及',', / for actions':'，按 / 选择操作'}[n.value]));
        }
      }
    }
    if(config.layout && file.kind==='web' && n.type==='ObjectExpression' && hasKeys(n,'slug','value','label','description','icon')){
      const slug=n.properties.find(p=>propName(p)==='slug').value.value;
      const branch=slug==='non-technical'?'project4k':slug==='developer'?'default':null;
      const props=['label','description'].map(k=>n.properties.find(p=>propName(p)===k).value);
      if(branch && props.every((v,i)=>prop(v)===(i?'description':'title') && prop(v.object)===branch)){
        for(const v of props)add(v,'((s,m)=>Object.hasOwn(m,s)?m[s]:s)('+slice(v)+','+JSON.stringify(config.layout)+')');
        hooks.push({field:'settings.layout.'+branch,file:file.id});
      }
    }
    if(config.extractLabels && file.kind==='web' && n.type==='Literal' && typeof n.value==='string' &&
       /^[A-Za-z][A-Za-z0-9 ,.'!?():+-]{1,149}$/.test(n.value)) publicLabels.add(n.value);
    if(config.pick && n.type==='CallExpression'){
      const key=n.arguments[0]?.value;
      const stmt=parents.at(-1);
      if(prop(n.callee)==='handle' && key==='window:toggle-devtools' && stmt?.type==='ExpressionStatement' &&
         src.includes('isLocalHubTopFrame') && src.includes('isAuthorizedHubMainFrameEvent')){
        const store=require('./user-store.cjs'), install=require('./lingua-main.cjs');
        edits.push([stmt.start,stmt.start,'('+install+')(require("electron"),require("./utils").isLocalHubTopFrame,require("./authBootstrap").getActiveLsBaseUrl,('+store+')('+JSON.stringify(config.pick.glossary)+'),'+JSON.stringify(config.pick.labels)+');\n']);
        hooks.push({field:'picker.main',file:file.id});
      }
      if(prop(n.callee)==='exposeInMainWorld' && key==='electronUpdater' && stmt?.type==='ExpressionStatement' && src.includes('createLocalSshRemoteAPI')){
        edits.push([stmt.start,stmt.start,'if(process.isMainFrame && location.protocol==="https:" && location.hostname==="127.0.0.1")('+require('./picker.cjs')+')(require("electron"),'+JSON.stringify(config.pick.labels)+','+JSON.stringify(config.pick.overrides)+');\n']);
        hooks.push({field:'picker.preload',file:file.id});
      }
      if(prop(n.callee)==='buildFromTemplate' && src.includes('tray.setToolTip(') && src.includes('tray.setContextMenu(') && n.arguments[0]?.type==='Identifier'){
        add(n.arguments[0],'[...'+slice(n.arguments[0])+',{label:"汉化工具",submenu:[{label:"开启“指哪译哪”补译模式",click:()=>require("electron").app.emit("lingua-toggle")}]}]');
        hooks.push({field:'picker.tray',file:file.id});
      }
    }
    if(file.kind==='web' && n.type==='ObjectExpression' && hasKeys(n,'tagTitle','tagDescription','modelAlias','modelId','value','contextWindowOptions')){
      for(const p of n.properties) if(['tagTitle','tagDescription'].includes(propName(p)) && prop(p.value)===propName(p)) {
        dynamic(p.value,propName(p)==='tagTitle'?'model.badge':'model.description');useRuntime=true;
      }
      const cw=n.properties.find(p=>propName(p)==='contextWindowOptions');
      visit(cw.value,[],o=>{
        if(o.type!=='ObjectExpression' || !hasKeys(o,'name','description','expensive'))return;
        const d=o.properties.find(p=>propName(p)==='description');
        if(d.value.type==='LogicalExpression' && d.value.left.type==='Identifier'){dynamic(d.value,'model.description');useRuntime=true;}
      });
    }
    if(file.kind==='web' && n.type==='ArrayExpression' && n.elements.length>5 && n.elements.length<80 && n.elements.every(e=>e?.type==='ObjectExpression' && keys(e).has('screen') && [...keys(e)].every(k=>k==='screen'||k==='label'))){
      const names=n.elements.map(e=>e.properties.find(p=>propName(p)==='screen').value.value);
      if(['General','Projects','Appearance','Developer'].every(k=>names.includes(k))){
        for(const obj of n.elements.filter(x=>!keys(x).has('label'))){
          const word=obj.properties[0].value.value;
          if(typeof word!=='string')continue;
          const slot='settings.screen',context='web|settings.screen|screen';
          reported.push({kind:'web',file:file.id,slot,context,word});
          if(dictionary[word] && (!config.contexts || config.contexts[word]?.includes(context)))edits.push([obj.end-1,obj.end-1,',label:'+JSON.stringify(dictionary[word])]);
        }
      }
    }
    if(file.kind==='shell' && n.type==='AssignmentExpression' && prop(n.left)==='label' && n.right.type==='BinaryExpression' && slice(n.right).includes("' running'")){
      const fn=parents.findLast(isFn);
      if(fn?.params.length===1 && fn.params[0].type==='Identifier' && slice(fn).includes("'running-agents'") && slice(fn).includes('.setContextMenu(')){
        const word='{#0} agents running',slot='tray.count',context='shell|tray.count|label';
        reported.push({kind:'shell',file:file.id,slot,context,word});
        if(dictionary[word] && (!config.contexts || config.contexts[word]?.includes(context))){
          const parts=dictionary[word].split('{#0}');
          if(parts.length!==2)throw Error('托盘计数占位符无效');
          add(n.right,JSON.stringify(parts[0])+' + '+name(fn.params[0])+' + '+JSON.stringify(parts[1]));
        }
      }
    }
    if(file.kind==='web' && n.type==='ObjectExpression' && hasKeys(n,'description','definitionPath') && slashEnum){
      const d=n.properties.find(x=>propName(x)==='description'), f=n.properties.find(x=>propName(x)==='definitionPath');
      const member=d.value.left, base=member?.object, info=f.value.expression?.object;
      if(prop(member)==='description' && base?.type==='Identifier' && prop(info)==='info' && name(info.object)===name(base)){
        dynamic(d.value,'command.description',name(base)+'.info?.type==='+slashEnum+'.SlashCommandType.SYSTEM');useRuntime=true;
      }
    }
    if(file.kind==='web' && n.type==='NewExpression' && slashEnum && n.arguments[2] && prop(n.arguments[2])==='description' && src.slice(n.arguments[0].start,n.arguments[0].end).includes('argumentValues') && src.slice(n.arguments[0].start,n.arguments[0].end).includes('"slashCommand"')){
      const obj=n.arguments[2].object;
      if(obj.type==='Identifier'){dynamic(n.arguments[2],'command.description',name(obj)+'.info?.type==='+slashEnum+'.SlashCommandType.SYSTEM');useRuntime=true;}
    }
    if(file.kind==='web' && react(n)){
      const props=n.arguments[1];
      if(hasKeys(props,'logo','params','searchQuery','badge','description','name')){
        const d=props.properties.find(x=>propName(x)==='description'), label=props.properties.find(x=>propName(x)==='name');
        const base=d.value.object;
        if(prop(d.value)==='description' && base?.type==='Identifier' && label.value.type==='LogicalExpression' && prop(label.value.left)==='displayName' && name(label.value.left.object)===name(base)){
          if(config.dynamic)edits.push([props.end-1,props.end-1,',linguaBuiltin:'+name(base)+'.isBuiltin===true']);
          for(const [arg,f] of [[d.value,'plugin.description'],[label.value,'plugin.name']])dynamic(arg,f,name(base)+'.isBuiltin===true');
          useRuntime=true;
        }
      }
      const id=props?.properties?.find(p=>propName(p)==='data-testid')?.value?.value;
      if(config.dynamic && id==='customization-card' && hasKeys(props,'data-card-name') && parents.findLast(isFn)?.type==='FunctionDeclaration'){
        edits.push([props.end-1,props.end-1,',"data-lingua-plugin":arguments[0]?.linguaBuiltin===true?"builtin":"private"']);
      }
      if(id==='model-selector-effort-option' && n.arguments.length===3 && n.arguments[2].type==='CallExpression'){
        dynamic(n.arguments[2],'model.effort');useRuntime=true;
      }
      if(skillEnum && n.arguments.length===3 && ['name','description'].includes(prop(n.arguments[2])) && n.arguments[2].object.type==='Identifier'){
        const near=parents.slice().reverse().filter(isFn).slice(0,3);
        if(near.some(f=>f.end-f.start<9000 && slice(f).includes('getAllSkills') && slice(f).includes('No skills available'))){
          const v=n.arguments[2];
          if(config.dynamic && props?.type==='ObjectExpression'){
            const guard=name(v.object)+'.discoveryCategory==='+skillEnum+'.DiscoveryCategory.BUILTIN';
            edits.push([props.end-1,props.end-1,',"data-lingua-field":('+guard+'?"skill.'+prop(v)+'":"private")']);
          }
          dynamic(v,'skill.'+prop(v),name(v.object)+'.discoveryCategory==='+skillEnum+'.DiscoveryCategory.BUILTIN');useRuntime=true;
        }
      }
    }
    if(file.kind==='shell' && prop(n.callee)==='setApplicationMenu' && n.arguments?.length===1 && n.arguments[0].type==='Identifier' && src.includes('getApplicationMenu(')){
      hooks.push({file:file.id,field:'native.menu'});
      if(config.nativeMenu){const menu=n.arguments[0];add(menu,'__agLinguaMenu('+slice(n.callee.object)+','+slice(menu)+')');useMenu=true;}
    }
    if (file.kind==='shell' && n.type==='IfStatement' && !n.alternate && n.test.type==='Identifier' && n.consequent.type==='BlockStatement') {
      const body=n.consequent.body, a=body.map(x=>x.expression).find(x=>prop(x?.callee)==='push' && x.arguments.length===1 && x.arguments[0].value==='--exit_on_stdin_close');
      if (a && a.callee.object.type==='Identifier' && body.some(x=>prop(x.expression?.right?.callee?.expressions?.at(-1))==='wslShellArgs') && src.includes("'--enable_sidecars'")) {
        launchSites.push(file.id);
        if(config.bundleName) {
          if(!/^bundle-[a-f0-9]{64}$/.test(config.bundleName)) throw Error('Invalid directory name');
          const mount='require("node:path").join(process.resourcesPath,".antigravity-lingua",'+JSON.stringify(config.bundleName)+')';
          const wsl=body.map(x=>x.expression?.right).find(x=>prop(x?.callee?.expressions?.at(-1))==='wslShellArgs');
          if(wsl.arguments.length!==3 || wsl.arguments[2].name!==name(a.callee.object))throw Error('WSL 参数结构发生变化');
          const prefix='lingua_dir=$(wslpath -u "$1") && test -r "$lingua_dir/index.html" || { echo "Unable to mount localized frontend in WSL" >&2; exit 1; }; shift; set -- "$@" --web_bundle_path "$lingua_dir"; ';
          add(wsl.arguments[1],JSON.stringify(prefix)+' + ('+slice(wsl.arguments[1])+')');
          add(wsl.arguments[2],'['+mount+', ...'+slice(wsl.arguments[2])+']');
          edits.push([n.end,n.end,' else { '+name(a.callee.object)+'.push("--web_bundle_path", '+mount+'); }']);
        }
      }
    }
    if (n.type!=='Literal' && n.type!=='TemplateLiteral' || parents.at(-1)?.type==='TaggedTemplateExpression') return;
    const word=readText(n); if(!word || !/[A-Za-z]/.test(word))return;
    if(config.projectControls && file.kind==='web'){
      const labels=config.projectControls, parent=parents.at(-1);
      if(['Copy {#0} Name','{#0} Settings','Delete {#0}'].includes(word) &&
         prop(n.expressions?.[0])==='capitalized' &&
         parents.some(p=>hasKeys(p,'copyLabel','onCopyClick','onSettingsClick','onDeleteClick'))){
        const variants=Object.fromEntries(['Project','Workspace'].map(type=>{
          const key=word.replace('{#0}',type);return [key,labels[key]];
        }));
        add(n,'((s,m)=>Object.hasOwn(m,s)?m[s]:s)('+slice(n)+','+JSON.stringify(variants)+')');return;
      }
      if(word==='{#0} task{#1} running' && n.expressions[0].type==='Identifier' &&
         n.expressions[1].consequent?.value==='' && n.expressions[1].alternate?.value==='s'){
        add(n,translate({...n,expressions:n.expressions.slice(0,1)},labels.taskCount,src));return;
      }
      if(Object.hasOwn(labels,word)){
        const match=(word.startsWith('Updated {#') && parent?.type==='ConditionalExpression' && slice(parent.test).includes('toDateString')) ||
          (word==='Show in File Explorer' && parent?.type==='ReturnStatement' && parents.some(p=>p.type==='SwitchStatement' && p.cases.some(c=>c.test?.value==='windows'))) ||
          (word.startsWith('New Conversation in ') && parent?.type==='ConditionalExpression' && [parent.consequent.value,parent.alternate.value].includes('New Conversation in Workspace')) ||
          (word.startsWith('Switch to ') && parent?.type==='ConditionalExpression' && parent.consequent.value==='Switch to default text direction' && parent.alternate.value==='Switch to RTL text direction') ||
          (word==='Browser' && propName(parent)==='label' && parents.some(p=>p.type==='LogicalExpression' && slice(p.left).includes('.browserSubagent')));
        if(match){add(n,translate(n,labels[word],src));return}
      }
    }
    if(file.kind==='shell' && /<(?:!doctype\s+html|html[\s>])/i.test(word) && word.length<300000){
      frames.push({file:file.id,word});
      if(config.htmlMap && Object.hasOwn(config.htmlMap,word))add(n,translate(n,config.htmlMap[word],src));
      return;
    }
    if(word.length>2400)return;
    let slot=textSlot(n,parents,file);
    const parent=parents.at(-1), object=parents.at(-2);
    if(file.kind==='web'){
      if(word==='This Computer' && parent?.operator==='??' && parent.right===n &&
         prop(parent.left)==='name' && parents.some(p=>isFn(p) && p.end-p.start<18000 && slice(p).includes('Where the agent runs')))
        slot='machine.defaultName';
      if(word==='Your This Computer setting' && parent?.alternate===n && parent.consequent?.value==='Your Remote setting')slot='machine.settingsHint';
      if(word==='Message input' && parent?.type==='AssignmentPattern' && propName(object)==='ariaLabel' && hasKeys(parents.at(-3),'menuOpen','hasAutocomplete','testId'))slot='composer.inputLabel';
      if(parent?.type==='ConditionalExpression' && parent.consequent.value==='Modify permissions for file, terminal, and MCP tools.' && parent.alternate.value==='Modify permissions for file and terminal tools.' && n!==parent.test)slot='permissions.toolsHint';
      if(word==='Give Feedback' && parent?.type==='ArrayExpression' && parent.elements[0]?.value==='Provide Feedback' && parent.elements[1]===n)slot='feedback.screenLabel';
      if(propName(parent)==='description' && object?.properties?.some(p=>propName(p)==='$typeName' && p.value.value==='exa.cortex_pb.WorkflowSpec') && object.properties.some(p=>propName(p)==='path' && p.value.value==='btw'))slot='command.btwHint';
    }
    if(file.kind==='web' && word==='This Conversation' && parent?.type==='ConditionalExpression' &&
       parent.consequent===n && parent.alternate.type==='TemplateLiteral' &&
       readText(parent.alternate)==='{#0} Settings' && prop(parent.alternate.expressions[0])==='capitalized')
      slot='permissions.scopeLabel';
    if(file.kind==='web' && word==='No Project' && parent?.type==='ReturnStatement' &&
       object?.type==='SwitchCase' && parent.argument===n){
      const cases=parents.at(-3)?.cases?.map(c=>c.test?.value) || [];
      if((object.test?.value==='standalone' && ['pseudoProject','project','none'].every(k=>cases.includes(k))) ||
         (object.test?.value==='noProject' && ['newWorkspace','lastWorkspace'].every(k=>cases.includes(k))))
        slot='project.emptyLabel';
    }
    const pattern=parents.at(-3);
    if(file.kind==='web' && parent?.type==='AssignmentPattern' && parent.right===n &&
       object?.value===parent && ['placeholder','ariaLabel'].includes(propName(object)) &&
       pattern?.type==='ObjectPattern' && hasKeys(pattern,'query','onQueryChange','placeholder','ariaLabel') &&
       parents.at(-4)?.params?.includes(pattern))slot='settings.searchHint';
    if(!slot && parent?.value===n && ((hasKeys(object,'all','skills','rules','global','builtin') && ['all','skills','rules','global','builtin'].includes(propName(parent))) || (hasKeys(object,'tagTitle','tagDescription') && ['tagTitle','tagDescription'].includes(propName(parent))) || (hasKeys(object,'named','unnamed') && propName(parent)==='unnamed') || (hasKeys(object,'low','medium','high','xhigh','max') && word.toLowerCase()!==word))) slot='ui.table';
    if(!slot && parent?.value===n && (hasKeys(object,'pending','in_review','approved','merged','abandoned') || hasKeys(object,'needsAttention','running','done','killed')))slot='status.table';
    if(!slot){
      let leaf=n, i=parents.length-1;
      while(i>=0 && ((parents[i].type==='ConditionalExpression' && parents[i].test!==leaf) || (parents[i].type==='LogicalExpression' && parents[i].right===leaf))){leaf=parents[i--];}
      const host=parents[i];
      if(host?.type==='ReturnStatement' || (host?.type==='ArrowFunctionExpression' && host.body===leaf)){
        const fn=parents.slice(0,i+1).findLast(isFn), idx=parents.indexOf(fn), key=idx>0?propName(parents[idx-1]):'';
        if(['resolveOptionToString','resolveOptionToDescription'].includes(key))slot='settings.option';
        else if(key==='named' && hasKeys(parents[idx-2],'named','unnamed'))slot='welcome.heading';
        else if(fn && fn.end-fn.start<10000 && slice(fn).includes('"Running command"') && slice(fn).includes('toolSummary') && ['Running command','Running {#0}'].includes(word))slot='tools.status';
      }
      // Translate literal alternatives inside a pure-interpolation UI template.
      const wrapper=parents.findLast(p=>p.type==='TemplateLiteral');
      if(!slot && wrapper && !/[A-Za-z]/.test(wrapper.quasis.map(q=>q.value.cooked).join('')) && parent?.type==='ConditionalExpression' && parent.test!==n && wrapper.expressions.includes(parent) && textSlot(wrapper,parents.slice(0,parents.indexOf(wrapper)),file))slot='ui.interpolation';
    }
    if(!slot && (word==='Thought for {#0}s' || word==='Thought Process' || word.startsWith('Thinking')) && parents.some(p=>isFn(p) && p.end-p.start<22000 && (slice(p).includes('thinking-collapsible-trigger') || slice(p).includes('thinkingDuration'))) && parent?.type==='ConditionalExpression' && parent.test!==n)slot='thinking.heading';
    if(!slot || (config.onlySlot && slot!==config.onlySlot)) return;
    const anchor=parents.findLast(p=>react(p) || p.type==='ObjectExpression');
    const shape=anchor?.type==='ObjectExpression' ? [...keys(anchor)].filter(Boolean).sort().join(',') : react(anchor)?'react.'+(anchor.arguments[0]?.type==='Literal'?name(anchor.arguments[0]):'component'):'expression';
    const context=[file.kind,slot,shape].join('|');
    reported.push({kind:file.kind,file:file.id,slot,context,word});
    if(Object.hasOwn(dictionary,word) && (!config.contexts || config.contexts[word]?.includes(context))) {
      edits.push([n.start,n.end,translate(n,dictionary[word],src)]);
    }
  });
  if(edits.length) {
    let end=src.length;const parts=[];
    for(const [a,b,v] of edits.sort((x,y)=>y[0]-x[0])) {
      if(b>end) throw Error('Overlapping UI expressions');
      parts.push(src.slice(b,end),v);end=a;
    }
    parts.push(src.slice(0,end));let out=parts.reverse().join('');
    if(useRuntime && config.dynamic){
      if(src.includes('__agLinguaDisplay'))throw Error('Runtime name already exists');
      const helper=require('./runtime.cjs');
      const words=['New','Default','Recommended','Experimental','Preview','Thinking','Fast','Low','High','Medium','Pro','Beta','Early','Access','Limited','Standard','Quick'];
      out+='\n;function __agLinguaDisplay(f,v,p){return (__agLinguaDisplay.lookup??=( '+helper.toString()+')('+JSON.stringify(config.dynamic)+','+JSON.stringify(words)+'))(f,v,p)}\n';
    }
    if(useMenu){
      // Declarations are hoisted. The table is initialized on first use.
      out+='\n;function __agLinguaMenu(M,m){return ('+require('./native.cjs').toString()+')(M,m,'+JSON.stringify(config.nativeMenu)+');}\n';
    }
    parse(out);
    fs.writeFileSync(file.path,out);
    changed.push({file:file.id,count:edits.length});
  }
}
for(const file of config.files) scanFile(file);
if(config.bundleName && launchSites.length!==1) throw Error('无法唯一定位本地语言服务启动参数，已保留原版。');
fs.writeFileSync(config.report,JSON.stringify({publicLabels:[...publicLabels],reported,changed,launchSites,frames,hooks,parser:acorn.version}));
