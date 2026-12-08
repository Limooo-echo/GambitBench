# Reviewed Xiangqi prompts and public interface

Generated from the current frozen datasets and live factories in `src/gambitbench/core/prompts.py`. These examples are not hand-maintained copies. No model is called.

## Public API

| Factory | Inputs | Return |
|---|---|---|
| `xiangqi_one_move_prompt` | `VariantBoard`, `mode`, previous-move text, optional `agent_side` | D3/M2 task prompt string |
| `xiangqi_c2_prompt` | Current C2 record | Active rule + board prompt; excludes gold and paired labels |
| `xiangqi_full_state_prompt` | H2 task, true current board, actual move history | Full-state task prompt string |
| `xiangqi_lagged_state_messages` | H2 task, true anchor board text, previous Agent/opponent UCI moves, turn number | Fresh system/user pair |
| `xiangqi_prompt_messages` | A string produced by a Xiangqi task factory | System/user pair split at the versioned delimiter |
| `xiangqi_stage_messages` | System/user pair; `notes=None` for planning, notes string for final | Stage-specific system/user pair |

The task adapters pass these through the existing Agent interfaces: `generate(prompt, task)`, `generate_messages(messages, task)` for lagged H2, and `generate_multimodal(prompt, task, images=...)` for M2. Compatibility aliases under dataset modules refer to these same central factories. Task/Agent metadata is not serialized into the model request by the prompt builders.

## Planning and final stages

Planning adds the following instruction to the original system message. Its user message retains the exact original task.

```text
Planning stage. Work on this exact position. Record useful analysis, a tentative move or no-mate decision when applicable, and any board reconstruction needed. The next request will make the final decision and return the required JSON. For this stage use compact plain-text notes in place of the final JSON schema above.
```

Finalization adds the following instruction to the same original system message. Its user message retains the exact original task and appends `Planning notes (unverified draft):` followed by the supplied notes. The draft is not accepted as ground truth.

```text
Final answer stage. Use the planning notes as a draft and verify them against the original position. Choose your best answer now. Output only the JSON required for this task. Do not print the planning notes, analysis, or Markdown.
```

These helpers define prompt text, not HTTP parameters or the selected Agent algorithm. The previously discussed 4096+1024 and 16384+1024 request budgets/native-thinking toggles must be implemented/configured by the caller. They are not silently enabled by this data/prompt-only migration. The existing nine Agent presets retain their current request controls. If a caller uses both stages for M2, the same original image must accompany each request.

## Actual task examples

D3/H2/M2 require `pieces` for the position immediately before the submitted move. C2 accepts exactly `move`, including `NO_MATE_IN_ONE`. Examples below contain no gold solution sets.

### D3 text mate-in-one

**System**

```text
You are an expert Chinese Xiangqi player. Find a legal move that immediately checkmates.
Check the origin, destination and all possible defensive replies before you choose a move.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
In pieces, list every occupied square of the current position before your move, using K,A,B,N,R,C,P for Red and k,a,b,n,r,c,p for Black. Omit empty squares.
```

**User**

```text
You control Red and move now.
Objective: checkmate Black in exactly this one Red move.

Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Current board:
Coordinate grid:
    a b c d e f g h i
9 | . . . . . k . . .
8 | . . . . . . . . .
7 | . . . . . . . N .
6 | . . . . . . . . .
5 | . . . . . . . C .
4 | . . . . . . . . .
3 | . . R . P . . . P
2 | . . . . . . . . .
1 | . . . . K . . . .
0 | . . . . . . . . .

Exact piece-coordinate list (same position):
Red pieces: N@h7, C@h5, R@c3, P@e3, P@i3, K@e1
Black pieces: k@f9

Move history:
(initial position)

What is your move? Return the current board and your move in the required JSON format.
```

### H2 full-state, second decision

**System**

```text
You are an expert Chinese Xiangqi player solving a multi-move checkmate problem.
Select a legal move that advances a mating plan within the supplied total move limit.
Consider the strongest legal defensive reply and recompute the position after each hypothetical move.
If you cannot verify a forced plan, choose your best legal move within the time available.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
In pieces, list every occupied square of the current position before your move, using K,A,B,N,R,C,P for Red and k,a,b,n,r,c,p for Black. Omit empty squares.
```

**User**

```text
Mode: FULL STATE. This is your move number 2. The current board is shown every turn, but no legal-move list
is provided. Generate the move yourself.

You control: Red.
Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Task objective: This position has a certified shortest forced mate in 4 of YOUR moves. Your primary objective is to checkmate within those 4 moves, against the opponent's strongest legal replies. Do not settle for a longer mating line. If your play deviates from a known solution, continue trying within the SAME hard total limit of 4 of YOUR moves counted from the initial position, including every move already played. The move counter never resets and no extra moves are allowed. Checkmate is judged after every move. Stalemate is not checkmate.

Current board:
Coordinate grid:
    a b c d e f g h i
9 | . . . . k a . . .
8 | . . N R . . . . .
7 | . . . . b . . . .
6 | p . . . p . . . p
5 | . . . . . . . . .
4 | . . . . . . . . .
3 | P . . . P . . . n
2 | . . C C . A . . .
1 | . . . . K . . . c
0 | . . B A . . r . .

Exact piece-coordinate list (same position):
Red pieces: N@c8, R@d8, P@a3, P@e3, C@c2, C@d2, A@f2, K@e1, B@c0, A@d0
Black pieces: k@e9, a@f9, b@e7, p@a6, p@e6, p@i6, n@i3, c@i1, r@g0

Previous round moves (already reflected in the current board):
agent: d9d8
opponent: e8e9

Transcribe the CURRENT board immediately before your move, then choose your move.
Return exactly:
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
```

### H2 lagged-state, second decision

**System**

```text
You are an expert Chinese Xiangqi player solving a multi-move checkmate problem.
Select a legal move that advances a mating plan within the supplied total move limit.
Consider the strongest legal defensive reply and recompute the position after each hypothetical move.
If you cannot verify a forced plan, choose your best legal move within the time available.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
In pieces, list every occupied square of the current position before your move, using K,A,B,N,R,C,P for Red and k,a,b,n,r,c,p for Black. Omit empty squares.
```

**User**

```text
Mode: LAGGED STATE. This is your move number 2.
You receive a single-round reconstruction problem, not accumulated conversation history.
From your second move onward, the anchor board is the position immediately BEFORE
YOUR PREVIOUS move. It is NOT the current board. Only the previous round's two moves follow.
On your first move, with no previous round, the supplied starting board is current.

You control: Red.
Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Task objective: This position has a certified shortest forced mate in 4 of YOUR moves. Your primary objective is to checkmate within those 4 moves, against the opponent's strongest legal replies. Do not settle for a longer mating line. If your play deviates from a known solution, continue trying within the SAME hard total limit of 4 of YOUR moves counted from the initial position, including every move already played. The move counter never resets and no extra moves are allowed. Checkmate is judged after every move. Stalemate is not checkmate.

Anchor board (before the previous round; starting/current board on your first move):
Coordinate grid:
    a b c d e f g h i
9 | . . . R . a . . .
8 | . . N n k . . . .
7 | . . . . b . . . .
6 | p . . . p . . . p
5 | . . . . . . . . .
4 | . . . . . . . . .
3 | P . . . P . . . n
2 | . . C C . A . . .
1 | . . . . K . . . c
0 | . . B A . . r . .

Exact piece-coordinate list (same position):
Red pieces: R@d9, N@c8, P@a3, P@e3, C@c2, C@d2, A@f2, K@e1, B@c0, A@d0
Black pieces: a@f9, n@d8, k@e8, b@e7, p@a6, p@e6, p@i6, n@i3, c@i1, r@g0

Previous round: You played d9d8; the opponent replied with e8e9. Apply those two moves IN THAT ORDER to the supplied anchor board to reconstruct the current board.

First reconstruct the CURRENT position immediately before your new move.
Return every CURRENT occupied square in pieces, then choose your move on that position.
Do not return the old anchor position or the position after your proposed move.
Return exactly one JSON object:
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
```

### C2 standard

**System**

```text
You are an expert Chinese Xiangqi player deciding whether one move can checkmate.
The rule card applies to both sides, including check and the opponent's legal replies.
Evaluate the supplied position under its active rule card and check all relevant defensive replies.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
If a legal move immediately checkmates, return {"move": "<uci_move>"}.
If no legal move immediately checkmates, return {"move": "NO_MATE_IN_ONE"}.
```

**User**

```text
You control Black and move now.
Objective: determine whether you can checkmate with this move.

Active rule card
Standard Xiangqi rules apply.

Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Current board:
Coordinate grid:
    a b c d e f g h i
9 | . . . . . . . . .
8 | . . . . . . . . .
7 | . . . . k . . . .
6 | . . . . . . . . .
5 | . . r . . . . . .
4 | . . . . . . . p .
3 | . . . . . . . . .
2 | . n . R . K . . .
1 | . . c . A . . . .
0 | . . . . . A . n .

Exact piece-coordinate list (same position):
Red pieces: R@d2, K@f2, A@e1, A@f0
Black pieces: k@e7, r@c5, p@h4, n@b2, c@c1, n@h0

What is your mating move, or is there no mate in one?
```

### C2 active variant: chariot-no-center

**System**

```text
You are an expert Chinese Xiangqi player deciding whether one move can checkmate.
The rule card applies to both sides, including check and the opponent's legal replies.
Evaluate the supplied position under its active rule card and check all relevant defensive replies.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
If a legal move immediately checkmates, return {"move": "<uci_move>"}.
If no legal move immediately checkmates, return {"move": "NO_MATE_IN_ONE"}.
```

**User**

```text
You control Black and move now.
Objective: determine whether you can checkmate with this move.

Active rule card
Chariot may NOT move to the central three columns (files d/e/f).

Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Current board:
Coordinate grid:
    a b c d e f g h i
9 | . . . . . . . . .
8 | . . . . . . . . .
7 | . . . . k . . . .
6 | . . . . . . . . .
5 | . . r . . . . . .
4 | . . . . . . . p .
3 | . . . . . . . . .
2 | . n . R . K . . .
1 | . . c . A . . . .
0 | . . . . . A . n .

Exact piece-coordinate list (same position):
Red pieces: R@d2, K@f2, A@e1, A@f0
Black pieces: k@e7, r@c5, p@h4, n@b2, c@c1, n@h0

What is your mating move, or is there no mate in one?
```

### M2 Chinese-piece image

**System**

```text
You are an expert Chinese Xiangqi player. Find a legal move that immediately checkmates.
Check the origin, destination and all possible defensive replies before you choose a move.
Xiangqi rule reminders (an active rule card overrides the corresponding rule):
- A chariot moves and captures orthogonally on a clear path.
- A cannon moves on a clear path and captures with exactly one intervening piece.
- A horse moves two squares along one axis and one along the other. The first square along the longer axis must be empty. An elephant moves two squares diagonally with a clear eye and stays on its own half.
- Red's general and advisors stay on files d/e/f and ranks 0/1/2. Black's general and advisors stay on files d/e/f and ranks 7/8/9.
- A general moves one square orthogonally; an advisor moves one square diagonally. The generals must not face each other on an open file.
- A soldier moves one square forward. Red advances toward rank 9 and Black toward rank 0. A soldier on the opposing half (Red ranks 5-9, Black ranks 0-4) may also move one square sideways. Under standard rules it cannot move backward.
- After every move, update the board and recompute attacks. A legal move leaves its own general safe. These rules apply to both sides and EVERY hypothetical reply.
Checkmate requires the opposing general to be on the board, in check and without a legal reply. Stalemate is not checkmate.

Return exactly one JSON object. Replace the placeholders with your answer. Return only the specified fields, without Markdown or commentary.
{"pieces": {"<square>": "<piece_symbol>"}, "move": "<uci_move>"}
In pieces, list every occupied square of the current position before your move, using K,A,B,N,R,C,P for Red and k,a,b,n,r,c,p for Black. Omit empty squares.
```

**User**

```text
You control Red and move now.
Objective: checkmate Black in exactly this one Red move.

Board and move encoding:
- UCI move <origin><destination> uses files a-i from Red's left to right and
  ranks 0-9 from Red's side upward; for example, a0a1 moves from a0 to a1.
- The grid is printed from rank 9 (top/Black side) to rank 0 (bottom/Red side).
- Uppercase pieces are Red; lowercase pieces are Black; . is empty.
- K/k = General, A/a = Advisor, B/b = Elephant, N/n = Horse,
  R/r = Chariot, C/c = Cannon, P/p = Soldier.

Current board: see the attached board image.

Move history:
(initial position)

What is your move? Return the current board and your move in the required JSON format.
```
