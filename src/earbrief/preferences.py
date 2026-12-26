"""Typed preferences: plain English in, inspectable rules out (design section 9).

The feedback page sends what the listener typed here. It is stored verbatim in
``preferences.text_raw``, and an AI step turns it into rules in
``parsed_rules``, which the page shows back and lets the listener switch off one
at a time:

.. code-block:: json

    {"scope": {"topic": "transfer_rumors"}, "action": "multiply_score", "factor": 0.3}
    {"scope": {"claim_type": "opinion"}, "action": "exclude"}
    {"scope": {"entity": "Arsenal"}, "action": "add_score", "value": 0.15}
    {"scope": {"global": true}, "action": "style", "note": "explain the why, skip the score"}

``style`` rules go into the script prompt. The rest apply at selection
(:mod:`earbrief.rank`): ``exclude`` takes matching stories out of the pool,
``multiply_score`` and ``add_score`` change a story's score.

**The model proposes, this module decides.** Every rule the model returns is
checked against the shapes above, with bounds, and anything else is dropped. The
same check runs on rules read back from the table, so a hand-edited row cannot
feed ranking a factor of 1e9.

**The text is never lost.** If no provider is configured, the call fails or the
reply is unusable, the row is still written with no rules, and the page says so.

Rules are the listener's own words and the strongest signal there is (section 9,
"Signal strength"). The learned profile, when it exists, never rewrites them.

**Setup uses this parser too** (section 9.0: "one code path, not two"). The
setup conversation's answer is sent with ``"setup": true``, and the reply then
also carries ``interests``, what the listener wants to hear as short phrases in
their own words, and ``interest_topics``, the topic labels those cover.
:mod:`earbrief.profile` embeds the phrases into the seed profile and turns the
labels into bandit priors. A feedback reply carries neither, and any it does
carry are ignored.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from sqlalchemy import Connection, text

from earbrief.listeners import PRIMARY
from earbrief.llm import LLMClient, LLMRequest, TokenBudget
from earbrief.normalize import CLAIM_TYPES

log = logging.getLogger(__name__)

TASK = "preferences"
ACTIONS = frozenset({"multiply_score", "add_score", "exclude", "style"})
SCOPES = frozenset({"topic", "claim_type", "entity", "global"})
#: ``multiply_score`` factors allowed. Zero is ``exclude``, which says so.
MIN_FACTOR, MAX_FACTOR = 0.05, 3.0
#: ``add_score`` values allowed. The whole section 7 score is in [0, 1].
MAX_ADD = 0.5
MAX_NOTE = 300
MAX_SCOPE_VALUE = 80
MAX_TEXT = 2000
#: How far back the topic vocabulary given to the parser reaches.
TOPIC_DAYS = 30
MAX_TOPICS = 200
#: Setup answers are longer than feedback: two questions, a list each.
MAX_SETUP_TEXT = 4000
MAX_INTERESTS = 30
MAX_INTEREST = 200
#: The two questions the setup conversation asks (section 9.0), as they head
#: each answer in the text sent to the parser and stored in ``text_raw``.
SETUP_WANT = "What I want to hear most mornings:"
SETUP_DONT_WANT = "What I don't want:"


def snake(value: str) -> str:
    """A topic in the form normalize gives them: lowercase words joined by ``_``."""
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")


class Rankable(Protocol):
    """What a rule can be matched against: a ranking candidate."""

    @property
    def topics(self) -> Sequence[str]: ...

    @property
    def claim_type(self) -> str: ...

    @property
    def entities(self) -> Sequence[Mapping[str, Any]]: ...


@dataclass(frozen=True)
class Rule:
    """One validated rule. ``scope`` is ``(kind, value)``; ``global`` has no value."""

    scope: tuple[str, str | None]
    action: str
    factor: float | None = None
    value: float | None = None
    note: str | None = None
    active: bool = True

    def matches(self, story: Rankable) -> bool:
        kind, wanted = self.scope
        if kind == "global":
            return True
        if kind == "topic":
            return any(snake(t) == wanted for t in story.topics)
        if kind == "claim_type":
            return story.claim_type == wanted
        assert wanted is not None
        names = (e.get("name") for e in story.entities if isinstance(e, Mapping))
        return any(isinstance(n, str) and n.casefold() == wanted.casefold() for n in names)

    def to_json(self) -> dict[str, Any]:
        kind, wanted = self.scope
        out: dict[str, Any] = {
            "scope": {kind: True if kind == "global" else wanted},
            "action": self.action,
        }
        if self.factor is not None:
            out["factor"] = self.factor
        if self.value is not None:
            out["value"] = self.value
        if self.note is not None:
            out["note"] = self.note
        out["active"] = self.active
        return out

    def describe(self) -> str:
        """The rule in a short line of English, for the feedback page."""
        kind, wanted = self.scope
        target = {
            "global": "every story",
            "topic": f"topic “{wanted}”",
            "claim_type": f"{wanted} stories",
            "entity": f"stories about {wanted}",
        }[kind]
        if self.action == "exclude":
            return f"Leave out {target}"
        if self.action == "multiply_score":
            return f"Score {target} times {self.factor:g}"
        if self.action == "add_score":
            return f"Score {target} {self.value:+g}"
        return f"Script style: {self.note}"

    def plain(self) -> str:
        """The rule as a listener reads it on ``/account/mix``: no numbers, no jargon.

        ``/feedback`` and the admin page keep :meth:`describe`.
        """
        if self.action == "style":
            note = self.note or ""
            return note[:1].upper() + note[1:]
        kind, value = self.scope
        if kind == "global":
            target = "everything"
        elif kind == "topic":
            target = (value or "").replace("_", " ")
        elif kind == "claim_type":
            target = f"{(value or '').replace('_', ' ')} stories"
        else:
            target = value or ""
        if self.action == "exclude":
            return f"No {target}"
        # A factor of 1 and an addition of 0 change nothing, so they are neither more nor less.
        neutral = 1.0 if self.action == "multiply_score" else 0.0
        amount = self.factor if self.action == "multiply_score" else self.value
        assert amount is not None
        if amount == neutral:
            return f"The same amount of {target}"
        return f"{'More' if amount > neutral else 'Less'} {target}"


def _number(value: Any) -> float | None:
    # bool is an int subclass; True is not a factor.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def rule_from_json(raw: Any) -> Rule | None:
    """The rule ``raw`` describes, or None if it is not one this system applies."""
    if not isinstance(raw, dict):
        return None
    scope = raw.get("scope")
    action = raw.get("action")
    if not isinstance(scope, dict) or len(scope) != 1 or action not in ACTIONS:
        return None
    ((kind, wanted),) = scope.items()
    if kind not in SCOPES:
        return None
    if kind == "global":
        if wanted is not True:
            return None
        value_of_scope = None
    else:
        if not isinstance(wanted, str) or not wanted.strip():
            return None
        wanted = wanted.strip()[:MAX_SCOPE_VALUE]
        if kind == "topic":
            wanted = snake(wanted)
            if not wanted:
                return None
        if kind == "claim_type" and wanted not in CLAIM_TYPES:
            return None
        value_of_scope = wanted

    active = raw.get("active", True)
    if not isinstance(active, bool):
        return None
    rule = Rule(scope=(kind, value_of_scope), action=action, active=active)

    if action == "multiply_score":
        factor = _number(raw.get("factor"))
        if factor is None or not MIN_FACTOR <= factor <= MAX_FACTOR:
            return None
        return replace(rule, factor=factor)
    if action == "add_score":
        value = _number(raw.get("value"))
        if value is None or value == 0 or abs(value) > MAX_ADD:
            return None
        return replace(rule, value=value)
    if action == "style":
        note = raw.get("note")
        # Style is about how the whole show is told; a scoped note has nowhere to go.
        if kind != "global" or not isinstance(note, str) or not note.strip():
            return None
        return replace(rule, note=note.strip()[:MAX_NOTE])
    # exclude. A global exclude would empty every episode.
    return None if kind == "global" else rule


def rules_from_json(raw: Any) -> list[Rule]:
    """Every valid rule in a ``parsed_rules`` array, in order. The rest are logged."""
    if not isinstance(raw, list):
        return []
    rules = []
    for entry in raw:
        rule = rule_from_json(entry)
        if rule is None:
            log.warning("preferences: ignoring a rule this system cannot apply: %r", entry)
        else:
            rules.append(rule)
    return rules


# ── Applying rules ─────────────────────────────────────────────────────────


def excluding_rule(story: Rankable, rules: Iterable[Rule]) -> Rule | None:
    """The first active ``exclude`` rule that matches ``story``, if any."""
    return next((r for r in rules if r.active and r.action == "exclude" and r.matches(story)), None)


def excluded(story: Rankable, rules: Iterable[Rule]) -> bool:
    return excluding_rule(story, rules) is not None


def adjust(score: float, story: Rankable, rules: Iterable[Rule]) -> float:
    """``score`` with the rules applied: every matching factor, then every addition.

    Factors first so an addition is not scaled by an unrelated rule's factor.
    """
    factor = 1.0
    added = 0.0
    for rule in rules:
        if not (rule.active and rule.matches(story)):
            continue
        if rule.action == "multiply_score":
            assert rule.factor is not None
            factor *= rule.factor
        elif rule.action == "add_score":
            assert rule.value is not None
            added += rule.value
    return score * factor + added


def style_notes(rules: Iterable[Rule]) -> list[str]:
    return [r.note for r in rules if r.active and r.action == "style" and r.note]


# ── Parsing ────────────────────────────────────────────────────────────────

SYSTEM = f"""\
You turn a listener's feedback about their private daily news podcast into rules.

Input is JSON: {{"text": "<what they typed>", "known_topics": ["snake_case", ...]}},
sometimes with "setup": true. known_topics are the topic labels stories have had
recently, most common first.

Reply with JSON only, no prose and no code fence: {{"rules": [<rule>, ...]}}

A rule is one of:
  {{"scope": <scope>, "action": "multiply_score", "factor": <{MIN_FACTOR}-{MAX_FACTOR}>}}
  {{"scope": <scope>, "action": "add_score", "value": <-{MAX_ADD} to {MAX_ADD}, not 0>}}
  {{"scope": <scope>, "action": "exclude"}}
  {{"scope": {{"global": true}}, "action": "style", "note": "<how to tell stories>"}}
and <scope> is exactly one of {{"topic": "<snake_case>"}}, {{"entity": "<name>"}},
{{"claim_type": "reported_fact|analysis|opinion|speculation"}}, {{"global": true}}.

How to choose:
- "less", "fewer", "not so much": multiply_score, 0.3-0.6. "much less": 0.15.
- "no", "never", "stop", "drop": exclude.
- "more": add_score, 0.1-0.2. A named person, team or company is an entity.
- How stories are told (tone, depth, what to skip saying): style, with a short
  note in the listener's terms.
- For a topic, prefer a label from known_topics that means the same thing. Use a
  new snake_case label only when none does.
- One rule per distinct request. Invent nothing the text does not ask for.
- If the text asks for nothing you can express, reply {{"rules": []}}.

With "setup": true the text answers two questions, "{SETUP_WANT}" and
"{SETUP_DONT_WANT}". Reply {{"rules": [...], "interests": [...], "interest_topics": [...]}}:
- interests: each distinct thing they want to hear, as a short phrase in their
  own words, keeping qualifiers ("tactical analysis, not transfer rumors"), never
  reduced to a keyword. At most {MAX_INTERESTS}.
- interest_topics: the snake_case topic labels those interests cover, preferring
  known_topics as above.
- rules: what they don't want, as exclude or multiply_score rules, plus any
  style request. Do not turn interests into add_score rules; the interests do
  that job.
"""


@dataclass(frozen=True)
class Parsed:
    rules: list[Rule]
    #: Rules the model returned that failed validation.
    dropped: int = 0
    #: Setup only: what the listener wants to hear, as phrases.
    interests: list[str] = field(default_factory=list)
    #: Setup only: the topic labels the interests cover, in normalize form.
    interest_topics: list[str] = field(default_factory=list)


def setup_text(want: str, dont_want: str) -> str:
    """The setup conversation's two answers as one text, headed by their questions."""
    return f"{SETUP_WANT}\n{want.strip()}\n\n{SETUP_DONT_WANT}\n{dont_want.strip()}".strip()


def build_prompt(text_raw: str, known_topics: Sequence[str], *, setup: bool = False) -> str:
    payload: dict[str, Any] = {"text": text_raw, "known_topics": list(known_topics)}
    if setup:
        payload["setup"] = True
    return json.dumps(payload, ensure_ascii=False)


def _unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for value in values:
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            out.append(value)
    return out


def _strings(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [v.strip() for v in raw if isinstance(v, str) and v.strip()]


def parse_reply(reply: str, *, setup: bool = False) -> Parsed:
    """The valid rules in a reply, and for setup its interests.

    An unusable reply is no rules, not an error.
    """
    body = reply.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, flags=re.DOTALL)
    try:
        document = json.loads(fenced.group(1) if fenced else body)
    except json.JSONDecodeError:
        return Parsed([], 0)
    entries = document.get("rules") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        return Parsed([], 0)
    rules = [r for r in (rule_from_json(e) for e in entries) if r is not None]
    # A model-proposed rule always starts active, whatever the reply said.
    rules = [replace(r, active=True) for r in rules]
    dropped = len(entries) - len(rules)
    if not setup:
        return Parsed(rules, dropped)
    interests = _unique(s[:MAX_INTEREST] for s in _strings(document.get("interests")))
    topics = _unique(snake(s[:MAX_SCOPE_VALUE]) for s in _strings(document.get("interest_topics")))
    return Parsed(rules, dropped, interests[:MAX_INTERESTS], topics[:MAX_TOPICS])


async def parse(
    client: LLMClient,
    text_raw: str,
    *,
    known_topics: Sequence[str],
    model: str,
    budget: TokenBudget,
    setup: bool = False,
) -> Parsed:
    """Ask the model for rules, and keep the ones that validate.

    ``setup`` marks the text as the setup conversation's answer
    (:func:`setup_text`), and the reply then carries interests too.

    Raises whatever the client or the budget raises; the caller decides what a
    failed parse means (on the feedback page: the text is kept, with no rules).
    """
    budget.check()
    completion = await client.complete(
        LLMRequest(
            model=model,
            system=SYSTEM,
            prompt=build_prompt(text_raw, known_topics, setup=setup),
            max_output_tokens=2000 if setup else 800,
            task=TASK,
        )
    )
    budget.charge(completion.input_tokens + completion.output_tokens)
    parsed = parse_reply(completion.text, setup=setup)
    if parsed.dropped:
        log.info("preferences: dropped %d invalid rules from the reply", parsed.dropped)
    return parsed


# ── Offline responder (LLM_PROVIDER=fake) ──────────────────────────────────

_CLAUSES = re.compile(r"[,;.\n]+|\band\b")
_LESS = re.compile(r"^(?:much\s+)?(?:less|fewer)\s+(.+)$")
_MORE = re.compile(r"^more\s+(.+)$")
_NO = re.compile(r"^(?:no(?:\s+more)?|never|stop|drop)\s+(.+)$")


def _setup_answers(text_raw: str) -> tuple[list[str], list[str]]:
    """The lines under each setup question, list markers stripped."""
    want: list[str] = []
    dont: list[str] = []
    current = want
    for line in text_raw.splitlines():
        line = line.strip()
        if line == SETUP_WANT:
            current = want
        elif line == SETUP_DONT_WANT:
            current = dont
        elif line := re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line).strip():
            current.append(line)
    return want, dont


def _offline_setup(payload: Mapping[str, Any]) -> str:
    """Setup offline: every wanted line is an interest, every unwanted one excluded.

    An interest covers a known topic when every word of the label is in it.
    """
    want, dont = _setup_answers(payload["text"])
    words = {line: set(snake(line).split("_")) for line in want}
    topics = [
        t for t in payload["known_topics"] if any(set(t.split("_")) <= w for w in words.values())
    ]
    rules = [{"scope": {"topic": snake(line)}, "action": "exclude"} for line in dont]
    return json.dumps({"rules": rules, "interests": want, "interest_topics": topics})


def offline_reply(request: LLMRequest) -> str:
    """Rules from simple phrasings, so the page works end to end with no provider.

    "less X" multiplies topic X by 0.3, "more X" adds 0.15, "no X" excludes it,
    and anything else becomes a style note. Setup answers are read line by line
    (:func:`_offline_setup`). Deterministic; nothing like a model.
    """
    payload = json.loads(request.prompt)
    if payload.get("setup"):
        return _offline_setup(payload)
    rules: list[dict[str, Any]] = []
    for clause in _CLAUSES.split(payload["text"]):
        clause = clause.strip().casefold()
        if not clause:
            continue
        if m := _LESS.match(clause):
            rule = {"scope": {"topic": snake(m[1])}, "action": "multiply_score", "factor": 0.3}
        elif m := _NO.match(clause):
            rule = {"scope": {"topic": snake(m[1])}, "action": "exclude"}
        elif m := _MORE.match(clause):
            rule = {"scope": {"topic": snake(m[1])}, "action": "add_score", "value": 0.15}
        else:
            rule = {"scope": {"global": True}, "action": "style", "note": clause}
        rules.append(rule)
    return json.dumps({"rules": rules})


RESPONDERS = {TASK: offline_reply}


# ── Database ───────────────────────────────────────────────────────────────

_KNOWN_TOPICS = text("""
    SELECT topic
    FROM stories st
    JOIN items i ON i.id = st.canonical_item_id
    CROSS JOIN LATERAL unnest(i.topics) AS topic
    WHERE st.last_seen_at >= now() - make_interval(days => :days)
    GROUP BY topic
    ORDER BY count(*) DESC, topic
    LIMIT :limit
""")

_INSERT = text("""
    INSERT INTO preferences (listener_id, episode_id, text_raw, parsed_rules, kind)
    VALUES (:listener, :episode_id, :text_raw, CAST(:rules AS jsonb), :kind)
    RETURNING id
""")

_ALL = text("""
    SELECT id, episode_id, text_raw, parsed_rules, created_at, kind
    FROM preferences
    WHERE listener_id = :listener
    ORDER BY created_at DESC, id DESC
""")


def known_topics(conn: Connection) -> list[str]:
    """The topic labels of recent stories, most common first."""
    return list(conn.execute(_KNOWN_TOPICS, {"days": TOPIC_DAYS, "limit": MAX_TOPICS}).scalars())


def store(
    conn: Connection,
    text_raw: str,
    rules: Sequence[Rule],
    *,
    episode_id: int | None,
    setup: bool = False,
    listener_id: int = PRIMARY,
) -> int:
    """Write one submission: the text as typed, and its rules. Returns the row id.

    ``setup`` marks the setup conversation's answer, which a later setup replaces.
    """
    return conn.execute(
        _INSERT,
        {
            "listener": listener_id,
            "kind": "setup" if setup else "feedback",
            "episode_id": episode_id,
            "text_raw": text_raw,
            "rules": json.dumps([r.to_json() for r in rules], ensure_ascii=False),
        },
    ).scalar_one()


def retire_setup_rules(conn: Connection, *, listener_id: int = PRIMARY) -> int:
    """Switch off every rule from earlier setup answers. Returns how many rows changed.

    A new setup answer replaces the old one, so its rules would otherwise stack:
    "less X" twice is X times 0.09. The old text and rules stay, switched off,
    and can be switched back on.
    """
    return conn.execute(
        text("""
            UPDATE preferences p
            SET parsed_rules = (
              SELECT coalesce(jsonb_agg(
                       CASE WHEN jsonb_typeof(r) = 'object'
                            THEN r || '{"active": false}' ELSE r END ORDER BY n), '[]')
              FROM jsonb_array_elements(p.parsed_rules) WITH ORDINALITY AS e(r, n)
            )
            WHERE listener_id = :listener AND kind = 'setup'
        """),
        {"listener": listener_id},
    ).rowcount


@dataclass(frozen=True)
class Submission:
    id: int
    episode_id: int | None
    text_raw: str
    #: Index in ``parsed_rules`` and the rule, for every rule that validates.
    rules: list[tuple[int, Rule]]
    created_at: Any
    #: ``setup`` for the sign-up or setup answer, ``feedback`` for typed text (EAR-60).
    kind: str = "feedback"


def submissions(conn: Connection, *, listener_id: int = PRIMARY) -> list[Submission]:
    """Every submission, newest first, with the rules that still validate."""
    out = []
    for row in conn.execute(_ALL, {"listener": listener_id}).mappings():
        raw = row["parsed_rules"] if isinstance(row["parsed_rules"], list) else []
        checked = ((i, rule_from_json(entry)) for i, entry in enumerate(raw))
        rules = [(i, rule) for i, rule in checked if rule is not None]
        out.append(
            Submission(
                row["id"], row["episode_id"], row["text_raw"], rules, row["created_at"], row["kind"]
            )
        )
    return out


def active_rules(conn: Connection, *, listener_id: int = PRIMARY) -> list[Rule]:
    """Every active rule, oldest submission first, for ranking and the script."""
    rules: list[Rule] = []
    for row in reversed(conn.execute(_ALL, {"listener": listener_id}).mappings().all()):
        rules.extend(r for r in rules_from_json(row["parsed_rules"]) if r.active)
    return rules


def set_active(
    conn: Connection,
    preference_id: int,
    index: int,
    active: bool,
    *,
    listener_id: int = PRIMARY,
) -> bool:
    """Switch one of ``listener_id``'s rules on or off. False if they have no such rule."""
    raw = conn.execute(
        text("""
            SELECT parsed_rules FROM preferences
            WHERE id = :id AND listener_id = :listener FOR UPDATE
        """),
        {"id": preference_id, "listener": listener_id},
    ).scalar_one_or_none()
    if not isinstance(raw, list) or not 0 <= index < len(raw) or not isinstance(raw[index], dict):
        return False
    raw[index] = {**raw[index], "active": active}
    conn.execute(
        text("UPDATE preferences SET parsed_rules = CAST(:rules AS jsonb) WHERE id = :id"),
        {"id": preference_id, "rules": json.dumps(raw, ensure_ascii=False)},
    )
    return True
