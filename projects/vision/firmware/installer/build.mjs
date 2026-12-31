import {build} from 'esbuild';
import {readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';

const [, , dir, output] = process.argv;
const file = suffix => readFileSync(join(dir, 'vision_cam.ino' + suffix + '.bin'));
const merged = file('.merged');
const app = file('');
assert.equal(merged.length, 16 * 1024 * 1024);
assert(app.includes('VISION/1 SENSOR') && app.includes('VISION WIFI '), 'Expected GOOUUU V1.5 build');
assert(app.includes('mjpeg-v1') && app.includes('/stream'), 'Expected streaming firmware');
assert.equal(app.readUInt16LE(12), 9); // ESP32-S3
const equalAt = (offset, data) => assert(merged.subarray(offset,offset+data.length).equals(data));
equalAt(0, file('.bootloader'));
equalAt(0x8000, file('.partitions'));
equalAt(0x10000, app);
const parts = [[0, file('.bootloader')], [0x8000, file('.partitions')],
  [0xe000, merged.subarray(0xe000,0x10000)], [0x10000,app]];
assert(parts[2][1].some(b=>b!==255));
const images = parts.map(([address, data]) => [address,data.toString('base64')]);
const {outputFiles} = await build({entryPoints:['installer.js'],bundle:true,write:false,
  minify:true,platform:'browser',format:'iife',target:'chrome110',define:{IMAGES: JSON.stringify(images)}});
const script = outputFiles[0].text;
assert(!/<\/script/i.test(script));
const licenses = ['@espressif/esptool-js/LICENSE','esp-flasher-stub/LICENSE-MIT','pako/LICENSE','atob-lite/LICENSE.md']
  .map(path => path+'\n'+readFileSync(join('node_modules',path),'utf8')).join('\n\n');
const html = readFileSync('page.html','utf8')
  .replace('<!--licenses-->',()=>licenses.replaceAll('&','&amp;').replaceAll('<','&lt;'))
  .replace('<!--bundle-->',()=>'<script>'+script+'</script>');
writeFileSync(output,html);
