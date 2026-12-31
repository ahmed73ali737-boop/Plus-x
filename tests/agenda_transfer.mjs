import assert from 'node:assert/strict';
import {exportChoices, reviewChoices, transferLimit} from '../web/agenda-state.mjs';
import {calendarText} from '../web/event-calendar.mjs';

const scope={origin:'https://events.example',event:'event-demo',revision:3,visitor:'private'};
const first={code:'talk',title:'الافتتاح',start:60,end:180,speaker:'Private',token:'secret'};
const second={code:'workshop',title:'ورشة',start:120,end:150};
const pending={code:'pending',title:'جلسة غير مؤرخة'};
const sessions=new Map([first,second,pending].map(item=>[item.code,item]));
const saved=new Map([['talk',[60,180]],['pending',[null,null]],['removed',[10,11]],['workshop',[120,150]]]);
const text=exportChoices(scope,saved,sessions);
const data=JSON.parse(text);
assert.deepEqual(data,{format:'eventna.agenda/1',origin:scope.origin,event:scope.event,
  revision:3,codes:['talk','workshop','pending']});
assert.doesNotMatch(text,/secret|private|الافتتاح|removed|speaker|180|token|visitor/i);
const receiving=new Map([['talk',[1,2]]]);
const changed={...second,start:180,title:'مختبر'};
const live=new Map([['talk',first],['workshop',changed]]);
assert.deepEqual(reviewChoices(text,{...scope,revision:4},receiving,live),
  {additions:[changed],existing:1,missing:1,older:true});
assert.deepEqual([...receiving],[['talk',[1,2]]]);
assert.deepEqual(reviewChoices(text,scope,saved,sessions),
  {additions:[],existing:3,missing:0,older:false});

const review=patch=>reviewChoices(JSON.stringify({...data,...patch}),scope,receiving,sessions);
for (const patch of [{codes:['talk','talk']},{codes:[]},{codes:['<script>']},{codes:[3]},
  {codes:['x'.repeat(65)]},{codes:[' a']},{codes:['a\n']},{codes:['/invite/abc']},
  {codes:Array.from({length:2001},(_,i)=>'talk'+i)},{revision:-1},{revision:1.5},
  {visitor:'info'},{url:'https://example.org'},{format:'other'}]) {
  assert.throws(()=>review(patch),/AGENDA_INVALID_TRANSFER/);
}
assert.throws(()=>review({origin:'https://example.org'}),/AGENDA_WRONG_EVENT/);
assert.throws(()=>review({event:'event-other'}),/AGENDA_WRONG_EVENT/);
assert.throws(()=>review({revision:4}),/AGENDA_NEWER_FILE/);
assert.throws(()=>reviewChoices('ع'.repeat(transferLimit/2+1),scope,receiving,sessions),/AGENDA_FILE_SIZE/);
assert.throws(()=>reviewChoices('{',scope,receiving,sessions),SyntaxError);
const maxRecords=new Map(Array.from({length:2000},(_,i)=>[String(i).padStart(64,'a'),{}]));
assert.ok(Buffer.byteLength(exportChoices(scope,maxRecords,maxRecords)) <= transferLimit);
const calendar=calendarText([{id:'demo',title:'جلسة',start:'2030-01-01T08:45Z'}],
  new Date('2029-01-02T03:04Z'),10,'فعاليات, عدن\r\nMETHOD:REQUEST');
assert.ok(calendar.includes('NAME:فعاليات\\, عدن\\nMETHOD:REQUEST\r\n'));
assert.ok(calendar.includes('X-WR-CALNAME:فعاليات\\, عدن\\nMETHOD:REQUEST\r\n'));
assert.doesNotMatch(calendar,/^METHOD:/m);
assert.match(calendar,/TRIGGER:-PT10M/);
console.log('PASS private choice format, event and publication scope, bounded upload, named UTF-8 calendar');
