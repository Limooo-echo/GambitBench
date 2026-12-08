"""Frozen-data, gold-set and pairing regressions for the reviewed 4x100 release."""
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gambitbench.core.prompts import xiangqi_c2_prompt, xiangqi_one_move_prompt
from gambitbench.datasets.xiangqi import c2_one_move, reference
from gambitbench.datasets.xiangqi.schema import FAMILY_PATHS, load_records, validate_record, fen_to_board, public_rule_cards
from gambitbench.datasets.xiangqi.tree_certificate import validate_saved_tree_certificate
from gambitbench.datasets.xiangqi.variants.board import VariantBoard
from gambitbench.datasets.xiangqi.variants.rules import Rule
from gambitbench.factory.config import compose_experiment_config
from gambitbench.tasks import get_task

PRESETS={'d3':'xiangqi_direct','c2':'xiangqi_rules','h2':'xiangqi_history','m2':'xiangqi_multimodal'}
FAMILIES={'d3':'xiangqi-mate-in-one','c2':'xiangqi-rule-variants','h2':'xiangqi-history','m2':'xiangqi-multimodal'}

class ReviewedDataGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows={key:load_records(FAMILY_PATHS[family]) for key,family in FAMILIES.items()}

    def test_exact_counts_and_source_hashes(self):
        release=json.loads(Path('data/xiangqi/submission_manifest.json').read_text())
        self.assertEqual((release['base_positions'],release['stored_records'],release['evaluation_conditions']),(400,500,600))
        for key,records in self.rows.items():
            self.assertEqual(len(records),200 if key=='c2' else 100)
            spec=release['datasets'][key]
            actual=hashlib.sha256(Path(spec['path']).read_bytes()).hexdigest()
            self.assertEqual(actual,spec['sha256'])
            self.assertEqual(actual,spec['source_sha256'])

    def test_c2_every_cell_and_rule_is_balanced_and_complete(self):
        pairs=defaultdict(list)
        for row in self.rows['c2']:
            pairs[row['scenario_id']].append(row)
        self.assertEqual(len(pairs),100)
        self.assertEqual(Counter(rows[0]['c2_cell'] for rows in pairs.values()),{'00':25,'01':25,'10':25,'11':25})
        for rows in pairs.values():
            self.assertEqual(len(rows),2)
            standard,variant=sorted(rows,key=lambda row:row['ruleset']!='standard')
            self.assertEqual(standard['fen'],variant['fen'])
            self.assertEqual(standard['agent_color'],variant['agent_color'])
            self.assertEqual(standard['ruleset'],'standard')
            self.assertEqual(variant['ruleset'],standard['focus_ruleset'])
            if standard['c2_cell']=='11':
                moves=standard['mate_in_one_uci']
                self.assertEqual(len(moves['standard']),1)
                self.assertEqual(len(moves[variant['ruleset']]),1)
                self.assertNotEqual(moves['standard'],moves[variant['ruleset']])
        for cell in ['00','01','10','11']:
            counts=Counter(rows[0]['focus_ruleset'] for rows in pairs.values() if rows[0]['c2_cell']==cell)
            self.assertEqual(len(counts),3)
            self.assertEqual(sorted(counts.values()),[8,8,9])

    def test_c2_active_card_matches_record_and_no_answers_leak(self):
        for row in self.rows['c2']:
            self.assertEqual(row['rules'],public_rule_cards(row['ruleset']))
            prompt=xiangqi_c2_prompt(row)
            if row['ruleset']=='standard':
                self.assertIn('Standard Xiangqi rules apply.',prompt)
            else:
                from gambitbench.datasets.xiangqi.schema import internal_rules
                for card in internal_rules(row):
                    self.assertIn(Rule.from_dict(card).describe(),prompt)
            for hidden in ['c2_cell','mate_in_one_uci','focus_ruleset','scenario_id','shortest_proof']:
                self.assertNotIn(hidden,prompt)
            self.assertNotIn(row['id'],prompt)

    def test_c2_forged_cell_card_and_gold_are_rejected(self):
        row=self.rows['c2'][0]
        changed=deepcopy(row); changed['c2_cell']='xx'
        with self.assertRaises(ValueError):
            validate_record(changed)
        changed=deepcopy(row); changed['rules']=[{'kind':'move-modification','piece':'horse','effect':'ignore-leg-block'}] if not row['rules'] else []
        with self.assertRaises(ValueError):
            validate_record(changed)
        changed=deepcopy(row)
        rule=changed['ruleset']
        changed['mate_in_one_uci'][rule]=['a0a1']
        with self.assertRaises(ValueError):
            c2_one_move.verified_outcomes(changed)

    def test_all_d3_unique_mates_match_independent_reference(self):
        for row in self.rows['d3']:
            board,color=fen_to_board(row['fen']); side=1 if color=='red' else -1
            moves=[move.to_uci() for move in reference.legal_moves(board,side)
                   if reference.terminal_status(reference.apply_move(board,move),-side)=='checkmate']
            self.assertEqual(sorted(moves),row['d3_analysis']['mate_moves_uci'])
            self.assertEqual(len(moves),1)

    def test_d3_m2_pairings_and_image_input_are_exact(self):
        by_id={row['id']:row for row in self.rows['d3']}
        for row in self.rows['m2']:
            d3=by_id[row['source_task_id']]
            for key in ['fen','agent_color','difficulty','oracle']:
                self.assertEqual(d3[key],row[key])
            self.assertEqual(d3['d3_analysis']['mate_moves_uci'],row['m2_analysis']['mate_moves_uci'])
            board,_=fen_to_board(row['fen'])
            prompt=xiangqi_one_move_prompt(VariantBoard(board,[]),'chinese-piece-image','')
            self.assertIn('attached board image',prompt)
            self.assertNotIn(row['fen'],prompt)
            self.assertNotIn('Coordinate grid:',prompt)
            self.assertNotIn('Exact piece-coordinate list',prompt)

    def test_formal_and_smoke_rosters_pin_exact_source_content(self):
        for key,preset in PRESETS.items():
            source={row['id']:row for row in self.rows[key]}
            for smoke in [False,True]:
                config=compose_experiment_config(task=preset,smoke=smoke)
                spec=config['task']['selection']
                path=Path(spec['path'])
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),spec['sha256'])
                roster=load_records(path)
                self.assertTrue(all(row==source[row['id']] for row in roster))
                if not smoke:
                    self.assertEqual(len(roster),len(source))
                if key=='c2' and smoke:
                    self.assertEqual(Counter(row['c2_cell'] for row in roster),{'00':2,'01':2,'10':2,'11':2})

    def test_tampered_roster_hash_and_gold_fail_before_agent(self):
        adapter=get_task(FAMILIES['d3'])
        tasks=adapter.load_tasks()
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'roster.jsonl'
            bad=deepcopy(self.rows['d3'][0]); bad['oracle']['best_move_uci']='a0a1'
            path.write_text(json.dumps(bad)+'\n')
            config={'selection':{'path':str(path),'sha256':'0'*64}}
            with self.assertRaisesRegex(ValueError,'sha256'):
                adapter.select_tasks(tasks,config,{},FAMILY_PATHS[FAMILIES['d3']])
            config['selection']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                adapter.select_tasks(tasks,config,{},FAMILY_PATHS[FAMILIES['d3']])

    def test_h2_independent_certificate_covers_the_whole_roster(self):
        checked=validate_saved_tree_certificate(self.rows['h2'],data_path=Path('data/xiangqi/history/tasks.jsonl'),tree_dir=Path('data/xiangqi/solution_trees/h2'))
        self.assertTrue(checked['valid'],checked['reasons'])

    def test_h2_unavailable_tree_evidence_is_rejected_before_paid_call(self):
        config=compose_experiment_config(task='xiangqi_history')
        adapter=get_task(FAMILIES['h2'])
        tasks=adapter.load_tasks()
        with patch('gambitbench.datasets.xiangqi.tree_certificate.validate_saved_tree_certificate',return_value={'valid':False,'reasons':['fixture corrupt certificate']}):
            with self.assertRaises(ValueError):
                adapter.select_tasks(tasks,config['task'],config['evaluation'],FAMILY_PATHS[FAMILIES['h2']])
