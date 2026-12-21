import copy
import json
import unittest
from hive.learning import assess, is_learning

def example():
    sources=[{'url':'https://docs.python.org/example','text':'An agent combines a model with instructions and tools. Tool failures must be handled explicitly.'}]
    lesson={'topic':'Agent design','concepts':[
        {'name':'Agent','explanation':'An agent selects tools to work toward a goal.','example':'A research agent reads documentation.','limitation':'Its tool choices can be mistaken.','source_url':sources[0]['url'],'quote':'An agent combines a model with instructions and tools.'},
        {'name':'Recovery','explanation':'Failed calls need bounded retries and an exit path.','example':'A failed download returns an explicit error.','limitation':'Retries cannot fix every outage.','source_url':sources[0]['url'],'quote':'Tool failures must be handled explicitly.'}],
        'procedure':['Define goal','Choose tools','Run a bounded loop','Check results'],
        'questions':[{'question':'Why tools?','expected_answer':'To act'},{'question':'Why limits?','expected_answer':'To stop runaway work'}], 'exercise':'Design an agent when a source is unavailable.'}
    answers={'answers':['Tools let it act.','Limits prevent runaway work.'],'application':'Use a bounded research loop. If the source fails twice, stop and report missing evidence. Check that the result includes a cited source before accepting it.'}
    answers.update(failure_handling='Retry a failed fetch twice, then stop and report missing evidence.',verification='Accept only a result with a quotation actually present in the fetched documentation.',hive_adaptation='Use the existing bounded fetch tool; a dynamic retry loop remains a proposed extension.')
    review={'answers_correct':[True,True],'application_pass':True,'grounded_and_relevant':True,'distinguishes_proposal_from_existing_features':True,'feedback':'Meets these checks.','gaps':[]}
    return lesson,answers,review,sources

class LearningTests(unittest.TestCase):
    def test_restart_resumes_after_saved_practice_without_refetching(self):
        from hive.learning import execute_learning
        lesson,answers,review,sources=example()
        sources[0]['retrieved']='test'
        class Engine:
            def __init__(self): self.calls=[]
            def generate(self,*args,**kwargs): return json.dumps(review)
            def action(self,kind,payload,epoch):
                self.calls.append((kind,payload))
                if kind not in ('checkpoint','finish'): raise AssertionError('Saved work was repeated')
                return {'ok':True}
        plan=[{'agent_id':str(i),'name':str(i),'role':'learning'} for i in range(3)]
        outputs=[{'agent_id':str(i),'name':str(i),'output':json.dumps(value)} for i,value in enumerate((lesson,answers))]
        task={'id':'test','epoch':2,'goal':'Learn agents','plan':json.dumps(plan),'outputs':json.dumps(outputs),'sources':json.dumps(sources)}
        engine=Engine();execute_learning(engine,task,[])
        self.assertEqual([c[0] for c in engine.calls],['checkpoint','finish'])
        self.assertEqual(engine.calls[-1][1]['learning']['assessment']['status'],'retained')

    def test_source_grounding_and_failure_gates(self):
        data=example()
        self.assertEqual(assess(*data)['status'],'retained')
        for field,value in [('quote','A fabricated quote that was never fetched.'),('source_url','https://invented.example/')]:
            changed=copy.deepcopy(data); changed[0]['concepts'][0][field]=value
            self.assertEqual(assess(*changed)['status'],'needs_review')
        for field,value in [('answers_correct',[True,False]),('application_pass',False),('grounded_and_relevant',False),('distinguishes_proposal_from_existing_features',False),('gaps',['Unsupported claim'])]:
            changed=copy.deepcopy(data); changed[2][field]=value
            self.assertFalse(assess(*changed)['checks_passed'])
    def test_repetition_cannot_pass(self):
        data=example();data[0]['concepts'][1]['explanation']=data[0]['concepts'][0]['explanation']
        self.assertFalse(assess(*data)['checks_passed'])
        from hive.learning import AGENT_SOURCES
        data=example();data[3][0]['url']=AGENT_SOURCES[0]
        for c in data[0]['concepts']: c['source_url']=AGENT_SOURCES[0]
        data[0]['concepts'][0]['explanation']='HIVE uses the external SDK Runner for all of its agent execution.'
        self.assertFalse(assess(*data)['checks_passed'])
    def test_learning_routing(self):
        self.assertTrue(is_learning('go online and learn about agent creation'))
        self.assertFalse(is_learning('Explain a queue'))

if __name__=='__main__': unittest.main()
