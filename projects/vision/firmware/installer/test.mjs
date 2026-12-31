// Exercise the actual browser handlers with a fake serial port. Never touches hardware.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {build} from 'esbuild';
import {test} from 'node:test';

test('ESP32-S3 loader stub is bundled offline',async()=>{
  const bundle=await build({stdin:{contents:`import {getStubJsonByChipName} from "@espressif/esptool-js";
    globalThis.stub=getStubJsonByChipName('ESP32-S3',0)`,resolveDir:process.cwd()},
    format:'iife',bundle:true,write:false,platform:'browser'});
  const env={atob,TextEncoder,TextDecoder};
  runInNewContext(bundle.outputFiles[0].text,env);
  assert((await env.stub).decodedText.length>0);
});

const source=readFileSync('installer.js','utf8').replace(/^import [^;]+;/,'');
function fixture(chip, size, protectedBoard=false) {
  const ui={};
  for(const [,id] of readFileSync('page.html','utf8').matchAll(/id="(\w+)"/g)) ui[id]={disabled:true};
  const writes=[];
  let accept=false;
  const context={
    document:{getElementById:id=>ui[id],querySelectorAll:()=>Object.entries(ui).map(([id,node])=>Object.assign(node,{id}))},
    navigator:{serial:{requestPort:async()=>({})}},
    Transport:class {async disconnect(){}},
    ESPLoader:class {
      chip={CHIP_NAME:chip};
      async main() {}
      async getSecurityInfo(){return {parsedFlags:{SECURE_BOOT_EN:protectedBoard},flashCryptCnt:0}}
      async detectFlashSize(){return size}
      async writeFlash(options){writes.push(options); throw Error('simulated disconnect')}
    },
    confirm:()=>accept,TextEncoder,TextDecoder,clearTimeout,atob,IMAGES:[[0,'AQID']]
  };
  runInNewContext(source,context);
  return {ui,writes,allow:()=>{accept=true}};
}

test('wrong chip, capacity or protected target never enables writing',async()=>{
  for(const args of [['ESP32','16MB'],['ESP32-S3','8MB'],['ESP32-S3','16MB',true]]){
    const {ui,writes}=fixture(...args);
    await ui.detect.onclick();
    assert(ui.flash.disabled && ui.backup.disabled && !ui.detect.disabled);
    assert.equal(writes.length,0);
  }
});

test('cancel leaves original firmware untouched and write failure allows retry',async()=>{
  const {ui,writes,allow}=fixture('ESP32-S3','16MB');
  await ui.detect.onclick();
  assert(!ui.flash.disabled);
  await ui.flash.onclick();
  assert.equal(writes.length,0);
  allow();
  await ui.flash.onclick();
  assert.equal(writes.length,1);
  assert.equal(writes[0].eraseAll,false);
  assert(!ui.detect.disabled && ui.flash.disabled);
  assert.match(ui.status.textContent,/写入未确认/);
});
