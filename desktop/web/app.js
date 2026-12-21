const $=id=>document.getElementById(id);
let token=location.hash.slice(1)||localStorage.getItem('hive-token')||sessionStorage.getItem('hive-token')||'';
if(token){localStorage.setItem('hive-token',token);sessionStorage.setItem('hive-token',token);history.replaceState(null,'',location.pathname);}
let selected=null,state=null,detailSignature='',busy=false,connected=false;
let activeChat=localStorage.getItem('hive-chat')||null,newChatMode=false,chatMessages=[],chatSignature='',lastPresence=0;
let showArchivedAgents=false;
function node(tag,text,cls){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;}
function error(message){$('error').textContent=message;$('error').hidden=!message;}
function connection(ok){connected=ok;for(const button of document.querySelectorAll('.actions button,#task-form button,#skill-form button,#export,#memories button,.rating button,#chat-form button,#agents button,#idle-enabled'))button.disabled=!ok;if(!ok){$('mode').className='badge stopped';$('mode').textContent='Disconnected';$('activity').textContent='Connection unavailable. Reopen Start HIVE.cmd if authentication is required.';for(const id of ['model','cpu','ram','gpu'])$(id).textContent='—';$('gpu-detail').textContent='Live readings unavailable';}applyWorkAvailability();}
async function api(path,body){token=localStorage.getItem('hive-token')||token;const response=await fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});const data=await response.json();if(!response.ok){if(response.status===403)connection(false);throw Error(data.error||'Request failed');}return data;}
function action(label,callback,cls){const b=node('button',label,cls);b.disabled=!connected;b.onclick=async()=>{b.disabled=true;try{error('');await callback();await refresh();}catch(e){error(e.message);}finally{b.disabled=!connected||(b.hiveNormalWork&&learningActive());}};return b;}
function badge(text){return node('span',text,'badge '+text);}
function learningActive(){return state?.learning_mode?.enabled===true;}
function normalWorkAvailable(){return connected&&!learningActive();}
function applyWorkAvailability(){
 for(const id of ['chat-send','task-start','new-chat','chat-input','goal'])$(id).disabled=!normalWorkAvailable();
 for(const button of document.querySelectorAll('.normal-work'))button.disabled=!normalWorkAvailable();
 const canLearn=connected&&(learningActive()||(state?.model==='Loaded'&&!['stopped','locked'].includes(state?.control?.mode)));
 for(const id of ['learning-toggle','learning-start'])$(id).disabled=!canLearn;
 for(const id of ['learning-topic','learning-minutes','learning-cycles'])$(id).disabled=!connected||learningActive();
 $('learning-view').disabled=!connected;
}
function normalAction(label,callback,cls=''){
 const button=action(label,async()=>{if(learningActive())throw Error('Exit Learning Mode before starting normal work.');await callback();},'normal-work '+cls);
 button.hiveNormalWork=true;button.disabled=!normalWorkAvailable();return button;
}
function asRecord(value){if(value&&typeof value==='object')return value;try{return JSON.parse(value||'{}');}catch{return {};}}
function learningTopic(topic){return ({auto:'Recent weaknesses','agent-use':'Choosing tools and reusing agents','data-checks':'Checking structured data','web-basics':'Website fundamentals'})[topic]||'Learning practice';}
function verifiedLearningScore(run,report){
 return run.status==='completed'&&Number.isInteger(report.total)&&report.total>0&&report.total<=100&&
  ['baseline_passed','candidate_passed'].every(key=>Number.isInteger(report[key])&&report[key]>=0&&report[key]<=report.total);
}
const expandedLearningReports=new Set();
function learningAnswer(raw){
 let answer=raw;
 if(typeof answer==='string'){try{answer=JSON.parse(answer);}catch{return answer.slice(0,500)||'Empty answer';}}
 if(!answer||typeof answer!=='object')return 'Answer unavailable';
 if(typeof answer.valid==='boolean'){
  if(!answer.valid)return 'Rejected the input. '+String(answer.error||'').slice(0,240);
  const items=Array.isArray(answer.items)?answer.items:[];
  const rows=items.slice(0,6).map(row=>`${row?.name??'?'} (${row?.quantity??'?'} at ${row?.unit_price??'?'})`).join(', ');
  return `Accepted ${items.length} row${items.length===1?'':'s'}. Total ${answer.total??'unknown'}.`+(rows?' '+rows:'');
 }
 if(typeof answer.mode==='string'){
  const tool=({write:'save a '+String(answer.format||'project')+' file',research:'read sources',mkdir:'create a folder'})[answer.tool]||'use a tool';
  const work=answer.mode==='answer'?'Answer directly.':`Plan to ${tool}.`;
  const agent=({reuse:' Reuse an agent.',create:' Create an agent.'})[answer.agent]||'';
  return (work+agent+' '+String(answer.reason||'')).trim().slice(0,500);
 }
 if(typeof answer.choice==='string')return ('Selected '+answer.choice+'. '+String(answer.reason||'')).trim().slice(0,500);
 return 'The answer could not be interpreted.';
}
function addLearningExamples(details,report){
 const before=new Map((report.baseline_results||[]).filter(item=>typeof item.case_id==='string').map(item=>[item.case_id,item]));
 for(const [index,item] of (report.candidate_results||[]).slice(0,4).entries()){
  const earlier=before.get(item.case_id);
  const outcome=earlier?(earlier.passed===item.passed?(item.passed?'passed both times':'needs more work'):item.passed?'improved':'lost an earlier pass'):(item.passed?'passed':'needs more work');
  details.append(node('strong',`Test ${index+1} · ${outcome}`));
  if(earlier)details.append(node('p','Before · '+learningAnswer(earlier.response)));
  details.append(node('p','With the lesson · '+learningAnswer(item.response)));
  const failed=(item.checks||[]).filter(check=>check.passed===false).map(check=>String(check.name).replace(/_/g,' '));
  if(failed.length)details.append(node('small','Needs work on '+failed.join(', ')+'.','muted'));
 }
}
function drawLearning(){
 const learning=state.learning_mode||{},session=learning.session||{},active=learningActive(),progress=asRecord(session.progress);
 const phase=({baseline:'Checking current answers',studying:'Studying sources',study:'Studying sources',practising:'Practising',practice:'Practising',candidate:'Writing a candidate lesson',evaluating:'Testing the candidate lesson',evaluation:'Testing the candidate lesson',finished:'Round finished'})[progress.phase]||String(progress.phase||'Preparing').replace(/_/g,' ');
 const minutes=Number.isFinite(session.deadline)?Math.max(0,Math.ceil((session.deadline-Date.now()/1000)/60)):null;
 $('learning-toggle').textContent=active?'Exit learning':'Learning Mode';
 $('learning-start').textContent=active?'Exit learning':'Start learning';
 $('learning-banner').hidden=!active;$('learning-settings').hidden=active;
 $('learning-banner-note').textContent='Normal work is saved and waiting. '+(state.control.mode==='paused'?'Learning is paused. Press Resume to continue.':phase+'.')+(minutes===null?'':` Up to ${minutes} minute${minutes===1?'':'s'} remaining.`);
 const status=active?(state.control.mode==='paused'?'Paused':'Learning'):({completed:'Session complete',stopped:'Stopped',interrupted:'Interrupted',cancelled:'Stopped',time_limit:'Time limit reached'})[session.status]||'Off';
 $('learning-session-status').textContent=status;$('learning-session-status').className='badge '+(active?'learning':session.status||'');
 $('learning-progress').textContent=active?(progress.note||phase):'';
 const rounds=Number.isInteger(session.completed_cycles)?session.completed_cycles:0;
 $('learning-session-note').textContent=active?`${learningTopic(session.topic)} · ${rounds} of ${session.max_cycles||'?'} rounds finished. Exit to restore normal work.`:
  state.model!=='Loaded'?'Press Resume to load the local model first.':session.id?`Last session: ${rounds} round${rounds===1?'':'s'} finished. Retained lessons remain available in normal mode.`:'Normal work keeps its saved progress. Exit learning to return to it.';
 fill('learning-reports',(learning.latest_runs||[]).map(run=>{
  const report=asRecord(run.report),verified=verifiedLearningScore(run,report),retained=verified&&Boolean(run.skill_id);
  const card=node('div',undefined,'card learning-report'),head=node('div',undefined,'section-title');
  const timedOut=run.status==='time_limit'||(run.status==='cancelled'&&run.session_id===session.id&&session.status==='time_limit');
  head.append(node('h3',learningTopic(run.topic)),badge(retained?'Lesson retained':verified?'No lesson retained':timedOut?'Time limit reached':run.status==='failed'?'Practice failed':run.status==='cancelled'?'Stopped':'In progress'));card.append(head);
  if(run.ended||run.started)card.append(node('small',date(run.ended||run.started),'muted'));
  if(verified){
   const trials=Array.isArray(report.practice_trials)?report.practice_trials.filter(trial=>trial.total===2&&Number.isInteger(trial.passed)&&trial.passed>=0&&trial.passed<=2).slice(0,2):[];
   if(trials.length)card.append(node('p','Lesson practice results · '+trials.map((trial,index)=>`Proposal ${index+1} passed ${trial.passed}/${trial.total}`).join(' · '),'muted'));
   const scores=node('div',undefined,'learning-scores');
   for(const [label,value] of [['Before',report.baseline_passed],['With candidate lesson',report.candidate_passed]]){const score=node('div');score.append(node('span',label),node('strong',`${value} / ${report.total}`),node('small','test cases passed'));scores.append(score);}card.append(scores);
   if(typeof report.candidate_instructions==='string'&&report.candidate_instructions.trim())card.append(node('strong',retained?'Lesson for normal tasks':'Lesson HIVE tried'),node('p',report.candidate_instructions,'prose'));
   card.append(node('p',retained?'Available in normal mode for relevant tasks. Earlier lessons are kept for rollback.':report.promotion_blocked||report.reason||'No verified improvement was retained.'));
   if(report.regressions?.length)card.append(node('p','Some earlier passing tests regressed; this candidate was not retained.','learning-warning'));
   card.append(node('p',`These scores measure performance on the ${report.total} test exercises.`,'hint'));
  }else if(timedOut)card.append(node('p','The session reached its time limit before this comparison finished.'));
  else if(run.status==='failed')card.append(node('p',report.reason||'This round did not complete a verified comparison. No improvement is claimed.'));
  else card.append(node('p',run.status==='cancelled'?'Stopped before a complete comparison.':'Measured results will appear after the comparison finishes.'));
  const sources=Array.isArray(report.sources)?report.sources:[],practice=Array.isArray(report.practice)?report.practice:[];
  if(verified)card.append(node('p',`${practice.length} practice exercise${practice.length===1?'':'s'} recorded · ${sources.length} source${sources.length===1?'':'s'} recorded`,'muted'));
  if(verified&&(practice.length||sources.length||report.candidate_results?.length)){
   const details=node('details');details.append(node('summary','Exercises and evidence'));
   details.open=expandedLearningReports.has(run.id);
   details.ontoggle=()=>{if(details.open)expandedLearningReports.add(run.id);else expandedLearningReports.delete(run.id);};
   addLearningExamples(details,report);
   for(const [index,item] of practice.slice(0,2).entries()){details.append(node('strong',`Practice ${index+1}`),node('p',learningAnswer(item.response??item.answer)));}
   for(const source of sources.slice(0,2)){let url;try{url=new URL(typeof source==='string'?source:source.url);}catch{continue;}if(url.protocol!=='https:')continue;const link=node('a',url.href,'source');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';details.append(link);}card.append(details);
  }
  return card;
 }),'No learning sessions yet. Start a bounded session to see evidence of what improves and what still needs work.');
 applyWorkAvailability();
}
function showLearning(){document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.dataset.tab==='skills'));document.querySelectorAll('.tab').forEach(t=>t.hidden=t.id!=='tab-skills');}
async function toggleLearning(){
 if(!connected)return;
 const active=learningActive(),body=active?{enabled:false}:{enabled:true,topic:$('learning-topic').value||'auto',minutes:Number($('learning-minutes').value||20),max_cycles:Number($('learning-cycles').value||3)};
 for(const id of ['learning-toggle','learning-start'])$(id).disabled=true;
 try{error('');await api('learning-mode',body);if(!active)showLearning();await refresh();}catch(e){error(e.message);}finally{applyWorkAvailability();}
}
function taskBadge(task){
 if(task.status==='completed'){
  const report=checkedWebsiteReport(task);
  if(report?.status==='issues')return node('span','Needs fixes','badge failed');
  if(report?.status==='unavailable')return node('span','Unchecked draft','badge paused');
  if(report?.status==='passed')return node('span','Checked draft','badge completed');
  if(task.kind==='legacy'&&!task.artifact)return badge('Text only');
 }
 return badge(task.status);
}
function capabilityLabel(value){
 const labels={research:'Online research',reasoning:'Reasoning & planning',reason:'Reasoning & planning',calculation:'Calculations',calculate:'Calculations',review:'Outcome review',folder:'Project folders',mkdir:'Project folders'};
 if(labels[value])return labels[value];
 const format=String(value||'').match(/^(?:write|writing):(.+)$/)?.[1];
 if(format)return ({html:'Interactive HTML files',py:'Python source files',md:'Documents & plans',txt:'Text files',json:'JSON files',csv:'CSV files'})[format]||format.toUpperCase()+' files';
 return String(value||'General specialist').replace(/[_:-]+/g,' ');
}
function agentChoices(task){
 const plan=JSON.parse(task.plan||'[]'),outputs=JSON.parse(task.outputs||'[]');
 if(!plan.some(step=>step.selection))return null;
 const list=node('div',undefined,'agent-choices');
 plan.forEach((step,index)=>{
  const item=node('div',undefined,'agent-choice'),head=node('div',undefined,'agent-choice-head');
  head.append(node('strong',step.name));
  if(step.selection)head.append(badge(step.selection==='reused'?'Reused':'New'));
  const progress=index<outputs.length?'Step finished':task.status==='running'?(index===outputs.length?'Working':'Waiting'):task.status==='queued'?'Waiting':['failed','cancelled'].includes(task.status)?(index===outputs.length?'Stopped here':'Not started'):'';
  if(progress)head.append(node('small',progress,'muted'));
  item.append(head);
  if(step.task_name&&step.task_name!==step.name)item.append(node('p','This assignment: '+step.task_name,'agent-assignment'));
  if(step.reason||step.selection_reason)item.append(node('p',step.reason||step.selection_reason,'agent-reason'));
  list.append(item);
 });
 return list;
}
function drawAgents(){
 const agents=state.agents||[],active=agents.filter(a=>!a.status||a.status==='active'),archived=agents.filter(a=>a.status==='archived'),review=agents.filter(a=>a.status==='needs_review');
 $('agent-count').textContent=active.length;
 $('agent-summary').textContent=`${active.length} ready to reuse${review.length?' · '+review.length+(review.length===1?' needs review':' need review'):''} · ${archived.length} archived`;
 $('archived-agent-count').textContent=archived.length;
 $('show-archived-agents').checked=showArchivedAgents;
 const visible=agents.filter(a=>showArchivedAgents||a.status!=='archived');
 fill('agents',visible.map(a=>{
  const archived=a.status==='archived',needsReview=a.status==='needs_review';
  const el=node('div',undefined,'card agent-card'+(archived?' archived-agent':''));
  el.append(node('h3',a.name),badge(archived?'Archived':needsReview?'Needs review':'Reusable'),node('p',capabilityLabel(a.capability||a.role),'agent-capability'));
  if(archived){const canonical=agents.find(other=>other.id===a.canonical_id);el.append(node('p',canonical?'This earlier definition is now covered by '+canonical.name+'.':'Kept as an earlier agent definition.'));
   const old=node('details');old.append(node('summary','Earlier instructions'),node('p',a.instructions));el.append(old);
  }else{el.append(node('p',a.instructions));if(needsReview)el.append(node('p','Reused only with an outcome reviewer; earlier feedback stays attached.','agent-review-note'));}
  el.append(node('small',`${a.uses} completed assignments · feedback score ${a.score}`,'muted'));
  if(a.last_used)el.append(node('small','Last used '+date(a.last_used),'agent-last-used muted'));
  el.append(action(archived?'Delete archived agent':'Delete saved agent',()=>api('agents/delete',{id:a.id}),'danger'));return el;
 }),'No reusable agents yet. HIVE adds one when a task needs a new capability.');
}
async function openArtifact(task){
 const project=await api('project/'+task.id);if(!project.preview)throw Error('This result is a file. Use Save a copy to download it.');
 const dialog=$('artifact-dialog'),frame=$('artifact-frame');$('artifact-title').textContent=task.goal.length>100?task.goal.slice(0,97)+'…':task.goal;$('artifact-title').title=task.goal;frame.src=project.preview;dialog.showModal();
}
function checkedWebsiteReport(task){
 if(!task.artifact?.endsWith('.html'))return null;
 let outputs;try{outputs=JSON.parse(task.outputs||'[]');}catch{return null;}
 if(!Array.isArray(outputs))return null;
 let report=null;
 for(const output of [...outputs].reverse()){
  let observation;try{observation=JSON.parse(output.output);}catch{continue;}
  const receipt=observation?.result,checks=receipt?.browser_checks;
  // The check must belong to the actual saved file, not another draft or a
  // model's prose claim. Earlier results without a receipt remain unlabelled.
  if(observation?.tool==='write'&&receipt?.path===task.artifact&&typeof receipt.sha256==='string'&&receipt.sha256&&checks?.sha256===receipt.sha256&&['passed','issues','unavailable'].includes(checks.status)){report=checks;break;}
 }
 return report;
}
function browserCheckNotice(task){
 const report=checkedWebsiteReport(task);if(!report)return null;
 const notice=node('div',undefined,'browser-checks '+report.status);
 notice.append(node('strong',({passed:'Browser checks passed',issues:'Saved draft — needs attention',unavailable:'Browser checks unavailable'})[report.status]));
 notice.append(node('p',report.status==='passed'?'Basic browser checks passed for this saved file. Full feature, accessibility, and design review is still needed.':report.status==='issues'?'The file is saved, but browser checks found issues to fix.':'The file is saved. Browser checks could not run, so its behaviour has not been verified.'));
 const features=Array.isArray(report.feature_checks)?report.feature_checks.filter(item=>item&&typeof item.name==='string'&&['passed','issues'].includes(item.status)).slice(0,100):[];
 if(features.length){
  const details=node('details'),passed=features.filter(item=>item.status==='passed').length;
  details.append(node('summary',`${passed}/${features.length} feature checks passed`));
  const list=node('ul');
  for(const item of features)list.append(node('li',`${item.status==='passed'?'Passed':'Needs work'} · ${String(item.viewport||'page')} · ${item.name.replaceAll('_',' ')} — ${String(item.detail||'')}`));
  details.append(list,node('p','These checks cover the listed behaviors. They do not rate visual appeal or verify every requested feature.'));notice.append(details);
 }
 const issues=Array.isArray(report.issues)?report.issues.filter(issue=>typeof issue==='string'&&issue.trim()):[];
 if(issues.length){const details=node('details');details.append(node('summary','Check details'));const list=node('ul');for(const issue of issues.slice(0,8))list.append(node('li',issue));details.append(list);if(issues.length>8)details.append(node('p',`${issues.length-8} more finding(s) are recorded in Task details.`));notice.append(details);}
 return notice;
}
function artifactTools(task){
 const result=node('div',undefined,'artifact-result'),checks=browserCheckNotice(task);if(checks)result.append(checks);
 const buttons=node('div',undefined,'artifact-actions');
 if(task.artifact.endsWith('.html'))buttons.append(action('Open / Play',()=>openArtifact(task),'primary'));
 buttons.append(action('Save a copy',async()=>{const r=await fetch('/api/download/'+task.id,{headers:{Authorization:'Bearer '+token}});if(!r.ok)throw Error('Could not download the saved result');const u=URL.createObjectURL(await r.blob());const a=node('a');a.href=u;a.download='HIVE-result.'+task.artifact.split('.').pop();document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),30000);}));
 buttons.append(action('Show saved file',()=>api('open-folder',{id:task.id})));
 result.append(buttons);return result;
}
function date(iso){return new Date(iso).toLocaleString();}
function fill(id,children,empty='Nothing here yet.'){const parent=$(id);parent.replaceChildren(...(children.length?children:[node('div',empty,'empty')]));}
function drawDetail(){
 const task=state.tasks.find(t=>t.id===selected),signature=JSON.stringify([task,learningActive()]);if(signature===detailSignature)return;detailSignature=signature;
 const target=$('task-detail');target.replaceChildren();if(!task){target.className='empty';target.textContent='Select a task to see its progress and saved result.';return;}target.className='';
 target.append(taskBadge(task),node('h3',task.goal));
 if(task.kind==='legacy'&&!task.artifact&&task.status==='completed'){
  const notice=node('div',undefined,'legacy-notice');notice.append(node('strong','Written response only'),node('p','This earlier run saved text, not an app or game. Claims about creating files or running tests in the answer below were not verified.'));
  notice.append(normalAction('Run with current tools',async()=>{const r=await api('tasks',{goal:task.goal});selected=r.id;activeChat=r.chat_id;newChatMode=false;localStorage.setItem('hive-chat',activeChat);chatSignature='';showChat();}));target.append(notice);
 }
 if(task.artifact){target.append(artifactTools(task),node('p','Saved on your laptop: '+task.artifact,'saved-path'));}
 const plan=JSON.parse(task.plan),outputs=JSON.parse(task.outputs),choices=agentChoices(task);
 if(choices)target.append(choices);else{const team=node('div',undefined,'team');for(const s of plan)team.append(node('span',s.name,'agent-chip'));target.append(team);}
 const learning=JSON.parse(task.learning||'{}');if(learning.assessment)target.append(badge(learning.assessment.status==='retained'?'Retained · provisional':'Learning needs review'),node('p','Source checks + same-model assessment. Model weights have not changed.','muted'));
 const reused=JSON.parse(task.reused_memory||'[]');if(reused.length)target.append(node('p',`Reused ${reused.length} saved knowledge entry / entries. See Activity log for references.`,'muted'));
 if(task.result)target.append(richText(task.result));else target.append(node('p',task.error||`${outputs.length} of ${plan.length} specialist steps completed.`,'muted'));
 for(const output of outputs){const detail=node('details');detail.append(node('summary',output.name),node('div',output.output,'prose'));target.append(detail);}
 if(task.status==='completed'){const rating=node('div',undefined,'rating');rating.append(action(task.rating===1?'✓ Marked useful':'Useful',()=>api('rate',{id:task.id,rating:1})),action(task.rating===-1?'✓ Needs improvement':'Needs improvement',()=>api('rate',{id:task.id,rating:-1})));target.append(rating);}
}
function draw(){const ctl=state.control;$('mode').className='badge '+ctl.mode;$('mode').textContent=learningActive()?(ctl.mode==='paused'?'Learning paused':'Learning'):ctl.mode;$('activity').textContent=state.activity;$('model').textContent=state.model;$('cpu').textContent=(state.metrics.cpu_percent??'—')+'%';$('ram').textContent=state.metrics.ram_used_gb?`${state.metrics.ram_used_gb} / ${state.metrics.ram_total_gb} GB`:'—';const gpu=state.metrics.gpu;$('gpu').textContent=gpu?`${gpu.memory_used_mb} / ${gpu.memory_total_mb} MB`:'Unavailable';$('gpu-detail').textContent=gpu?`${gpu.utilization}% utilization · ${gpu.temperature}°C`:'NVIDIA telemetry unavailable';$('task-count').textContent=state.tasks.length+' tasks';
fill('tasks',state.tasks.map(t=>{const item=node('button',undefined,'task'+(t.id===selected?' selected':''));const top=node('div',undefined,'task-top');top.append(taskBadge(t),node('small',date(t.created)));item.append(top,node('p',t.goal.slice(0,180)));item.onclick=()=>{selected=t.id;draw();};return item;}),'Your first task starts here.');drawDetail();
drawAgents();drawLearning();
fill('memories',state.memories.map(m=>{const el=node('div',undefined,'card');const head=node('div',undefined,'memory-head');head.append(badge(m.status==='retained'?'Retained · provisional':m.status==='reference'?'Source-linked · provisional':m.status),node('small',date(m.created),'muted'));el.append(head);const content=node('details');content.append(node('summary',m.content.slice(0,150)+'…'),node('div',m.content,'prose'));el.append(content);for(const s of JSON.parse(m.sources)){let url;try{url=new URL(s.url);}catch{continue;}if(url.protocol!=='https:')continue;const a=node('a',s.url,'source');a.href=s.url;a.target='_blank';a.rel='noopener noreferrer';el.append(a);}const buttons=node('div',undefined,'memory-actions');buttons.append(action('Mark owner-approved',()=>api('memory',{id:m.id,status:'approved'})),action('Reject',()=>api('memory',{id:m.id,status:'rejected'})));el.append(buttons);return el;}),'Completed tasks become reviewable memory entries.');
fill('skills',state.skills.map(s=>{const el=node('div',undefined,'card');el.append(node('h3',`${s.name} · v${s.version}`),badge(s.status),node('p',s.instructions,'prose'));return el;}));
$('idle-enabled').checked=state.settings?.idle_enabled==='true';$('warehouse-stats').textContent=`${state.warehouse?.documents||0} shared documents · ${Math.round((state.warehouse?.bytes||0)/1024)} KB of source text`;
fill('events',state.events.map(e=>{const el=node('div',undefined,'event');el.append(node('time',new Date(e.time).toLocaleTimeString()),node('strong',e.kind),node('p',e.message));return el;}));}
async function refresh(){if(busy)return;busy=true;try{state=await api('state');if(!activeChat&&!newChatMode&&state.chats?.length)activeChat=state.chats[0].id;const requestedChat=activeChat;const chatData=requestedChat?await api('chat/'+requestedChat):{messages:[]};if(activeChat===requestedChat)chatMessages=chatData.messages||[];if(!connected)error('');connection(true);if(!selected&&state.tasks.length)selected=state.tasks[0].id;draw();drawChat();}catch(e){connection(false);error(e.message);}finally{busy=false;}}
for(const button of document.querySelectorAll('.nav'))button.onclick=()=>{document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b===button));document.querySelectorAll('.tab').forEach(t=>t.hidden=t.id!=='tab-'+button.dataset.tab);};
for(const [id,mode] of [['resume','ready'],['pause','paused'],['stop','stopped'],['lock','locked']])$(id).onclick=async()=>{const b=$(id);b.disabled=true;try{error('');$('activity').textContent=mode==='ready'?'Loading the local model…':'Applying control…';await api('control',{mode});await refresh();}catch(e){error(e.message);await refresh();}finally{b.disabled=!connected;}};
$('task-form').onsubmit=async e=>{e.preventDefault();if(learningActive()){error('Exit Learning Mode before starting a task.');return;}const button=e.target.querySelector('button');button.disabled=true;try{error('');const result=await api('tasks',{goal:$('goal').value});selected=result.id;activeChat=result.chat_id;newChatMode=false;localStorage.setItem('hive-chat',activeChat);chatSignature='';showChat();$('goal').value='';await refresh();}catch(e){error(e.message);}finally{applyWorkAvailability();}};
$('skill-form').onsubmit=async e=>{e.preventDefault();try{await api('skills',{name:$('skill-name').value,instructions:$('skill-instructions').value});e.target.reset();await refresh();}catch(e){error(e.message);}};
$('export').onclick=async()=>{try{const result=await api('export',{});$('export-result').textContent=`Exported ${result.count} reviewed examples to ${result.path}`;}catch(e){error(e.message);}};
window.addEventListener('storage',event=>{if(event.key==='hive-token'&&event.newValue){token=event.newValue;sessionStorage.setItem('hive-token',token);refresh();}});
connection(false);refresh();setInterval(refresh,2500);

function showChat(){document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.dataset.tab==='chat'));document.querySelectorAll('.tab').forEach(t=>t.hidden=t.id!=='tab-chat');}
function richText(text){
 const box=node('div',undefined,'message-text');let fenced=false,code=[];
 function inline(parent,line){const tokens=line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);for(const token of tokens){if(token.startsWith('**')&&token.endsWith('**'))parent.append(node('strong',token.slice(2,-2)));else if(token.startsWith('`')&&token.endsWith('`'))parent.append(node('code',token.slice(1,-1)));else parent.append(node('span',token));}}
 for(const line of text.split('\n')){if(line.trim().startsWith('```')){if(fenced){const pre=node('pre');pre.append(node('code',code.join('\n')));box.append(pre);code=[];}fenced=!fenced;continue;}if(fenced){code.push(line);continue;}const row=node(/^#{1,4} /.test(line)?'h3':'div');inline(row,line.replace(/^#{1,4} /,''));if(!line)row.append(node('br'));box.append(row);}
 if(code.length){const pre=node('pre');pre.append(node('code',code.join('\n')));box.append(pre);}return box;
}
function drawChat(){
 fill('chat-list',(state.chats||[]).map(c=>{const b=node('button',c.title,c.id===activeChat?'selected':'');b.onclick=()=>{activeChat=c.id;newChatMode=false;localStorage.setItem('hive-chat',c.id);chatSignature='';showChat();refresh();};return b;}),'');
 const tasks=state.tasks.filter(t=>t.chat_id===activeChat),pending=tasks.find(t=>['queued','running'].includes(t.status));
 applyWorkAvailability();$('chat-status').textContent=learningActive()?'Learning Mode is on. Your draft and unfinished tasks are kept; exit learning to chat.':pending?(pending.status==='queued'?'Message queued. ': '')+state.activity:state.control.mode==='ready'?'Ready':`HIVE is ${state.control.mode}. Press Resume to chat.`;
 const pane=$('chat-messages');const atBottom=!chatSignature||pane.scrollHeight-pane.clientHeight-pane.scrollTop<90;
 const signature=JSON.stringify([activeChat,learningActive(),chatMessages,tasks.map(t=>[t.id,t.status,t.route,t.artifact,t.plan,t.outputs,t.strategy])]);if(signature===chatSignature)return;chatSignature=signature;
 const messages=chatMessages.map(m=>{const el=node('div',undefined,'message '+m.role);el.append(node('div',m.role==='user'?'You':'HIVE','message-label'),m.role==='assistant'?richText(m.content):node('div',m.content,'message-text'));const task=tasks.find(t=>t.id===m.task_id);
 if(m.role==='assistant'&&task?.status==='failed')el.append(normalAction('Retry saved work',()=>api('retry',{id:task.id})));
 if(m.role==='assistant'&&task?.strategy){const approach=JSON.parse(task.strategy||'{}');if(approach.mode){const detail=node('details');detail.append(node('summary','How HIVE approached this'),node('p',approach.reason));if(approach.mode==='answer')detail.append(node('p','Answered directly; no specialist agent was needed.'));else{detail.append(node('p','Goal check: '+approach.success_criteria));const choices=agentChoices(task);if(choices)detail.append(choices);else for(const step of approach.steps||[])detail.append(node('p',step.name+' — '+step.instructions));}el.append(detail);}}
 if(m.role==='assistant'&&task?.artifact)el.append(artifactTools(task));
 if(m.role==='user'&&task&&task.status==='cancelled')el.append(node('small','Cancelled','muted'));return el;});
 if(pending){const choices=agentChoices(pending);if(choices){const progress=node('div',undefined,'message assistant pending-work');progress.append(node('div',learningActive()?'Saved work · paused':'HIVE · Working team','message-label'),choices);messages.push(progress);}}
 fill('chat-messages',messages,'What would you like to make, learn, or solve today?');if(atBottom)pane.scrollTop=pane.scrollHeight;
}
$('new-chat').onclick=()=>{if(learningActive()){error('Exit Learning Mode before starting a new chat.');return;}activeChat=null;newChatMode=true;chatMessages=[];chatSignature='';localStorage.setItem('hive-chat','');showChat();if(state)drawChat();$('chat-input').focus();};
$('chat-form').onsubmit=async e=>{e.preventDefault();if(learningActive()){error('Exit Learning Mode before sending a message. Your draft is kept.');return;}const button=e.target.querySelector('button');button.disabled=true;try{error('');const message=$('chat-input').value.trim();if(!message)return;const result=await api('chat',{chat_id:activeChat,message});activeChat=result.chat_id;newChatMode=false;localStorage.setItem('hive-chat',activeChat);$('chat-input').value='';chatSignature='';await refresh();}catch(e){error(e.message);}finally{applyWorkAvailability();}};
$('chat-input').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('chat-form').requestSubmit();}};
$('idle-enabled').onchange=async()=>{try{await api('idle',{enabled:$('idle-enabled').checked});await refresh();}catch(e){error(e.message);await refresh();}};
$('show-archived-agents').onchange=()=>{showArchivedAgents=$('show-archived-agents').checked;if(state)drawAgents();};
function presence(){if(!connected||Date.now()-lastPresence<15000)return;lastPresence=Date.now();api('presence',{}).catch(()=>{});}
window.addEventListener('keydown',presence);window.addEventListener('pointerdown',presence);

$('artifact-close').onclick=()=>$('artifact-dialog').close();
$('artifact-dialog').onclose=()=>{$('artifact-frame').src='about:blank';};
if(typeof window!=='undefined' && window.addEventListener){
 let busyFeed=false;
 window.addEventListener('message',async e=>{
  const f=$('artifact-frame'),d=$('artifact-dialog'),p=e.ports?.[0];
  if(!d?.open||!f||e.source!==f.contentWindow||e.origin!=='null'||!p||e.data?.type!=='hive-public-feed')return;
  const name=e.data.name;
  if(busyFeed||typeof name!=='string'||!/^[a-z0-9_-]{1,48}$/.test(name)){p.postMessage({error:'Invalid or busy feed'});p.close();return}
  busyFeed=true;
  try{const result=await api('public-feed',{name});if(d.open)p.postMessage(result)}
  catch(err){p.postMessage({error:'Feed unavailable. Check HIVE mode and internet settings.'})}
  finally{busyFeed=false;p.close()}
 });
 const keys=['research','learning','preview'];
 const showPolicy=data=>{
   const list=$('feed-list');list.replaceChildren();
   for(const name of data.names||[]){const o=document.createElement('option');o.value=name;o.textContent=name;list.appendChild(o)}
   $("feed-names").textContent="Available feeds: "+(data.names||[]).join(", ");for(const k of keys){const box=$('net-'+k);box.checked=!!data[k];box.disabled=false}};
 if($('net-research')){
  $('test-feed').onclick=async function(){
   this.disabled=true;const out=$('feed-status');out.textContent='Checking public data...';
   try{const r=await api('public-feed',{name:$('feed-list').value});
    out.textContent=r.name+' received '+new Date(r.receivedAt).toLocaleString()+(Array.isArray(r.data?.rows)?' | '+r.data.rows.length+' rows':' | JSON received');
   }catch(e){out.textContent=e.message}
   finally{this.disabled=false}
  };
  $('add-feed').onclick=async function(){
    this.disabled=true;
    try{
     const name=$('feed-name').value.trim(),url=$('feed-url').value.trim();
     const result=await api('register-feed',{name,url});showPolicy(result);
     $('feed-result').textContent='Registered '+name+'. Availability checked on first use.';
     $('feed-url').value='';$('feed-name').value='';
    }catch(e){$('feed-result').textContent=e.message}
    finally{this.disabled=false}
  };
  api('internet').then(showPolicy).catch(()=>{});
  for(const k of keys)$('net-'+k).onchange=async function(){
    this.disabled=true;
    try{showPolicy(await api('internet',{key:k,value:this.checked}))}
    catch(e){this.checked=!this.checked;error(e.message)}
    finally{this.disabled=false}
  };
 }
}


$('learning-toggle').onclick=toggleLearning;
$('learning-start').onclick=toggleLearning;
$('learning-view').onclick=()=>{showLearning();$('learning-report-title').scrollIntoView?.({block:'start'});};
