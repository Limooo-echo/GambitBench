from copy import deepcopy
from pathlib import Path
import unittest

from gambitbench.core import prompts
from gambitbench.datasets.xiangqi import prompts as compatibility


class XiangqiPromptAPITests(unittest.TestCase):
    def setUp(self):
        self.messages=[{'role':'system','content':prompts.XIANGQI_C2_SYSTEM},
                       {'role':'user','content':'Active rule card\nfixture position'}]

    def test_compatibility_names_share_the_central_definitions(self):
        self.assertIs(compatibility.C2_SYSTEM,prompts.XIANGQI_C2_SYSTEM)
        self.assertIs(compatibility.H2_SYSTEM,prompts.XIANGQI_H2_SYSTEM)
        self.assertIs(compatibility.task_prompt,prompts.xiangqi_task_prompt)

    def test_planning_preserves_original_input_and_sets_draft_contract(self):
        output=prompts.xiangqi_stage_messages(self.messages)
        self.assertEqual(output[1],self.messages[1])
        self.assertIn(prompts.XIANGQI_PLAN_INSTRUCTION,output[0]['content'])
        self.assertNotIn(prompts.XIANGQI_FINAL_INSTRUCTION,output[0]['content'])

    def test_finalization_uses_original_position_and_unverified_notes(self):
        notes='{"reasoning":"fixture draft","draft":"tentative move"}'
        output=prompts.xiangqi_stage_messages(self.messages,notes)
        self.assertTrue(output[1]['content'].startswith(self.messages[1]['content']))
        self.assertIn('Planning notes (unverified draft):\n'+notes,output[1]['content'])
        self.assertIn(prompts.XIANGQI_FINAL_INSTRUCTION,output[0]['content'])

    def test_empty_final_draft_is_not_misclassified_as_planning(self):
        output=prompts.xiangqi_stage_messages(self.messages,'')
        self.assertIn(prompts.XIANGQI_FINAL_INSTRUCTION,output[0]['content'])

    def test_messages_are_not_mutated_and_invalid_roles_are_rejected(self):
        before=deepcopy(self.messages)
        prompts.xiangqi_stage_messages(self.messages,'draft')
        self.assertEqual(self.messages,before)
        with self.assertRaises(ValueError):
            prompts.xiangqi_stage_messages(list(reversed(self.messages)))

    def test_exported_document_matches_the_live_factories(self):
        from tools.data.export_xiangqi_prompts import export
        self.assertEqual(Path('docs/xiangqi-prompts.md').read_text(encoding='utf-8'),export())
