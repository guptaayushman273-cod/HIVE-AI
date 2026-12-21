import sqlite3
import unittest
import hashlib
from unittest.mock import patch

from hive.curriculum import (CURRICULUM, MAX_CONTEXT_CHARS, MAX_SKILL_CHARS,
                             POLICY_NAME, WEB_DESIGN_NAME, WEB_INTERACTION_NAME,
                             WEB_QUALITY_NAME, seed_curriculum, select_skills, select_website_skills)


class CurriculumTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE skills(id TEXT PRIMARY KEY,name TEXT,instructions TEXT,version INTEGER,status TEXT,created TEXT)')

    def tearDown(self):
        self.db.close()

    def test_seed_is_idempotent_and_has_verifiable_provenance(self):
        self.assertEqual(seed_curriculum(self.db)['installed'], len(CURRICULUM))
        before = [tuple(row) for row in self.db.execute('SELECT * FROM skills ORDER BY id')]
        self.assertEqual(seed_curriculum(self.db)['installed'], 0)
        self.assertEqual(before, [tuple(row) for row in self.db.execute('SELECT * FROM skills ORDER BY id')])
        for row in self.db.execute('SELECT instructions FROM skills'):
            self.assertIn('References: https://', row[0])
            self.assertIn('not model-weight training', row[0])
            self.assertLessEqual(len(row[0]), MAX_SKILL_CHARS)

    def test_owner_replacement_and_archived_history_are_preserved(self):
        seed_curriculum(self.db)
        self.db.execute("UPDATE skills SET status='archived' WHERE name=?", (POLICY_NAME,))
        self.db.execute("INSERT INTO skills VALUES('owner-edit',?,'My revised reuse instructions',2,'approved','today')", (POLICY_NAME,))
        seed_curriculum(self.db)
        selected = select_skills(self.db, 'Explain agent reuse')
        self.assertEqual(selected[0]['id'], 'owner-edit')
        self.assertEqual(selected[0]['instructions'], 'My revised reuse instructions')
        self.assertEqual(selected[0]['origin'], 'owner_skill')
        self.assertEqual(selected[0]['sources'], [])
        self.assertEqual(self.db.execute('SELECT count(*) FROM skills WHERE name=?', (POLICY_NAME,)).fetchone()[0], 2)

    def test_policy_always_included_and_domains_selected_relevantly(self):
        seed_curriculum(self.db)
        self.assertEqual([s['name'] for s in select_skills(self.db, 'What is two plus two?')], [POLICY_NAME])
        self.assertTrue(any('interactive game' in s['name'] for s in select_skills(self.db, 'Teach game creation')))
        self.assertTrue(any('API' in s['name'] for s in select_skills(self.db, 'Create an API endpoint')))
        self.assertTrue(any('folders' in s['name'] for s in select_skills(self.db, 'Create a folder')))
        self.assertFalse(any('API' in s['name'] for s in select_skills(self.db, 'What is the capital of France?')))
        self.assertTrue(any('research with' in s['name'] for s in select_skills(self.db, 'Fresh facts', tools=['research'])))

    def test_multiple_domains_and_owner_skill_obey_budget(self):
        seed_curriculum(self.db)
        self.db.execute("INSERT INTO skills VALUES('custom','API endpoint response conventions',?,1,'approved','today')", ('Owner convention. ' * 400,))
        selected = select_skills(self.db, 'API API API endpoint response game folder research')
        self.assertEqual(selected[0]['name'], POLICY_NAME)
        self.assertLessEqual(len(selected), 3)
        self.assertLessEqual(sum(len(s['instructions']) for s in selected), MAX_CONTEXT_CHARS)
        self.assertTrue(all(len(s['instructions']) <= MAX_SKILL_CHARS for s in selected))

    def test_policy_fallback_is_read_only(self):
        selected = select_skills(self.db, 'Explain agents')
        self.assertEqual(selected[0]['name'], POLICY_NAME)
        self.assertEqual(self.db.execute('SELECT count(*) FROM skills').fetchone()[0], 0)

    def test_web_workflows_route_to_design_and_the_relevant_companion(self):
        seed_curriculum(self.db)
        for goal in ('Create a customized interactive website for my cafe',
                     'Teach me how to create a dynamic websight',
                     'Explain how to build HTML forms'):
            with self.subTest(goal=goal):
                names = [s['name'] for s in select_skills(self.db, goal)]
                self.assertEqual(names, [POLICY_NAME, WEB_DESIGN_NAME, WEB_INTERACTION_NAME])
        names = [s['name'] for s in select_skills(self.db, 'Learn website creation with free tools and browser tests')]
        self.assertEqual(names, [POLICY_NAME, WEB_DESIGN_NAME, WEB_QUALITY_NAME])
        selected = select_skills(self.db, 'Save the requested interactive catalog', tools=['write', 'write:html'])
        self.assertIn(WEB_DESIGN_NAME, [s['name'] for s in selected])
        self.assertLessEqual(sum(len(s['instructions']) for s in selected), MAX_CONTEXT_CHARS)

    def test_web_skill_does_not_override_other_domains_or_repeated_keywords(self):
        seed_curriculum(self.db)
        for goal in ('Research current news on three websites', 'Create a CSV list of website addresses',
                     'Explain how to create an API', 'Teach me how to build a game', 'What is two plus two?'):
            with self.subTest(goal=goal):
                self.assertNotIn(WEB_DESIGN_NAME, [s['name'] for s in select_skills(self.db, goal)])
        selected = select_skills(self.db, 'Build a website. ' + 'research sources evidence ' * 60)
        self.assertEqual(selected[1]['name'], WEB_DESIGN_NAME)
        api = select_skills(self.db, 'Design a website backed by a real API backend')
        self.assertTrue(any('API' in s['name'] for s in api))

    def test_web_owner_revision_and_archive_survive_reseeding(self):
        seed_curriculum(self.db)
        self.db.execute("UPDATE skills SET status='archived' WHERE name=?", (WEB_DESIGN_NAME,))
        self.db.execute("INSERT INTO skills VALUES('owner-web',?,'Our custom web design rules',2,'approved','today')", (WEB_DESIGN_NAME,))
        seed_curriculum(self.db)
        selected = select_skills(self.db, 'Create a website')
        self.assertEqual(selected[1]['id'], 'owner-web')
        self.assertEqual(selected[1]['instructions'], 'Our custom web design rules')
        self.assertEqual(selected[1]['origin'], 'owner_skill')
        self.db.execute("UPDATE skills SET status='archived' WHERE name=?", (WEB_DESIGN_NAME,))
        seed_curriculum(self.db)
        self.assertNotIn(WEB_DESIGN_NAME, [s['name'] for s in select_skills(self.db, 'Create a website')])

    def test_website_teaching_states_actual_tool_and_test_limits(self):
        seed_curriculum(self.db)
        selected = select_skills(self.db, 'Teach responsive website creation and interactions')
        design = next(s for s in selected if s['name'] == WEB_DESIGN_NAME)
        interaction = next(s for s in selected if s['name'] == WEB_INTERACTION_NAME)
        self.assertIn('without creating an unsolicited website', design['instructions'])
        self.assertIn('not a working payment', interaction['instructions'])
        quality = next(s for s in select_skills(self.db, 'Teach website creation using free tools') if s['name'] == WEB_QUALITY_NAME)
        self.assertIn('only installed supported tools', quality['instructions'])
        self.assertIn('automated checks are partial', quality['instructions'])
        self.assertIn('Saving is not publishing', quality['instructions'])

    def test_web_routing_distinguishes_missing_backend_from_requested_backend(self):
        seed_curriculum(self.db)
        for constraint in ('No backend services.', 'Without login, payment or backend.',
                           'Do not invent real client claims, remote images or backend services.'):
            goal = 'Create a portfolio website with three demo projects, search and reset. ' + constraint
            with self.subTest(constraint=constraint):
                names = [s['name'] for s in select_skills(self.db, goal)]
                self.assertEqual(names, [POLICY_NAME, WEB_DESIGN_NAME, WEB_INTERACTION_NAME])
                writer = select_website_skills(self.db, goal)
                self.assertEqual([s['name'] for s in writer], [WEB_DESIGN_NAME, WEB_INTERACTION_NAME, WEB_QUALITY_NAME])
        positive = select_skills(self.db, 'Build a website backed by a real API backend.')
        self.assertTrue(any('API' in s['name'] for s in positive))

    def test_feature_workflows_keep_interactions_even_when_free_tools_are_mentioned(self):
        seed_curriculum(self.db)
        goal = 'Create a web sight with a 35 people attendence checklist using free tools and SVG.'
        selected = select_skills(self.db, goal)
        self.assertEqual([s['name'] for s in selected], [POLICY_NAME, WEB_DESIGN_NAME, WEB_INTERACTION_NAME])
        writer = select_website_skills(self.db, goal)
        self.assertEqual([s['name'] for s in writer], [WEB_DESIGN_NAME, WEB_INTERACTION_NAME, WEB_QUALITY_NAME])
        self.assertLessEqual(sum(len(s['instructions']) for s in writer), MAX_CONTEXT_CHARS)
        self.assertTrue(all('[Skill excerpt ends here.]' not in s['instructions'] for s in writer))
        self.assertIn('all N', writer[1]['instructions'])
        self.assertIn('first, middle and last', writer[1]['instructions'])
        self.assertIn('prefers-reduced-motion', writer[0]['instructions'])

    def test_stock_web_lessons_upgrade_with_history_and_preserve_owner_decisions(self):
        # A fingerprint is the migration's external version marker. Use small
        # fixtures here so checks exercise exact-match vs modified content.
        original = 'Unmodified original installed lesson'
        digest = hashlib.sha256(original.encode()).hexdigest()
        self.db.executemany('INSERT INTO skills VALUES(?,?,?,?,?,?)', [
            ('hive-curriculum-web-design-v1', WEB_DESIGN_NAME, original, 1, 'approved', 'old'),
            ('hive-curriculum-web-interactions-v1', WEB_INTERACTION_NAME, original, 1, 'archived', 'old'),
            ('hive-curriculum-web-quality-v1', WEB_QUALITY_NAME, original + ' owner edit', 1, 'approved', 'old'),
        ])
        with patch.dict('hive.curriculum._PREVIOUS_WEB', dict.fromkeys(('web-design','web-interactions','web-quality'), digest)):
            result = seed_curriculum(self.db)
            self.assertEqual(result['updated'], 1)
            old = self.db.execute("SELECT instructions,status FROM skills WHERE id='hive-curriculum-web-design-v1'").fetchone()
            self.assertEqual(tuple(old), (original, 'archived'))
            updated = self.db.execute("SELECT version,status FROM skills WHERE id='hive-curriculum-web-design-v2'").fetchone()
            self.assertEqual(tuple(updated), (2, 'approved'))
            self.assertEqual(self.db.execute('SELECT count(*) FROM skills WHERE name=?', (WEB_INTERACTION_NAME,)).fetchone()[0], 1)
            self.assertEqual(self.db.execute('SELECT instructions FROM skills WHERE name=?', (WEB_QUALITY_NAME,)).fetchone()[0], original + ' owner edit')
            before = [tuple(row) for row in self.db.execute('SELECT * FROM skills ORDER BY id')]
            self.assertEqual(seed_curriculum(self.db)['installed'], 0)
            self.assertEqual(before, [tuple(row) for row in self.db.execute('SELECT * FROM skills ORDER BY id')])

    def test_additional_owner_version_prevents_stock_migration(self):
        original = 'Unmodified original installed lesson'
        digest = hashlib.sha256(original.encode()).hexdigest()
        self.db.executemany('INSERT INTO skills VALUES(?,?,?,?,?,?)', [
            ('hive-curriculum-web-design-v1', WEB_DESIGN_NAME, original, 1, 'approved', 'old'),
            ('owner-design', WEB_DESIGN_NAME, 'Owner customization', 3, 'approved', 'new'),
        ])
        with patch.dict('hive.curriculum._PREVIOUS_WEB', {'web-design': digest}):
            self.assertEqual(seed_curriculum(self.db)['updated'], 0)
        selected = select_website_skills(self.db, 'Create a website')
        self.assertEqual(selected[0]['id'], 'owner-design')
        self.assertEqual(selected[0]['instructions'], 'Owner customization')
        self.assertIsNone(self.db.execute("SELECT 1 FROM skills WHERE id='hive-curriculum-web-design-v2'").fetchone())

    def test_limits_are_honest_and_learning_does_not_build_projects(self):
        seed_curriculum(self.db)
        api = next(s for s in select_skills(self.db, 'API') if 'API' in s['name'])
        self.assertIn('cannot execute', api['instructions'])
        game = next(s for s in select_skills(self.db, 'game') if 'game' in s['name'])
        self.assertIn('do not start building a game', game['instructions'])
        folders = next(s for s in select_skills(self.db, 'folder') if 'folders' in s['name'])
        self.assertIn('inside the task project', folders['instructions'])
        self.assertIn('actual location returned by the tool', folders['instructions'])
