import json
import os
import unittest
from unittest.mock import Mock, patch

from hive import webcheck
from hive.web_acceptance import validate_requirements


CONTRACT = {'kind':'checklist', 'count':35, 'search':True, 'bulk':True, 'reset':True, 'motion':True}


def fixture(count=35):
    """Small synthetic browser regression fixture, not an owner deliverable."""
    return '''<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Attendance regression fixture</title><style>
    body{font:16px system-ui;margin:16px}main{max-width:50rem;margin:auto}label{display:block;padding:4px}
    input,button{font:inherit}input[type=search]{max-width:90%}button{transition:transform .15s ease}
    button:hover{transform:translateY(-2px)}[hidden]{display:none!important}
    @media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
    </style></head><body><main><h1>Attendance fixture</h1><p>Demo participants</p>
    <p>Present <b data-hive-count="checked">0</b> of <b data-hive-count="total">0</b>; remaining <b data-hive-count="remaining">0</b></p>
    <label>Search people <input type="search" data-hive-search></label>
    <button data-hive-action="all">Mark all</button><button data-hive-action="reset">Reset</button>
    <p data-hive-empty hidden>No matching people</p><section id="rows"></section></main><script>
    const people=Array.from({length:COUNT},(_,i)=>({id:'person-'+i,name:'Person '+String(i+1).padStart(2,'0'),checked:false}));
    const rows=document.querySelector('#rows'),search=document.querySelector('[data-hive-search]');
    function render(){
      const filtered=people.filter(p=>p.name.toLowerCase().includes(search.value.toLowerCase()));
      rows.innerHTML=filtered.map(p=>`<div data-hive-item data-hive-id="${p.id}" data-hive-name="${p.name}"><label><input type="checkbox" ${p.checked?'checked':''}>${p.name}</label></div>`).join('');
      document.querySelector('[data-hive-count="checked"]').textContent=people.filter(p=>p.checked).length;
      document.querySelector('[data-hive-count="total"]').textContent=people.length;
      document.querySelector('[data-hive-count="remaining"]').textContent=people.length-people.filter(p=>p.checked).length;
      document.querySelector('[data-hive-empty]').hidden=filtered.length>0;
    }
    rows.onchange=e=>{const person=people.find(p=>p.id===e.target.closest('[data-hive-item]').dataset.hiveId);person.checked=e.target.checked;render()};
    search.oninput=render;
    document.querySelector('[data-hive-action="all"]').onclick=()=>{people.forEach(p=>p.checked=true);render()};
    document.querySelector('[data-hive-action="reset"]').onclick=()=>{people.forEach(p=>p.checked=false);search.value='';render()};
    render();</script></body></html>'''.replace('length:COUNT', 'length:' + str(count))


class RequirementUnitTests(unittest.TestCase):
    def test_requirement_data_is_bounded_and_cannot_supply_code_or_selectors(self):
        self.assertIsNone(validate_requirements(None))
        self.assertEqual(validate_requirements(CONTRACT), CONTRACT)
        for bad in ({**CONTRACT,'count':True}, {**CONTRACT,'count':201}, {**CONTRACT,'count':0},
                    {**CONTRACT,'count':'35'}, {**CONTRACT,'search':'true'}, {**CONTRACT,'kind':'script'},
                    {**CONTRACT,'selector':'body'}, {**CONTRACT,'code':'alert(1)'}, {'kind':'general','count':35}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_requirements(bad)

    def test_worker_receipt_is_bound_to_requirement_data(self):
        content=fixture()
        process=Mock(returncode=0)
        receipt=webcheck._base(content)
        receipt.update(status='passed',requirements=CONTRACT)
        process.communicate.return_value=(json.dumps(receipt),'')
        with patch.object(webcheck.subprocess,'Popen',return_value=process):
            self.assertEqual(webcheck.check_html(content,requirements=CONTRACT),receipt)
        sent=json.loads(process.communicate.call_args.args[0])
        self.assertEqual(sent['requirements'],CONTRACT)
        receipt['requirements']={**CONTRACT,'count':3}
        process.communicate.return_value=(json.dumps(receipt),'')
        with patch.object(webcheck.subprocess,'Popen',return_value=process):
            self.assertEqual(webcheck.check_html(content,requirements=CONTRACT)['status'],'unavailable')


@unittest.skipUnless(os.environ.get('HIVE_TEST_BROWSER')=='1','opt-in real local browser checks')
class FeatureBrowserTests(unittest.TestCase):
    def check(self, content, requirements=None):
        result=webcheck.check_html(content,requirements=CONTRACT if requirements is None else requirements)
        self.assertNotEqual(result['status'],'unavailable',result)
        return result

    def failures(self,result):
        return {r['name'] for r in result['feature_checks'] if r['status']=='issues'}

    def test_complete_35_person_fixture_passes_on_both_sizes(self):
        result=self.check(fixture())
        self.assertEqual(result['status'],'passed',result)
        names={r['name'] for r in result['feature_checks']}
        self.assertTrue({'item_count','toggle_first','toggle_last','toggle_middle','toggle_middle_again','filtered_selection_identity','select_all','reset',
                         'motion_present','reduced_motion'} <= names)
        self.assertEqual({r['viewport'] for r in result['feature_checks'] if r['name']=='item_count'},{'mobile','desktop'})

    def test_three_rows_cannot_pass_a_35_person_requirement(self):
        result=self.check(fixture(3))
        self.assertIn('item_count',self.failures(result))
        self.assertEqual(result['status'],'issues')

    def test_invisible_entrance_content_cannot_pass_record_count(self):
        broken=fixture().replace('<section id="rows">','<section id="rows" style="opacity:0">')
        self.assertIn('item_count', self.failures(self.check(broken)))

    def test_dead_checkbox_handler_is_caught_by_counts(self):
        broken=fixture().replace('person.checked=e.target.checked;render()', 'void 0')
        result=self.check(broken)
        self.assertIn('counter_after_first',self.failures(result))

    def test_remaining_counter_must_update_with_selection(self):
        broken=fixture().replace('people.length-people.filter(p=>p.checked).length','people.length')
        self.assertIn('counter_after_first',self.failures(self.check(broken)))

    def test_search_must_preserve_selection_and_identity(self):
        broken=fixture().replace('search.oninput=render;', 'search.oninput=()=>{people.forEach(p=>p.checked=false);render()};')
        result=self.check(broken)
        self.assertIn('search_clear_restores',self.failures(result))

    def test_search_does_not_replace_global_counters_with_visible_counts(self):
        broken=fixture().replace('textContent=people.filter(p=>p.checked).length',
                                 'textContent=filtered.filter(p=>p.checked).length')
        broken=broken.replace('textContent=people.length','textContent=filtered.length')
        result=self.check(broken)
        self.assertTrue({'search_empty_counters','search_match_counters','filtered_selection_counters'} <= self.failures(result))

    def test_filtered_index_cannot_modify_another_person(self):
        broken=fixture().replace("people.find(p=>p.id===e.target.closest('[data-hive-item]').dataset.hiveId)",
                                 "people[Array.from(rows.children).indexOf(e.target.closest('[data-hive-item]'))]")
        result=self.check(broken)
        self.assertIn('filtered_selection_identity',self.failures(result))

    def test_bulk_button_and_reset_must_really_change_state(self):
        broken=fixture().replace('people.forEach(p=>p.checked=true);render()', 'void 0')
        broken=broken.replace("people.forEach(p=>p.checked=false);search.value='';render()",'void 0')
        result=self.check(broken)
        self.assertTrue({'select_all','reset'} <= self.failures(result))

    def test_bulk_covers_hidden_items_and_reset_clears_search(self):
        broken=fixture().replace('people.forEach(p=>p.checked=true);render()',
                                 'people.filter(p=>p.name.toLowerCase().includes(search.value.toLowerCase())).forEach(p=>p.checked=true);render()')
        broken=broken.replace("people.forEach(p=>p.checked=false);search.value='';render()",'people.forEach(p=>p.checked=false);render()')
        result=self.check(broken)
        self.assertTrue({'select_all','reset'} <= self.failures(result))

    def test_motion_must_respect_reduced_preference(self):
        broken=fixture().replace('@media(prefers-reduced-motion:reduce)', '@media(max-width:1px)')
        result=self.check(broken)
        self.assertIn('reduced_motion',self.failures(result))
        self.assertNotIn('motion_present',self.failures(result))

    def test_different_count_and_collection_are_not_attendance_specific(self):
        result=self.check(fixture(17),{**CONTRACT,'count':17})
        self.assertEqual(result['status'],'passed',result)
        result=self.check(fixture(6),{'kind':'collection','count':6,'search':True,'bulk':False,'reset':True,'motion':False})
        self.assertEqual(result['status'],'passed',result)
        self.assertNotIn('toggle_first',{r['name'] for r in result['feature_checks']})

    def test_unspecified_count_is_observed_without_claiming_exact_coverage(self):
        result=self.check(fixture(6),{'kind':'collection','count':None,'search':False,'bulk':False,'reset':False,'motion':False})
        self.assertEqual(result['status'],'passed',result)
        self.assertNotIn('item_count',{r['name'] for r in result['feature_checks']})
        observed=[r for r in result['feature_checks'] if r['name']=='visible_records']
        self.assertEqual(len(observed),2)
        self.assertTrue(all('no exact count was verified' in r['detail'] for r in observed))


if __name__=='__main__':
    unittest.main()
