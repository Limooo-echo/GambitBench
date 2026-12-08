"""Offline 600-condition integration acceptance using explicit oracle fixtures.

This is a software test, not a model benchmark. No provider is constructed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'))
from gambitbench.datasets.xiangqi.schema import FAMILY_PATHS,load_records,fen_to_board
from gambitbench.datasets.xiangqi.text_encoding import FILES,piece_symbol
from gambitbench.experiments.runner import run_family_experiment
from gambitbench.factory.config import compose_experiment_config


def pieces(board):
    return {f'{FILES[c]}{9-r}':piece_symbol(value) for r,row in enumerate(board)
            for c,value in enumerate(row) if value}


class OracleFixtureAgent:
    name='offline_oracle_fixture'
    def __init__(self):
        self.rows={row['id']:row for path in FAMILY_PATHS.values() for row in load_records(path)}
        self.calls=0
        self.cursor=None
        self.tree=None

    def reset(self):
        self.cursor=None
        self.tree=None

    def _answer(self,task):
        self.calls+=1
        row=self.rows[task['id'] if isinstance(task,dict) else task.id]
        family=row['family']
        if family=='xiangqi-rule-variants':
            # Prove that only the evaluator/fixture holds the paired gold data.
            assert not {'mate_in_one_uci','c2_cell','oracle','focus_ruleset'} & task.keys()
            moves=row['mate_in_one_uci'][row['ruleset']]
            return json.dumps({'move':moves[0] if moves else 'NO_MATE_IN_ONE'})
        if family=='xiangqi-history':
            if self.tree is None:
                self.tree=json.loads((ROOT/row['shortest_proof']['tree_path']).read_text())
                self.cursor=self.tree['root']
            node=self.tree['nodes'][self.cursor]
            if node['turn']!=self.tree['attacker']:
                defense=min(node['edges'],key=lambda move:(-self.tree['nodes'][node['edges'][move]]['dtm_plies'],move))
                self.cursor=node['edges'][defense]
                node=self.tree['nodes'][self.cursor]
            board,_=fen_to_board(node['fen'])
            move=min(node['edges'])
            self.cursor=node['edges'][move]
            return json.dumps({'pieces':pieces(board),'move':move})
        board,_=fen_to_board(row['fen'])
        key='d3_analysis' if family=='xiangqi-mate-in-one' else 'm2_analysis'
        return json.dumps({'pieces':pieces(board),'move':row[key]['mate_moves_uci'][0]})

    def generate(self,prompt,task):
        return self._answer(task)

    def generate_messages(self,messages,task,**options):
        assert [m['role'] for m in messages]==['system','user']
        assert 'Mode: LAGGED STATE' in messages[1]['content']
        return self._answer(task)

    def generate_multimodal(self,prompt,task,*,images):
        assert len(images)==1
        assert 'Coordinate grid:' not in prompt
        assert 'Exact piece-coordinate list' not in prompt
        return self._answer(task)


def accept():
    report={'kind':'offline_oracle_fixture_software_acceptance','model_calls':0,'tracks':{}}
    for key,preset,count in [('d3','xiangqi_direct',100),('h2','xiangqi_history',200),
                             ('c2','xiangqi_rules',200),('m2','xiangqi_multimodal',100)]:
        print('Checking '+key,flush=True)
        with tempfile.TemporaryDirectory(prefix='gambit-xiangqi-accept-') as temporary:
            config=compose_experiment_config(task=preset,agent='direct')
            config['run'].update(output_dir=temporary,run_name=key)
            agent=OracleFixtureAgent()
            with patch('gambitbench.experiments.runner.make_agent_from_config',return_value=agent):
                directory,summary=run_family_experiment(config)
            predictions=directory/'predictions.jsonl'
            rows=[json.loads(line) for line in predictions.read_text().splitlines() if line]
            assert len(rows)==count,(key,len(rows),count)
            assert all(row.get('success') is True for row in rows),(key,[r.get('reasons') for r in rows if r.get('success') is not True][:3])
            assert len({(r.get('task_id',r.get('id')),r.get('history_mode',r.get('input_mode',r.get('mode','single')))) for r in rows})==count
            before=hashlib.sha256(predictions.read_bytes()).hexdigest()
            calls=agent.calls
            config['run']['on_existing']='resume'
            with patch('gambitbench.experiments.runner.make_agent_from_config',side_effect=AssertionError('Complete result was rerun')):
                try:
                    run_family_experiment(config)
                except ValueError as exc:
                    assert 'already completed' in str(exc),str(exc)
                else:
                    raise AssertionError('A completed run must be protected from reuse')
            assert hashlib.sha256(predictions.read_bytes()).hexdigest()==before
            assert agent.calls==calls
            labels=[json.loads(line) for line in (directory/'outcome_labels.jsonl').read_text().splitlines()]
            diagnostics=[json.loads(line) for line in (directory/'legality_diagnostics.jsonl').read_text().splitlines()]
            assert len(labels)==len(diagnostics)==count
            report['tracks'][key]={'conditions':count,'fixture_decisions':calls,'all_scored_expected':True,
                'completed_run_refused_without_new_calls':True,
                'resume_recomputed_conditions':0,'labels_and_diagnostics_saved':True}
            print(json.dumps({key:report['tracks'][key]}),flush=True)
    report['conditions']=sum(track['conditions'] for track in report['tracks'].values())
    report['passed']=report['conditions']==600
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=accept()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report),flush=True)


if __name__=='__main__':
    main()
