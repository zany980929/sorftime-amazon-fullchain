from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
PATH=Path(__file__).resolve().parents[1]/'scripts'/'question_mining.py'
SPEC=importlib.util.spec_from_file_location('question_mining',PATH)
M=importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class QuestionMiningTests(unittest.TestCase):
    def test_clusters_themes_and_unanswered_intent(self):
        items=[
            {'question_id':'q1','question':'Does it work with Google Calendar?','answer_count':0,'votes':5,'source':'amazon_qa'},
            {'question_id':'q2','question':'How do I connect it to WiFi?','answer_count':1,'votes':2,'source':'alexa'},
            {'question_id':'q3','question':'Can it be mounted on the wall?','answer_count':0,'votes':4,'source':'amazon_qa'},
            {'question_id':'q4','question':'What is the warranty?','answer_count':0,'votes':1,'source':'amazon_qa'},
            {'question_id':'q5','question':'Can I use it while charging?','answer_count':1,'votes':3,'source':'alexa'},
        ]
        result=M.mine_questions(items)
        self.assertEqual(result['summary']['total'],5)
        self.assertEqual(result['summary']['unanswered'],3)
        themes={x['theme'] for x in result['themes']}
        self.assertTrue({'compatibility','setup_app','installation','warranty_support'}.issubset(themes))
        self.assertTrue(result['listing_feedback']['bullet_candidates'])
        self.assertTrue(result['listing_feedback']['a_plus_candidates'])

    def test_empty_question_input_is_blocked_with_reason(self):
        result=M.mine_questions([])
        self.assertEqual(result['evidence_status'],'BLOCKED')
        self.assertIn('missing_reason',result)
