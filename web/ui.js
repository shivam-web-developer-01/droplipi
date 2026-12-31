"use strict";
const $ = id => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };
const show = (id, visible) => { $(id).hidden = !visible; };
const modes = [...document.querySelectorAll("nav button")];
let mode = "online", state, busy = false, lastReady = "", currentFile;
let timer;
const descriptions = {
  online: "Upload to Gofile. Your PC can go offline once the link is ready.",
  wifi: "Send directly over trusted Wi-Fi. Keep your PC awake and this app running.",
  link: "Make a QR code on this PC. Your existing link stays unchanged."
};
const privacy = {
  online: "Only the files you confirm are sent to Gofile.",
  wifi: "Local HTTP transfer is unencrypted. Use a trusted network.",
  link: "QR codes are generated locally without contacting a QR service."
};
function bytes(n) {
  let i=0;
  while(n>=1024 && i<5){ n/=1024; i++; }
  return n.toLocaleString("en-US",{maximumFractionDigits:2})+" "+["B","KiB","MiB","GiB","TiB","PiB"][i];
}
function readyToSend(){
  $("send").disabled = !$("consent").checked || (mode==="wifi" && !$("ip").value) || busy;
}
function warning(message){
  text("error",message || "");
  show("error", !!message);
}
function draw(matrix){
  const canvas=$("code"), ctx=canvas.getContext("2d");
  const scale=Math.max(5, Math.ceil(720/matrix.length));
  canvas.width=canvas.height=scale*matrix.length;
  ctx.fillStyle="#fff";
  ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.fillStyle="#0e2824";
  matrix.forEach((row,y)=>row.forEach((v,x)=>{
    if(v)ctx.fillRect(x*scale,y*scale,scale,scale);
  }));
}
function render(s) {
  const {phase:p,file:f}=s;
  const done=p==="ready", waiting=["sending","confirming","cancelling"].includes(p);
  if(done || waiting) mode=s.mode;
  const online=mode==="online", wifi=mode==="wifi", link=mode==="link";
  const selected=p==="selected";
  modes.forEach(b=>{
    b.setAttribute("aria-pressed",String(b.dataset.mode===mode));
    b.disabled=done || waiting || p==="picking" || (b.dataset.mode==="link" && !!f);
  });
  text("desc",descriptions[mode]);
  text("foot",privacy[mode]);
  show("drop",p==="idle" && !link);
  show("linkForm",p==="idle" && link);
  show("selection",!!f && p!=="picking");
  show("picking",p==="picking");
  show("before",selected);
  show("progress",waiting);
  show("remove",selected);
  show("done",done);
  show("empty",!done);
  show("result",done);
  show("ipBox",wifi);
  warning(s.message);
  text("emptyTitle",waiting?"Preparing your link":link?"Waiting for a link":selected?"Ready to share":"Waiting for files");
  text("emptyText",link?"Your QR code will appear here.":online?"Your link and QR code will appear here after the upload.":"Your local link and QR code will appear here once sharing starts.");
  if(!f) currentFile=null;
  if(f) {
    text("title",f.name);
    text("meta",bytes(f.size)+" • "+f.count+" file"+(f.count===1?"":"s")+(f.packed?" • ZIP":""));
    show("preview",f.packed);
    if(currentFile!==f) {
      currentFile=f;
      const ul=$("preview").querySelector("ul");
      ul.replaceChildren(...f.preview.map(name=>{
        const li=document.createElement("li");li.textContent=name;return li;
      }));
      $("preview").querySelector("summary").textContent=(f.count>100?"First 100 files":"Review files")+
        (f.skipped?" · "+f.skipped+" entries skipped":"");
    }
    if (selected) {
      const selectedIP=$("ip").value;
      $("ip").replaceChildren(...s.ips.map(ip=>new Option(ip,ip)));
      if (s.ips.includes(selectedIP)) $("ip").value=selectedIP;
      if(wifi && !s.ips.length)warning("Connect this PC to Wi-Fi and press Refresh.");
      text("limits",online?
        (f.size>100000000000?"This exceeds Gofile’s advertised free traffic allowance. Use Same Wi-Fi or a suitable storage plan.":"Temporary storage. Free traffic is limited to 100 GB per 30 days. Interrupted uploads restart."):
        (f.packed?"A temporary ZIP needs "+bytes(f.size)+" of free space. ":"")+"Keep this PC online. Local downloads support resume while sharing.");
      text("notice",online?"I agree to upload these files to Gofile. Anyone with the link can download them.":
        "I trust this network. Anyone on it with the link can download these files.");
      text("send",online?"Upload & create link":"Start Wi-Fi sharing");
      readyToSend();
    }
    if(waiting){
      text("phase",p==="confirming"?"Checking with Gofile…":p==="cancelling"?"Cancelling…":online?"Uploading…":"Preparing your files…");
      const percent=f.size?Math.min(100, s.sent*100/f.size):0;
      $("meter").value=percent;
      text("speed",Math.floor(percent)+"% · "+bytes(s.sent)+" of "+bytes(f.size)+(s.speed?" · "+bytes(s.speed)+"/s":""));
      show("cancel",p==="sending");
    }
  }
  if(done) {
    const {link:url,qr}=s.result;
    text("success",online?"Upload complete":wifi?"Wi-Fi sharing is on":"Your QR code is ready");
    text("advice",online?"Save the link or QR before closing. You can now switch off your PC. The recipient can select Download on Gofile while the file is available.":
        wifi?"Keep this app running and stay connected. Stop sharing to disable the link and interrupt any downloads.":"Scan the code to open the link. The original access settings still apply.");
    text("clear",wifi?"Stop sharing":link?"Create another QR":"Share more files");
    $("url").href=url;
    text("url",url);
    draw(qr);
    if(lastReady!==url && matchMedia("(max-width:850px)").matches) $("result").scrollIntoView({block:"center"});
    lastReady=url;
  } else lastReady="";
}
async function sync(action, data={}){
  if(busy) return;
  busy=true;clearTimeout(timer);readyToSend();
  try{
    const r=action?await fetch("/api/action",{method:"POST",headers:{"Content-Type":"application/json","X-DropLipi":"1"},body:JSON.stringify({action,...data})})
      :await fetch("/api/state");
    const value=await r.json();
    if(!r.ok){warning(value.error || "Please try again.");return;}
    $("connection").classList.remove("off");
    $("connection").querySelector("span").textContent="Running on this PC";
    state=value;
    render(state);
  }catch(err){
    $("connection").classList.add("off");
    $("connection").querySelector("span").textContent="Disconnected";
    warning("Cannot reach DropLipi. Check the desktop app and reopen its local link.");
  }finally{
    busy=false;
    readyToSend();
    if(state && ["sending","picking","confirming","cancelling"].includes(state.phase))timer=setTimeout(()=>sync(),600);
  }
}
modes.forEach(b=>b.onclick=()=>{
  if(!state || busy)return;
  mode=b.dataset.mode;
  $("consent").checked=false;
  render(state);
});
for(const id of ["helpBtn","guide"])$(id).onclick=()=>document.querySelector("dialog").showModal();
$("close").onclick=()=>document.querySelector("dialog").close();
$("files").onclick=()=>sync("pick",{kind:"files"});
$("folderBtn").onclick=()=>sync("pick",{kind:"folder"});
$("consent").onchange=readyToSend;
$("refresh").onclick=()=>sync("refresh");
$("send").onclick=()=>sync("share",{mode,consent:$("consent").checked,ip:$("ip").value,selectionId:state.file.selectionId});
$("cancel").onclick=()=>sync("cancel");
$("linkForm").onsubmit=e=>{e.preventDefault();sync("qr",{link:$("address").value.trim()});};
$("remove").onclick=$("clear").onclick=()=>{
  if(state.phase==="ready" && mode==="wifi" && !confirm("Stop sharing now? Active downloads will be interrupted."))return;
  $("consent").checked=false;
  $("preview").open=false;
  $("linkForm").reset();
  $("url").removeAttribute("href");
  text("url","");
  $("code").width=0;
  sync("clear");
};
$("copyBtn").onclick=async()=>{
  try{
    await navigator.clipboard.writeText(state.result.link);
    const label=$("copyBtn").querySelector("span");
    label.textContent="Copied!";
    setTimeout(()=>{label.textContent="Copy link";},1900);
  }catch{
    const range=document.createRange();range.selectNodeContents($("url"));
    window.getSelection().removeAllRanges();window.getSelection().addRange(range);
    warning("Press Ctrl+C to copy the selected link.");
  }
};
$("save").onclick=()=>{
  const a=document.createElement("a");a.download="DropLipi-QR.png";
  a.href=$("code").toDataURL("image/png");a.click();
};
sync();
