import {ESPLoader,Transport} from '@espressif/esptool-js';

const el = id => document.getElementById(id);
const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));
const message = text => { el('status').textContent=text; };
const detail = text => { el('detail').textContent=text; };
const progress = value => { el('bar').hidden=value===null; el('bar').value=value||0; };
const encoder = new TextEncoder();
const hex = bytes => Array.from(bytes,n=>n.toString(16).padStart(2,'0')).join('');
let port, transport, loader, reader, timer, sensor='', writing=false;
function controls(...enabled) {
  for(const node of document.querySelectorAll('button,input')) node.disabled=!enabled.includes(node.id);
}
function idle() { controls('detect','monitor'); }
function identified() { controls('backup','flash','release'); }
function configured() { controls('ssid','password','join','forget','release'); }

async function disconnect() {
  clearTimeout(timer);
  el('password').value='';
  const oldReader=reader;
  reader=null;
  if(oldReader) await oldReader.cancel().catch(()=>{});
  if(transport) await transport.disconnect().catch(()=>{});
  if(port?.readable) await port.close().catch(()=>{});
  port=transport=loader=null;
  progress(null);
  idle();
}

function onClick(button, action) {
  el(button).onclick=async()=>{
    controls();
    try { await action(); }
    catch(error) {
      message(error.name==='NotFoundError'?'已取消选择串口':writing?
        '写入未确认完成，请保持供电，重新检测并写入。':'串口连接中断，请检查 TTL 数据线和端口占用，重新连接。');
      writing=false;
      await disconnect();
    }
  };
}

onClick('detect',async()=>{
  port=await navigator.serial.requestPort();
  sensor=''; detail(''); el('ip').textContent='';
  message('正在识别芯片和 Flash，请保持连接…');
  transport=new Transport(port,false);
  loader=new ESPLoader({transport,baudrate:460800,terminal:{clean(){},write(){},writeLine(){}}});
  await loader.main();
  if(loader.chip.CHIP_NAME!=='ESP32-S3' || loader.secureDownloadMode) {
    message('芯片或安全模式不符合要求，未写入。'); return disconnect();
  }
  const info=await loader.getSecurityInfo();
  if(info.parsedFlags.SECURE_BOOT_EN || info.flashCryptCnt!==0) {
    message('检测到安全启动或 Flash 保护配置，已停止，未写入。'); return disconnect();
  }
  const size=await loader.detectFlashSize();
  if(size!=='16MB') {
    message('未检测到 16 MB Flash，已停止，未写入。'); return disconnect();
  }
  detail('ESP32-S3  /  16 MB Flash  /  TTL');
  message('检测通过 · 请确认板上丝印为 GOOUUU ESP32-S3-CAM V1.5');
  identified();
});

onClick('backup',async()=>{
  const parts=[];
  const size=16*1024*1024, step=256*1024;
  message('正在备份，请不要拔线或关闭页面…');
  for(let addr=0;addr<size;addr+=step){
    parts.push(await loader.readFlash(addr,step,(_,n)=>progress(100*(addr+n)/size)));
  }
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(parts,{type:'application/octet-stream'}));
  a.download='Vision-backup-'+Date.now()+'.bin';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),60000);
  progress(null);
  message('备份已读取 · 请在 Mac 确认 16 MB 文件下载成功再写入');
  identified();
});

onClick('flash', async()=>{
  if(!confirm('确认是 GOOUUU ESP32-S3-CAM V1.5，并同意覆盖原程序和分区表？如需保留原程序，请先取消并备份。')) return identified();
  writing=true;
  message('正在写入并校验固件，请不要拔线或关闭页面…');
  const fileArray=IMAGES.map(([address,data])=>({address,data:Uint8Array.from(atob(data),c=>c.charCodeAt(0))}));
  const total=fileArray.reduce((sum,f)=>sum+f.data.length,0);
  await loader.writeFlash({fileArray,flashSize:'keep',flashMode:'keep',flashFreq:'keep',
    eraseAll:false,compress:true,reportProgress(i,done){
      progress(100*(fileArray.slice(0,i).reduce((sum,f)=>sum+f.data.length,0)+done)/total);
    }});
  writing=false;
  progress(null);
  message('固件已校验 · 正在启动摄像头');
  await loader.after('hard_reset');
  await transport.disconnect();
  transport=loader=null;
  await sleep(450);
  await monitor();
});

async function send(command) {
  const writer=port.writable.getWriter();
  try { await writer.write(encoder.encode(command+'\n')); }
  finally { writer.releaseLock(); }
}
function timeout(ms,text) {
  clearTimeout(timer);
  timer=setTimeout(()=>{ message(text); controls('release'); },ms);
}
function receive(line) {
  if(!line.startsWith('VISION/1 ')) return;
  const [,kind,arg,extra]=line.split(' ');
  if(kind==='MEMORY' || kind==='BOOT') return;
  if(kind==='SENSOR' && /^[a-f0-9]{4}$/i.test(arg)) {
    sensor=arg==='5640'?'OV5640':'PID 0x'+arg;
    return;
  }
  if(!['ERR','IDLE','JOIN','IP','UNSAVED','TIMEOUT','INVALID','LOST'].includes(kind)) return;
  clearTimeout(timer);
  el('ip').textContent='';
  if(kind==='ERR'){
    const errors={MEMORY:'内存不符合 N16R8 要求',CAMERA:'摄像头初始化失败，请断电检查排线',JPEG:'未取得有效 JPEG，请断电检查镜头连接',NVS:'板上存储不可用'};
    message(errors[arg]||'板端自检未通过');
    detail('错误码 · '+arg+' '+(extra||''));
    controls('release'); return;
  }
  detail('ESP32-S3  /  内存自检通过  /  JPEG 正常'+(sensor?'  /  '+sensor:''));
  if(kind==='JOIN') {
    message('正在连接 Wi-Fi，请等待约 25 秒…');
    controls('release'); timeout(32000,'配网未确认，请断开连接后重新读取状态。'); return;
  }
  if(kind==='IP' || kind==='UNSAVED'){
    if(!/^(?:10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(arg)){
      message('当前地址不在 App 支持的私有网段，请换用家庭路由器。');
    } else {
      message(kind==='IP'?'已联网 · 请把下方 IP 填入安卓 App':'已联网，但配网记录未保存，断电后需重新配网。');
      el('ip').textContent=arg;
      detail(el('detail').textContent+'  /  '+arg);
    }
  } else message(({IDLE:'摄像头已就绪 · 请在第 3 步配网',TIMEOUT:'连接超时，请检查 2.4 GHz Wi-Fi 名称和密码后重试',INVALID:'配网格式错误，请重新输入',LOST:'Wi-Fi 已断开，请检查路由器'})[kind]);
  configured();
}

async function monitor() {
  await port.open({baudRate:115200});
  await port.setSignals({dataTerminalReady:false,requestToSend:false});
  const input=reader=port.readable.getReader();
  message('正在读取板上状态 · 如无响应，请轻按 RST');
  detail(''); sensor=''; el('ip').textContent='';
  controls('release');
  timeout(15000,'未收到 Vision 状态。请轻按 RST，若未烧录则断开连接后从第 1 步开始。');
  (async()=>{
    const decoder=new TextDecoder();
    let buffer='';
    try {
      while(reader===input) {
        const {value,done}=await input.read();
        if(done || reader!==input) break;
        buffer+=decoder.decode(value,{stream:true});
        const lines=buffer.split('\n');
        buffer=lines.pop().slice(-256);
        for(const line of lines) receive(line.trim());
      }
    } catch { /* unplugged */ }
    finally {
      input.releaseLock();
      if(reader===input) {
        reader=null; message('串口已断开 · 重新连接后可以直接读取状态');
        await disconnect();
      }
    }
  })();
  await send('\nVISION?');
}
onClick('monitor',async()=>{ port=await navigator.serial.requestPort(); await monitor(); });
onClick('join',async()=>{
  const name=encoder.encode(el('ssid').value),pass=encoder.encode(el('password').value);
  if(!name.length || name.length>32 || pass.length<8 || pass.length>63){
    message('Wi-Fi 名称限 1–32 字节，密码限 8–63 字节。'); configured(); return;
  }
  el('password').value='';
  message('正在发送 Wi-Fi 设置…'); timeout(6000,'板子未确认收到配置，轻按 RST 后再试。');
  await send('VISION WIFI '+hex(name)+' '+hex(pass));
});
onClick('forget',async()=>{
  if(!confirm('清除板上保存的 Wi-Fi 配置并断开网络？')) return configured();
  el('password').value=''; el('ssid').value='';
  timeout(5000,'未收到清除确认，请重新读取状态。');
  await send('VISION FORGET');
});
onClick('release',async()=>{
  if(loader) await loader.after('hard_reset').catch(()=>{});
  await disconnect();
  message('已关闭串口 · 关闭串口不会给板子断电');
});
if(!navigator.serial){
  controls();
  message('请将文件保存到 Mac，再使用桌面版 Google Chrome 打开。');
}
