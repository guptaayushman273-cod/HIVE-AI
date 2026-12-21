import unittest
from hive.web_brief import derive_requirements, verification_guidance, coverage_gaps


class WebBriefTests(unittest.TestCase):
    def test_counts_follow_owner_not_fixed_training_example(self):
        for count in (17, 35, 64):
            result = derive_requirements(f'Create a {count}-person attendance checklist with search, mark all present, reset and animations.')
            self.assertEqual(result, {'kind':'checklist','count':count,'search':True,'bulk':True,'reset':True,'motion':True})
            self.assertIn(f'exactly {count} distinct records', verification_guidance(result))

    def test_unsupported_or_conflicting_count_is_not_silently_capped(self):
        for goal in ('list of 250 people', 'roster with 35 people and 17 volunteers'):
            self.assertIsNone(derive_requirements(goal)['count'])

    def test_catalog_does_not_become_attendance_or_enable_unrequested_controls(self):
        result = derive_requirements('Make a searchable catalog of 12 books without animations or reset.')
        self.assertEqual(result, {'kind':'collection','count':12,'search':True,'bulk':False,'reset':False,'motion':False})
        self.assertNotIn('checkbox', verification_guidance(result))

    def test_generic_page_gets_no_fake_list_coverage(self):
        self.assertEqual(derive_requirements('Build a 35-year anniversary landing page')['kind'], 'general')

    def test_negation_covers_lists_and_unknown_count_is_disclosed(self):
        result=derive_requirements('Create check-lists for 35 people. No search, reset or animations.')
        self.assertEqual(result['kind'],'checklist')
        self.assertFalse(any(result[key] for key in ('search','reset','motion')))
        goal='Create a list of 250 people'
        self.assertTrue(coverage_gaps(goal,derive_requirements(goal)))

    def test_qualifiers_do_not_hide_explicit_record_count(self):
        self.assertEqual(derive_requirements('Create an attendance checklist for exactly 35 fictional people')['count'],35)
        self.assertEqual(derive_requirements('Create a catalog of 12 fictional demo books')['count'],12)

