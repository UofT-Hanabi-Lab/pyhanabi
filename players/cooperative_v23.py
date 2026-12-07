"""V23 (V22 + V16), i.e. V16 + V6 + V15.

Built the way V19 is built from V17 and V18: one turn pipeline in which each
stage comes from the version it is borrowed from, every stage gated by
``if not result``. The pipeline is V16's turn (``CooperativeHintPlayer``):

  1. receive hint / play or discard / pending V16 follow-up   (V16)
  2. intentional hint                                          (V22 = V6 + V15)
     or V16 starter in its place, if at least as good          (V16)
  3. at max tokens: redundant hint, else random hint           (baseline)

The intentional hint is scored with V15's ``pretend_v15``: discard-intention
hints are rejected when fewer than 4 hint tokens remain. Among the legal
hints, V6's rule picks the choice: the best *play* hint wins whenever any
play hint is legal; discard hints are only a fallback.

V16's starter is compared against that same V22 (V6+V15) baseline, so a starter is
only given when it is at least as good as what V22 would have said.

Follow-up legality uses baseline ``pretend`` (as in V21): V15's low-token
discard gate must not block completing a collaboration that A already started.
"""

from players.cooperative_hints import CooperativeHintPlayer, _action_to_hint
from players.self_intentional import Action, Color, format_intention
from utils import Intent, pretend, pretend_v15


class CooperativeV23Player(CooperativeHintPlayer):
    """V23: V16 collaborative hints on top of V22 (V6 play preference + V15 scoring)."""

    def __init__(self, name, pnr, cooperative=True):
        super().__init__(name, pnr, cooperative=cooperative)
        # cooperative=False falls back to V15's turn in SelfIntentionalPlayer.
        self.version = 15

    # --- scoring: V15 legality/score, plus V6's is_play flag ---------------

    def _score_hint_play(
        self, hint, knowledge, intentions, hand, board, trash, hints
    ):
        isvalid, score, expl = pretend_v15(
            hint, knowledge, intentions, hand, board, trash, hints
        )
        # pretend_v15 only appends Intent.PLAY for an aligned play, so for a
        # valid hint this is exactly pretend_v6's is_play.
        is_play = bool(isvalid) and Intent.PLAY in expl
        return isvalid, score, expl, is_play

    def _score_hint(self, hint, knowledge, intentions, hand, board, trash, hints):
        isvalid, score, expl, _is_play = self._score_hint_play(
            hint, knowledge, intentions, hand, board, trash, hints
        )
        return isvalid, score, expl

    def _pick_baseline(self, valid):
        # V6: play hints first, else the best of what is left. Stable sort
        # keeps enumeration order on ties.
        plays = [v for v in valid if v[3]]
        pool = plays if plays else valid
        return sorted(pool, key=lambda x: x[1], reverse=True)[0]

    # --- intentional hint: give_intentional_hint_v6 with the V15 scorer ----

    def _give_intentional(
        self, nr, hands, knowledge, trash, board, hints, num_players, result
    ):
        redundant_hints = []
        if num_players == 2:
            intents_for_next = self._create_intents(
                hands[(self.pnr + 1) % 2], board, trash
            )
            self.explanation.append(
                ["Intentions for next player"]
                + list(map(format_intention, intents_for_next))
            )
            intents_for_sub = None
        else:
            intents_for_next = self._create_intents(hands[self._next_pnr], board, trash)
            self.explanation.append(
                ["Intentions for next player"]
                + list(map(format_intention, intents_for_next))
            )
            intents_for_sub = self._create_intents(hands[self._sub_pnr], board, trash)
            self.explanation.append(
                ["Intentions for subsequent player"]
                + list(map(format_intention, intents_for_sub))
            )

        if hints <= 0:
            self.intent = None
            return result, redundant_hints

        play_hints = []
        discard_hints = []
        for hintee_id in range(num_players):
            if hintee_id == nr:
                continue
            if num_players == 2 or hintee_id == self._next_pnr:
                hintee_intentions = intents_for_next
            else:
                hintee_intentions = intents_for_sub

            candidates = [
                ((Action.ActionType.HINT_COLOR, c), "Hint Color " + c.display_name)
                for c in Color
            ] + [
                ((Action.ActionType.HINT_NUMBER, r), "Hint Rank " + str(r))
                for r in range(1, 6)
            ]
            for hint_action, label in candidates:
                isvalid, score, expl, isplay = self._score_hint_play(
                    hint_action,
                    knowledge[hintee_id],
                    hintee_intentions,
                    hands[hintee_id],
                    board,
                    trash,
                    hints,
                )
                self.explanation.append(
                    ["Prediction for: " + label] + list(map(format_intention, expl))
                )
                if hint_action[0] == Action.ActionType.HINT_NUMBER:
                    shown = hint_action[1]
                else:
                    shown = hint_action[1].display_name
                if isvalid:
                    if isplay:
                        play_hints.append((hint_action, score, hintee_id))
                    else:
                        discard_hints.append((hint_action, score, hintee_id))
                    self.valid_hints.append((shown, hintee_id, score))
                if expl == ["No new information"]:
                    redundant_hints.append((hint_action, hintee_id))
                    self.redun_hints.append((shown, hintee_id, score))

        if (play_hints or discard_hints) and not result:
            if play_hints:
                valid = play_hints
                self.intent = "Play"
            else:
                valid = discard_hints
                self.intent = "Discard"
            valid.sort(key=lambda x: x[1], reverse=True)
            selected_action, _, hintee_id = valid[0]
            if selected_action[0] is Action.ActionType.HINT_COLOR:
                result = Action(
                    Action.ActionType.HINT_COLOR,
                    pnr=hintee_id,
                    col=Color(selected_action[1]),
                )
            else:
                result = Action(
                    Action.ActionType.HINT_NUMBER,
                    pnr=hintee_id,
                    num=selected_action[1],
                )
        if not result:
            self.intent = None
        return result, redundant_hints

    # --- follow-up legality: baseline pretend, as in V21 -------------------

    def _followup_ok(self, follow, nr, hands, knowledge, trash, board):
        target = follow.pnr
        if target is None or target == nr or not hands[target]:
            return False
        intentions = self._create_intents(hands[target], board, trash)
        hint = _action_to_hint(follow)
        isvalid, _, _, _ = pretend(
            hint, knowledge[target], intentions, hands[target], board, trash
        )
        return isvalid
