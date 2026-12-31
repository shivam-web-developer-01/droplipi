"use strict";
(() => {
const $ = id => document.getElementById(id);
const text = (id,v) => { $(id).textContent = v; };
const show = (id,b) => { $(id).hidden = !b; };
const tick = ms => new Promise(done=>setTimeout(done,ms));
const MB = 1024**2, FRAME = 16384, WINDOW = 8 * MB, SMALL = 64 * MB;
const MAX_FILES = 100000;
const options = {secure:true, host:"0.peerjs.com", port:443, path:"/",
  config:{iceServers:[{urls:"stun:stun.cloudflare.com:3478"}]}};
const hex = n => Array.from(crypto.getRandomValues(new Uint8Array(n)),v=>v.toString(16).padStart(2,"0")).join("");
const size = n => {
  let i=0; while(n>=1024 && i<5){ n/=1024;i++; }
  return n.toLocaleString("en",{maximumFractionDigits:2})+" "+["B","KiB","MiB","GiB","TiB","PiB"][i];
};
const warn = msg => {text("error",msg);show("error",!!msg);};
const fail = msg => {throw new Error(msg);};
const check = (ok,msg="Invalid transfer data. Start a new session.") => {if(!ok)fail(msg);};
const validInt = n => Number.isSafeInteger(n) && n>=0;
const saveURL = (url,name) => {const a=document.createElement("a");a.href=url;a.download=name;a.click();};
function saveBlob(blob,name){
  const url=URL.createObjectURL(blob);saveURL(url,name);setTimeout(()=>URL.revokeObjectURL(url),60000);
}
const validPath = path => typeof path==="string" && path.length>0 && path.length<=4096 &&
  path.split("/").every(p=>p && p.length<=255 && !/[\\<>:"|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]/.test(p)
    && !/[. ]$/.test(p) && !/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(p));
const skip = path=>path.split("/").some(p=>p.startsWith(".") ||
  /(^id_rsa$|^id_ed25519$|^credentials\.json$|^gofile\.guest$|^desktop\.ini$|^thumbs\.db$|\.(pem|key|pfx|p12|lnk|url)$)/i.test(p));
let sending=true, files=[], meta=null, code="", peer=null, conn=null, generation=0;
let rx=null, tx=null, deadline=null, chain=Promise.resolve(), active=false, complete=false;
let paused=false, speedStart=0, speedBase=0, lastDraw=0, allowGranted=false, selecting=false;
let drawTimer, signalTimer;
function chooseMode(send){
  if(!send && sending && files.length)$("remove").click();
  sending=send;warn("");
  show("startSend",send);show("startGet",!send);
  $("sendMode").setAttribute("aria-pressed",String(send));
  $("getMode").setAttribute("aria-pressed",String(!send));
}
function choose(list,folder){
  try {
    warn("");
    const seen=new Set();let total=0,skipped=0;
    const entries=[];
    for(const file of list){
      const path=folder?file.webkitRelativePath:file.name;
      if(skip(path)){skipped++;continue;}
      check(validPath(path),"Unsupported file or folder name. Rename it and try again.");
      const key=path.toLowerCase().normalize("NFC");
      check(!seen.has(key),"Duplicate file names. Select their parent folder instead.");
      seen.add(key); total+=file.size;
      entries.push({path,file});
    }
    check(entries.length && entries.length<=MAX_FILES && validInt(total),"Select 1 to 100,000 supported files.");
    const multi=folder||entries.length>1;
    const name=folder?entries[0].path.split("/")[0]:multi?"Multiple files":entries[0].path;
    files=entries;
    meta={name,size:total,count:entries.length,multi,session:hex(16)};
    text("chosenTitle",name);
    text("chosenMeta",entries.length+" file(s) · "+size(total)+(skipped?" · "+skipped+" skipped":""));
    text("reviewLabel",entries.length>100?"First 100 files":"Review files");
    $("names").replaceChildren(...entries.slice(0,100).map(e=>{
      const li=document.createElement("li");li.textContent=e.path;return li;
    }));
    show("choose",false);show("review",true);
  }catch(e){warn(e.message);}
}
function screen(title,desc,buttons=[],step="DIRECT P2P"){
  text("step",step);text("activeTitle",title);text("activeText",desc);
  for(const id of ["allow","save","pause","retry","match","transfer"])show(id,buttons.includes(id));
  text("reset",complete?"Start over":"Cancel");
}
function begin(){
  active=true;show("startSend",false);show("startGet",false);show("active",true);
  show("guidePanel",false);show("tips",true);show("access",false);
  $("sendMode").disabled=$("getMode").disabled=true;
}
function cleanup(){
  generation++;clearTimeout(deadline);clearTimeout(signalTimer);clearInterval(drawTimer);
  const old=conn;conn=null;tx=null;allowGranted=false;
  try{old?.close();}catch{}
}
function dispose(){
  cleanup();
  const prev=peer;peer=null;
  try{prev?.destroy();}catch{}
}
function downloadLink(){
  return (location.protocol==="https:"?location.origin+location.pathname:"http://127.0.0.1:47851/direct")+"#join="+code;
}
function invite(){
  const link=downloadLink();
  const img=qrcode(0,"M");img.addData(link);img.make();
  const c=$("qr"), count=img.getModuleCount(), n=16;
  c.width=c.height=(count+8)*n;
  const ctx=c.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,c.width,c.height);
  ctx.fillStyle="#102f29";
  for(let r=0;r<count;r++)for(let col=0;col<count;col++)if(img.isDark(r,col))ctx.fillRect((col+4)*n,(r+4)*n,n,n);
  text("code",code.match(/.{1,4}/g).join(" "));
  text("linkHint",location.protocol==="https:"?"Open the link on the other device.":
    "App links require DropLipi running on the receiver’s PC. For the portable page, paste the code or import the QR.");
  show("access",true);show("tips",false);
}
function parseCode(v){
  const raw=v.trim().toLowerCase().split("#join=").pop().replace(/[\s-]/g,"");
  check(/^[a-f0-9]{24}$/.test(raw),"Enter the 24-character pairing code or a DropLipi invite link.");
  return raw;
}
function blocked(message){
  if(complete)return;
  cleanup();paused=false;if(rx)rx.requested=false;warn(message);
  if(sending && peer?.open){
    screen("Waiting for a receiver","Share your code again. The other person can reconnect here without closing their tab.",[],"READY TO PAIR");
    invite();
  }else{
    screen("Connection interrupted","Keep both tabs open and reconnect. If your network blocks direct traffic, try a different network.",["retry"]);
  }
}
function send(obj){
  check(conn?.open,"Peer disconnected.");
  conn.dataChannel.send(JSON.stringify(obj));
}
function endError(e){
  if(complete)return;
  try{send({t:"stop"});}catch{}
  dispose();
  if(rx?.writer)rx.writer.abort().catch(()=>{});
  active=false;
  show("access",false);show("tips",true);
  screen("Transfer stopped","Start again after checking the file, browser and available space.");
  text("reset","Start over");
  warn(e?.message||"Transfer failed.");
}
async function pin(c){
  const get=s=>s?.sdp?.match(/^a=fingerprint:sha-256 ([0-9a-f:]+)/im)?.[1]?.toUpperCase();
  const pc=c.peerConnection;
  const a=get(pc.localDescription), b=get(pc.remoteDescription);
  check(a&&b,"The browser did not provide a connection fingerprint.");
  const input=[a,b].sort().join("/");
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(input));
  return String(new DataView(bytes).getUint32(0)%1000000).padStart(6,"0");
}
function attach(c){
  if(conn || complete || (!sending && c.peer!=="dl-"+code)){c.close();return;}
  conn=c;const gen=++generation;
  clearTimeout(deadline);
  deadline=setTimeout(()=>{if(c===conn)blocked("No direct path was found. Some routers and mobile networks block P2P.");},35000);
  c.on("error",()=>{if(c===conn)blocked("The other device could not connect.");});
  c.on("close",()=>{if(c===conn)blocked("Peer disconnected. Any open file will stay pending in this tab.");});
  c.on("open",()=>{
    if(c!==conn)return;
    clearTimeout(deadline);warn("");
    c.dataChannel.binaryType="arraybuffer";
    c.peerConnection.addEventListener("connectionstatechange",()=>{
      if(c===conn && ["failed","closed"].includes(c.peerConnection?.connectionState))blocked("The connection was lost.");
    });
    chain=chain.then(async()=>{
      if(gen!==generation)return;
      const number=await pin(c);
      if(gen!==generation)return;
      text("digits",number);show("access",false);show("tips",true);
      screen("Verify the connection",sending?"Ask the receiver to read their number. Only allow a match.":"Read this number to the sender. Wait for their approval.",sending?["match","allow"]:["match"],"CONNECTED");
    }).catch(e=>{if(gen===generation)endError(e);});
  });
  let queued=0;
  c.on("data",data=>{
    if(gen!==generation)return;
    const amount=typeof data==="string"?data.length:data.byteLength;
    queued+=amount;
    if(!validInt(amount)||amount>FRAME||queued>WINDOW+3*MB){endError(new Error("Invalid data size."));return;}
    chain=chain.then(async()=>{
      queued-=amount;
      if(gen!==generation)return;
      if(typeof data==="string") await control(JSON.parse(data),gen);
      else await binary(data,gen);
    }).catch(e=>{if(gen===generation)endError(e);});
  });
}
function start(){
  try{
    check(window.isSecureContext && crypto.subtle && window.RTCPeerConnection && window.Peer,"Open the portable page in desktop Chrome or Edge.");
    if(!sending)code=parseCode($("codeInput").value);
    else if(!code)code=hex(12);
    begin();dispose();warn("");paused=false;
    screen("Connecting…","Contacting the pairing service. No files have been sent.");
    const p=new Peer(sending?"dl-"+code:"dl-r-"+hex(12),options);
    peer=p;
    deadline=setTimeout(()=>{if(p===peer && !conn){dispose();blocked("The pairing service did not respond.");}},25000);
    p.on("error",e=>{
      if(p!==peer||complete||conn?.open)return;
      dispose();
      blocked(e.type==="peer-unavailable"?"That sender is unavailable. Check the code and keep the sender tab open.":"Pairing failed. Check internet access and try again.");
    });
    p.on("disconnected",()=>{
      if(p!==peer||complete)return;
      signalTimer=setTimeout(()=>{
        if(peer===p && !p.destroyed && p.disconnected){try{p.reconnect();}catch{}}
      },2500);
    });
    p.on("connection",c=>{
      if(p!==peer||!sending||conn||c.metadata?.app!=="DropLipi-1"||c.serialization!=="raw")c.close();
      else attach(c);
    });
    p.on("open",()=>{
      if(peer!==p||conn||complete)return;
      clearTimeout(deadline);
      if(sending){
        screen("Waiting for a receiver","Send the pairing code privately. File names and data are shared only after you approve.",[],"READY TO PAIR");
        invite();
        if(matchMedia("(max-width:850px)").matches)$("access").scrollIntoView({block:"center"});
      }else{
        screen("Finding the sender…","Trying to make a direct browser connection.");
        attach(p.connect("dl-"+code,{serialization:"raw",reliable:true,metadata:{app:"DropLipi-1"}}));
      }
    });
  }catch(e){warn(e.message);if(active)blocked(e.message);}
}

function progress(total,force=false){
  const now=performance.now();
  if(!force && now-lastDraw<220)return;
  lastDraw=now;
  $("progress").value=meta.size?total/meta.size:complete?1:0;
  text("amount",size(total)+" / "+size(meta.size));
  text("rate",complete?"100%":paused?"Paused":size(Math.max(0,total-speedBase)*1000/Math.max(250,now-speedStart))+"/s");
}
function transferScreen(total,name,i){
  speedBase=total;speedStart=performance.now();
  text("name",name);text("meta","File "+(i+1)+" of "+meta.count);
  screen(sending?"Sending directly":"Saving directly","Keep both tabs open and devices awake.",["transfer","pause"],"TRANSFERRING");
  text("pause",paused?"Resume":"Pause");progress(total,true);
}
function finished(){
  complete=true;active=false;paused=false;
  screen("Transfer complete",sending?"The receiver confirmed all file data. You can close this tab.":
    rx.memory?"Your browser download has started. Check Downloads.":"All files are saved. You can now close this tab.",["transfer"],"DONE");
  text("name",meta.name);text("meta",meta.count+" file(s)");progress(meta.size,true);
  clearTimeout(deadline);
}
async function pump(job,gen){
  try{
    const entry=files[job.i], file=entry.file;
    send({t:"file",i:job.i,path:entry.path,size:file.size,offset:job.sent});
    transferScreen(job.base+job.sent,entry.path,job.i);
    while(job.sent<file.size){
      if(gen!==generation || tx!==job)return;
      const dc=conn.dataChannel;
      if(paused||job.remotePaused||job.sent-job.ack>=WINDOW||dc.bufferedAmount>=2*MB){await tick(20);continue;}
      const start=job.sent,n=Math.min(MB, file.size-start);
      const buf=await file.slice(start,start+n).arrayBuffer();
      if(gen!==generation || tx!==job)return;
      check(buf.byteLength===n,"File changed during transfer.");
      for(let p=0;p<n;p+=FRAME){
        dc.send(new Uint8Array(buf,p,Math.min(FRAME,n-p)));
      }
      job.sent+=n;
    }
    if(gen===generation && tx===job)send({t:"end",i:job.i});
  }catch(e){
    if(gen===generation){
      if(!conn?.open)blocked("Connection interrupted.");
      else endError(e);
    }
  }
}
function requestFile(){
  rx.requested=true;send({t:"get",i:rx.i,offset:rx.offset});
}
function safeMeta(m){
  return m && typeof m.multi==="boolean" && validInt(m.count)&&m.count>=1 && m.count<=MAX_FILES &&
    (m.multi||m.count===1)&&validInt(m.size)&&validPath(m.name)&&!m.name.includes("/")&&!skip(m.name)&&
    typeof m.session==="string"&&/^[0-9a-f]{32}$/.test(m.session);
}
function checkOffer(m){
  check(safeMeta(m));
  if(meta){
    check(["name","size","count","multi","session"].every(k=>m[k]===meta[k]),"Different transfer detected. Start again.");
  }else meta=m;
  const can=meta.multi?!!window.showDirectoryPicker:!!window.showSaveFilePicker || meta.size<=SMALL;
  text("name",meta.name);text("meta",meta.count+" file(s) · "+size(meta.size));
  text("save",rx?"Resume transfer":meta.multi?"Choose destination folder":"Save file");
  screen(rx?"Ready to resume":"Incoming files",!can?"Use desktop Chrome or Edge for this transfer. This browser only supports single files up to 64 MiB.":
    rx?"Continue from the last data written in this tab.":meta.multi?"Choose a trusted location. A new DropLipi subfolder will be created.":"Only accept files from someone you trust.",
    can?["transfer","save"]:["transfer"],"SENDER APPROVED");
  progress(rx?rx.base+rx.offset:0,true);
}
async function accept(){
  if(selecting)return;
  const gen=generation;
  selecting=true;warn("");$("save").disabled=true;
  try{
    if(!rx){
      const state={i:0,offset:0,base:0,entry:null,writer:null,dir:null,memory:false,parts:[],buffer:new Uint8Array(MB),used:0,seen:new Set()};
      if(meta.multi){
        const dir=await window.showDirectoryPicker({mode:"readwrite"});
        if(gen!==generation)return;
        state.dir=await dir.getDirectoryHandle("DropLipi-"+hex(8),{create:true});
      }else if(window.showSaveFilePicker){
        const handle=await window.showSaveFilePicker({suggestedName:meta.name});
        if(gen!==generation)return;
        state.writer=await handle.createWritable();
      }else{
        check(meta.size<=SMALL);state.memory=true;
      }
      if(gen!==generation){await state.writer?.abort();return;}
      rx=state;
    }
    rx.used=0;rx.inFile=false;
    show("save",false);requestFile();
  }catch(e){if(e.name!=="AbortError")warn("Cannot open the destination. Check its name, permissions and free space.");}
  finally{selecting=false;$("save").disabled=false;}
}
async function openEntry(m){
  check(rx && !rx.inFile && m.i===rx.i && m.offset===rx.offset && validPath(m.path) && !skip(m.path));
  check(validInt(m.size)&&m.size<=meta.size-rx.base && m.size>=rx.offset);
  if(!meta.multi)check(m.path===meta.name && m.size===meta.size);
  if(rx.entry)check(rx.entry.path===m.path && rx.entry.size===m.size);
  else{
    const key=m.path.toLowerCase().normalize("NFC");
    check(!rx.seen.has(key),"Duplicate file path.");
    if(meta.multi){
      const parts=m.path.split("/");
      const name=parts.pop();let dest=rx.dir;
      for(const part of parts)dest=await dest.getDirectoryHandle(part,{create:true});
      try{
        await dest.getFileHandle(name);
        fail("A file with that name already exists. Stopped to avoid replacing it.");
      }catch(e){if(e.name!=="NotFoundError")throw e;}
      const handle=await dest.getFileHandle(name,{create:true});
      rx.writer=await handle.createWritable();
    }
    rx.entry={path:m.path,size:m.size};rx.seen.add(key);
  }
  rx.inFile=true;rx.used=0;transferScreen(rx.base+rx.offset,m.path,rx.i);
}
async function flush(gen){
  const n=rx.used;if(!n)return;
  const piece=rx.buffer.subarray(0,n);
  if(rx.memory)rx.parts.push(piece.slice());
  else await rx.writer.write(piece);
  rx.offset+=n;rx.used=0;
  if(gen!==generation)return;
  send({t:"ack",i:rx.i,pos:rx.offset});
  progress(rx.base+rx.offset);
}
async function binary(data,gen){
  check(!sending && rx?.inFile && data instanceof ArrayBuffer && data.byteLength>0 && data.byteLength<=FRAME);
  check(rx.used+data.byteLength<=MB && rx.offset+rx.used+data.byteLength<=rx.entry.size);
  rx.buffer.set(new Uint8Array(data),rx.used);rx.used+=data.byteLength;
  if(rx.used===MB)await flush(gen);
}
async function closeEntry(gen){
  check(rx.offset+rx.used===rx.entry.size,"Incomplete file.");
  await flush(gen);
  if(gen!==generation)return;
  if(rx.memory)saveBlob(new Blob(rx.parts,{type:"application/octet-stream"}),meta.name);
  else await rx.writer.close();
  rx.writer=null;rx.base+=rx.offset;rx.offset=0;rx.i++;rx.entry=null;rx.inFile=false;
  if(rx.i===meta.count){
    check(rx.base===meta.size);
    if(gen===generation)send({t:"done",size:rx.base});
    finished();
  }else if(gen===generation)requestFile();
}
async function control(m,gen){
  check(m && typeof m.t==="string");
  if(m.t==="stop"){endError(new Error("The other device cancelled."));return;}
  if(sending){
    check(allowGranted);
    if(m.t==="get"){
      check(validInt(m.i)&&m.i<files.length && validInt(m.offset)&&m.offset<=files[m.i].file.size);
      if(tx)check(m.i===tx.i+1 && tx.ack===files[tx.i].file.size);
      const base=tx?tx.base+files[tx.i].file.size:files.slice(0,m.i).reduce((n,e)=>n+e.file.size,0);
      tx={i:m.i,base,sent:m.offset,ack:m.offset,remotePaused:false};
      void pump(tx,gen);
    }else if(m.t==="ack"){
      check(tx&&m.i===tx.i&&validInt(m.pos)&&m.pos>=tx.ack&&m.pos<=tx.sent);
      tx.ack=m.pos;progress(tx.base+m.pos);
    }else if(m.t==="pause"){
      check(tx&&typeof m.paused==="boolean");tx.remotePaused=m.paused;
      text("activeText",m.paused?"Receiver paused the transfer.":"Keep both tabs open and devices awake.");
    }else if(m.t==="done"){
      check(tx&&tx.i===meta.count-1&&m.size===meta.size&&tx.ack===files[tx.i].file.size);
      finished();
    }else fail("Unexpected transfer request.");
  }else{
    if(m.t==="offer"){
      check(!allowGranted);allowGranted=true;checkOffer(m.meta);
    }else if(m.t==="file"){
      check(allowGranted && rx?.requested);
      await openEntry(m);
    }else if(m.t==="end"){
      check(rx?.inFile && rx.i===m.i);await closeEntry(gen);
    }else fail("Unexpected sender message.");
  }
}

async function copy(id,value){
  const old=$(id).textContent;
  try{await navigator.clipboard.writeText(value);text(id,"Copied!");setTimeout(()=>text(id,old),1800);}
  catch{window.prompt("Copy this invite",value);}
}
$("allow").onclick=()=>{
  if(!sending||!conn?.open||allowGranted)return;
  allowGranted=true;
  send({t:"offer",meta});
  screen("Waiting for the receiver","They can now choose where to save your files.",[],"APPROVED");
};
$("pause").onclick=()=>{
  paused=!paused;
  if(!sending && conn?.open)send({t:"pause",paused});
  text("pause",paused?"Resume":"Pause");
  text("activeText",paused?"Paused. Data already in transit may still arrive.":"Keep both tabs open and devices awake.");
};
$("reset").onclick=async()=>{
  if(!complete && active && (rx||tx) && !confirm("Cancel the transfer? Unfinished data will be lost."))return;
  if(!complete && conn?.open)try{send({t:"stop"});}catch{}
  active=false;dispose();
  if(rx?.writer)try{await rx.writer.abort();}catch{}
  if(location.hash)history.replaceState(null,"",location.href.split("#")[0]);
  location.reload();
};
$("sendMode").onclick=()=>chooseMode(true);
$("getMode").onclick=()=>chooseMode(false);
$("files").onclick=()=>$("fileInput").click();
$("folder").onclick=()=>$("dirInput").click();
$("fileInput").onchange=e=>choose(e.target.files,false);
$("dirInput").onchange=e=>choose(e.target.files,true);
$("remove").onclick=()=>{
  files=[];meta=null;warn("");show("choose",true);show("review",false);
  $("fileInput").value=$("dirInput").value="";
};
$("invite").onclick=$("join").onclick=$("retry").onclick=start;
$("save").onclick=accept;
$("copy").onclick=()=>copy("copy",code);
$("copyLink").onclick=()=>copy("copyLink",downloadLink());
$("saveQR").onclick=()=>saveURL($("qr").toDataURL("image/png"),"DropLipi-pair.png");
$("scan").onclick=()=>$("qrInput").click();
$("qrInput").onchange=async e=>{
  let img;
  try{
    const [file]=e.target.files;check(file?.size<=10*MB,"Use a QR image under 10 MiB.");
    img=await createImageBitmap(file);
    const scale=Math.min(1,1400/Math.max(img.width,img.height));
    const canvas=document.createElement("canvas");canvas.width=img.width*scale;canvas.height=img.height*scale;
    const ctx=canvas.getContext("2d");ctx.drawImage(img,0,0,canvas.width,canvas.height);
    const pixels=ctx.getImageData(0,0,canvas.width,canvas.height);
    const result=jsQR(pixels.data,pixels.width,pixels.height);
    check(result,"QR not found. Try the original image or paste the code.");
    $("codeInput").value=parseCode(result.data);warn("");
  }catch(e){warn(e.message);}finally{img?.close();$("qrInput").value="";}
};
$("portable").onclick=async()=>{
  try{
    const response=await fetch("/direct");
    check(response.ok);saveBlob(await response.blob(),"DropLipi-Direct.html");
  }catch{warn("Use DropLipi-Direct.html from the Windows package.");}
};
show("portable",location.hostname==="127.0.0.1");
for(const id of ["helpBtn","guide"])$(id).onclick=()=>document.querySelector("dialog").showModal();
$("close").onclick=()=>document.querySelector("dialog").close();
if(location.hash.startsWith("#join=")){
  chooseMode(false);
  try{$("codeInput").value=parseCode(location.hash);}catch(e){warn(e.message);}
}
window.addEventListener("beforeunload",e=>{
  if(active&&!complete){e.preventDefault();e.returnValue="";}
});
window.addEventListener("pagehide",dispose);
})();
