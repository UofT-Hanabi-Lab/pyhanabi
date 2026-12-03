"""V25 (V6 + V15), built the way V19 is: V15's turn pipeline unchanged, with
the intentional-hint stage replaced by one scored with ``pretend_v15``
(discard hints rejected under 4 tokens) that, like V6, gives the best *play*
hint whenever any play hint is legal and falls back to discard hints only
otherwise.
"""

from players.self_intentional import (
    Action,
    Color,
    SelfIntentionalPlayer,
    format_intention,
)
from utils import Intent, pretend_v15


class V25Player(SelfIntentionalPlayer):
    def __init__(self, name, pnr, **kwargs):
        kwargs["version"] = 15
        super().__init__(name, pnr, **kwargs)

    def give_intentional_hint_v15(
        self, nr, hands, knowledge, trash, board, hints, num_players, result,
        ignore_dead=False,
    ):
        redundant_hints = []
        play_hints = []
        valid = []

        intents_for_next = self._create_intents(
            hands[self._next_pnr] if num_players > 2 else hands[(self.pnr + 1) % 2],
            board, trash,
        )
        self.explanation.append(
            ["Intentions for next player"]
            + list(map(format_intention, intents_for_next))
        )
        intents_for_sub = None
        if num_players > 2:
            intents_for_sub = self._create_intents(hands[self._sub_pnr], board, trash)
            self.explanation.append(
                ["Intentions for subsequent player"]
                + list(map(format_intention, intents_for_sub))
            )

        if hints > 0:
            for hintee_id in range(num_players):
                if hintee_id == nr:
                    continue
                if num_players == 2 or hintee_id == self._next_pnr:
                    hintee_intentions = intents_for_next
                else:
                    hintee_intentions = intents_for_sub

                candidates = [(Action.ActionType.HINT_COLOR, c) for c in Color]
                candidates += [(Action.ActionType.HINT_NUMBER, r) for r in range(1, 6)]
                for hint_action in candidates:
                    isvalid, score, expl = pretend_v15(
                        hint_action,
                        knowledge[hintee_id],
                        hintee_intentions,
                        hands[hintee_id],
                        board,
                        trash,
                        hints,
                        ignore_dead,
                    )
                    if hint_action[0] == Action.ActionType.HINT_COLOR:
                        label = hint_action[1].display_name
                        self.explanation.append(
                            ["Prediction for: Hint Color " + label]
                            + list(map(format_intention, expl))
                        )
                    else:
                        label = hint_action[1]
                        self.explanation.append(
                            ["Prediction for: Hint Rank " + str(label)]
                            + list(map(format_intention, expl))
                        )
                    if isvalid:
                        valid.append((hint_action, score, hintee_id))
                        if Intent.PLAY in expl:
                            play_hints.append((hint_action, score, hintee_id))
                        self.valid_hints.append((label, hintee_id, score))
                    if expl == ["No new information"]:
                        redundant_hints.append((hint_action, hintee_id))
                        self.redun_hints.append((label, hintee_id, score))

            if valid and not result:
                self.intent = "Discard"
                if play_hints:
                    valid = play_hints
                    self.intent = "Play"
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
