'use strict';
module.exports=function localizeDefaultMenu(Menu, original, words) {
  if(process.platform!=='win32' || !original?.items) return original;
  const copy=menu=>menu.items.map(item=>{
    const label=item.label;
    const key=typeof label==='string'?label.replace(/&/g,''):label;
    const row={};
    for(const k of ['id','role','type','accelerator','enabled','visible','checked','icon','sublabel','toolTip','registerAccelerator','acceleratorWorksWhenHidden']) {
      if(item[k]!==undefined && item[k]!==null && item[k]!=='')row[k]=item[k];
    }
    if(label!=null) row.label=item.role && Object.hasOwn(words,key)?words[key]:label;
    if(item.submenu) row.submenu=copy(item.submenu);
    else if(!item.role && typeof item.click==='function')
      row.click=(clicked,window,event)=>{if(['checkbox','radio'].includes(item.type))item.checked=clicked.checked;return item.click(item,window,event);};
    return row;
  });
  const rows=copy(original);
  if(!rows.some(r=>r.id==='lingua-tools')) rows.push({id:'lingua-tools',label:'汉化工具',submenu:[{
    label:'开启“指哪译哪”补译模式',
    click:(_item,win)=>require('electron').app.emit('lingua-toggle',win&&require('./utils').getHubWebContents(win))
  }]});
  return Menu.buildFromTemplate(rows);
};
