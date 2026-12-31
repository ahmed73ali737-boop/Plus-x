/** Real temporary folder and independent client state. Uses Node 22+ Web Crypto. */
import assert from 'node:assert/strict';
import {mkdtemp, mkdir, readdir, readFile, writeFile, rename, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {protectAgenda, protectedCopy, protectedFileLimit} from '../web/agenda-privacy.mjs';
import {exportChoices, linkChoices, reviewChoices} from '../web/agenda-state.mjs';
import {calendarText} from '../web/event-calendar.mjs';

const phrase='اختيارات تجريبية خاصة';
const scope={origin:'https://events.test',event:'private-scope',revision:6};
const sessions=new Map([['talk-private-code',{}],['workshop',{}]]);
const a=await protectAgenda(scope,phrase);
const b=await protectAgenda({...scope,revision:7},phrase);
const other=await protectAgenda({...scope,event:'different'},phrase);
const wrong=await protectAgenda(scope,'another test phrase here');
const raw=exportChoices(scope,sessions,sessions);
const locked=await a.seal(raw,'transfer');
assert.ok(protectedCopy(locked));
assert.doesNotMatch(locked,/private-scope|events\.test|talk-private-code|workshop|تجريبية/);
assert.equal(await b.open(locked,'transfer'),raw);
assert.notEqual(await a.seal(raw,'transfer'),locked);
await assert.rejects(protectAgenda(scope,'   short     '),/SHORT_PASSWORD/);
await assert.rejects(other.open(locked,'transfer'),/AGENDA_LOCKED/);
await assert.rejects(a.open(locked,'sync:writer'),/AGENDA_LOCKED/);
await assert.rejects(wrong.open(locked,'transfer'),/AGENDA_LOCKED/);
await assert.rejects(a.open(locked.slice(0,-10), 'transfer'), /AGENDA_LOCKED/);
const packet=JSON.parse(locked);
packet.data=(packet.data[0]==='x'?'y':'x')+packet.data.slice(1);
await assert.rejects(b.open(JSON.stringify(packet),'transfer'), /AGENDA_LOCKED/);
assert.throws(()=>reviewChoices(raw,{...scope,revision:5},new Map(),sessions),/NEWER_FILE/);
const max=new Map(Array.from({length:2000},(_,i)=>[String(i).padStart(64,'p'),{}]));
assert.ok((await a.seal(exportChoices(scope,max,max),'transfer')).length<protectedFileLimit);
console.log('PASS protected choices, wrong passphrase/event/purpose, invalid input, replay limits and size');

const base=await mkdtemp(join(tmpdir(),'eventna-field-'));
const directory={
  async getDirectoryHandle(name){
    const folder=join(base,name);
    await mkdir(folder,{recursive:true});
    const handle=path=>({
      kind:'file',
      async getFile(){
        const bytes=await readFile(path);
        return {size:bytes.length,text:async()=>bytes.toString()};
      },
      async createWritable(){
        let pending;
        return {write:async data=>{pending=data;},abort:async()=>{pending=null;},close:async()=>{
          await writeFile(path+'.tmp',pending);await rename(path+'.tmp',path);
        }};
      }
    });
    return {
      async *entries(){for(const file of await readdir(folder))yield [file,handle(join(folder,file))];},
      async getFileHandle(file){return handle(join(folder,file));}
    };
  }
};
const clients=[];
const errors=[];
async function connect(state, protection){
  const client=await linkChoices(directory,scope,sessions,()=>new Set(state),
    edits=>edits.forEach(([code,on])=>on?state.add(code):state.delete(code)),()=>true,
    error=>{if(error)errors.push(error.message);},protection);
  if(client)clients.push(client);
  return client;
}
try{
  const left=new Set(['talk-private-code']),right=new Set(['workshop']);
  const first=await connect(left,a);
  const second=await connect(right,b);
  await first.sync();
  assert.deepEqual(left,right);
  assert.equal(left.size,2);
  right.delete('talk-private-code');
  await second.sync();await first.sync();
  assert.deepEqual([...left],['workshop']);
  const folder=join(base,await a.folderName());
  assert.equal((await readdir(base)).length,1);
  for(const name of await readdir(folder)){
    const content=await readFile(join(folder,name),'utf8');
    assert.ok(protectedCopy(content));
    assert.doesNotMatch(content,/workshop|talk-private-code|private-scope|events\.test/);
  }
  const privateState=new Set(['talk-private-code']);
  assert.equal(await connect(privateState,wrong),null);
  assert.deepEqual(errors,['AGENDA_LOCKED']);
  assert.deepEqual([...privateState],['talk-private-code']);
  assert.equal((await readdir(folder)).length,2);
  first.stop();left.clear();await first.sync();
  await second.sync();assert.deepEqual([...right],['workshop']);
  console.log('PASS two clients, same on-disk directory, confidential additions and removals, wrong key stopped, disconnect');
}finally{
  clients.forEach(client=>client.stop());
  await rm(base,{recursive:true,force:true});
}
const entry={id:'event-session',title:'موعد',start:'2030-02-01T00:00:00Z',sequence:6};
const before=calendarText([entry],new Date(),15);
const after=calendarText([{...entry,sequence:7,start:'2030-02-02T01:00:00Z'}],new Date(),15);
assert.equal(before.match(/^UID:.+/m)[0],after.match(/^UID:.+/m)[0]);
assert.match(before,/SEQUENCE:6\r\n/);
assert.match(after,/SEQUENCE:7\r\n/);
assert.match(after,/TRIGGER:-PT15M/);
console.log('PASS stable UID, updated SEQUENCE and preserved reminder');
