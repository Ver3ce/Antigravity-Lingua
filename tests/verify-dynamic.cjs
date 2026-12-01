const assert=require('node:assert/strict');
global.window={};
const dictionary=require('../dictionaries/dynamic.json');
const lookup=require('../engine/runtime.cjs')(dictionary,['New','Preview']);
let total=0;
for(const [field,rows] of Object.entries(dictionary))for(const [source,target] of Object.entries(rows)){
  assert.equal(lookup(field,source,true),target);
  assert.equal(lookup(field,source,false),source);
  total++;
}
const audit=window.AntigravityLinguaAudit;
assert.equal(lookup('model.badge','New Preview',true),'New Preview');
assert.equal(audit.read().length,0);
audit.start();
lookup('skill.description','confidential customer description',true);
lookup('model.badge','New Preview',true);
lookup('plugin.name','private content',false);
assert.deepEqual(audit.read(),[{field:'skill.description',label:'',count:1},{field:'model.badge',label:'New Preview',count:1}]);
audit.stop();
audit.clear();
assert.equal(audit.read().length,0);
console.log(total,'dynamic field/value pairs passed');
audit.start({captureText:true});
for(const field of Object.keys(dictionary)){
  lookup(field,'Unseen official display text',false);
  lookup(field,'Unseen official display text',true);
  lookup(field,'Unseen official display text',true);
  lookup(field,Object.keys(dictionary[field])[0],true);
}
lookup('other','Outside official fields',true);
const full=JSON.parse(audit.exportJson());
assert.equal(full.schemaVersion,1);
assert.equal(full.mode,'captureText');
assert.ok(Number.isFinite(Date.parse(full.exportedAt)));
assert.deepEqual(full.dynamic,Object.keys(dictionary).map(field=>({field,text:'Unseen official display text',count:2})));
audit.start({captureText:true,maxSamples:1});
for(const v of ['First sample','Second sample','First sample'])lookup('model.badge',v,true);
assert.equal(audit.read()[0].count,2);
assert.equal(audit.read().length,1);
audit.start();
lookup('model.description','Sensitive sentence',true);
assert.deepEqual(JSON.parse(audit.exportJson()).dynamic,[{field:'model.description',text:'',count:1}]);
assert.equal(JSON.parse(audit.exportJson()).mode,'redacted');
audit.stop();
