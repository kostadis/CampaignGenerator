<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import ReviewSetup from './ReviewSetup.vue'
const reviewSetup = ref<InstanceType<typeof ReviewSetup> | null>(null)
const setupReady = ref(true)
const props = defineProps<{ context: 'npc' | 'grounding'; selected?: string[] }>()
const reviewId=ref(''), selection=ref(''), bundle=ref(''), grant=ref(''), transaction=ref(''), plan=ref('')
const host=ref('127.0.0.1'), port=ref<number|''>(''), origin=ref('http://127.0.0.1:8766'), generation=ref(1)
// Port, grant lifetime and page size default in config/review.yaml; a blank field is omitted.
const tlsCert=ref(''), tlsKey=ref(''), expiresIn=ref<number|''>(''), pageLimit=ref<number|''>(''), sectionOffset=ref<number|''>('')
const createKind=ref<'npc_verification'|'grounding_documents'|'duplicate_identity'>(props.context==='npc'?'npc_verification':'grounding_documents')
const decisionVerdict=ref<'approve'|'reject'|'discuss'>('discuss'), decisionDisposition=ref<'accept_no_change'|'source_correction'|'merge'|'distinct'|'document_signoff'>('accept_no_change'), decisionNote=ref(''), summariesDir=ref('')
const retractEvent=ref(''), retractRevision=ref(1), retractReason=ref('')
const cursor=ref(''), historyItem=ref(''), decisionRevision=ref(0), rerunMode=ref<'unresolved'|'selected'>('unresolved')
const dependencyPlan=ref(''), scopeKind=ref<'global'|'chapter'|'scene'|'location'|'document'|'evidence'>('global'), scopeValue=ref('')
const operationFile=ref(''), itemId=ref(''), checkSelection=ref(''), selectionSha=ref(''), targetKind=ref<'source'|'draft'>('draft'), replacement=ref(''), proposalId=ref(''), proposalSha=ref(''), identityReceipt=ref(''), guardResolution=ref(''), guardResolutionSha=ref(''), guardNote=ref(''), executeRegeneration=ref(false), documentSha=ref(''), npcDraftSha=ref(''), reviewer=ref('GM')
const busy=ref(false), note=ref(''), capabilityUrl=ref(''), result=ref('')
const given=(value:number|'')=>typeof value==='number'&&Number.isFinite(value)
async function request(path:string, method:'GET'|'POST'='POST', payload?:object) {
  busy.value=true; note.value=''
  try { const response=await fetch(`/api/reviews${path}`,{method,headers:payload?{'Content-Type':'application/json'}:undefined,body:payload?JSON.stringify(payload):undefined}); const body=await response.json()
    if(!response.ok||body.ok===false) { if (['REVIEW_NOT_INITIALIZED','REVIEW_AUTHORITY_REQUIRED'].includes(body.code)) void reviewSetup.value?.refresh().catch(() => {}); if(body.data) result.value=JSON.stringify(body.data,null,2); throw new Error(body.message||body.detail||`Review command failed (${response.status})`) }
    reviewId.value=body.data?.review_id||reviewId.value; generation.value=body.data?.generation||generation.value; grant.value=body.data?.grant_id||grant.value; if(path.includes("/dependencies/migrate")) dependencyPlan.value=body.data?.plan_sha256||dependencyPlan.value; else plan.value=body.data?.plan_sha256||plan.value; result.value=JSON.stringify(body.data??body,null,2)
    capabilityUrl.value=body.data?.capability_url||body.data?.url||''; note.value=body.message||'Completed.'; return body
  } catch(error) { note.value=error instanceof Error?error.message:String(error); return null } finally { busy.value=false }
}
async function requestStream(path:string, payload:object) {
  busy.value=true; note.value='Running selected producers…'; result.value=''
  try {
    const response=await fetch(`/api/reviews${path}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
    if(!response.ok||!response.body) throw new Error(`Review run failed (${response.status})`)
    const reader=response.body.getReader(), decoder=new TextDecoder(); let output=''
    while(true){const {done,value}=await reader.read();if(done)break;output+=decoder.decode(value,{stream:true});result.value=output}
    note.value='Regeneration run finished. Generated prose still requires review and exact sign-off.'
  } catch(error) { note.value=error instanceof Error?error.message:String(error) } finally { busy.value=false }
}
// Card packet (spec 043): the launcher keeps only the form fields, the last export/plan answer and that plan's hash.
type CardMember={itemId:string;category?:string;disposition?:string|null;previous?:{verdict:string;disposition:string}|null}
type RejectedFinding={itemId:string;line?:number|null;note?:string}
type CardRow={cardId:string;state:string;verdict?:string;refusal?:{code:string;message:string};members:CardMember[];withRejectedFindings?:RejectedFinding[]}
const cardItems=ref(''), cardActions=ref(''), decisionsPath=ref(''), cardPacket=ref<any>(null), cardPlan=ref<{planSha256:string;cards:CardRow[]}|null>(null)
const splitList=(text:string)=>text.split(/[\s,]+/).filter(Boolean)
watch([decisionsPath,reviewer],()=>{cardPlan.value=null})
const planGroups=computed(()=>{
  const cards=cardPlan.value?.cards??[], groups={record:[] as string[],supersede:[] as string[],noop:[] as string[],unmarked:[] as string[],refused:[] as CardRow[],withRejected:[] as string[]}
  for(const card of cards){
    if(card.state==='unmarked') groups.unmarked.push(card.cardId) // the plan lists no members for an unmarked card
    else if(card.state==='refused') groups.refused.push(card)
    else {
    const rejected=card.withRejectedFindings??[]
    if(rejected.length) groups.withRejected.push(`${card.cardId}: approved with ${rejected.length} rejected finding(s): ${rejected.map(f=>f.line?`${f.itemId} L${f.line}`:f.itemId).join(', ')}`)
    for(const m of card.members){
      if(m.category==='record') groups.record.push(`${m.itemId}: ${card.verdict}/${m.disposition}`)
      else if(m.category==='supersede') groups.supersede.push(`${m.itemId}: ${m.previous?.verdict}/${m.previous?.disposition} \u2192 ${card.verdict}/${m.disposition}`)
      else groups.noop.push(`${m.itemId}: ${card.verdict}/${m.disposition}`)
    }}
  }
  return groups
})
async function exportCards(){
  const body=await request(`/${rid()}/cards/export`,'POST',{items:splitList(cardItems.value),actions:splitList(cardActions.value)})
  if(body) cardPacket.value=body.data
}
async function planCards(){
  cardPlan.value=null
  const body=await request(`/${rid()}/cards/decide`,'POST',{decisions_path:decisionsPath.value,reviewer:reviewer.value,write:false,plan_sha256:null})
  if(body?.data?.planSha256) cardPlan.value={planSha256:body.data.planSha256,cards:body.data.cards??[]}
}
async function confirmCards(){
  if(!cardPlan.value) return
  const confirmedHash=cardPlan.value.planSha256
  cardPlan.value=null
  await request(`/${rid()}/cards/decide`,'POST',{decisions_path:decisionsPath.value,reviewer:reviewer.value,write:true,plan_sha256:confirmedHash})
}
const rid=()=>encodeURIComponent(reviewId.value.trim())
async function recordDecision(){
  const item=await request(`/${rid()}?item=${encodeURIComponent(itemId.value)}`,'GET')
  if(!item) return
  const status=await request(`/${rid()}/status`,'GET')
  if(!status) return
  const data=item.data, disposition=decisionVerdict.value==='approve'?decisionDisposition.value:decisionVerdict.value==='reject'?'reject_action':'defer'
  const bytes=new Uint8Array(16); crypto.getRandomValues(bytes)
  await request(`/${rid()}/decisions`,'POST',{version:1,request_id:Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join(''),review_generation:status.data?.generation??generation.value,reviewer:reviewer.value,decisions:[{item_id:data.item_id,item_revision:data.revision,review_digest:data.review_digest,expected_decision_revision:data.decision_revision??0,verdict:decisionVerdict.value,disposition,note:decisionNote.value,...(decisionVerdict.value==='approve'&&decisionDisposition.value==='merge'&&proposalId.value&&proposalSha.value?{proposal_id:proposalId.value,proposal_digest:proposalSha.value}:{})}]})
}
function openCapability(){if(capabilityUrl.value) window.open(capabilityUrl.value,'_blank','noopener,noreferrer')}
const router=useRouter()
// The promotion panel lives on the Grounding promotion page, not beside this launcher.
async function openWholeBundlePromotion(){await router.push('/grounding/promotion');await nextTick();setTimeout(()=>document.querySelector('[data-test="grounding-promotion-preview"]')?.scrollIntoView({behavior:'smooth',block:'start'}),100)}
</script>
<template>
  <section class="review-launcher" aria-labelledby="review-launcher-title">
    <h2 id="review-launcher-title">Review queue</h2><p>Create and manage a private review queue. Decisions remain separate from correction and publication actions.</p>
    <p v-if="props.selected?.length">{{ props.selected.length }} NPC subjects are selected in the dossier view. Save the literal dossier paths in the selection file below before creating the review.</p>
    <ReviewSetup ref="reviewSetup" @status="setupReady = $event.authority_initialized && $event.review_initialized" />
    <label>Selection file <input v-model="selection" placeholder="campaign/selections/npcs.json"></label><label>Review ID <input v-model="reviewId"></label><label>Expected generation <input v-model.number="generation" type="number" min="1"></label>
    <div class="actions">
      <label>Review kind <select v-model="createKind"><option v-if="props.context==='npc'" value="npc_verification">NPC verification</option><option v-if="props.context!=='npc'" value="grounding_documents">Grounding documents</option><option value="duplicate_identity">Duplicate identity pairs</option></select></label>
      <button :disabled="busy||!selection||!setupReady" @click="request('/create','POST',{kind:createKind,selection})">Create selected review</button><button v-if="props.context!=='npc'" :disabled="busy||!reviewId||!selection" @click="request(`/${rid()}/document/create`,'POST',{selection})">Add selected documents to this review</button>
      <button :disabled="busy" @click="request('/migrate','POST',{dry_run:true})">Preview migration</button><button :disabled="busy||!plan" @click="request('/migrate','POST',{plan_sha256:plan})">Apply migration</button>
      <button :disabled="busy" @click="request('','GET')">List reviews</button><button :disabled="busy||!reviewId" @click="request(`/${rid()}/status`,'GET')">Refresh status</button><button :disabled="busy||!reviewId" @click="request(`/${rid()}?${given(pageLimit)?`limit=${pageLimit}`:''}${cursor?`&cursor=${encodeURIComponent(cursor)}`:''}`,'GET')">Queue page</button><button :disabled="busy||!reviewId||!itemId" @click="request(`/${rid()}?item=${encodeURIComponent(itemId)}${given(sectionOffset)?`&section_offset=${sectionOffset}`:''}`,'GET')">Read item</button>
      <button :disabled="busy||!reviewId" @click="request(`/${rid()}/access/issue`,'POST',given(expiresIn)?{expires_in:expiresIn}:{})">Issue private link</button>
      <button :disabled="busy||!reviewId" @click="request(`/${rid()}/service/start`,'POST',{host,origin,...(given(port)?{port}:{}),...(tlsCert&&tlsKey?{tls_cert:tlsCert,tls_key:tlsKey}:{})})">Start reviewer</button><button :disabled="busy||!reviewId" @click="request(`/${rid()}/service/status`,'GET')">Reviewer status</button><button :disabled="busy||!reviewId" @click="request(`/${rid()}/service/stop`,'POST',{})">Stop reviewer</button>
      <button :disabled="busy||!reviewId||!selection" @click="request(`/${rid()}/export`,'POST',{selection})">Export decisions</button><button :disabled="busy||!bundle" @click="request('/import','POST',{bundle,expected_generation:generation})">Import decisions</button><button :disabled="busy||!reviewId" @click="request(`/${rid()}/history${historyItem?`?item=${encodeURIComponent(historyItem)}`:''}`,'GET')">Decision history</button>
    </div>
    <label>Migration plan digest <input v-model="plan"></label><button :disabled="busy" @click="request('/dependencies/migrate','POST',{dry_run:true})">Preview dependency adoption</button><label>Dependency plan digest <input v-model="dependencyPlan"></label><button :disabled="busy||!dependencyPlan" @click="request('/dependencies/migrate','POST',{plan_sha256:dependencyPlan})">Apply dependency adoption</button><label>Import bundle <input v-model="bundle"></label><label>Queue cursor <input v-model="cursor"></label><label>History item filter <input v-model="historyItem"></label>
    <fieldset><legend>Private reviewer endpoint</legend><label>Host <input v-model="host"></label><label>Port <input v-model.number="port" type="number" placeholder="config/review.yaml port"></label><label>Origin <input v-model="origin"></label><label>TLS certificate <input v-model="tlsCert"></label><label>TLS key <input v-model="tlsKey"></label><label>Grant lifetime seconds <input v-model.number="expiresIn" type="number" min="60" placeholder="config/review.yaml grant_expiry_seconds"></label><label>Queue page size <input v-model.number="pageLimit" type="number" min="1" placeholder="config/review.yaml max_page_items"></label><label>Document section offset (bytes) <input v-model.number="sectionOffset" type="number" min="0" placeholder="whole item, no document section"></label></fieldset>
    <div v-if="capabilityUrl" class="capability"><p>The capability link is shown once. Copy it now or open it directly.</p><code>{{ capabilityUrl }}</code><button @click="openCapability">Open private queue</button></div>
    <label>Grant ID <input v-model="grant"></label><button :disabled="busy||!reviewId||!grant" @click="request(`/${rid()}/access/revoke`,'POST',{grant})">Revoke link</button>
    <fieldset><legend>Withdraw a decision</legend><label>Event ID <input v-model="retractEvent"></label><label>Expected decision revision <input v-model.number="retractRevision" type="number" min="1"></label><label>Reason <input v-model="retractReason"></label><button :disabled="busy||!reviewId||!retractEvent||!retractReason||!reviewer" @click="request(`/${rid()}/retract`,'POST',{event:retractEvent,expected_decision_revision:retractRevision,reason:retractReason,reviewer})">Withdraw decision</button></fieldset>
    <fieldset><legend>Record a decision</legend><p>Reads the item named under Item ID below, then saves one decision bound to its current revision. The reviewer is the Reviewer field below.</p><label>Verdict <select v-model="decisionVerdict"><option value="approve">Approve</option><option value="reject">Reject</option><option value="discuss">Discuss</option></select></label><label v-if="decisionVerdict==='approve'">Approval disposition <select v-model="decisionDisposition"><option value="accept_no_change">Accept without change</option><option value="source_correction">Source correction</option><option value="merge">Merge (uses the proposal ID and digest below)</option><option value="distinct">Distinct</option><option value="document_signoff">Document sign-off</option></select></label><label>Decision note <input v-model="decisionNote"></label><button :disabled="busy||!reviewId||!itemId||!reviewer" @click="recordDecision">Record decision</button></fieldset>
    <fieldset><legend>Refresh and selected checks</legend><button :disabled="busy||!reviewId" @click="request(`/${rid()}/refresh`,'POST',{expected_generation:generation})">Refresh custody</button><label>Finding or operation file <input v-model="operationFile"></label><button :disabled="busy||!reviewId||!operationFile" @click="request(`/${rid()}/findings?expected_generation=${generation}`,'POST',{selection:operationFile})">Add attributed findings</button><label>Rerun selection file <input v-model="checkSelection"></label><label>Rerun mode <select v-model="rerunMode"><option value="unresolved">Current unresolved only</option><option value="selected">Exact selected items</option></select></label><button :disabled="busy||!reviewId||!checkSelection" @click="request(`/${rid()}/rerun/preview`,'POST',{selection:checkSelection,mode:rerunMode})">Preview rerun</button><label>Selection digest <input v-model="selectionSha"></label><button :disabled="busy||!reviewId||!selectionSha" @click="request(`/${rid()}/rerun/run`,'POST',{selection_sha256:selectionSha})">Run exact checks</button></fieldset>
    <fieldset><legend>Correction, identity, and publication</legend><label>Item ID <input v-model="itemId"></label><label>Current expected decision revision <input v-model.number="decisionRevision" type="number" min="0"></label><label>Correction target <select v-model="targetKind"><option value="draft">Authored draft</option><option value="source">Maintained summary source</option></select></label><label>Exact replacement <input v-model="replacement"></label><button :disabled="busy||!reviewId||!itemId||!replacement" @click="request(`/${rid()}/correction/prepare`,'POST',{item:itemId,target_kind:targetKind,replacement,expected_decision_revision:decisionRevision,...(summariesDir?{summaries_dir:summariesDir}:{})})">Preview correction</button><label>Summaries directory <input v-model="summariesDir" placeholder="docs/summaries"></label><label>Proposal ID <input v-model="proposalId"></label><label>Proposal digest <input v-model="proposalSha"></label><button :disabled="busy||!reviewId||!proposalId||!proposalSha" @click="request(`/${rid()}/correction/apply`,'POST',{proposal:proposalId,proposal_sha256:proposalSha,...(summariesDir?{summaries_dir:summariesDir}:{})})">Apply reviewed correction</button><label>Identity scope <select v-model="scopeKind"><option value="global">Global</option><option value="chapter">Chapter</option><option value="scene">Scene</option><option value="location">Location</option><option value="document">Document</option><option value="evidence">Evidence</option></select></label><label v-if="scopeKind!=='global'">Scope value <input v-model="scopeValue"></label><button :disabled="busy||!reviewId||!itemId" @click="request(`/${rid()}/identity/prepare`,'POST',{item:itemId,expected_decision_revision:decisionRevision,scope_kind:scopeKind,...(scopeKind!=='global'?{scope_value:scopeValue}:{})})">Prepare both identity alternatives</button><button :disabled="busy||!reviewId||!proposalId" @click="request(`/${rid()}/identity/${encodeURIComponent(proposalId)}`,'GET')">Show identity proposal</button><button :disabled="busy||!reviewId||!proposalId||!proposalSha" @click="request(`/${rid()}/identity/apply`,'POST',{proposal:proposalId,proposal_sha256:proposalSha})">Apply reviewed identity</button><button :disabled="busy||!reviewId||!proposalId" @click="request(`/${rid()}/identity/${encodeURIComponent(proposalId)}/resolution`,'GET')">Show separate conflict resolution</button><label>Guard resolution note <input v-model="guardNote"></label><button :disabled="busy||!reviewId||!proposalId||!guardNote" @click="request(`/${rid()}/identity/guard/prepare`,'POST',{proposal:proposalId,reviewer,note:guardNote})">Prepare exact guard resolution</button><label>Guard resolution ID <input v-model="guardResolution"></label><label>Guard resolution digest <input v-model="guardResolutionSha"></label><button :disabled="busy||!reviewId||!guardResolution||!guardResolutionSha" @click="request(`/${rid()}/identity/guard/apply`,'POST',{resolution:guardResolution,resolution_sha256:guardResolutionSha})">Apply reviewed guard resolution</button><label>Identity application receipt <input v-model="identityReceipt"></label><label><input v-model="executeRegeneration" type="checkbox"> Execute through the long-running local stream</label><button :disabled="busy||!reviewId||!identityReceipt||!operationFile" @click="executeRegeneration?requestStream(`/${rid()}/identity/regenerate`,{receipt:identityReceipt,selection:operationFile,execute:true}):request(`/${rid()}/identity/regenerate`,'POST',{receipt:identityReceipt,selection:operationFile})">Prepare or execute selected affected regeneration</button><label>Exact NPC draft digest <input v-model="npcDraftSha"></label><button :disabled="busy||!reviewId||!itemId||!npcDraftSha" @click="request(`/${rid()}/npc/sign`,'POST',{item:itemId,draft_sha256:npcDraftSha,expected_decision_revision:decisionRevision,reviewer})">Sign verified NPC draft</button><label>Exact document digest <input v-model="documentSha"></label><label>Reviewer <input v-model="reviewer"></label><button :disabled="busy||!reviewId||!itemId||!documentSha" @click="request(`/${rid()}/document/sign`,'POST',{item:itemId,document_sha256:documentSha,expected_decision_revision:decisionRevision,reviewer})">Sign exact document</button><p>The per-document prepare and promote actions are retired. Keep using decision history and exact document sign-offs here, then preview and publish the complete four-document bundle with its timeline, references, retained records, and dependencies.</p><button type="button" @click="openWholeBundlePromotion">Go to whole-bundle promotion</button></fieldset>
    <fieldset><legend>Card packet</legend><p>Export the undecided items as cards for the review page, then plan and record the decisions file the page saved. Plan is a dry run; Confirm and record writes exactly the plan shown.</p>
      <label>Item ids (optional, comma or space separated) <input v-model="cardItems"></label><label>Action names (optional, comma or space separated) <input v-model="cardActions"></label>
      <button :disabled="busy||!reviewId" @click="exportCards">Export card packet</button>
      <div v-if="cardPacket" data-test="card-packet"><p>Packet {{ cardPacket.packetId }}: {{ cardPacket.cards }} cards ({{ cardPacket.members }} members)</p><ul v-if="cardPacket.skippedSignoffs?.length"><li v-for="skip in cardPacket.skippedSignoffs" :key="skip.itemId">Skipped sign-off {{ skip.itemId }} ({{ skip.npc }}): {{ skip.code }}</li></ul></div>
      <label>Decisions file <input v-model="decisionsPath" placeholder="campaign/decisions.json"></label><label>Reviewer (card decisions) <input v-model="reviewer"></label>
      <div class="actions"><button :disabled="busy||!reviewId||!decisionsPath||!reviewer" @click="planCards">Plan</button><button :disabled="busy||!cardPlan" @click="confirmCards">Confirm and record</button></div>
      <div v-if="cardPlan" data-test="card-plan"><p>Plan {{ cardPlan.planSha256 }}</p>
        <h3>Record</h3><ul><li v-for="line in planGroups.record" :key="line">{{ line }}</li></ul>
        <template v-if="planGroups.withRejected.length"><h3>Approved with rejected findings</h3><ul><li v-for="line in planGroups.withRejected" :key="line">{{ line }}</li></ul></template>
        <h3>Supersede (old &rarr; new)</h3><ul><li v-for="line in planGroups.supersede" :key="line">{{ line }}</li></ul>
        <h3>No change</h3><ul><li v-for="line in planGroups.noop" :key="line">{{ line }}</li></ul>
        <h3>Unmarked</h3><ul><li v-for="line in planGroups.unmarked" :key="line">{{ line }}</li></ul>
        <h3>Refused</h3><ul><li v-for="card in planGroups.refused" :key="card.cardId">{{ card.cardId }}: {{ card.refusal?.code }}: {{ card.refusal?.message }} (items: {{ card.members.map(m=>m.itemId).join(', ') }})</li></ul>
      </div>
    </fieldset>
    <label>Recovery transaction <input v-model="transaction"></label><button :disabled="busy||!transaction" @click="request('/recover','POST',{transaction})">Recover</button><p aria-live="polite">{{ note }}</p><pre v-if="result" aria-label="Review command result">{{ result }}</pre>
  </section>
</template>
<style scoped>
/* Matches the app's page type scale (Summary-native, Claims): 12px headings, 11px labels,
   11px mono inputs, small neutral buttons. */
.review-launcher { font-size: 11px; color: var(--text-sub); min-width: 0; max-width: 100%; }
h2 { font-size: 12px; font-weight: 700; color: var(--text); margin: 0 0 8px; }
p { margin: 4px 0 8px; color: var(--text-muted); }
.actions { display: flex; flex-wrap: wrap; gap: 6px; margin-block: 10px; }
.actions button { margin: 0; }
fieldset { display: grid; gap: 6px; margin-block: 12px; padding: 10px; min-width: 0; border: 1px solid var(--bg-surface0); border-radius: 4px; }
h3 { font-size: 11px; font-weight: 700; color: var(--text); margin: 8px 0 2px; }
ul { margin: 0; padding-left: 18px; }
legend { padding: 0 4px; font-size: 11px; font-weight: 700; color: var(--text); }
label { display: block; min-width: 0; margin-bottom: 8px; font-weight: 600; color: var(--text-sub); overflow-wrap: anywhere; }
label:has(> input[type=checkbox]) { display: flex; align-items: center; gap: 6px; font-weight: 400; }
input[type=checkbox] { accent-color: var(--mauve); }
input:not([type=checkbox]), select {
  display: block; width: min(38rem, 100%); max-width: 100%; box-sizing: border-box; margin-top: 3px;
  padding: 6px 8px; border: 1px solid var(--bg-surface1); border-radius: 4px; outline: none;
  background: var(--bg-base); color: var(--text); font-family: var(--mono); font-size: 11px;
}
input:focus, select:focus { border-color: var(--mauve); }
button { margin: 0 6px 8px 0; font-size: 11px; padding: 4px 10px; background: var(--bg-surface0); color: var(--text); justify-self: start; }
.capability { margin-block: 10px; padding: 8px 10px; border-left: 3px solid var(--mauve); overflow-wrap: anywhere; }
code { font-family: var(--mono); font-size: 10px; overflow-wrap: anywhere; }
pre {
  margin: 8px 0 0; padding: 8px 10px; max-height: 24rem; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere;
  border: 1px solid var(--bg-surface0); border-radius: 4px; background: var(--bg-mantle, var(--bg-base));
  font-family: var(--mono); font-size: 10px; color: var(--text);
}
</style>
