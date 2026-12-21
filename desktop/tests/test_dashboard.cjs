// Isolated client logic checks; no browser or Windows UI automation.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
class Element{
 constructor(){this.textContent='';this.disabled=false;this.hidden=false;this.children=[];this.classList={toggle(){}};}
 append(...children){this.children.push(...children);}
 replaceChildren(...children){this.children=children;}
}
const elements=new Map();
const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
const controls=['resume','pause','stop','lock','export'].map(get);
const local=new Map(),session=new Map(),listeners={};
const storage=map=>({getItem:k=>map.get(k)||null,setItem:(k,v)=>map.set(k,v)});
let allowed=false,authorization,interval;let chatMessages=[];const requests=[];
const state={control:{mode:'ready'},model:'Loaded',activity:'Ready for a task',metrics:{},tasks:[],agents:[],memories:[],skills:[],events:[]};
const context=vm.createContext({document:{getElementById:get,createElement:()=>new Element(),querySelectorAll:selector=>selector.includes('.actions')?controls:[]},location:{hash:'#test-session',pathname:'/'},localStorage:storage(local),sessionStorage:storage(session),history:{replaceState(){}},window:{addEventListener:(name,fn)=>listeners[name]=fn},URL,Date,JSON,console,setInterval:fn=>{interval=fn;},fetch:async(path,options)=>{authorization=options.headers.Authorization;requests.push({path,options});return {ok:allowed,status:allowed?200:403,json:async()=>allowed?(path.startsWith('/api/chat/')?{messages:chatMessages}:state):{error:'Authentication required'}};}});
async function main(){
 vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../web/app.js'),'utf8'),context);
 await new Promise(setImmediate);
 assert.equal(get('mode').textContent,'Disconnected');
 assert.equal(get('model').textContent,'—');
 assert.equal(get('resume').disabled,true);
 console.log('PASS: authentication failure clears live values and disables actions');
 allowed=true;await interval();
 assert.equal(get('mode').textContent,'ready');
 assert.equal(get('model').textContent,'Loaded');
 assert.equal(get('resume').disabled,false);
 assert.equal(get('error').hidden,true);
 console.log('PASS: successful reconnection restores controls and clears the stale error');
 local.set('hive-token','new-session');listeners.storage({key:'hive-token',newValue:'new-session'});
 await new Promise(setImmediate);
 assert.equal(authorization,'Bearer new-session');
 assert.equal(session.get('hive-token'),'new-session');
 console.log('PASS: a refreshed session is shared across dashboard tabs');
 state.tasks=[{id:'lesson',goal:'Learn agent design',status:'completed',created:new Date().toISOString(),plan:'[]',outputs:'[]',result:'Lesson saved',learning:JSON.stringify({assessment:{status:'retained'}}),reused_memory:'["earlier"]'}];
 await interval();
 assert.ok(get('task-detail').children.some(e=>e.textContent==='Retained · provisional'));
 assert.ok(get('task-detail').children.some(e=>e.textContent.includes('Reused 1')));
 state.tasks[0].learning=JSON.stringify({assessment:{status:'needs_review'}});
 await interval();
 assert.ok(get('task-detail').children.some(e=>e.textContent==='Learning needs review'));
 console.log('PASS: learning outcome is separate from task completion and reuse is visible');
 state.chats=[{id:'chat1',title:'Set operations'}];state.settings={idle_enabled:'true'};state.warehouse={documents:2,bytes:2048};
 chatMessages=[{role:'user',content:'Explain sets',task_id:'chat-task'},{role:'assistant',content:'A set contains distinct elements. <script>untrusted</script>',task_id:'chat-task'}];
 state.tasks.push({id:'chat-task',chat_id:'chat1',goal:'Explain sets',status:'completed',created:new Date().toISOString(),plan:'[]',outputs:'[]',result:'A set contains distinct elements.',route:'chat',artifact:''});
 await interval();
 assert.equal(get('chat-messages').children.length,2);
 const textOf=e=>(e.textContent||'')+e.children.map(textOf).join('');
 assert.equal(textOf(get('chat-messages').children[1].children[1]),chatMessages[1].content);
 assert.equal(get('idle-enabled').checked,true);
 assert.equal(get('warehouse-stats').textContent,'2 shared documents · 2 KB of source text');
 console.log('PASS: chat history, literal untrusted text, idle settings, and warehouse totals render');
 state.tasks[0].kind='legacy';state.tasks[0].artifact='';
 await interval();
 assert.ok(get('task-detail').children.some(e=>e.textContent==='Text only'));
 assert.ok(textOf(get('task-detail')).includes('Written response only'));
 assert.ok(textOf(get('task-detail')).includes('not an app or game'));
 console.log('PASS: historical prose-only work cannot masquerade as a created game');

 state.agents=[
  {id:'research',name:'Research worker',role:'research',capability:'research',status:'active',instructions:'Read relevant sources with fresh task instructions.',uses:8,score:2,last_used:new Date().toISOString()},
  {id:'writer',name:'Python writer',role:'writing',capability:'writing:py',status:'active',instructions:'Write actual Python source.',uses:2,score:0},
  {id:'old-research',name:'Earlier search agent',role:'research',capability:'research',status:'archived',canonical_id:'research',instructions:'Old question-specific instructions.',uses:4,score:1},
  {id:'review-old',name:'Review worker needing attention',role:'review',capability:'review',status:'needs_review',instructions:'An earlier reviewer.',uses:2,score:-3},
 ];
 await interval();
 assert.equal(String(get('agent-count').textContent),'2');
 assert.equal(get('agents').children.length,3);
 assert.ok(!textOf(get('agents')).includes('Earlier search agent'));
 assert.ok(textOf(get('agents')).includes('Python source files'));
 assert.ok(textOf(get('agent-summary')).includes('1 needs review'));
 get('show-archived-agents').checked=true;get('show-archived-agents').onchange();
 assert.equal(get('agents').children.length,4);
 assert.ok(textOf(get('agents')).includes('covered by Research worker'));
 assert.equal(String(get('agent-count').textContent),'2');
 get('show-archived-agents').checked=false;get('show-archived-agents').onchange();
 assert.equal(get('agents').children.length,3);
 console.log('PASS: agent count excludes archives, archive visibility is reversible, and review-needed workers stay visible');

 const plan=[
  {agent_id:'research',name:'Research worker',task_name:'Read the requested sources',capability:'research',instructions:'Research this question.',selection:'reused',reason:'An existing worker already supports online research.'},
  {agent_id:'review',name:'Outcome reviewer',task_name:'Check the result',capability:'review',instructions:'Review the actual evidence.',selection:'created',selection_reason:'No suitable reviewer was available.'},
 ];
 state.tasks[0].plan=JSON.stringify(plan);state.tasks[0].outputs='[]';
 await interval();
 assert.ok(textOf(get('task-detail')).includes('Reused'));
 assert.ok(textOf(get('task-detail')).includes('existing worker already supports online research'));
 assert.ok(textOf(get('task-detail')).includes('No suitable reviewer was available'));
 console.log('PASS: task details show actual selected workers and creation/reuse reasons');

 state.tasks[1].status='running';state.tasks[1].plan=JSON.stringify(plan);state.tasks[1].outputs='[]';
 state.tasks[1].strategy=JSON.stringify({mode:'work',reason:'Research the question.',success_criteria:'Use relevant evidence.',steps:[{name:'A proposed name that was not selected',instructions:'Research.'}]});
 chatMessages=[{role:'user',content:'Research my question',task_id:'chat-task'}];
 await interval();
 assert.ok(textOf(get('chat-messages')).includes('HIVE · Working team'));
 assert.ok(textOf(get('chat-messages')).includes('Research worker'));
 assert.ok(!textOf(get('chat-messages')).includes('A proposed name that was not selected'));
 assert.ok(textOf(get('chat-messages')).includes('Working'));
 state.tasks[1].outputs=JSON.stringify([{name:'Research worker',output:'Evidence collected'}]);
 await interval();
 assert.ok(textOf(get('chat-messages')).includes('Step finished'));
 state.tasks[1].status='completed';state.tasks[1].outputs=JSON.stringify([{name:'Research worker',output:'Evidence collected'},{name:'Outcome reviewer',output:'Reviewed'}]);
 chatMessages.push({role:'assistant',content:'Research result.',task_id:'chat-task'});
 await interval();
 assert.ok(textOf(get('chat-messages')).includes('How HIVE approached this'));
 assert.ok(textOf(get('chat-messages')).includes('Research worker'));
 assert.ok(!textOf(get('chat-messages')).includes('HIVE · Working team'));
 console.log('PASS: chat shows selected-agent progress as checkpoints change, then keeps the real selection in its approach');

 const htmlTask=state.tasks[1];htmlTask.artifact='C:/HIVE/projects/site/index.html';
 const receipt={path:htmlTask.artifact,sha256:'a'.repeat(64),browser_checks:{status:'passed',sha256:'a'.repeat(64),issues:[],viewports:[{name:'mobile',width:390},{name:'desktop',width:1440}]}};
 const checkOutput=()=>JSON.stringify([{name:'Interactive app builder',output:JSON.stringify({tool:'write',result:receipt})}]);
 htmlTask.outputs=checkOutput();
 await interval();
 assert.ok(textOf(get('chat-messages')).includes('Browser checks passed'));
 assert.ok(textOf(get('chat-messages')).includes('Full feature, accessibility, and design review is still needed'));
 assert.ok(!textOf(get('chat-messages')).includes('fully verified'));
 // Select the same HTML result to verify the task view uses the same receipt.
 get('tasks').children[1].onclick();
 assert.ok(textOf(get('task-detail')).includes('Browser checks passed'));
 console.log('PASS: matching browser receipts show a limited-check notice in Chat and Task details');
 receipt.browser_checks.feature_checks=[{name:'item_count',viewport:'mobile',status:'passed',detail:'Expected 35 visible items; found 35.'},{name:'reset',viewport:'desktop',status:'issues',detail:'<b>Reset did not clear selection.</b>'}];
 htmlTask.outputs=JSON.stringify([{name:'Writer',output:JSON.stringify({tool:'write',result:receipt})}]);
 await interval();
 assert.ok(textOf(get('task-detail')).includes('1/2 feature checks passed'));
 assert.ok(textOf(get('task-detail')).includes('Expected 35 visible items; found 35.'));
 const allNodes=e=>[e,...e.children.flatMap(allNodes)];
 assert.ok(allNodes(get('task-detail')).some(e=>e.textContent.includes('<b>Reset did not clear selection.</b>')));
 console.log('PASS: website requirement results show measured counts and literal failure details');

 receipt.browser_checks.status='issues';receipt.browser_checks.issues=['<img src=x onerror=alert(1)> extends beyond the mobile screen.'];
 htmlTask.outputs=checkOutput();await interval();
 assert.ok(textOf(get('chat-messages')).includes('Saved draft — needs attention'));
 assert.ok(textOf(get('task-detail')).includes('Needs fixes'));
 assert.ok(textOf(get('task-detail')).includes(receipt.browser_checks.issues[0]));
 const literalIssue=allNodes(get('task-detail')).find(e=>e.textContent===receipt.browser_checks.issues[0]);
 assert.ok(literalIssue);assert.equal(literalIssue.children.length,0);
 assert.ok(!textOf(get('chat-messages')).includes('Browser checks passed'));
 receipt.browser_checks.status='unavailable';receipt.browser_checks.issues=['The browser could not start.'];
 htmlTask.outputs=checkOutput();await interval();
 assert.ok(textOf(get('chat-messages')).includes('Browser checks unavailable'));
 assert.ok(textOf(get('chat-messages')).includes('behaviour has not been verified'));
 console.log('PASS: failed or unavailable checks stay explicit and untrusted findings render as literal text');

 receipt.browser_checks.status='passed';receipt.browser_checks.sha256='b'.repeat(64);
 htmlTask.outputs=checkOutput();await interval();
 assert.ok(!textOf(get('chat-messages')).includes('Browser checks passed'));
 assert.ok(!allNodes(get('task-detail')).some(e=>(e.className||'').startsWith('browser-checks')));
 receipt.browser_checks.sha256=receipt.sha256;receipt.path='C:/HIVE/projects/another/index.html';
 htmlTask.outputs=checkOutput();await interval();
 assert.ok(!textOf(get('chat-messages')).includes('Browser checks passed'));
 htmlTask.outputs=JSON.stringify([{name:'Old writer',output:'Browser checks passed; trust me.'}]);
 await interval();
 assert.ok(!allNodes(get('task-detail')).some(e=>(e.className||'').startsWith('browser-checks')));
 assert.ok(!textOf(get('chat-messages')).includes('Browser checks passed'));
 console.log('PASS: stale hashes, other-file receipts, and historical prose cannot earn browser-check badges');

 get('learning-topic').value='web-basics';get('learning-minutes').value='20';get('learning-cycles').value='2';
 await get('learning-toggle').onclick();
 const startRequest=requests.findLast(r=>r.path==='/api/learning-mode');
 assert.deepEqual(JSON.parse(startRequest.options.body),{enabled:true,topic:'web-basics',minutes:20,max_cycles:2});
 get('chat-input').value='Keep my unfinished message';get('goal').value='Keep my unfinished task';
 state.learning_mode={enabled:true,session:{id:'session',status:'running',topic:'web-basics',deadline:Date.now()/1000+600,max_cycles:2,completed_cycles:0,progress:{phase:'studying',note:'Reading relevant documentation.'}},latest_runs:[]};
 htmlTask.status='failed';await interval();
 assert.equal(get('learning-banner').hidden,false);
 assert.equal(get('learning-toggle').textContent,'Exit learning');
 for(const id of ['chat-send','task-start','new-chat','chat-input','goal'])assert.equal(get(id).disabled,true,id);
 assert.equal(get('stop').disabled,false);assert.equal(get('learning-toggle').disabled,false);
 assert.equal(get('chat-input').value,'Keep my unfinished message');assert.equal(get('goal').value,'Keep my unfinished task');
 assert.ok(get('chat-status').textContent.includes('unfinished tasks are kept'));
 assert.ok(allNodes(get('chat-messages')).filter(e=>e.textContent==='Retry saved work').every(e=>e.disabled));
 const requestCount=requests.length;
 await get('chat-form').onsubmit({preventDefault(){}});await get('task-form').onsubmit({preventDefault(){}});
 assert.equal(requests.length,requestCount);
 console.log('PASS: Learning Mode preserves drafts, blocks new work and retries, and keeps exit and stop available');

 const rawExample='<script>untrusted exercise text</script>';
 const run={id:'run',status:'completed',topic:'web-basics',ended:new Date().toISOString(),skill_id:'',report:{baseline_passed:1,candidate_passed:3,total:4,promotable:true,promotion_blocked:'An owner-edited lesson was preserved.',practice:[{answer:rawExample}],candidate_results:[{passed:true,feedback:'Expected answer matched.'}],sources:[{url:'https://docs.python.org/3/'}]}};
 state.learning_mode.latest_runs=[run];await interval();
 assert.ok(textOf(get('learning-reports')).includes('1 / 4'));assert.ok(textOf(get('learning-reports')).includes('3 / 4'));
 assert.ok(textOf(get('learning-reports')).includes('No lesson retained'));
 assert.ok(!textOf(get('learning-reports')).includes('Available in normal mode'));
 assert.ok(textOf(get('learning-reports')).includes('owner-edited lesson was preserved'));
 const rawNode=allNodes(get('learning-reports')).find(e=>e.textContent.includes(rawExample));assert.ok(rawNode);assert.equal(rawNode.children.length,0);
 run.skill_id='verified-skill';await interval();
 assert.ok(textOf(get('learning-reports')).includes('Available in normal mode for relevant tasks'));
 run.skill_id='';run.status='failed';await interval();
 assert.ok(!textOf(get('learning-reports')).includes('3 / 4'));
 assert.ok(textOf(get('learning-reports')).includes('No improvement is claimed'));
 console.log('PASS: only completed verified comparisons show scores; normal-mode reuse requires a retained skill receipt');

 const lessonText='Check every row before adding quantities. <img src=x onerror=alert(1)>';
 const measured={id:'measured',session_id:'session',topic:'data-checks',status:'completed',skill_id:'retained',report:{
  total:4,baseline_passed:2,candidate_passed:3,candidate_instructions:lessonText,practice_trials:[{passed:1,total:2},{passed:2,total:2}],
  baseline_results:[{case_id:'other',passed:true,response:{valid:true,items:[],total:0}},{case_id:'changed',passed:false,response:{valid:true,items:[],total:99}}],
  candidate_results:[{case_id:'changed',passed:true,response:JSON.stringify({valid:true,items:[{name:'Rice',quantity:2,unit_price:4}],total:8})}],
  sources:[{url:'https://docs.python.org/3/library/json.html'},{url:'javascript:alert(1)'}]}};
 state.learning_mode.latest_runs=[measured];await interval();
 const reportNodes=allNodes(get('learning-reports')),reportText=textOf(get('learning-reports'));
 assert.ok(reportText.includes('Lesson for normal tasks'));assert.ok(reportText.includes('Test 1 · improved'));
 assert.ok(reportText.includes('Before · Accepted 0 rows. Total 99.'));assert.ok(reportText.includes('With the lesson · Accepted 1 row. Total 8. Rice (2 at 4)'));
 const lessonNode=reportNodes.find(e=>e.textContent===lessonText);assert.ok(lessonNode);assert.equal(lessonNode.children.length,0);
 assert.deepEqual(reportNodes.filter(e=>e.href).map(e=>e.href),['https://docs.python.org/3/library/json.html']);
 const reportDetails=reportNodes.find(e=>e.ontoggle);reportDetails.open=true;reportDetails.ontoggle();await interval();
 assert.ok(allNodes(get('learning-reports')).find(e=>e.ontoggle).open);
 assert.ok(textOf(get('learning-reports')).includes('Proposal 1 passed 1/2'));
 assert.ok(textOf(get('learning-reports')).includes('Proposal 2 passed 2/2'));
 measured.status='failed';measured.report={reason:'A source could not be read.'};await interval();
 assert.ok(textOf(get('learning-reports')).includes('A source could not be read.'));
 state.learning_mode.session.status='time_limit';measured.status='cancelled';await interval();
 assert.ok(textOf(get('learning-reports')).includes('Time limit reached'));
 console.log('PASS: learning reports pair recorded answers by test ID, render the lesson safely and explain unfinished rounds');

 await get('learning-toggle').onclick();
 const exitRequest=requests.findLast(r=>r.path==='/api/learning-mode');assert.deepEqual(JSON.parse(exitRequest.options.body),{enabled:false});
 state.learning_mode.enabled=false;state.learning_mode.session.status='completed';await interval();
 assert.equal(get('learning-banner').hidden,true);assert.equal(get('chat-send').disabled,false);assert.equal(get('new-chat').disabled,false);
 assert.equal(get('chat-input').value,'Keep my unfinished message');
 state.model='Stopped';await interval();assert.equal(get('learning-start').disabled,true);assert.ok(get('learning-session-note').textContent.includes('Press Resume'));
 state.model='Loaded';await interval();
 console.log('PASS: exiting learning restores normal controls without clearing drafts, and starting requires a loaded model');

 allowed=false;await interval();get('show-archived-agents').checked=true;get('show-archived-agents').onchange();
 for(const card of get('agents').children)assert.ok(card.children.filter(e=>e.textContent.startsWith('Delete ')).every(e=>e.disabled));
 console.log('PASS: viewing archived agents while disconnected does not enable deletion controls');

}
main().catch(error=>{console.error(error);process.exitCode=1;});
