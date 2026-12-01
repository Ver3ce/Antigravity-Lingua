'use strict';
// This closure is embedded only in the local renderer. No DOM, IPC or storage access.
module.exports = function makeLookup(words, publicLabels) {
  let active = false;
  let captureText = false;
  let limit = 80;
  const fields = new Set(['model.badge','model.effort','model.description','command.description','skill.name','skill.description','plugin.name','plugin.description']);
  const samples = new Map();
  const allowed = new Set(publicLabels);
  const api = Object.freeze({
    start(options = {}) {
      captureText = options.captureText === true;
      limit = captureText ? (Number.isSafeInteger(options.maxSamples) && options.maxSamples > 0 ? options.maxSamples : 500) : 80;
      samples.clear();
      active=true;
    },
    exportJson() {
      return JSON.stringify({schemaVersion:1, mode:captureText?'captureText':'redacted',exportedAt:new Date().toISOString(),
        dynamic:Array.from(samples.values(), ({field,label,count})=>({field,text:label,count}))},null,2);
    },
    stop() { active=false; },
    read() { return Array.from(samples.values(), x=>({...x})); },
    clear() { samples.clear(); }
  });
  if (typeof window !== 'undefined' && !Object.hasOwn(window,'AntigravityLinguaAudit'))
    Object.defineProperty(window,'AntigravityLinguaAudit',{value:api,enumerable:false});
  const display=typeof window!=='undefined' && window.linguaDisplay;
  let custom={};
  const seen=new Set();
  if(display)display.subscribe(value=>{custom=value});
  return function lookup(field,value,official) {
    if (official!==true || typeof value!=='string') return value;
    if(display){
      if(!Object.hasOwn(words[field]||{},value) && !seen.has(field+'\n'+value) && seen.size<2048){
        seen.add(field+'\n'+value);display.official(field,value);
      }
      if(custom[field] && Object.hasOwn(custom[field],value))return custom[field][value];
    }
    const entries=words[field];
    if(entries && Object.hasOwn(entries,value)) return entries[value];
    if(active && (captureText ? fields.has(field) && /[a-z]/i.test(value) : samples.size<80)) {
      // Raw text requires an explicit maintenance session.
      const safe=field==='model.badge' && value.length<=36 && value.split(' ').every(v=>allowed.has(v));
      const label=captureText || safe ? value : '';
      const key=field+'\n'+label;
      if (!samples.has(key) && samples.size>=limit) return value;
      const sample=samples.get(key) || {field,label,count:0};
      sample.count++; samples.set(key,sample);
    }
    return value;
  };
};
