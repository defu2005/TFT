// Versioned, source-neutral evidence observations. Offline validation/replay only.
// No collection, privilege escalation, game input or accuracy inference.

function object(v){return v!==null&&typeof v==="object"&&!Array.isArray(v)}

function fail(message){throw new Error("observation: "+message)}

function keys(v, required, optional=[], where="record"){
  if(!object(v))fail(where+" must be an object");
  for(const k of required)if(!Object.hasOwn(v,k))fail(where+" missing "+k);
  for(const k of Object.keys(v))if(!required.includes(k)&&!optional.includes(k))fail(where+" unexpected "+k);
}

function token(v){return typeof v==="string"&&/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(v)}

function integer(v,min=0){return Number.isSafeInteger(v)&&v>=min&&v<=2147483647}

function validSlot(v,where){
  if(!object(v))fail(where+" invalid slot");
  if(v.kind==="empty"||v.kind==="unknown"){keys(v,["kind"],[],where);return}
  if(v.kind==="champion"){
    keys(v,["kind","id","cost","price"],[],where);
    if(!token(v.id)||(v.cost!==null&&!integer(v.cost,1))||(v.price!==null&&!integer(v.price)))fail(where+" invalid champion");
    return;
  }
  if(v.kind==="offer"){
    keys(v,["kind","id","price"],[],where);
    if(!token(v.id)||(v.price!==null&&!integer(v.price)))fail(where+" invalid offer");
    return;
  }
  fail(where+" invalid slot kind");
}

function validValue(name,v){
  if(name==="gold"||name==="hp")return integer(v);
  if(name==="level"||name==="stage"||name==="round")return integer(v,1);
  if(name==="phase")return ["planning","combat","carousel","other"].includes(v);
  if(name==="xp"){
    keys(v,["current","needed"],[],"xp");
    return integer(v.current)&&integer(v.needed,1)&&v.current<=v.needed;
  }
  if(name==="shop"){
    if(!Array.isArray(v)||v.length!==5)return false;
    for(let i=0;i<5;i++)validSlot(v[i],"shop["+i+"]");
    return true;
  }
  return false;
}

function validateRecord(o,delta){
  keys(o,["schema","matchId","label","set","patch","timeBasis","timeMs","sequence","source","fields"],[],"record");
  if(o.schema!==(delta?"tft.observation.delta.v1":"tft.observation.v1"))fail("unsupported schema");
  if(!token(o.matchId)||!["real","synthetic"].includes(o.label))fail("invalid match or label");
  if(o.set!==null&&!token(o.set)||o.patch!==null&&!token(o.patch))fail("invalid set or patch");
  if(!["utc","match","media"].includes(o.timeBasis)||!Number.isSafeInteger(o.timeMs)||o.timeMs<0||!Number.isSafeInteger(o.sequence)||o.sequence<0)fail("invalid clock or sequence");
  keys(o.source,["kind","streamId","version","evidenceId"],[],"source");
  if(!["screen","api","client-log","manual","authorized-export","fixture"].includes(o.source.kind)||!["streamId","version","evidenceId"].every(k=>token(o.source[k])))fail("invalid source provenance");
  if(o.source.kind==="fixture"&&o.label!=="synthetic")fail("fixture cannot be real");
  validateObservationFields(o.fields,delta);
  return o;
}

export function validateObservationFields(fields,delta=false){
  const required=["gold","level","hp","stage","shop"], optional=["xp","round","phase"];
  keys(fields,delta?[]:required,delta?[...required,...optional]:optional,"fields");
  if(delta&&!Object.keys(fields).length)fail("empty delta");
  for(const [name,field] of Object.entries(fields)){
    keys(field,["status","value"],[],name);
    if(!["observed","unknown","conflict","estimated","stale","unsupported"].includes(field.status))fail(name+" invalid status");
    if(["unknown","conflict","stale","unsupported"].includes(field.status)){
      if(field.value!==null)fail(name+" "+field.status+" must be null");
    }else if(!validValue(name,field.value))fail(name+" invalid value");
  }
}

export function validateObservation(o){
  return validateRecord(o,false);
}

export function validateObservationDelta(o){
  return validateRecord(o,true);
}

export function assessObservation(o){
  validateObservation(o);
  return assessEconomyFields(o.fields,o.set,o.patch);
}

export function assessEconomyFields(fields,set,patch){
  const missing=[];
  for(const k of ["gold","level","hp","stage","shop"])if(fields[k]?.status!=="observed")missing.push(k);
  if(set===null)missing.push("set");
  if(patch===null)missing.push("patch");
  const shop=fields.shop?.status==="observed"?fields.shop.value:[];
  for(let i=0;i<shop.length;i++){
    const s=shop[i];
    if(s.kind==="unknown"||s.kind==="champion"&&(s.cost===null||s.price===null)||s.kind==="offer"&&s.price===null)missing.push("shop["+i+"]");
  }
  const economyShapeReady=missing.length===0;
  return {economyShapeReady,legacyReplayReady:economyShapeReady&&shop.every(s=>s.kind==="empty"||s.kind==="champion"),missing};
}

export function auditObservations(records,{allowDeltas=false}={}){
  if(!Array.isArray(records)||!records.length)fail("empty dataset");
  const streams=new Map(), matches=new Map();
  const groups={real:{records:0,economyShapeReady:0,legacyReplayReady:0,unreadyReasons:{}},synthetic:{records:0,economyShapeReady:0,legacyReplayReady:0,unreadyReasons:{}}};
  for(const o of records){
    const delta=allowDeltas&&o?.schema==="tft.observation.delta.v1";
    if(delta)validateObservationDelta(o);
    else validateObservation(o);
    const a=assessEconomyFields(o.fields,o.set,o.patch);
    const group=groups[o.label];
    const mk=o.matchId, previous=matches.get(mk);
    if(previous){
      if(previous.label!==o.label)fail("mixed labels in match "+mk);
      for(const k of ["set","patch"])if(previous[k]!==null&&o[k]!==null&&previous[k]!==o[k])fail("conflicting "+k+" in match "+mk);
      previous.set=previous.set??o.set;previous.patch=previous.patch??o.patch;
    }else matches.set(mk,{label:o.label,set:o.set,patch:o.patch});
    const sk=JSON.stringify([mk,o.source.streamId]), last=streams.get(sk);
    if(last&&(last.timeBasis!==o.timeBasis||last.kind!==o.source.kind||last.version!==o.source.version||last.schema!==o.schema||o.sequence<=last.sequence||o.timeMs<last.timeMs))fail("inconsistent stream or non-monotonic observation");
    streams.set(sk,{sequence:o.sequence,timeMs:o.timeMs,timeBasis:o.timeBasis,kind:o.source.kind,version:o.source.version,schema:o.schema});
    group.records++;
    if(a.economyShapeReady)group.economyShapeReady++;
    if(a.legacyReplayReady)group.legacyReplayReady++;
    for(const reason of a.missing)group.unreadyReasons[reason]=(group.unreadyReasons[reason]??0)+1;
    if(a.economyShapeReady&&!a.legacyReplayReady)group.unreadyReasons.legacyOfferUnsupported=(group.unreadyReasons.legacyOfferUnsupported??0)+1;
  }
  return {schema:"tft.observation.audit.v1",matches:matches.size,streams:streams.size,groups,accuracy:null,note:"Shape and provenance checks only. No independent labels or permission verification."};
}

export function observationToReplayState(o){
  const a=assessObservation(o);
  if(!a.legacyReplayReady)fail("not ready for legacy economy replay: "+(a.missing.join(", ")||"special offer unsupported"));
  const f=o.fields;
  const state={gold:f.gold.value,level:f.level.value,hp:f.hp.value,stage:f.stage.value,shop:f.shop.value.map(s=>s.kind==="empty"?null:{id:s.id,cost:s.cost,price:s.price,priority:0}),target:null,missing:["board","bench","freeRolls","takenByOthers"]};
  if(f.round?.status==="observed")state.round=f.round.value;
  if(f.phase?.status==="observed")state.phase=f.phase.value;
  if(f.xp?.status==="observed"){state.xp=f.xp.value.current;state.xpToNext=f.xp.value.needed}
  state.observation={schema:o.schema,matchId:o.matchId,label:o.label,set:o.set,patch:o.patch,timeBasis:o.timeBasis,timeMs:o.timeMs,sequence:o.sequence,source:{...o.source}};
  return state;
}

export function observationReplaySource(data){
  keys(data,["schema","frames"],[],"replay");
  if(data.schema!=="tft.observation.replay.v1")fail("invalid replay schema");
  auditObservations(data.frames);
  const first=data.frames[0];
  const states=data.frames.map(o=>{
    if(o.matchId!==first.matchId||o.source.streamId!==first.source.streamId||o.label!==first.label||o.set!==first.set||o.patch!==first.patch)fail("replay requires one match, stream, label and patch");
    return observationToReplayState(o);
  });
  let i=0;
  return {kind:"replay",synthetic:first.label==="synthetic",frameCount:states.length,read:async()=>{
    if(i>=states.length)fail("end of observation replay");
    return JSON.parse(JSON.stringify(states[i++]));
  }};
}
