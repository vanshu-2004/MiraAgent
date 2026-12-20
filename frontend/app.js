
const $=id=>document.getElementById(id), sayStatus=x=>$('status').textContent=x
const owner=localStorage.miraOwner ||=crypto.randomUUID(), synth=window.speechSynthesis
let last='Welcome to Garden House. I’m Mira, your AI receptionist. How can I help you today?',audio,rec,serial=0,busy=false,voices=[],utter
for(let h of [8,17,26,14,31,21,12,24,16,8]){
 let i=document.createElement('i');i.style.height=h+'px';i.style.animationDelay=-h/30+'s';$('wave').append(i)
}
function menu(){
 let v=$('voice'),old=v.value
 voices=(synth?.getVoices()||[]).filter(x=>x.lang.startsWith('en'))
 v.replaceChildren(new Option('Browser default','auto'),new Option('Windows fallback','windows'))
 voices.forEach((x,i)=>v.add(new Option(x.name,i)))
 v.value=old||'auto'
}
menu();if(synth)synth.onvoiceschanged=menu
async function api(path,msg='',ref=''){
 const r=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({owner,msg,ref})})
 if(!r.ok)throw Error()
 return path==='voice'?r.blob():r.json()
}
function stop(){
 serial++;synth?.cancel();rec?.abort();rec=null
 if(audio){audio.pause();URL.revokeObjectURL(audio.src);audio=null}
 $('wave').className=''
}
$('stop').onclick=()=>{stop();sayStatus('Stopped.')}
function speak(text){
 stop();const id=serial
 $('wave').className='active';sayStatus('Preparing voice…')
 const done=()=>{if(id===serial){$('wave').className='';sayStatus('Ready. Tap Speak for your next question.')}}
 let fallback=false
 async function windows(){
  if(id!==serial||fallback)return
  fallback=true;synth?.cancel();sayStatus('Trying Windows voice…')
  try{
   const blob=await api('voice',text.slice(0,800));if(id!==serial)return
   audio=new Audio(URL.createObjectURL(blob));audio.onended=done;await audio.play()
   if(id===serial)sayStatus('Speaking via Windows…')
  }catch{if(id===serial){done();sayStatus('Audio failed. Check volume, choose another voice and click Replay.')}}
 }
 if(!synth||$('voice').value==='windows')return windows()
 let started=false
 utter=new SpeechSynthesisUtterance(text);utter.lang='en-IN'
 let v=voices[$('voice').value]||voices.find(x=>x.lang==='en-IN')||voices[0]
 if(v){utter.voice=v;utter.lang=v.lang}
 utter.onstart=()=>{started=true;if(id===serial)sayStatus('Speaking…')}
 utter.onend=()=>{started=true;if(!fallback)done()}
 utter.onerror=()=>{started=true;windows()}
 synth.resume();synth.speak(utter);setTimeout(()=>{if(!started)windows()},3500)
}
$('test').onclick=()=>speak('Hi, I am Mira. Your voice test is working.')
$('repeat').onclick=()=>speak(last)
function bubble(msg,who){
 let p=document.createElement('div');p.className='bubble '+who;p.textContent=msg;$('chat').append(p);$('chat').scrollTop=$('chat').scrollHeight
}
bubble(last,'bot')
async function desk(msg='',ref=''){
 try{
 const d=await api('desk',msg,ref);$('mode').textContent=d.mode+' · Demo'
 const el=$('desk');el.replaceChildren()
 function item(title,note){
  let a=document.createElement('div');a.className='item';a.textContent=title
  let b=document.createElement('div');b.textContent=note;a.append(b);el.append(a);return a
 }
 if(!d.jobs.length&&!d.stays.length)item('No activity yet','Confirm a stay or a service request to see it here.')
 for(let [r,k,n,s,due] of d.jobs){
  let a=item(k+' · '+r,n),v=document.createElement('select')
  for(let x of ['Open','In progress','Resolved'])v.add(new Option(x,x))
  v.value=s;v.onchange=()=>desk(v.value,r);a.append(v)
  if(k==='Housekeeping' && s!=='Resolved'){
   const eta=document.createElement('select')
   eta.setAttribute('aria-label','Housekeeping arrival estimate')
   eta.add(new Option('Set arrival estimate',''))
   for(let m of [10,20,30,60])eta.add(new Option('In '+m+' minutes','ETA '+m))
   eta.add(new Option('Clear estimate','Clear ETA'))
   eta.onchange=()=>eta.value&&desk(eta.value,r)
   a.append(eta)
   if(due){
    const when=document.createElement('div')
    when.textContent=due*1000>Date.now()?'Expected around '+new Date(due*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}):'Estimate expired'
    a.append(when)
   }
  }
 }
 for(let [r,k,a,b,g,p] of d.stays)item(k+' · '+r,a+' → '+b+' · '+g+' guests · ₹'+p)
 }catch{sayStatus('Desk unavailable. Check the Python window and refresh.')}
}
desk();$('refresh').onclick=()=>desk()
async function send(msg){
 if(busy||!msg.trim())return
 busy=true;stop();$('box').value='';bubble(msg,'mine');sayStatus('Checking…')
 try{
  const reply=await api('chat',msg);last=reply.answer
  bubble(reply.source+'\n'+last,'bot');desk()
  if($('read').checked)speak(last);else sayStatus('Voice off. Use Replay to listen.')
 }catch{sayStatus('Request failed. Check the Python window and try Status before retrying.')}
 finally{busy=false}
}
document.querySelector('form').onsubmit=e=>{e.preventDefault();send($('box').value)}
$('quick').onclick=e=>{if(e.target.tagName==='BUTTON')send(e.target.textContent)}
$('talk').onclick = () => {

    if (busy) return;

    // Stop listening when the user finishes speaking
    if (rec) {
        rec.stop();
        return;
    }

    stop();

    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        sayStatus("Please use Google Chrome.");
        return;
    }

    const recognition = new SpeechRecognition();
    rec = recognition;

    recognition.lang = "en-IN";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    let transcript = "";

    recognition.onstart = () => {
        sayStatus("Listening... Speak your complete sentence.");
        $('talk').textContent = "Done & Send";
    };

    recognition.onresult = (event) => {

        if (rec !== recognition) return;

        transcript = "";

        for (let i = 0; i < event.results.length; i++) {
            transcript += event.results[i][0].transcript + " ";
        }

        // Display live transcription
        $('box').value = transcript.trim();
    };

    recognition.onerror = (event) => {
        console.error("Speech error:", event.error);
        rec = null;
        $('talk').textContent = "● Speak";
        sayStatus("Microphone error: " + event.error);
    };

    recognition.onend = () => {

        if (rec !== recognition) return;

        rec = null;
        $('talk').textContent = "● Speak";

        if (transcript.trim() !== "") {
            send(transcript.trim());
        } else {
            sayStatus("No speech detected. Please try again.");
        }
    };

    recognition.start();
};
