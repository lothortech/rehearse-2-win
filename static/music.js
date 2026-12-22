const $ = id => document.getElementById(id);
const audio = $("audio");
const script = new URLSearchParams(location.search).get("script");
async function json(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error("Music unavailable");
  return response.json();
}
async function openMusic() {
  const catalog = await json("/private-music/catalog.json");
  if (!Object.hasOwn(catalog,script)) throw Error("Unknown production");
  const root = "/private-music/"+encodeURIComponent(catalog[script])+"/";
  const [settings, bars] = await Promise.all(["settings","timeline"].map(f=>json(root+f+".json")));
  $("title").textContent = settings.title;
  $("part").textContent = settings.part;
  $("note").textContent = settings.note;
  $("status").textContent = "";
  for (const id of ["studio","scenes"]) $(id).href += "?script="+encodeURIComponent(script);
  $("controls").hidden = false;
  $("midi").href = root+"Parts.mid";
  if(settings.excerpts) { $("cuts").hidden=false; $("cuts").href=root+"Bass-excerpts.mp3"; }
  $("seek").max = bars.length-1;
  $("from").max = $("to").max = bars.at(-1)[0];
  for (const [m,name] of Object.entries(settings.sections)) $("jump").add(new Option(m+" · "+name,m));
  const index = m => bars.findIndex(b=>b[0]===Number(m));
  const active = b => b && (["Guide","All"].includes($("mix").value) ? b[4].length>0 : b[4].includes($("mix").value.toLowerCase()));
  const find = (i,entry=false) => bars.findIndex((b,j)=>j>=i && active(b) && (!entry || !active(bars[j-1]) || settings.entrances?.includes(b[0])));
  let current = find(0);
  const clock = t => Math.floor(t/60)+":"+String(Math.floor(t%60)).padStart(2,"0");
  function paint() {
    const [m,t,system,page,groups] = bars[current];
    $("bar").textContent = "Bar "+m+" · Page "+page;
    $("time").textContent = clock(t)+" / "+clock(audio.duration || bars.at(-1)[1]);
    $("seek").value = current;
    $("jump").value = Object.keys(settings.sections).filter(k=>Number(k)<=m).at(-1);
    $("prev").disabled = !current;
    $("next").disabled = current===bars.length-1;
    $("entry").disabled = find(current+1,true)<0;
    const paper = $("paper");
    const imageKey = $("view").value==="page" ? "p"+page : $("view").value==="system" ? "s"+system : "b"+m;
    const key = imageKey+"/"+$("zoom").value;
    if(paper.dataset.key===key) return;
    paper.dataset.key=key;
    paper.scrollLeft=0;
    paper.replaceChildren();
    function add(file,caption) {
      const fig=document.createElement("figure"), label=document.createElement("figcaption"), img=new Image();
      label.textContent=caption;
      fig.style.width=$("zoom").value+"%";
      img.alt=caption;
      img.src=root+file;
      fig.append(label,img);
      paper.append(fig);
    }
    if ($("view").value==="page") add("p"+page+".jpg","Vocal score · Page "+page);
    else if ($("view").value==="system") add("s"+system+".jpg","Printed system · From bar "+system);
    else {
      let shown=0;
      for (const [n,,, ,g] of bars.slice(current,current+4)) {
        if (!g.includes("bass") && !g.includes("choir")) break;
        if (g.includes("choir")!==groups.includes("choir")) break;
        add("b"+n+".svg",n+" · "+(g.includes("choir")?"Offstage choir":"Bass"));
        if(shown) {
          const target=current+shown;
          const fig=paper.lastElementChild;
          fig.style.cursor="pointer";
          fig.onclick=()=>seek(target);
        }
        shown++;
      }
      if (!shown) {
        const next=bars.slice(current+1).find(b=>b[4].includes("bass"));
        paper.textContent=next ? "Bass rests · Next bass entrance at bar "+next[0] : "Bass rests · End of number";
      }
    }
  }
  function seek(i) {
    if (i<0 || i>=bars.length) return;
    current=i;
    audio.currentTime=bars[i][1];
    paint();
  }
  function changeMix(initial=false) {
    const playing=!audio.paused;
    audio.pause();
    const mode=$("mix").value;
    audio.src=$("mp3").href=root+mode+".mp3";
    $("mp3").textContent=mode+" MP3 ↓";
    audio.playbackRate=Number($("speed").value);
    $("view").value=["Guide","All"].includes(mode)?"system":"bass";
    const i=initial || !active(bars[current]) ? find(0) : current;
    seek(i);
    if(initial) {
      $("from").value=bars[i][0];
      $("to").value=bars.slice(i).find(b=>!active(b))?.[0]-1 || bars.at(-1)[0];
    }
    if (playing) play();
  }
  function advance(i) {
    const looping=$("loop").checked;
    const start=looping?index($("from").value):0;
    const end=looping?bars.findLastIndex(b=>b[0]===Number($("to").value)):bars.length-1;
    if(start<0 || end<start) {
      audio.pause(); $("status").textContent="Choose a valid range of bars."; return false;
    }
    if(i>end || i<start) i=start;
    if($("skip").checked && !active(bars[i])) {
      i=find(i);
      if(looping && (i<0 || i>end)) i=find(start);
      if(i<0 || i>end) {
        audio.pause();
        $("status").textContent=looping?"No notes in this loop. Change the range or mix.":"End of part. Press Play to restart.";
        if(!looping) seek(find(0));
        return false;
      }
    }
    if(i!==current || audio.ended) seek(i);
    return true;
  }
  async function play() {
    $("status").textContent="";
    if(!advance(current)) return;
    try { await audio.play(); } catch(e) { if(e.name!=="AbortError") $("status").textContent="Could not play this track. Try the MP3 download."; }
  }
  function tick() {
    if(audio.paused)return;
    if(!audio.seeking) {
      const i=bars.findLastIndex(b=>b[1]<=audio.currentTime+0.001);
      if(i>=0 && i!==current) {
        current=i;
        if(advance(i)) paint();
      }
    }
    requestAnimationFrame(tick);
  }
  audio.onplay=()=>{ $("play").textContent="Pause"; requestAnimationFrame(tick); };
  audio.onpause=()=>{ $("play").textContent="Play"; };
  audio.onended=()=>{seek($("loop").checked?index($("from").value):0);if($("loop").checked)play();};
  $("play").onclick=()=>audio.paused?play():audio.pause();
  $("start").onclick=()=>{
    $("mix").value="All";
    $("skip").checked=true;
    $("loop").checked=false;
    audio.pause();
    changeMix();
    seek(find(0));
    play();
  };
  $("prev").onclick=()=>seek(current-1);
  $("next").onclick=()=>seek(current+1);
  $("entry").onclick=()=>seek(find(current+1,true));
  $("jump").onchange=()=>seek(index($("jump").value));
  $("seek").oninput=()=>seek(Number($("seek").value));
  $("speed").onchange=()=>audio.playbackRate=Number($("speed").value);
  $("view").onchange=$("zoom").onchange=paint;
  $("mix").onchange=()=>changeMix();
  $("loop").onchange=()=>{if($("loop").checked)seek(index($("from").value));};
  changeMix(true);
}
openMusic().catch(()=>{$("status").textContent="No music is available for this production.";});
