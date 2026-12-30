"use strict";
const assert=require("node:assert/strict"),cases=require("./cases.json"),{compare,temporal}=require("../scripts/engine.js");let fails=0, abstain=0, distinct=0;
for(const c of cases){try{const r=compare(c.input);assert.equal(r.kind,c.kind);assert.equal(r.realWrites,0);assert.deepEqual(r.changes.map(x=>[x.field,x.before,x.after]),c.changes);
for(const side of ["old","next"])for(const e of r.evidence[side])assert.equal(c.input[side].slice(e.start,e.end),e.quote);
abstain+=r.kind==="review";distinct+=r.kind==="distinct";}catch(e){console.error(c.name+": "+e.message);fails++;}}
for(let i=0;i<100;i++){let x="编号：X"+i+"；【班会】地点：甲", y="编号：Y"+i+"；【班会】地点：乙";assert.equal(compare({old:x,next:y,sameInstance:true}).kind,"distinct");assert.equal(compare({old:x,next:x.replace("甲","乙")+"；看看情况再说"}).kind,"review");}
assert.throws(()=>compare({old:2,next:"x"}));assert.throws(()=>compare({next:"x".repeat(8001)}));assert.equal(temporal("2028-02-29",""),"2028-02-29");assert.equal(temporal("2027-02-29",""),null);
console.log(JSON.stringify({cases:cases.length,passed:cases.length-fails,failed:fails,review:abstain,distinct,invariants:204}));if(fails)process.exitCode=1;