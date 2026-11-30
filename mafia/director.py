"""Director: step-based game flow shared by the web server, CLI and simulator.

Owner: Fatema   Milestone: M1

The whole game is one generator. It runs AI turns itself and PAUSES whenever the
human has to choose, returning a Pending request. It never blocks on input and
never touches a UI, so an HTTP server can resume it one request at a time:

    d = Director.create(seed=7, human=True, human_role=DETECTIVE)
    step = d.advance()                 # runs until the human is needed
    while not step.done:
        step = d.submit(choose(step.pending))
    print(step.winner)

Each Step carries `items`: everything that happened since the last call, in
order (Message, Event, VoteResult, ProbeResult, GameOver).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence, Union

from .agents.bayesian import BayesianAgent
from .agents.base import Agent
from .core.config import DETECTIVE, DOCTOR, MAFIA, GameConfig
from .core.events import (Event, GameOver, Message, NightActions, NightMove,
                          Observation, Phase, ProbeResult, Speech, Vote)
from .core.game import Game, GameResult

SPEECH_KINDS = {"accuse", "defend", "claim", "pass", "stand"}
_NOTHING = object()


@dataclass(frozen=True)
class Pending:
    """What the human must decide next."""
    kind: str                     # night_kill | night_protect | night_probe |
                                  # speak | reply | vote
    seat: int
    options: tuple[int, ...]      # legal targets
    round: int = 0                # speak: 1 or 2
    challenger: int = -1          # reply: who accused / claimed against you
    challenge: str = ""           # reply: "accuse" | "claim"
    votes: tuple[tuple[int, int], ...] = ()   # vote: votes cast so far
    can_abstain: bool = False
    forbidden: int = -1           # night_protect: seat you may not guard again
    hint: Optional[NightMove] = None   # night_kill: your Mafia partner's suggestion
    quote: str = ""               # reply: what was said to you...
    quote_why: str = ""           # ...and the reason given
    verdict: str = ""             # reply to a Detective claim: "mafia" | "innocent"


@dataclass
class Step:
    items: list[Any] = field(default_factory=list)
    pending: Optional[Pending] = None
    winner: Optional[str] = None

    @property
    def done(self) -> bool:
        return self.pending is None


AgentSpec = Union[type, tuple]    # a class, or (class, kwargs)
Assign = Callable[[int, int], AgentSpec]   # (seat, role) -> AgentSpec


def agent_seed(game_seed: int, seat: int) -> int:
    """Per-seat seed so agents never share or disturb each other's randomness."""
    return (game_seed * 1_000_003 + seat * 7_919 + 17) & 0x7FFFFFFF


class Director:
    def __init__(self, game: Game, agents: Mapping[int, Agent],
                 human: Optional[int] = None,
                 advisor: Optional[Agent] = None,
                 day_hook: Optional[Callable[[Game, Mapping[int, Agent]], None]] = None,
                 narrate: bool = False, pause_phases: bool = False) -> None:
        self.narrate = narrate      # also emit secret night moves (for the UI)
        self.pause_phases = pause_phases   # spectators: stop at each phase boundary
        self.game = game
        self.agents = dict(agents)
        self.human = human
        self.advisor = advisor
        self.day_hook = day_hook
        self.rng = random.Random(game.seed ^ 0x5EED)
        self.result: Optional[GameResult] = None
        self._cursor = 0
        self._out: list[Any] = []
        self._pending: Optional[Pending] = None
        self._flow = self._run()
        self._started = False
        self._finished = False
        for seat, ag in self.agents.items():
            ag.reset(game.observation(seat))
        if advisor is not None and human is not None:
            advisor.reset(game.observation(human))

    # ------------------------------------------------------------ factories
    @classmethod
    def create(cls, seed: int = 0, human: bool = False,
               human_role: Optional[int] = None, human_name: str = "You",
               assign: Optional[Assign] = None,
               config: Optional[GameConfig] = None,
               day_hook=None, narrate: bool = False,
               pause_phases: bool = False,
               names: Optional[Sequence[str]] = None) -> "Director":
        game = Game(config, seed, human_name if human else None,
                    human_role if human else None, names)
        assign = assign or (lambda seat, role: BayesianAgent)
        agents: dict[int, Agent] = {}
        for seat in range(game.n):
            if human and seat == 0:
                continue
            spec = assign(seat, game.roles[seat])
            klass, kw = spec if isinstance(spec, tuple) else (spec, {})
            agents[seat] = klass(seat, agent_seed(seed, seat), **kw)
        advisor = BayesianAgent(0, agent_seed(seed, 0)) if human else None
        return cls(game, agents, 0 if human else None, advisor, day_hook, narrate,
                   pause_phases)

    # ------------------------------------------------------------ public API
    def advance(self) -> Step:
        """Run until the human is needed or the game ends."""
        if not self._started:
            self._started = True
            return self._resume(_NOTHING)
        return Step([], self._pending, self.result.winner if self._finished else None)

    def submit(self, action: Any) -> Step:
        """Answer the current Pending and keep going."""
        if self._pending is None:
            raise RuntimeError("nothing to submit: no pending request")
        self._validate(self._pending, action)
        return self._resume(action)

    def run_to_end(self) -> GameResult:
        """AI-only games."""
        if self.human is not None:
            raise RuntimeError("run_to_end needs an all-AI table")
        step = self.advance()
        while not step.done:
            step = self.submit(None)       # only "continue" pauses can occur
        return self.result

    def observation(self) -> Optional[Observation]:
        """The human's own view (for the UI)."""
        return None if self.human is None else self.game.observation(self.human)

    def advisor_beliefs(self):
        """Posterior the advisor holds for the human, or None."""
        if self.advisor is None or not self.game.alive[self.human]:
            return None
        return self.advisor.beliefs(self.game.observation(self.human))

    def mind(self, seat: int):
        """(posterior, observation) for a seat's own belief, or None if that
        brain keeps none. The human's seat answers with the advisor."""
        ag = self.advisor if seat == self.human else self.agents.get(seat)
        if ag is None:
            return None
        obs = self.game.observation(seat)
        B = ag.beliefs(obs)
        return None if B is None else (B, obs)

    def brain_of(self, seat: int) -> Optional[Agent]:
        return self.agents.get(seat)

    # ------------------------------------------------------------- internals
    def _resume(self, action) -> Step:
        try:
            p = next(self._flow) if action is _NOTHING else self._flow.send(action)
            self._pending = p
        except StopIteration:
            self._pending = None
            self._finished = True
        step = Step(self._out, self._pending,
                    self.result.winner if self._finished else None)
        self._out = []
        return step

    def _ask(self, pending: Pending):
        action = yield pending
        return action

    def _sync(self) -> None:
        g = self.game
        new = g.log[self._cursor:]
        self._cursor = len(g.log)
        for ev in new:
            self._out.append(ev)
            for seat, ag in self.agents.items():
                if g.alive[seat]:
                    ag.observe(ev)
            if self.advisor is not None and g.alive[self.human]:
                self.advisor.observe(ev)

    def _emit(self, seat: int, rnd: int, sp: Speech) -> None:
        self._out.append(Message(seat, rnd, sp))

    # ------------------------------------------------------------------ flow
    def _run(self):
        g = self.game
        while g.winner() is None and g.day < g.config.max_days:
            g.start_night()
            self._out.append(Phase("night", g.day))
            yield from self._night()
            self._sync()
            if g.winner():
                break
            if self.pause_phases:
                yield Pending("continue", -1, ())
            yield from self._day()
            self._sync()
            if self.day_hook:
                self.day_hook(g, self.agents)
        self.result = g.result()
        self._out.append(GameOver(self.result.winner, g.day, self.result.timed_out))

    def _night(self):
        g = self.game
        alive = g.alive_ids()
        mafia = g.seats_with(MAFIA)
        doc = next(iter(g.seats_with(DOCTOR)), None)
        det = next(iter(g.seats_with(DETECTIVE)), None)

        moves: dict[str, NightMove] = {}
        why = lambda seat, kind, tgt: (                      # noqa: E731
            self.agents[seat].night_reason(g.observation(seat), kind, tgt)
            if self.narrate else "")

        if self.human in mafia:
            opts = tuple(s for s in alive if g.roles[s] != MAFIA)
            hint = None
            partner = next((m for m in mafia if m != self.human), None)
            if partner is not None and self.narrate:
                tgt = self.agents[partner].night_kill(g.observation(partner))
                hint = NightMove(partner, tgt, why(partner, "kill", tgt))
            kill = yield from self._ask(Pending("night_kill", self.human, opts,
                                                hint=hint))
        else:
            kill = self.agents[mafia[0]].night_kill(g.observation(mafia[0]))
            moves["kill"] = NightMove(mafia[0], kill, why(mafia[0], "kill", kill))

        protect = -1
        if doc is not None:
            if doc == self.human:
                opts = tuple(s for s in alive if s != g.last_protect)
                protect = yield from self._ask(Pending(
                    "night_protect", doc, opts, forbidden=g.last_protect))
            else:
                protect = self.agents[doc].night_protect(g.observation(doc))
                moves["protect"] = NightMove(doc, protect, why(doc, "protect", protect))

        probe = -1
        if det is not None:
            done = {r.target for r in g.probes.get(det, ())}
            opts = tuple(s for s in alive if s != det and s not in done)
            if opts:
                if det == self.human:
                    probe = yield from self._ask(Pending("night_probe", det, opts))
                else:
                    probe = self.agents[det].night_probe(g.observation(det))
                    if probe >= 0:
                        moves["probe"] = NightMove(det, probe, why(det, "probe", probe))

        if self.narrate:
            self._out.append(NightActions(
                g.day, moves.get("kill") or NightMove(self.human, kill, ""),
                moves.get("protect") or (NightMove(self.human, protect) if protect >= 0 and doc == self.human else None),
                moves.get("probe") or (NightMove(self.human, probe) if probe >= 0 and det == self.human else None)))
        res = g.resolve_night(kill, protect, probe)
        self._out.append(Phase("dawn", g.day))
        self._sync()
        if res.probe is not None:
            if det == self.human:
                self._out.append(res.probe)
                if self.advisor is not None:
                    self.advisor.observe_probe(res.probe)
            else:
                self.agents[det].observe_probe(res.probe)

    def _day(self):
        g = self.game
        order = g.alive_ids()
        start = self.rng.randrange(len(order))
        seq = order[start:] + order[:start]
        self._out.append(Phase("day", g.day))

        for rnd in (1, 2):
            if rnd == 2:
                self._out.append(Phase("round2", g.day))
            for seat in seq:
                if not g.alive[seat]:
                    continue
                skip = rnd == 2 and self.rng.random() > 0.7
                if skip and seat != self.human:
                    continue
                if seat == self.human:
                    opts = tuple(s for s in g.alive_ids() if s != seat)
                    sp = yield from self._ask(Pending("speak", seat, opts, round=rnd))
                else:
                    sp = self.agents[seat].speak(g.observation(seat), rnd)
                self._emit(seat, rnd, sp)
                g.apply_speech(seat, sp)
                self._sync()
                if (sp.kind in ("accuse", "claim") and g.alive[sp.target]
                        and sp.target != seat and self.rng.random() < 0.85):
                    who = sp.target
                    if who == self.human:
                        opts = tuple(s for s in g.alive_ids() if s != who)
                        rp = yield from self._ask(Pending(
                            "reply", who, opts, challenger=seat,
                            challenge=sp.kind, quote=sp.text, quote_why=sp.why,
                            verdict=sp.verdict))
                    else:
                        rp = self.agents[who].reply(g.observation(who), seat, sp.kind)
                    self._emit(who, rnd, rp)
                    g.apply_speech(who, rp)
                    self._sync()

        if self.pause_phases:
            yield Pending("continue", -1, ())
        votes: list[tuple[int, int]] = []
        self._out.append(Phase("vote", g.day))
        for seat in seq:
            if not g.alive[seat]:
                continue
            if seat == self.human:
                opts = tuple(s for s in g.alive_ids() if s != seat)
                v = yield from self._ask(Pending(
                    "vote", seat, opts, votes=tuple(votes), can_abstain=True))
            else:
                v = self.agents[seat].vote(g.observation(seat), tuple(votes))
            votes.append((seat, v.target))
            if v.target < 0:
                self._emit(seat, 0, Speech("abstain", text="I abstain.", why=v.why))
            g.apply_vote(seat, v)
            self._sync()
        res = g.tally(votes)
        self._sync()                 # the death event comes first...
        self._out.append(res)        # ...so the tally card can show the role

    # ------------------------------------------------------------ validation
    def _validate(self, p: Pending, a: Any) -> None:
        if p.kind == "continue":
            return
        if p.kind in ("night_kill", "night_protect", "night_probe"):
            if not isinstance(a, int) or isinstance(a, bool):
                raise ValueError("expected a seat number")
            if a not in p.options and not (p.kind == "night_protect" and a == -1):
                raise ValueError(f"{a} is not a legal choice: {p.options}")
        elif p.kind == "speak":
            if not isinstance(a, Speech) or a.kind not in SPEECH_KINDS:
                raise ValueError("expected a Speech (accuse/defend/claim/pass)")
            if a.kind in ("accuse", "claim") and a.target not in p.options:
                raise ValueError(f"illegal target {a.target}")
            if a.kind == "defend" and a.target not in p.options + (p.seat,):
                raise ValueError(f"illegal target {a.target}")
            if a.kind == "claim" and a.verdict not in ("mafia", "innocent"):
                raise ValueError("claim needs verdict 'mafia' or 'innocent'")
        elif p.kind == "reply":
            if not isinstance(a, Speech) or a.kind != "reply":
                raise ValueError("expected a Speech of kind 'reply'")
            if a.counter is not None and a.counter[0] not in p.options:
                raise ValueError(f"illegal counter-accusation {a.counter[0]}")
        elif p.kind == "vote":
            if not isinstance(a, Vote):
                raise ValueError("expected a Vote")
            if a.target != -1 and a.target not in p.options:
                raise ValueError(f"illegal vote {a.target}")
