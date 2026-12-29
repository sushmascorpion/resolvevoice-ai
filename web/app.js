"use strict";
const $=id=>document.getElementById(id);
const paths={
 wave:"M3 10v4 M7.5 6v12 M12 3v18 M16.5 7v10 M21 10v4",
 grid:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 history:"M3 5v5h5 M3 10a9 9 0 1 1 1 7 M12 7v5l3 2",
 help:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9.5 9a2.6 2.6 0 1 1 4 2.3Q12 12 12 14 M12 17h.01",
 flask:"M9 3h6 M10 3v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3 M8 14h8",
 mic:"M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v4",
 muted:"M3 3l18 18 M9 5a3 3 0 0 1 6 1v5 M9 9v3a3 3 0 0 0 4 3 M5 11a7 7 0 0 0 12 5 M19 11l-.4 2 M12 18v4",
 chat:"M7 4h10q4 0 4 4v7q0 4-4 4H9l-6 3V8q0-4 4-4z M8 10h8 M8 14h5",
 phone:"M5 3h3l2 5-2.4 2.3a15 15 0 0 0 6.1 6.1L16 14l5 2v3q0 2-2 2A17 17 0 0 1 3 5q0-2 2-2z",
 end:"M3 16v-4q9-8 18 0v4h-5l-1-3q-3-1-6 0l-1 3z",
 lines:"M4 5h16 M4 10h12 M4 15h16 M4 20h9",
 list:"M3 6l2 2 3-4 M11 6h10 M3 15l2 2 3-4 M11 15h10",
 clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2",
 pulse:"M2 12h5l3-9 4 18 3-9h5",
 user:"M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21q0-7 8-7t8 7",
 shield:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M9 11l2 2 4-4",
 target:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M12 12h.01",
 route:"M4 4h3q4 0 5 8t5 8h4 M17 16l4 4-4 3 M4 20h3q2 0 3-3 M14 7q1-3 3-3h4 M17 1l4 3-4 4",
 check:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6",
 branch:"M7 3a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M7 20a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M21 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M5 5v13 M19 8q0 5-7 5t-7 5",
 db:"M4 6a8 3 0 1 1 16 0 8 3 0 1 1-16 0v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0",
 wifi:"M2 8q10-9 20 0 M5 12q7-6 14 0 M8 16q4-4 8 0 M12 20h.01",
 arrow:"M6 18L18 6 M7 6h11v11",
 send:"M3 3l19 9-19 9 3-9z M6 12h15", x:"M6 6l12 12 M6 18L18 6"
};
function icon(name){
 const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
 svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
 svg.innerHTML='<path stroke="currentColor" stroke-width="'+(name==="wave"?2.3:1.7)+'" stroke-linecap="round" stroke-linejoin="round" fill="none" d="'+paths[name]+'"/>';
 return svg;
}
document.querySelectorAll("[data-icon]").forEach(e=>e.append(icon(e.dataset.icon)));
function el(tag,cls="",text=""){const e=document.createElement(tag);e.className=cls;e.textContent=text;return e}
function empty(name,label){let e=el("div","empty"),i=el("i");i.append(icon(name));e.append(i,el("span","",label));return e}
const agents={
 VPN_SUPPORT:["Connectivity","VPN Agent","wifi","Checks service outages, VPN access, client connectivity and DNS. Compares model reasoning with diagnostic evidence.",/vpn|troubleshooting/],
 ACCOUNT_SUPPORT:["Identity","Account Agent","shield","Checks account status, lockouts and password expiration. Provides approved recovery instructions without changing credentials.",/account|password/],
 SOFTWARE_ACCESS:["Applications","Software Agent","grid","Checks the approved catalog, entitlements, availability, licensing and required approvals. Never grants access or installs software.",/software|license/]
};
const names={VPN_SUPPORT:"VPN support",ACCOUNT_SUPPORT:"Account support",SOFTWARE_ACCESS:"Software access",UNKNOWN:"Unclear"};
const outcomes={RESOLVED:"Resolved",ESCALATION_REQUIRED:"Escalation required",GUIDANCE_AVAILABLE:"Guidance available"};
let mode="voice",s=null,tools=null,historyRows=[],connected=false,view="transcript",detail="timeline",socket,dialogKey="",starting=false;
const running=()=>!!s&&!["ended","error"].includes(s.phase);
const duration=n=>[Math.floor(n/60),n%60].map(v=>String(v).padStart(2,"0")).join(":");
const pretty=t=>t.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase()).replace(/\b(vpn|dns|mcp)\b/gi,c=>c.toUpperCase());
function command(action,args={}){
 if(socket.readyState===1)socket.send(JSON.stringify({action,...args}));
}
function notice(text){$("notice").hidden=!text;$("notice").textContent=text}
function connect(){
 socket=new WebSocket("ws://"+location.host+"/session");
 socket.onmessage=e=>{
   const data=JSON.parse(e.data),initial=!connected;
   const focus=starting&&data.session?.mode==="text"&&data.session.phase==="typing";
   connected=true;starting=false;document.body.classList.add("online");
   $("connection").lastChild.nodeValue="Local server";
   const changed=JSON.stringify(tools)!==JSON.stringify(data.tools);
   tools=data.tools;
   if(data.session||running())s=data.session;
   historyRows=data.history;
   syncAudio(s,data.notice);
   notice(data.notice||s?.error||"");
   render();
   if(changed&&dialogKey)inspect(dialogKey);
   if(focus||(!initial&&document.activeElement===$("send").querySelector("button")))$("reply").focus();
 };
 socket.onclose=()=>{
   stopTone();$("confirmCall").close();connected=false;starting=false;document.body.classList.remove("online");$("connection").lastChild.nodeValue="Offline";
   if(running())s={...s,phase:"error",active:null};
   notice("Local server disconnected. Reconnecting… Any open session will close.");render();
   setTimeout(connect,2200);
 };
}
function setTag(id,value,color=""){$(id).textContent=value;$(id).className=color?"tag "+color:""}
function selected(a,b,one){$(a).setAttribute("aria-pressed",one);$(b).setAttribute("aria-pressed",!one);$(a).classList.toggle("selected",one);$(b).classList.toggle("selected",!one)}
function render(){
 const run=running(),phase=!connected?"offline":starting?"connecting":s?.phase||"ready";
 const label={ready:"Ready",offline:"Offline",connecting:"Connecting",thinking:"Processing",typing:"Text session",speaking:"Speaking",listening:"Listening",muted:"Muted",ended:"Ended",error:"Disconnected",ending:"Ending",finishing:"Finishing"};
 $("phase").textContent=label[phase];
 $("timer").textContent=duration(s?.seconds||0);
 const title={ready:"How can I help?",connecting:"Connecting…",thinking:"Working on it…",typing:"Text support",speaking:"Assistant speaking",listening:"Listening…",muted:"Microphone muted",ended:outcomes[s?.outcome]==="Resolved"?"Issue resolved":s?.outcome==="ESCALATION_REQUIRED"?"Escalation required":"Session ended",error:"Session interrupted",offline:"Waiting for server",ending:"Ending session…",finishing:"Wrapping up…"};
 $("callTitle").textContent=title[phase];
 $("hint").textContent=run?"Use synthetic details only. Never share passwords or codes.":s?.outcome==="ESCALATION_REQUIRED"?"Contact IT support. No ticket or transfer was created.":mode==="voice"?"Start a call and describe your IT issue.":"Start a text session and describe your IT issue.";
 for(const m of ["voice","text"]){$(m).classList.toggle("chosen",mode===m);$(m).disabled=run||starting;$(m).setAttribute("aria-pressed",mode===m)}
 const voice=mode==="voice",done=!!s&&!run;
 summary(done);
 $("agentLabel").textContent=done?"Last specialist":"Active agent";
 $("primary").replaceChildren(icon(run?"end":voice?"phone":"chat"),run?(voice?"End call":"End session"):done?"Start New Conversation":(voice?"Start call":"Start chat"));
 $("primary").classList.toggle("end",run);
 $("primary").disabled=!connected||starting||phase==="ending";
 $("mute").hidden=!voice||done;$("mute").disabled=!run||phase==="ending";
 $("mute").classList.toggle("off",!!s?.muted);
 $("mute").title=!run?"Microphone available during a call":s.muted?"Unmute microphone":"Mute microphone";
 $("mute").setAttribute("aria-label",$("mute").title);
 $("mute").replaceChildren(icon(s?.muted?"muted":"mic"));
 $("send").hidden=!run||voice;$("send").querySelector("button").disabled=phase!=="typing";
 $("count").textContent=s?.steps.length||"";
 setTag("eligibility",s?.eligible==null?"Pending":s.eligible?"Eligible":"Ineligible",s?.eligible==null?"gray":s.eligible?"green":"orange");
 const v=s?.verification;setTag("verified",s?.eligible===false?"Skipped":v==="SIMULATED_VERIFIED"?"Verified":v==="FAILED"?"Failed":"Pending",v==="SIMULATED_VERIFIED"?"green":v==="FAILED"?"orange":"gray");
 setTag("intent",names[s?.intent]||"—");setTag("agent",s?.agent?agents[s.agent][1]:"—");
 if(done){const [text,color]=outcomeFor(s);setTag("outcome",text,color)}
 else setTag("outcome",outcomes[s?.outcome]||(run?"In progress":s?"Unresolved":"Not started"),s?.outcome==="RESOLVED"?"green":s?.outcome==="ESCALATION_REQUIRED"?"orange":run?"purple":"gray");
 for(const card of $("cards").children){
   const active=run&&card.dataset.key===s.agent;
   card.classList.toggle("active",active);
   const last=done&&card.dataset.key===s.agent;
   card.classList.toggle("last",last);
   card.querySelector(".role").textContent=active?"Active":last?"Last invoked":"";
   card.querySelector(".role").hidden=!active&&!last;
 }
 feed();trace();past();
}
let feedKey="",traceKey="";
function feed(){
 const chat=view==="transcript",list=(chat?s?.messages:s?.steps)||[],box=$("conversation");
 selected("transcript","guidance",chat);
 const key=JSON.stringify([chat,list,!running()]);if(key===feedKey)return;feedKey=key;
 box.replaceChildren();
 if(!list.length)box.append(empty(chat?"chat":"list",s&&!running()?(chat?"No transcript was received.":"No guidance was returned."):(chat?"Your conversation will appear here.":"Approved troubleshooting steps will appear here.")));
 list.forEach((row,i)=>{
   const entry=el("div","entry"+(chat&&row[0]==="caller"?" user":""));
   entry.append(el("strong","",chat?(row[0]==="caller"?"You":"Assistant"):"Step "+(i+1)),el("span","",chat?row[1]:row));
   box.append(entry);
 });
 box.scrollTop=chat?box.scrollHeight:0;
}
// Short, finite Web Audio envelopes. No looping media, fetches or repeat timers.
let tone=null, silencing=Promise.resolve(), acknowledged=null;
function stopTone(){
 const audio=tone;
 if(!audio)return silencing;
 tone=null;
 audio.gain.disconnect();
 for(const osc of audio.sources){osc.stop();osc.disconnect()}
 const drain=Math.max(80,1000*((audio.ctx.outputLatency||0)+(audio.ctx.baseLatency||0)));
 silencing=audio.ctx.close().catch(()=>{}).then(()=>new Promise(done=>setTimeout(done,drain)));
 return silencing;
}
function ring(){
 const Audio=window.AudioContext||window.webkitAudioContext;
 if(!Audio||tone)return false;
 try{
   const ctx=new Audio({latencyHint:"interactive"});
   const gain=ctx.createGain(),sources=[];
   tone={ctx,gain,sources};
   gain.connect(ctx.destination);
   const now=ctx.currentTime;
   gain.gain.value=0;
   for(let i=0;i<6;i++){
     const at=now+6*i;
     gain.gain.setValueAtTime(0,at);
     gain.gain.linearRampToValueAtTime(.024,at+.04);
     gain.gain.setValueAtTime(.024,at+1.92);
     gain.gain.linearRampToValueAtTime(0,at+2);
   }
   for(const hz of [440,480]){
     const osc=ctx.createOscillator();sources.push(osc);
     osc.frequency.value=hz;osc.connect(gain);osc.start();osc.stop(now+32);
   }
   ctx.resume().catch(()=>{if(tone?.ctx===ctx)stopTone()});
   return true;
 }catch{stopTone();return false}
}
function syncAudio(session,notice){
 if(session?.silence&&session.phase==="connecting"&&session.started!==acknowledged){
   const started=acknowledged=session.started;
   stopTone().then(()=>{
     if(connected&&s?.started===started&&s.phase==="connecting")command("silent",{started});
   });
 }
 if(notice||session?.phase!=="connecting"||session.mode!=="voice")stopTone();
}
function endSession(){stopTone();command("end")}
addEventListener("pagehide",()=>{stopTone();socket?.close()});
addEventListener("pageshow",event=>{if(event.persisted)location.reload()});

const diagnoses={
 DNS_FAILURE:"DNS failure", NETWORK_UNSTABLE:"Unstable network", VPN_DISCONNECTED:"VPN disconnected",
 LOCKED:"Account locked", EXPIRED:"Password expired", LOGIN_FAILURE:"Sign-in problem", OUTAGE:"Account service outage",
 ENTITLED:"Existing assignment", INSTALL_FAILED:"Installation failure", REQUEST:"Access request",
 APPROVAL:"Approval required", NO_LICENSE:"No license available", UNAVAILABLE:"Application unavailable",
 NOT_LISTED:"No catalog match"
};
function outcomeFor(session){
 if(session.phase==="error")return ["Interrupted","red","end"];
 if(session.outcome==="RESOLVED")return ["Resolved","green","check"];
 if(session.outcome==="ESCALATION_REQUIRED")return ["Escalation required","orange","route"];
 return ["Ended unresolved","gray","end"];
}
let summaryKey="";
function summary(done){
 const hero=document.querySelector(".hero"),box=$("summary");
 hero.classList.toggle("complete",done);box.hidden=!done;
 if(!done){summaryKey="";return}
 const key=JSON.stringify(s);
 if(key===summaryKey)return;
 summaryKey=key;
 const [status,color,pic]=outcomeFor(s);
 hero.dataset.status=color;
 box.replaceChildren();
 const header=el("div","resultTitle"),stamp=el("span","stamp");
 stamp.append(icon(pic));
 const title=el("div");
 title.append(el("span","eyebrow",s.mode==="voice"?"Call summary":"Chat summary"),el("h2","",status));
 header.append(stamp,title);
 const grid=el("div","resultGrid");
 const info=el("div","facts"),steps=el("div","instructions");
 for(const [name,value] of [
   ["Duration",duration(s.seconds)],["Specialist",agents[s.agent]?.[1]||"None invoked"],
   ["Intent",names[s.intent]||"Not classified"],["Diagnosis",diagnoses[s.diagnosis]||pretty(s.diagnosis||"")]
 ]){
   if(!value)continue;
   const row=el("div");row.append(el("span","",name),el("strong","",value));info.append(row)
 }
 steps.append(el("h3","","Troubleshooting guidance"));
 if(s.steps.length){
   const list=el("ol");
   for(const text of s.steps)list.append(el("li","",text));
   steps.append(list);
 }else steps.append(el("p","","No guidance was returned."));
 if(s.outcome==="ESCALATION_REQUIRED")steps.append(el("p","referral","Contact IT support. No ticket or transfer was created."));
 grid.append(info,steps);box.append(header,grid);
}
const stages={
 collect_employee:"Employee ID",check_employee:"Eligibility check",proceed_to_verification:"Simulated verification",
 collect_issue:"Issue description",identify_intent:"Intent classification",clarify_intent:"Clarification",
 vpn_support:"VPN diagnostics",account_support:"Account diagnostics",software_support:"Software access check",
 confirm_resolution:"Resolution confirmation",fallback:"Referral to IT"
};
const flags={
 check_vpn_access:["Granted","Denied"],check_software_entitlement:["Assigned","Not assigned"],
 check_software_availability:["Available","Unavailable"],check_license_availability:["Available","Unavailable"],
 is_account_locked:["Locked","Unlocked"],is_password_expired:["Expired","Not expired"],
 requires_software_approval:["Required","Not required"]
};
function indicator(name,value){
 if(typeof value==="boolean"&&flags[name]){
   const negative=["is_account_locked","is_password_expired","requires_software_approval"].includes(name);
   const color=value!==negative?"green":name==="requires_software_approval"?"amber":"red";
   return [flags[name][value?0:1],color];
 }
 if(value==null)return ["Unknown","amber"];
 const label=String(value);
 if(/^(OPERATIONAL|ACTIVE|CONNECTED|STABLE|OK|HEALTHY|GRANTED|PASSED)$/i.test(label))return [pretty(label.toLowerCase()),"green"];
 if(/^(FAILED|DENIED|OUTAGE|UNSTABLE|DISCONNECTED|INACTIVE|UNAVAILABLE|TOOL FAILED)$/i.test(label))return [pretty(label.toLowerCase()),"red"];
 if(/^(UNKNOWN|PENDING|UNCERTAIN|DEGRADED)$/i.test(label))return [pretty(label.toLowerCase()),"amber"];
 return [label,"gray"];
}
function evidence(name,value){
 const box=el("details","reading"),line=el("summary"),raw=el("pre","",JSON.stringify(value,null,2));
 line.append(el("code","",name));box.append(line,raw);
 const block=el("div","observation");
 if(Array.isArray(value)){
   block.append(el("p","",value.join(" · ")||"Empty list"));
 }else{
   const pairs=value&&typeof value==="object"?Object.entries(value):[[name,value]];
   for(const [field,v] of pairs){
     const row=el("div","metric"),[label,color]=indicator(field,v);
     const labels={check_vpn_outage:"VPN service",check_account_outage:"Account service",is_account_locked:"Account lock",is_password_expired:"Password status",requires_software_approval:"Approval"};
     row.append(el("span","",labels[field]||pretty(field).replace(/^Check |^Is /,"").replace(/^./,c=>c.toUpperCase())),el("span","tag "+color,label));
     block.append(row)
   }
 }
 block.append(box);return block;
}
function trace(){
 const timeline=detail==="timeline",box=$("events"),list=(timeline?s?.nodes:s?.evidence)||[];
 selected("timeline","evidence",timeline);
 const active=timeline&&running()?s.active:null;
 const key=JSON.stringify([timeline,list,active]);if(key===traceKey)return;
 const follow=box.scrollHeight-box.scrollTop-box.clientHeight<36;
 const offset=box.scrollTop;
 const opened=new Set([...box.querySelectorAll("details[open]")].map(d=>d.querySelector("code").textContent));
 traceKey=key;box.replaceChildren();
 if(!list.length&&!active)box.append(empty(timeline?"branch":"db",timeline?"LangGraph activity will appear here.":"No MCP tool results yet."));
 if(timeline){
   for(const [name,seconds] of [...list,...(active?[active]:[])]){
     const current=!!active&&name===active[0]&&box.children.length===list.length;
     const row=el("div","event"+(current?" now":""));
     const mark=el("span","point");if(!current)mark.append(icon("check"));
     mark.setAttribute("aria-label",current?"Active":"Completed");
     row.append(mark,el("span","",stages[name]||pretty(name)));
     if(current)row.append(el("small","","Active"));
     const clock=el("time","",duration(seconds));clock.title="Elapsed time from session start";row.append(clock);box.append(row);
   }
 }else for(const [name,value] of list){
    const item=evidence(name,value);
    item.querySelector("details").open=opened.has(name);box.append(item);
 }
 box.scrollTop=timeline&&follow?box.scrollHeight:offset;
}
function past(){
 const box=$("history");box.replaceChildren();
 if(running()){
   const bar=el("div","returnBar"),back=el("button","","Return to session"),end=el("button","","End session");
   back.onclick=()=>page(false);end.onclick=endSession;
   bar.append(back,end);box.append(bar);
 }
 if(!historyRows.length)box.append(empty("history","No completed sessions in this tab yet."));
 for(const r of historyRows){
   const row=el("div","row");
   const [outcome,color]=outcomeFor(r);
   row.append(el("time","",new Date(r.started).toLocaleString()),el("span","",pretty(r.mode)),el("span","",agents[r.agent]?.[1]||"No specialist"),el("span","",duration(r.seconds)),el("span","tag "+color,outcome));box.append(row)
 }
}
function page(past){
 $("workspace").hidden=past;$("history").hidden=!past;
 document.querySelector("h1").textContent=past?"Session history":"Support workspace";selected("home","past",!past);
}
function inspect(key){
 const box=$("info"),dialog=document.querySelector("dialog");box.replaceChildren();
 dialogKey=key;
 if(key==="help"){
   $("dialogTitle").textContent="Using the workspace";
   for(const text of ["Voice uses the server computer’s default microphone and speakers. Use headphones and wait until the assistant finishes before speaking.","Use synthetic IDs only. Try EMP001, say yes to simulate verification, then describe one issue. Never share credentials.","Calls use ElevenLabs and OpenAI. Text uses OpenAI after verification. Both may incur usage charges.","Closing or refreshing this tab ends the session and clears its in-memory history. Escalation is a referral only."])box.append(el("p","item",text));
 }else{
   const [name,agent,,description,match]=agents[key];
   $("dialogTitle").textContent=name+" · "+agent;
   box.append(el("p","",description),el("h3","","Registered MCP tools"));
   const found=Object.entries(tools||{}).filter(([id])=>match.test(id));
   if(!found.length)box.append(el("p","",tools===null?"Reading local registry…":"Registry unavailable. Restart the local server to retry."));
   found.forEach(([id,desc])=>{let item=el("div","item");item.append(el("strong","",id),el("p","",desc));box.append(item)});
 }
 if(!dialog.open)dialog.showModal();
}
for(const [key,[name,agent,pic]] of Object.entries(agents)){
 const card=el("button","card"),stamp=el("span","stamp"),copy=el("span");
 stamp.append(icon(pic));copy.append(el("strong","",name),el("em","",agent));
 card.dataset.key=key;card.append(stamp,copy,el("span","role"),icon("arrow"));card.onclick=()=>inspect(key);$("cards").append(card)
}
$("close").onclick=()=>document.querySelector("dialog").close();
document.querySelector("dialog").onclose=()=>dialogKey="";
$("help").onclick=()=>inspect("help");
$("home").onclick=()=>page(false);$("past").onclick=()=>page(true);
for(const m of ["voice","text"])$(m).onclick=()=>{mode=m;render()};
for(const v of ["transcript","guidance"])$(v).onclick=()=>{view=v;feed()};
for(const d of ["timeline","evidence"])$(d).onclick=()=>{detail=d;trace()};
function begin(){
 if(!connected||starting||running())return;
 starting=true;view="transcript";detail="timeline";acknowledged=null;
 $("reply").value="";
 const ringback=mode==="voice"&&ring();
 command("start",{mode,ringback});render();
}
$("primary").onclick=()=>{
 if(running()){endSession();return}
 if(mode==="voice")$("confirmCall").showModal();
 else begin();
};
$("cancelCall").onclick=()=>$("confirmCall").close();
$("acceptCall").onclick=()=>{
 if(!$("confirmCall").open)return;
 $("confirmCall").close();
 begin();
};
$("mute").onclick=()=>command("mute",{muted:!s.muted});
$("send").onsubmit=e=>{e.preventDefault();if(s?.phase==="typing"&&$("reply").value.trim()){command("reply",{text:$("reply").value.trim()});$("reply").value="";$("reply").focus()}};
render();connect();

// A locally rendered glass sphere. The glow, rotation and wave amplitude follow the SDK phase.
const orb=$("orb"),glass=orb.getContext("2d"),waves=$("waves"),ctx=waves.getContext("2d");
const image=glass.createImageData(520,520);
for(let j=0;j<520;j++)for(let i=0;i<520;i++){
 const x=i/260-1,y=j/260-1,r=Math.hypot(x,y);
 if(r>1)continue;
 const z=Math.sqrt(1-r*r),theta=Math.atan2(y,x);
 const u=x+.32*Math.sin(y*3+z*4),v=y+.31*Math.sin(x*3.2+z*2.8);
 const a=2.7*v+2.1*u+z*2.6,b=3.7*u-2.6*v+z*3.4;
 const light=.53+.21*Math.sin(a)+.18*Math.cos(b)+.11*Math.sin(y*7-x*3+z*5);
 const rim=Math.exp(-((r-.93)**2)*550)*(.35+.18*Math.sin(theta*5))+.35*(1-z)**5;
 const beam=.23*Math.exp(-((v+.28)**2)*28)+.32*Math.exp(-((u+.62)**2)*16);
 const silk=.15*Math.pow(.5+.5*Math.cos(a*3+b),14)+.07*Math.pow(.5+.5*Math.sin(b*4),12);
 const hi=Math.min(1,rim+beam+silk+.55*Math.exp(-((x+.47)**2+(y+.63)**2)*12));
 const blue=.5+.5*Math.sin(4*u+5*v+1);
 const c=[70+108*light+30*blue,42+114*light+10*(1-blue),191+74*light];
 const k=(j*520+i)*4;
 for(let n=0;n<3;n++)image.data[k+n]=c[n]*(1-hi)+[249,237,255][n]*hi;
 image.data[k+3]=255;
}
glass.putImageData(image,0,0);
const reduced=matchMedia("(prefers-reduced-motion: reduce)");
let last=-1000;
function draw(t){
 requestAnimationFrame(draw);
 if(document.hidden||!waves.clientWidth||$("workspace").hidden||t-last<(reduced.matches?750:45))return;
 last=t;
 const w=waves.clientWidth,h=waves.clientHeight,d=Math.min(devicePixelRatio,2);
 if(!w)return;
 if(waves.width!==Math.round(w*d)||waves.height!==Math.round(h*d)){waves.width=Math.round(w*d);waves.height=Math.round(h*d)}
 ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
 const phase=s?.phase,live=running(),amp=phase==="speaking"?1.65:phase==="listening"?1.3:1;
 const time=reduced.matches?0:t*.0003;
 const speed=phase==="thinking"?8:live?3:.6;
 orb.style.transform="rotate("+(time*18)+"deg) scale("+(live&&phase!=="muted"?1+.032*Math.sin(time*speed*4):1)+")";
 orb.style.filter=phase==="muted"||!connected?"saturate(.4)":"none";
 for(let line=0;line<34;line++){
   const n=line/33;
   ctx.beginPath();
   for(let px=0;px<=w+2;px+=2){
     const x=px/w,spread=Math.sin(12*x+.6+time*.3);
     const y=h*.51+amp*(24*Math.sin(12*x-1+n*2+time*.45)+15*Math.cos(19*x+time*.47+n*1.8)+22*(n-.5)*spread+6*Math.sin(30*x+n+time*speed));
     ctx.lineTo(px,y);
   }
   ctx.lineWidth=.85;ctx.strokeStyle="rgba(139,106,235,"+(.13+.19*Math.sin(n*Math.PI))+")";ctx.stroke();
 }
 for(let k=0;k<49;k++){
   const x=(.5+.5*Math.sin(k*53))*w,y=h*(.5+.36*Math.sin(k*11+time*.2));
   ctx.fillStyle=k%3?"#aa94ec77":"#ffffff";ctx.beginPath();ctx.arc(x,y,k%7===0?2:1,0,7);ctx.fill();
 }
}
requestAnimationFrame(draw);
