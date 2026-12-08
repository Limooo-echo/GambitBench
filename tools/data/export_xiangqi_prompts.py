"""Export actual reviewed Xiangqi prompt factories without a model call."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src'))
from gambitbench.core.prompts import (
    xiangqi_one_move_prompt, xiangqi_c2_prompt, xiangqi_full_state_prompt,
    xiangqi_lagged_state_messages, xiangqi_prompt_messages, xiangqi_stage_messages,
    XIANGQI_PLAN_INSTRUCTION, XIANGQI_FINAL_INSTRUCTION,
)
from gambitbench.datasets.xiangqi.dataset import xiangqi_task_from_dict
from gambitbench.datasets.xiangqi.schema import FAMILY_PATHS, load_records, fen_to_board
from gambitbench.datasets.xiangqi.text_encoding import board_state_text
from gambitbench.datasets.xiangqi.variants.board import VariantBoard


def export() -> str:
    d3=load_records(FAMILY_PATHS['xiangqi-mate-in-one'])[0]
    h2=load_records(FAMILY_PATHS['xiangqi-history'])[0]
    c2=load_records(FAMILY_PATHS['xiangqi-rule-variants'])
    scenario=next(row['scenario_id'] for row in c2 if row['c2_cell']=='11')
    pair=sorted([row for row in c2 if row['scenario_id']==scenario],key=lambda row:row['ruleset']!='standard')
    initial,color=fen_to_board(d3['fen'])
    board=VariantBoard(initial,[])
    htask=xiangqi_task_from_dict(h2)
    anchor,_=fen_to_board(h2['fen'])
    hboard=VariantBoard(anchor,[])
    previous=[]
    for side,move_text in [(1,h2['shortest_line_uci'][0]),(-1,h2['shortest_line_uci'][1])]:
        hboard.apply(next(move for move in hboard.legal_moves(side) if move.to_uci()==move_text))
        previous.append({'actor':'agent' if side==1 else 'opponent','uci':move_text})
    cases=[
        ('D3 text mate-in-one',xiangqi_prompt_messages(xiangqi_one_move_prompt(board,'text',''))),
        ('H2 full-state, second decision',xiangqi_prompt_messages(xiangqi_full_state_prompt(htask,hboard,previous))),
        ('H2 lagged-state, second decision',xiangqi_lagged_state_messages(htask,board_state_text(anchor),
              agent_uci=previous[0]['uci'],opponent_uci=previous[1]['uci'],turn_number=2)),
        ('C2 standard',xiangqi_prompt_messages(xiangqi_c2_prompt(pair[0]))),
        ('C2 active variant: '+pair[1]['ruleset'],xiangqi_prompt_messages(xiangqi_c2_prompt(pair[1]))),
        ('M2 Chinese-piece image',xiangqi_prompt_messages(xiangqi_one_move_prompt(board,'chinese-piece-image',''))),
    ]
    output=['# Reviewed Xiangqi prompts and public interface\n',
    'Generated from the current frozen datasets and live factories in `src/gambitbench/core/prompts.py`. '
    'These examples are not hand-maintained copies. No model is called.\n',
    '## Public API\n',
    '| Factory | Inputs | Return |\n|---|---|---|\n'
    '| `xiangqi_one_move_prompt` | `VariantBoard`, `mode`, previous-move text, optional `agent_side` | D3/M2 task prompt string |\n'
    '| `xiangqi_c2_prompt` | Current C2 record | Active rule + board prompt; excludes gold and paired labels |\n'
    '| `xiangqi_full_state_prompt` | H2 task, true current board, actual move history | Full-state task prompt string |\n'
    '| `xiangqi_lagged_state_messages` | H2 task, true anchor board text, previous Agent/opponent UCI moves, turn number | Fresh system/user pair |\n'
    '| `xiangqi_prompt_messages` | A string produced by a Xiangqi task factory | System/user pair split at the versioned delimiter |\n'
    '| `xiangqi_stage_messages` | System/user pair; `notes=None` for planning, notes string for final | Stage-specific system/user pair |\n',
    'The task adapters pass these through the existing Agent interfaces: `generate(prompt, task)`, '
    '`generate_messages(messages, task)` for lagged H2, and `generate_multimodal(prompt, task, images=...)` for M2. '
    'Compatibility aliases under dataset modules refer to these same central factories. '
    'Task/Agent metadata is not serialized into the model request by the prompt builders.\n',
    '## Planning and final stages\n',
    'Planning adds the following instruction to the original system message. Its user message retains the exact original task.\n',
    '```text\n'+XIANGQI_PLAN_INSTRUCTION+'\n```\n',
    'Finalization adds the following instruction to the same original system message. Its user message retains the exact original task '
    'and appends `Planning notes (unverified draft):` followed by the supplied notes. The draft is not accepted as ground truth.\n',
    '```text\n'+XIANGQI_FINAL_INSTRUCTION+'\n```\n',
    'These helpers define prompt text, not HTTP parameters or the selected Agent algorithm. '
    'The previously discussed 4096+1024 and 16384+1024 request budgets/native-thinking toggles '
    'must be implemented/configured by the caller. They are not silently enabled by this data/prompt-only migration. '
    'The existing nine Agent presets retain their current request controls. '
    'If a caller uses both stages for M2, the same original image must accompany each request.\n',
    '## Actual task examples\n',
    'D3/H2/M2 require `pieces` for the position immediately before the submitted move. '
    'C2 accepts exactly `move`, including `NO_MATE_IN_ONE`. Examples below contain no gold solution sets.\n']
    for title,messages in cases:
        output.append('### '+title+'\n')
        for message in messages:
            output.append('**'+message['role'].title()+'**\n\n```text\n'+message['content']+'\n```\n')
    return '\n'.join(output)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'docs/xiangqi-prompts.md')
    args=parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(export(),encoding='utf-8',newline='\n')
    print(args.output)


if __name__=='__main__':
    main()
