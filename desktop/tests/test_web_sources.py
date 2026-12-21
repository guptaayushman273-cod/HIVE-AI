import json
import unittest
from unittest.mock import Mock

import test_features as fixtures
from test_guardian import operate, rows
from hive.brain import CATALOG, WEB_SOURCE, WEB_SOURCES, category, collect, execute, route_hint, web_sources
from hive.engine import Engine


class WebSourceTests(unittest.TestCase):
    setUp=fixtures.FeatureTests.setUp
    chat=fixtures.FeatureTests.chat

    def test_specific_web_gaps_choose_primary_relevant_documents(self):
        cases={
            'Research responsive CSS layouts for mobile screens':['responsive'],
            'Research CSS grids and flexbox':['grid','flexbox'],
            'Read about accessible HTML forms and input validation':['forms','accessibility'],
            'Research JavaScript event handlers for interactive buttons':['events','dom'],
            'Research DOM scripting':['dom'],
            'Learn website typography and readable fonts':['typography'],
            'Research CSS selectors':['css'],
        }
        for query,expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(web_sources(query),[WEB_SOURCES[key] for key in expected])
                self.assertEqual(category(query),'web development')
        broad=web_sources('web development')
        self.assertEqual(broad,[WEB_SOURCE,WEB_SOURCES['css']])
        self.assertEqual(len(web_sources('Website forms accessibility responsive CSS grid JavaScript events')),2)

    def test_nonweb_subjects_keep_existing_categories(self):
        for query,expected in [('Reuse research agents','AI agents'),('Set operations','sets and mathematics'),('Python classes','Python'),('Latest technology news','technology news')]:
            self.assertEqual(category(query),expected)
            self.assertEqual(web_sources(query),[])
        for query in ('responsive leadership','accessibility on buses','tax forms','power grids','keyboard piano lessons'):
            self.assertEqual(web_sources(query),[])
            self.assertIsNone(category(query))

    def reader(self):
        engine=Mock()
        def action(kind,payload,epoch):
            self.assertEqual(kind,'fetch')
            return {'url':payload['url'],'text':'A real source response from the selected URL.','retrieved':'now'}
        engine.action.side_effect=action
        return engine

    def test_collect_fetches_selected_topic_not_intro_html(self):
        engine=self.reader()
        sources,errors=collect(engine,{'id':'task','epoch':0,'sources':'[]'},'Research CSS responsive layout and grid')
        self.assertFalse(errors)
        self.assertEqual([source['url'] for source in sources],[WEB_SOURCES['responsive'],WEB_SOURCES['grid']])
        self.assertEqual(engine.action.call_count,2)

    def test_explicit_urls_override_curated_topics_and_stay_bounded(self):
        engine=self.reader()
        requested=['https://docs.python.org/3/library/html.html','https://en.wikipedia.org/wiki/HTML']
        query='Research responsive CSS using '+requested[0]+' and '+requested[1]+'. Also https://example.com/ignored'
        sources,errors=collect(engine,{'id':'task','epoch':0,'sources':'[]'},query)
        self.assertFalse(errors)
        self.assertEqual([source['url'] for source in sources],requested)
        self.assertEqual(engine.action.call_count,2)

    def test_other_category_collect_behavior_is_preserved(self):
        engine=self.reader()
        sources,errors=collect(engine,{'id':'task','epoch':0,'sources':'[]'},'Research Python classes')
        self.assertFalse(errors)
        self.assertEqual([source['url'] for source in sources],CATALOG['Python'])

    def test_fetch_failure_is_reported_without_claiming_a_source(self):
        engine=Mock();engine.action.side_effect=ValueError('Source temporarily unavailable')
        sources,errors=collect(engine,{'id':'task','epoch':0,'sources':'[]'},'Research responsive CSS')
        self.assertEqual(sources,[])
        self.assertEqual(errors,['Source temporarily unavailable'])

    def test_teaching_web_topic_does_not_force_research_or_creation(self):
        goal='Explain responsive CSS to me offline; do not build anything.'
        self.assertIsNone(route_hint(goal))
        _,lease=self.chat(goal)
        task=rows('SELECT * FROM tasks WHERE id=?',(lease['task_id'],))[0]
        engine=Engine('x','y')
        engine.generate=Mock(return_value=json.dumps({'mode':'answer','answer':'Use flexible layouts and media queries.','reason':'Explain a familiar topic offline.','success_criteria':'Explain the concept.','knowledge_gaps':[],'steps':[]}))
        engine.action=Mock(side_effect=lambda kind,payload,epoch:operate(kind,{**payload,'epoch':epoch}))
        execute(engine,task)
        actions=[call.args[0] for call in engine.action.call_args_list]
        self.assertEqual(actions,['strategy','memory_used','finish'])
        self.assertEqual(rows('SELECT artifact FROM tasks WHERE id=?',(lease['task_id'],))[0]['artifact'],'')


if __name__=='__main__':unittest.main()
