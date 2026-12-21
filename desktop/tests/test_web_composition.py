import unittest
import json
from unittest.mock import Mock
from hive.web_composition import compose, validate_shell

REQ={'kind':'checklist','count':35,'search':True,'bulk':True,'reset':True,'motion':True}
SHELL='''<!doctype html><html lang="en"><head><title>Test interface</title><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body><main><h1>Test</h1><b data-hive-count="checked">0</b><b data-hive-count="total">35</b><b data-hive-count="remaining">35</b>
<label>Search<input type="search" data-hive-search></label><p data-hive-empty hidden>No matches</p>
<button data-hive-action="all">All</button><button data-hive-action="reset">Reset</button><section data-hive-list></section></main></body></html>'''

SHELL_JSON=json.dumps({"title":"Test interface","css":"body{font:16px system-ui;margin:1rem;color:#222;background:#fff}","body":SHELL.split("<body>")[1].split("</body>")[0]})
SCRIPT="const items=[]; /* model generated behavior fixture */"
SCRIPT_JSON=json.dumps({"javascript":SCRIPT})

class CompositionTests(unittest.TestCase):
    def test_shell_requires_actual_controls_before_behavior_generation(self):
        self.assertEqual(validate_shell(SHELL,REQ),SHELL)
        for old,new in [('data-hive-search','data-missing'),('data-hive-list','data-other'),
                        ('data-hive-count="checked"','data-hive-count="wrong"'),
                        ('</main>','<script>1</script></main>'),('<main>','<main onclick="1">')]:
            with self.subTest(old=old),self.assertRaises(ValueError):
                validate_shell(SHELL.replace(old,new),REQ)

    def test_two_model_outputs_form_one_artifact_without_handwritten_application(self):
        engine=Mock();engine.generate.side_effect=[SHELL_JSON,SCRIPT_JSON]
        result=compose(engine,{'epoch':1},{'owner_request':'Create 35 fictional people'}, {},REQ)
        self.assertIn('<script>\n'+SCRIPT+'\n</script>\n</body>',result)
        self.assertEqual(engine.generate.call_count,2)
        self.assertIn('data-hive-list',json.loads(engine.generate.call_args.args[1])['actual_interface_html'])

    def test_failed_logic_retry_preserves_the_validated_interface(self):
        engine=Mock();engine.generate.side_effect=[SHELL_JSON,ValueError('output limit'),SCRIPT_JSON]
        progress={}
        with self.assertRaisesRegex(ValueError,'output limit'):
            compose(engine,{'epoch':1},{'owner_request':'Create 35 people'}, {},REQ,progress)
        result=compose(engine,{'epoch':1},{'owner_request':'Create 35 people'}, {},REQ,progress)
        self.assertIn('const items=[]',result)
        self.assertEqual(engine.generate.call_count,3)

    def test_script_tags_are_not_accepted_as_behavior(self):
        engine=Mock();engine.generate.side_effect=[SHELL_JSON,json.dumps({'javascript':'<script>console.log(123456789)</script>'})]
        with self.assertRaisesRegex(ValueError,'script tags'):
            compose(engine,{'epoch':1},{'owner_request':'Create 35 people'}, {},REQ)

    def test_phantom_rows_and_caption_counters_are_reported_together(self):
        bad=SHELL.replace('data-hive-count="checked">0','data-hive-count="checked">Present 0').replace('</main>','<div data-hive-item>Example row</div></main>')
        with self.assertRaises(ValueError) as error:validate_shell(bad,REQ)
        self.assertIn('static/demo item',str(error.exception))
        self.assertIn('numeric value only',str(error.exception))
