const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('web/configuration.js','utf8');
const code=source.slice(source.indexOf('async function load('),source.indexOf("document.querySelector('main').addEventListener('input'"));
let prompts=0,reads=0;
const context=vm.createContext({$:()=>({value:'2026-11'}),dirty:true,busy:false,loaded:null,confirm:()=>{prompts++;return false},api:async()=>{reads++;return {}},render:()=>{},status:()=>{}});
vm.runInContext(code,context);
(async()=>{
 await context.load();assert.equal(prompts,1);assert.equal(reads,0,'standalone cancel preserves edits');
 await context.load({type:'click'});assert.equal(prompts,2);assert.equal(reads,0,'native click cannot skip confirmation');
 await context.load(true);assert.equal(prompts,2);assert.equal(reads,1,'workspace confirmation avoids a second prompt');
 console.log('configuration reload guard passed');
})().catch(e=>{console.error(e);process.exitCode=1});
