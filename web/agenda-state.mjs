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
