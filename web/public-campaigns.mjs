import {api} from './ui.mjs';

const REFRESH_MS=15000;
const MAX_FRESH_MS=30000;
const monotonic=()=>performance.now();

// Freshness is attached only to a successful network projection. Cached bundles
// never regain campaign authority merely because a device clock changes.
export function initializeCampaignProjection(page){
  page._campaignReceivedAt=page.offline?-Infinity:monotonic();
  page._campaignOfflineRecovered=false;
  return page;
}

export function campaignVisible(record,page,source,{preview=false,at=monotonic()}={}){
  if(preview)return true;
  const marker=record?.campaign,projection=page?.ad_campaigns;
  if(!marker)return !(projection?.bound_codes||[]).includes(record?.code);
  if((page.offline&&!page._campaignOfflineRecovered)||globalThis.navigator?.onLine===false||!projection||projection.source!==source||marker.site_id!==page.id||!marker.sources?.includes(source))return false;
  const age=at-page._campaignReceivedAt,issued=Date.parse(projection.as_of),until=Date.parse(projection.fresh_until);
  if(!Number.isFinite(age)||age<0||age>=MAX_FRESH_MS||!Number.isFinite(issued)||!Number.isFinite(until)||issued+age>=until)return false;
  if(!(projection.bound_codes||[]).includes(record.code))return false;
  // Detached callbacks for an older revision must not record or navigate a
  // newly replaced ad. The current page contains only server-projected records.
  if(!(page.config.records||[]).some(item=>item.code===record.code&&item.campaign?.id===marker.id&&item.campaign?.snapshot_hash===marker.snapshot_hash&&item.campaign?.approved_revision===marker.approved_revision))return false;
  return (!record.start||Date.parse(record.start)<=issued+age)&&(!record.end||issued+age<Date.parse(record.end));
}

export function campaignMeasurement(record){
  const marker=record?.campaign;
  return marker?{campaign_id:marker.id,approved_revision:marker.approved_revision,snapshot_hash:marker.snapshot_hash}:{};
}

export function adMeasurementKey(record){
  return record?.campaign?record.code+':'+record.campaign.id+':'+record.campaign.approved_revision:record?.code||'';
}

function signature(page){
  const bound=new Set(page.ad_campaigns?.bound_codes||[]);
  return JSON.stringify({records:(page.config.records||[]).filter(record=>record.kind==='ad'||bound.has(record.code)),bound:[...bound].sort()});
}

export function startCampaignRefresh({getPage,source,preview=false,onChanged=()=>{},onVersionChanged=()=>{}}){
  if(preview||getPage()?.kind==='platform')return()=>{};
  let disposed=false,busy=false,sequence=0,expirationTimer,poll;
  const available=()=>!disposed&&!!getPage();
  const projectionCodes=page=>new Set([...(page.ad_campaigns?.bound_codes||[]),...(page.config.records||[]).filter(item=>item.kind==='ad').map(item=>item.code)]);

  function hide(){
    if(!available())return;
    const page=getPage(),codes=projectionCodes(page),before=signature(page);
    page._campaignReceivedAt=-Infinity;
    page._campaignOfflineRecovered=false;
    const bound=new Set(page.ad_campaigns?.bound_codes||[]);
    page.config.records=(page.config.records||[]).filter(record=>!record.campaign&&!bound.has(record.code));
    if(before!==signature(page))onChanged(codes);
  }

  function expire(){
    clearTimeout(expirationTimer);if(!available())return;
    const page=getPage(),projection=page.ad_campaigns;
    const records=(page.config.records||[]).filter(item=>item.campaign);
    if(!records.length)return;
    const age=monotonic()-page._campaignReceivedAt,issued=Date.parse(projection?.as_of),until=Date.parse(projection?.fresh_until);
    const ends=records.map(item=>Date.parse(item.end)).filter(Number.isFinite);
    const nextEnd=ends.length?Math.min(...ends):Infinity;
    const remaining=Math.min(MAX_FRESH_MS-age,until-issued-age,nextEnd-issued-age);
    if(!Number.isFinite(remaining)||remaining<=0){hide();return;}
    expirationTimer=setTimeout(()=>{hide();if(!document.hidden)void refresh();},remaining+10);
  }

  async function refresh(){
    if(!available()||busy||document.hidden)return;
    if(globalThis.navigator?.onLine===false){hide();return;}
    const page=getPage(),id=page.id,version=page.version,request=++sequence;busy=true;
    try{
      const fresh=await api('/api/public/site/'+encodeURIComponent(page.slug)+'/ad-campaigns?source='+encodeURIComponent(source));
      if(!available()||request!==sequence||getPage().id!==id)return;
      if(fresh.id!==id||!Array.isArray(fresh.records)||!Array.isArray(fresh.ad_campaigns?.bound_codes)||fresh.ad_campaigns.source!==source)throw new Error('AD_CAMPAIGN_PROJECTION_INVALID');
      if(fresh.version!==version){hide();onVersionChanged();return;}
      const before=signature(page),codes=new Set([...projectionCodes(page),...fresh.ad_campaigns.bound_codes,...fresh.records.map(record=>record.code)]);
      const bound=new Set([...(page.ad_campaigns?.bound_codes||[]),...fresh.ad_campaigns.bound_codes]);
      page.config.records=[...(page.config.records||[]).filter(record=>record.kind!=='ad'&&!record.campaign&&!bound.has(record.code)),...fresh.records];
      page.ad_campaigns=fresh.ad_campaigns;page._campaignReceivedAt=monotonic();
      // Campaign freshness is independent of the people directory's offline
      // state. A recovered projection may be used while its own stamp is live.
      if(page.offline)page._campaignOfflineRecovered=true;
      if(before!==signature(page))onChanged(codes);
      expire();
    }catch{if(available()&&request===sequence)hide();}
    finally{if(request===sequence)busy=false;}
  }

  function offline(){sequence++;busy=false;hide();}
  function online(){void refresh();}
  function visibility(){
    if(!document.hidden){
      const page=getPage();if(page&&(monotonic()-page._campaignReceivedAt>=MAX_FRESH_MS))hide();
      void refresh();
    }
  }
  window.addEventListener('offline',offline);window.addEventListener('online',online);document.addEventListener('visibilitychange',visibility);
  expire();void refresh();poll=setInterval(()=>{void refresh();},REFRESH_MS);
  return()=>{disposed=true;sequence++;clearInterval(poll);clearTimeout(expirationTimer);window.removeEventListener('offline',offline);window.removeEventListener('online',online);document.removeEventListener('visibilitychange',visibility);};
}
