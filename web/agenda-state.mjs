/** Only store public session codes, times and optional resource change markers. Never persist titles, links or visitor data. */
function slot(session) {
  const times = session?.timed ? [session.start, session.end] : [null, null];
  if (session?.resourceRevision) times.push(session.resourceRevision);
  return times;
}

const validTime = value => value === null || (Number.isSafeInteger(value) && Number.isFinite(new Date(value).getTime()));

export function readSchedule(raw, sessions) {
  const saved = new Map();
  if (raw == null) return {revision:0, saved};
  const data = JSON.parse(raw);
  // v1 only recorded codes. Establish a baseline from the visible publication.
  if (Array.isArray(data)) {
    for (const code of data) if (typeof code==='string' && sessions.has(code)) {
      saved.set(code,slot(sessions.get(code)));
    }
    return {revision:0, saved, legacy:true};
  }
  if (!data || !Number.isSafeInteger(data.revision) || data.revision < 0 || !Array.isArray(data.entries)) {
    throw new TypeError('AGENDA_INVALID_DATA');
  }
  for (const row of data.entries) {
    if (!Array.isArray(row) || (row.length!==3 && row.length!==4)) continue;
    const [code, start, end, marker] = row;
    if (row.length===4 && (typeof marker!=='string' || !/^[a-f0-9]{64}$/.test(marker))) continue;
    if (typeof code!=='string' || !code || code.length>256 || !validTime(start) || !validTime(end)) continue;
    if (end!==null && (start===null || end<=start)) continue;
    saved.set(code,marker?[start,end,marker]:[start,end]);
  }
  return {revision:data.revision,saved};
}

export function writeSchedule(revision, saved) {
  return JSON.stringify({revision,entries:Array.from(saved,([code,times])=>[code,...times])});
}

export function updateSlot(saved, session) {
  saved.set(session.code, slot(session));
}

export function scheduleChanges(saved, sessions) {
  const changes = [];
  let removed = 0;
  for (const [code,[start,end,marker]] of saved) {
    const session = sessions.get(code);
    if (!session) {removed++;continue;}
    const [newStart, newEnd] = slot(session);
    if (session.resourceRevision!==marker) changes.push({session,start,end,resourcesChanged:true});
    else if (start!==newStart || end!==newEnd) changes.push({session,start,end});
  }
  return {changes,removed};
}

// A portable copy is deliberately smaller than local state. Resolve every label,
// time and change marker against the receiving device's current publication.
export const transferLimit = 160 * 1024;
const transferFormat = 'eventna.agenda/1';
const validCode = code => typeof code === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(code);

function validateTransfer(data) {
  if (!data || data.format !== transferFormat || Object.keys(data).length !== 5 ||
      typeof data.origin !== 'string' || typeof data.event !== 'string' || !data.event ||
      !Number.isSafeInteger(data.revision) || data.revision < 0 ||
      !Array.isArray(data.codes) || !data.codes.length || data.codes.length > 2000 ||
      !data.codes.every(validCode) || new Set(data.codes).size !== data.codes.length) {
    throw new TypeError('AGENDA_INVALID_TRANSFER');
  }
}

export function exportChoices(scope, saved, sessions) {
  const codes = [...sessions.keys()].filter(code => saved.has(code));
  const data = {format:transferFormat, origin:scope.origin, event:scope.event, revision:scope.revision, codes};
  validateTransfer(data);
  return JSON.stringify(data);
}

export function reviewChoices(raw, scope, saved, sessions) {
  if (typeof raw !== 'string' || raw.length > transferLimit || new TextEncoder().encode(raw).length > transferLimit) {
    throw new RangeError('AGENDA_FILE_SIZE');
  }
  const data = JSON.parse(raw);
  validateTransfer(data);
  if (data.origin !== scope.origin || data.event !== scope.event) throw new Error('AGENDA_WRONG_EVENT');
  if (data.revision > scope.revision) throw new Error('AGENDA_NEWER_FILE');
  const wanted = new Set(data.codes);
  const additions = [];
  let existing = 0, missing = wanted.size;
  for (const [code, session] of sessions) {
    if (!wanted.has(code)) continue;
    missing--;
    if (saved.has(code)) existing++;
    else additions.push(session);
  }
  return {additions, existing, missing, older:data.revision < scope.revision};
}

// Each open connection writes a new, randomly named file. Never overwrite a peer's
// snapshot. Per-choice logical clocks avoid depending on the two devices' time zones.
export async function linkChoices(directory, scope, sessions, read, apply, valid, report, protection=null) {
  const namePattern = /^choices-([0-9a-f-]{36})\.json$/;
  if (!/^[A-Za-z0-9_.-]{1,80}$/.test(scope.event)) throw new Error('AGENDA_INVALID_SCOPE');
  if(!valid())return null;
  const folderName=protection?await protection.folderName():'Eventna-'+scope.event;
  if(!valid())return null;
  const folder = await directory.getDirectoryHandle(folderName,{create:true});
  const writer = crypto.randomUUID();
  const own = new Map(), known = new Map();
  let last, output, interval, active=true, busy=false, queued=false, clock=0;
  const limit=(protection?352:256)*1024;
  const stop=()=>{active=false;clearInterval(interval);};
  function current(){
    if(active&&!valid()){
      stop();
      report(new Error('AGENDA_LINK_EXPIRED'),0);
    }
    return active;
  }
  const put=(key,seq,value,id)=>{
    const other=known.get(key);
    if(!other || seq>other.seq || (seq===other.seq && id>other.id)){
      known.set(key,{seq,value,id});
    }
    clock=Math.max(seq,clock);
  };
  async function peers(){
    let count=0;
    for await(const [name,handle] of folder.entries()){
      if(!current())return;
      const id=namePattern.exec(name)?.[1];
      if(!id || handle.kind!=='file' || id===writer)continue;
      if(++count>=32)throw new Error('AGENDA_FOLDER_FULL');
      const file=await handle.getFile();
      if(file.size>limit)throw new Error('AGENDA_FILE_SIZE');
      if(!file.size)continue; // Peer is opening its first writable file.
      const raw=await file.text();
      if(!current())return;
      const data=JSON.parse(protection?await protection.open(raw,'sync:'+id):raw);
      if(!current())return;
      if(data?.format!=='eventna.live/1'||data.origin!==scope.origin||data.event!==scope.event||
          data.writer!==id||!Number.isSafeInteger(data.revision)||data.revision<0||
          !Array.isArray(data.changes)||data.changes.length>2000)throw new Error('AGENDA_WRONG_EVENT');
      if(data.revision>scope.revision)throw new Error('AGENDA_NEWER_FILE');
      const seen=new Set();
      for(const item of data.changes){
        if(!Array.isArray(item)||item.length!==3)throw new Error('AGENDA_INVALID_TRANSFER');
        const [code,seq,value]=item;
        if(!validCode(code)||seen.has(code)||!Number.isSafeInteger(seq)||seq<1||seq>=2**48||
          typeof value!=='boolean')throw new Error('AGENDA_INVALID_TRANSFER');
        seen.add(code);
        if(sessions.has(code))put(code,seq,value,id);
      }
    }
  }
  async function sync(){
    if(!current()){stop();return;}
    if(busy){queued=true;return;}
    busy=true;
    try{
      await peers();
      if(!current()){stop();return;}
      const selected=read();
      const changes=[];
      for(const code of sessions.keys()){
        const checked=selected.has(code);
        // On reconnect, prefer shared decisions. Seed only previously unseen choices.
        if(last ? last.has(code)!==checked : checked&&!known.has(code))changes.push([code,checked]);
      }
      if(changes.length){
        if(clock>=2**48-1)throw new Error('AGENDA_INVALID_TRANSFER');
        const seq=++clock;
        for(const [code,value] of changes){
          put(code,seq,value,writer);
          own.set(code,[code,seq,value]);
        }
        const clear=JSON.stringify({format:'eventna.live/1',origin:scope.origin,event:scope.event,revision:scope.revision,writer,changes:[...own.values()]});
        const content=protection?await protection.seal(clear,'sync:'+writer):clear;
        if(!current())return;
        if(new TextEncoder().encode(content).length>limit)throw new Error('AGENDA_FILE_SIZE');
        output??=await folder.getFileHandle('choices-'+writer+'.json',{create:true});
        if(!current()){stop();return;}
        const stream=await output.createWritable();
        try{
          if(!current()){await stream.abort();return;}
          await stream.write(content);
          if(!current()){await stream.abort();stop();return;}
          await stream.close();
        }catch(err){await stream.abort().catch(()=>{});throw err;}
      }
      if(!current()){stop();return;}
      // A local toggle can happen while the file is being written. Never revert it.
      const latest=read();
      last=new Set(selected);
      const edits=[];
      for(const [code,{value}] of known){
        if(latest.has(code)!==selected.has(code)){queued=true;continue;}
        if(value===selected.has(code))continue;
        edits.push([code,value]);
        if(value)last.add(code);else last.delete(code);
      }
      if(edits.length)apply(edits);
      if(current())report(null,edits.length);
      else stop();
    }catch(err){
      if(active)report(err,0);
      stop();
    }finally{
      busy=false;
      if(active&&queued){queued=false;queueMicrotask(sync);}
    }
  }
  await sync();
  if(!active)return null;
  interval=setInterval(sync,5000);
  return {stop,sync};
}
