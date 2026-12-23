"""Decide whether the verdict of ``tests/test.sh`` can depend on the tests it runs.

The verdict of a Harbor verifier is its reward file. The script is walked once with abstract
values. A command's exit status is "always 0", "never 0" or unknown. A reward file holds a constant
that is always written, or something that depends on a command. When the script ends and the reward
is a constant success, no test result can change it, and that is a finding.

Matching lines such as ``|| true`` or ``exit 0`` does not work: both are normal after grading, in
clean-up and before a grader runs, while ``pytest | tee log`` loses the status without them.

Everything uncertain counts as "may depend on the tests", so the walk stays silent about it. A
script that uses something the walk does not model raises ``ShellSyntaxError``: it is reported as
not analysed, never as clean.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial

from aethens.harbor.shell_syntax import (
    DECLARES,
    Block,
    Chain,
    Command,
    Pipeline,
    Script,
    ShellSyntaxError,
    Statements,
    Word,
    parse_script,
)

REWARD_TXT, REWARD_JSON = "reward.txt", "reward.json"
_REWARD_PATH = re.compile(r"reward\.(?:txt|json)")

MAX_STEPS = 100_000
_MAX_NESTING = 50
_MAX_SCRIPTS = 50
_MAX_VALUE = 4096

# How much a status, a value or a condition says about the tests.
_NOTHING, _SETUP, _RESULT = 0, 1, 2


def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Always succeed as far as a verdict is concerned. As the last command of a pipeline they hide the
# status of the commands before them.
_QUIET = _names(
    "echo printf true : cat tee head tail sort uniq sed tr cut nl column fold wc ls date sleep"
    " shopt unset alias pwd clear break continue shift umask ulimit hash env exec"
)
# Prepare the environment. They may fail, but not because the solution is wrong.
_PREPARES = _names(
    "cd pushd popd mkdir cp mv rm rmdir ln chmod chown chgrp touch install apt apt-get apk yum dnf"
    " microdnf pacman pip pip3 conda mamba curl wget git tar unzip gunzip command which type"
    " source . kill pkill killall sync stat find ps id whoami uname service systemctl corepack"
    " nvm rustup nproc free df du"
)
# As $(...), these describe the machine or the script, not the solution.
_ASKS_SYSTEM = _names(
    "dirname basename realpath readlink pwd cd date id whoami uname hostname nproc mktemp command"
    " which type"
)
# Set by the shell or the container, not by the tests. "#" and "@" are the script's arguments.
_ENVIRONMENT = _names(
    "PWD HOME USER LOGNAME UID EUID PATH SHELL TERM LANG TMPDIR HOSTNAME CI DEBUG VIRTUAL_ENV"
    " BASH_SOURCE BASH_VERSION OSTYPE RANDOM SECONDS 0 # @ * $ ! -"
)
# These run the command that follows them.
_WRAPPERS = _names("command builtin nohup sudo env timeout nice stdbuf setsid xvfb-run")
_WRAPPER_ARGUMENT = re.compile(r"-.*|\w+=.*|\d+(?:\.\d+)?[smhd]?", re.DOTALL)
_SHELLS = _names("bash sh dash zsh ksh")
_RUNNERS = _names(
    "pytest py.test unittest nosetests tox vitest jest mocha ava tap playwright cypress ctest"
    " rspec phpunit bats nextest gotestsum"
)
_RUNNER_SUBCOMMANDS = {
    "go": ("test",),
    "cargo": ("test",),
    "node": ("--test",),
    "deno": ("test",),
    "make": ("test", "check"),
    "mvn": ("test", "verify"),
    "gradle": ("test", "check"),
    "gradlew": ("test", "check"),
    "dotnet": ("test",),
    "swift": ("test",),
    "mix": ("test",),
    "zig": ("test",),
    "rake": ("test",),
    "sbt": ("test",),
    "npm": ("test", "t"),
    "pnpm": ("test",),
    "yarn": ("test",),
    "bun": ("test",),
}
_NOT_A_RUN = _names(
    "install add uninstall remove download which --version --help --collect-only --co"
)
_ENVIRONMENT_HOOK = re.compile(r"\b(?:conda|mamba|micromamba|ssh-agent|brew|pyenv|direnv|opam|fnm)")
_CHANGES_ERRORS = re.compile(r"\b(?:set\s+-|trap\s)")
_ECHO_OPTION = re.compile(r"-[neE]+")
_LITERAL_FORMAT = re.compile(r"%(?:s|b|d|i|f|\.\d+f)(?:\\n)?")
_ARITHMETIC = re.compile(r"\s*(!?)\s*\$?\{?(\w+|\?)\}?\s*(?:(==|!=)\s*(\d{1,9}))?\s*")
_JSON_REWARD = re.compile(r"\{\s*\"reward\"\s*:\s*([\w.+-]{1,40})\s*[,}]")
_START_MARK = ">>>>>"  # SWE-style scripts print their log, and the harness parses it


@dataclass(frozen=True)
class _Status:
    """``always`` is True (always 0), False (never 0) or None (unknown)."""

    always: bool | None
    says: int = _NOTHING
    why: str = ""  # what threw a test result away, when the status is always 0 because of it


_ZERO = _Status(True)
_UNKNOWN = _Status(None, _RESULT)


@dataclass
class _Frame:
    """The script, a function call or a subshell: what ``exit`` and ``return`` leave."""

    kind: str
    arguments: tuple[str | None, ...] = ()
    # The code that follows may not be reached, depending on something that says this much.
    guard: int = _NOTHING
    # What ``always`` is of the statuses that the early ways out of this frame end with.
    ends: set[bool | None] = field(default_factory=set)


def runs_tests(words: list[str]) -> bool:
    """Whether a command line runs a test framework, rather than installing or querying it."""
    tokens = [token.rsplit("/", 1)[-1] for word in words[:200] for token in word[:2000].split()]
    for index, token in enumerate(tokens):
        follows = tokens[index + 1 : index + 3]
        subcommands = _RUNNER_SUBCOMMANDS.get(token, ())
        by_name = follows[:1] == ["run"] and follows[-1].startswith("test")  # npm run test:unit
        if token in _RUNNERS or (
            subcommands and follows and (follows[0] in subcommands or by_name)
        ):
            return _NOT_A_RUN.isdisjoint(tokens[:index]) and _NOT_A_RUN.isdisjoint(follows)
    return False


def _constant_reward(content: str) -> str:
    """``pass`` or ``fail`` for a reward that never changes, ``depends`` if that is not clear."""
    text = content.strip()
    if text.startswith("{"):
        match = _JSON_REWARD.search(text[:_MAX_VALUE])
        if match is None:
            return "depends"
        text = match.group(1)
    try:
        return "pass" if float(text) > 0 else "fail"
    except ValueError:
        return "fail"  # empty or not a number: Harbor reports an error, not a pass


class _Walk:
    def __init__(
        self, script: Script, elsewhere: frozenset[str], scripts: Mapping[str, str]
    ) -> None:
        self._script = script
        self._scripts = scripts
        self._elsewhere = set(elsewhere)  # reward files that a program may write
        self._errexit = self._pipefail = False
        self._unchecked = 0  # > 0 where errexit does not apply, as in a condition
        self._assigned = Counter(script.assigned)  # in every script that shares the variables
        self._functions: dict[str, tuple[Script, Statements]] = {}
        self._values: dict[str, str | None] = {}
        self._setup_only: set[str] = set()  # unknown values that say nothing about the tests
        self._frames = [_Frame("script")]
        self._maybe = _NOTHING  # what the condition says that the current code runs under
        self._stopped = ""  # "exit" or "return" once the code that follows is not reached
        self._at_exit = ""
        self._on_error = False  # an ERR trap may change the reward before the script ends
        self._now: dict[str, str] = {}  # the reward files on the path that is being walked
        # The reward each early way out may end with, by what decides whether it is taken.
        self._early: dict[int, set[str]] = {_NOTHING: set(), _SETUP: set(), _RESULT: set()}
        self._steps = self._nesting = self._scripts_followed = 0
        self.status = _ZERO
        self.verdict: dict[str, str] = {}  # reward file -> pass | fail | depends, as written here
        self.test = ""  # the last command that ran tests
        self.command = ""  # the last command that could have graded something
        self.why = ""  # how the result of the last test command was lost
        self.graded_after = False  # a possible grader ran after the last test command
        self.forced_success = False  # || true or exit 0 replaced the test's exit status

    # --- control flow

    @property
    def guard(self) -> int:
        return max(frame.guard for frame in self._frames)

    def _spend(self) -> None:
        self._steps += 1
        if self._steps > MAX_STEPS:
            raise ShellSyntaxError("it runs too many commands to follow")

    def _shown(self, span: tuple[int, int]) -> str:
        text = " ".join(self._script.text[span[0] : min(span[1], span[0] + 400)].split())
        return text if len(text) <= 100 else text[:97] + "..."

    def _leave(self, how: str, says: int, always: bool | None, ends_with: str = "") -> bool:
        """From here on, code is not always reached. True when the script itself may end here.

        ``always`` describes the exit status that the early way out has.
        """
        for frame in reversed(self._frames):
            frame.guard = max(frame.guard, says)
            if how == "return" or frame.kind == "subshell":
                frame.ends.add(always)
                return False
        self._early[says].add(ends_with or _final(self._now))
        return True

    def _sometimes(self, says: int, run: Callable[[], None]) -> dict[str, str]:
        """Run code that is reached only under a condition. Returns the rewards it writes."""
        before, outer, now = self.verdict, self._maybe, dict(self._now)
        self.verdict, self._maybe = {}, max(outer, says, _SETUP)
        run()
        wrote, self.verdict = self.verdict, before
        if self._stopped:
            # Leaving says what the condition says, and "exit $?" passes on what $? says.
            says = max(self._maybe, self.status.says)
            if self._leave(self._stopped, says, self.status.always):
                wrote = {}  # the code after this point never sees them
            self._stopped = ""
        self._maybe, self._now = outer, now
        return wrote

    def run(self, statements: Statements) -> None:
        self._nesting += 1
        if self._nesting > _MAX_NESTING:
            raise ShellSyntaxError("it is nested too deeply to follow")
        for chain in statements:
            if self._stopped:
                break
            self._chain(chain)
        self._nesting -= 1

    def _framed(
        self, kind: str, statements: Statements, arguments: tuple[str | None, ...] = ()
    ) -> None:
        flags = self._errexit, self._pipefail
        self._frames.append(_Frame(kind, arguments))
        self.run(statements)
        frame = self._frames.pop()
        if frame.ends - {self.status.always}:  # it may have ended early with another status
            self.status = _Status(None, max(frame.guard, self.status.says))
        if kind == "subshell":
            self._errexit, self._pipefail = flags
        if kind == "subshell" or self._stopped == "return":
            self._stopped = ""

    def _chain(self, chain: Chain) -> None:
        if chain.background:
            self._framed("subshell", (Chain(chain.first, chain.rest, False, chain.span),))
            self.status = _ZERO
            return
        pipelines = [("", chain.first), *chain.rest]
        ran_last, own = False, _ZERO
        for index, (op, pipeline) in enumerate(pipelines):
            before, is_last = self.status, index == len(pipelines) - 1
            ran_last = False
            if op and before.always is (op == "||"):
                continue  # never reached: the status stays what it was
            ran_last = is_last
            self._unchecked += not is_last  # errexit looks at the last command of a list only
            if not op or before.always is not None:
                self._pipeline(pipeline)
                own = self.status
            else:
                own = self._after_unknown(before, op, pipeline, chain)
            self._unchecked -= not is_last
            if self._stopped:
                return
        if self._errexit and not self._unchecked and ran_last and _is_checked(pipelines[-1][1]):
            # The last command's own status: a failing pytest in "pytest && echo ok" goes unseen.
            if self.status.always is False:
                self._stopped = "exit"
            elif own.always is not True:
                self._leave("exit", own.says, False, "depends" if self._on_error else "")

    def _after_unknown(self, before: _Status, op: str, pipeline: Pipeline, chain: Chain) -> _Status:
        """The right side of ``&&`` or ``||`` when the left side may succeed or fail.

        Returns the status of the right side alone; ``self.status`` becomes that of the list.
        """
        wrote = self._sometimes(before.says, partial(self._pipeline, pipeline))
        own = self.status
        for key in wrote:
            self._write(key, "depends")
        if op == "||" and self.status.always is True:
            why = before.why or f"`{self._shown((chain.span[0], pipeline.span[1]))}`"
            self.status = _Status(True, why=why)
            if self.test and not self.guard:
                self.why, self.forced_success = why, True
        else:
            self.status = _Status(None, max(before.says, self.status.says))
        return own

    def _pipeline(self, pipeline: Pipeline) -> None:
        if len(pipeline.parts) == 1:
            self._part(pipeline.parts[0])
        else:
            self._piped(pipeline)
        if pipeline.negated:
            always = self.status.always
            self.status = _Status(None if always is None else not always, self.status.says)

    def _piped(self, pipeline: Pipeline) -> None:
        strongest, test = _ZERO, self.test
        piped: str | None = None
        for part in pipeline.parts:
            output = self._printed(part) if isinstance(part, Command) else None
            if isinstance(part, Command):
                self._command(part, piped)
                self._stopped = ""  # exit leaves only this part of the pipeline
            else:
                self._framed("subshell", (_alone(part),))
            piped = output
            if self.status.always is not True and self.status.says >= strongest.says:
                strongest = self.status
        if self._pipefail:
            self.status = strongest
        elif self.status.always is True and strongest.says == _RESULT:
            why = f"`{self._shown(pipeline.span)}`, a pipeline without pipefail"
            self.status = _Status(True, why=why)
            if self.test != test:
                self.why = why

    def _part(self, part: Command | Block) -> None:
        if isinstance(part, Command):
            self._command(part, None)
            return
        self._spend()
        if part.kind == "function":
            self._functions[part.name] = (self._script, part.arms[0][1])
            self.status = _ZERO
        elif part.kind == "test":
            self.status = self._test(list(part.words))
        elif part.kind == "arith":
            self.status = self._arithmetic(part.words[0])
        elif part.kind == "group":
            self.run(part.arms[0][1])
        elif part.kind == "subshell":
            self._framed("subshell", part.arms[0][1])
        else:
            self._branches(part)
        for redirect in part.redirects:
            self._write_to(redirect.op, redirect.target, None)

    def _branches(self, block: Block) -> None:
        """``if``, ``case`` and loops: run every arm that may be reached, then join them."""
        says = _SETUP if block.kind == "if" else _RESULT
        left = _NOTHING  # what the last command of any arm says: it is the status of the block
        wrote: list[dict[str, str]] = []
        complete = False  # one of the arms is certainly taken
        # What $? is on the way into the next condition, and into a body without one.
        reached_with = _UNKNOWN if block.kind == "loop" else self.status
        if block.kind == "loop" and _CHANGES_ERRORS.search(self._script.text, *block.span):
            self._errexit = self._pipefail = True  # from the second round on, for all we know
        for condition, body in block.arms:
            always: bool | None = True if block.kind == "if" else None
            inside = reached_with
            if condition is not None:
                self.status = reached_with
                self._unchecked += 1
                self.run(condition)
                self._unchecked -= 1
                if self._stopped:
                    return
                says = max(says, self.status.says)
                always = self.status.always if block.kind == "if" else None
                inside, reached_with = _ZERO, _Status(False, says)
            if always is False:
                continue
            self.status = inside
            if always is True and not wrote:
                self.run(body)
                return
            wrote.append(self._sometimes(says, partial(self.run, body)))
            left = max(left, self.status.says)
            if always is True:
                complete = True
                break
        for key in {key for one in wrote for key in one}:
            contents = {one.get(key) for one in wrote}
            same = contents.pop() if complete and len(contents) == 1 else None
            self._write(key, same or "depends")
        self.status = _Status(None, max(says, left))

    # --- values

    def _value(self, word: Word) -> str | None:
        """The literal value of a word, or None when it is not known."""
        out = ""
        for kind, text in word.parts:
            value: str | None = None
            if kind == "text":
                value = text
            elif kind == "name" and text == "?":
                value = "0" if self.status.always else None
            elif kind == "name" and text.isdigit():
                value = self._argument(int(text[:4]))
            elif kind == "name" and self._assigned[text] == 1:
                # A variable that is assigned in one place only. Others may have changed by now.
                value = self._values.get(text)
            if value is None or len(out) + len(value) > _MAX_VALUE:
                return None
            out += value
        return out

    def _argument(self, number: int) -> str | None:
        """``$1`` in a function whose call is being followed."""
        for frame in reversed(self._frames):
            if frame.kind == "function":
                known = 0 < number <= len(frame.arguments)
                return frame.arguments[number - 1] if known else None
        return None

    def _says(self, word: Word) -> int:
        """What a word that is not known says about the tests."""
        says = _NOTHING
        for kind, text in word.parts:
            if kind == "name" and text == "?":
                says = max(says, self.status.says)
            elif kind == "name":
                given = text in _ENVIRONMENT and not self._assigned[text]
                says = max(says, _SETUP if given or text in self._setup_only else _RESULT)
            elif kind == "code":
                says = max(says, _SETUP if _first_word(text) in _ASKS_SYSTEM else _RESULT)
        return says

    def _assign(self, name: str, word: Word, command: Command) -> None:
        says = self._says(word)
        value = None if self._maybe else self._value(word)
        self._values[name] = value
        if value is None and not self._maybe and says < _RESULT:
            self._setup_only.add(name)
        # $(...) in the value runs now, so it may be the test itself.
        code = [text for kind, text in word.parts if kind == "code"]
        if code and says == _RESULT:
            self._ran(command, is_test=runs_tests(code))

    def _test(self, words: list[Word]) -> _Status:
        """``[ ... ]`` and ``[[ ... ]]``: decides comparisons of known values, and little else."""
        negated = len(words) == 3 and words[0].raw == "!"
        if len(words) == 2 + negated and words[-2].raw in ("-f", "-e", "-s"):
            key = self._reward_key(words[-1])
            if key is not None:  # known when a reward was certainly written before
                certain = self._now.get(key) in ("pass", "fail")
                return _Status(not negated) if certain else _UNKNOWN
        if len(words) == 3:
            left, op, right = (self._value(word) for word in words)
            if left is not None and right is not None and op in ("-eq", "=", "==", "-ne", "!="):
                equal = left.strip() == right.strip()
                return _Status(equal == (op in ("-eq", "=", "==")), why=self.status.why)
        return _Status(None, max([_SETUP, *(self._says(word) for word in words)]))

    def _arithmetic(self, word: Word) -> _Status:
        """``(( rc == 0 ))``, ``(( rc ))`` and ``(( ! rc ))``."""
        match = _ARITHMETIC.fullmatch(word.parts[0][1][:200])
        if match is None:
            return _UNKNOWN
        negated, name, op, number = match.groups()
        operand = Word(name, (("text" if name.isdigit() else "name", name),))
        value = self._value(operand)
        if value is None or not re.fullmatch(r"\d{1,9}", value):
            return _Status(None, max(_SETUP, self._says(operand)))
        truth = (int(value) == int(number)) == (op == "==") if op else int(value) != 0
        return _Status(truth != bool(negated), why=self.status.why)

    # --- rewards

    def _reward_key(self, word: Word) -> str | None:
        """Which reward file a word names, if any."""
        match = _REWARD_PATH.search(self._value(word) or word.raw)
        if match is not None:
            return match.group()
        for kind, name in word.parts:
            if kind == "name" and "reward" in name.lower():
                return REWARD_JSON if "json" in name.lower() else REWARD_TXT
        return None

    def _write(self, key: str, content: str) -> None:
        # Inside a function or subshell that may have returned already, a write may not happen.
        # Leaving the whole script early is accounted for in _early.
        if content == "pass" and any(frame.guard for frame in self._frames[1:]):
            content = "depends"
        self.verdict[key] = self._now[key] = content

    def _write_to(self, op: str, target: Word, output: str | None) -> None:
        key = None if op.startswith("<") else self._reward_key(target)
        if key is None:
            return
        added = op.endswith(">>") and key in self.verdict
        self._write(key, "depends" if output is None or added else _constant_reward(output))

    def _printed(self, command: Command) -> str | None:
        """What a command prints, when that never changes."""
        if not command.words:
            return ""
        name, *arguments = (self._value(word) for word in command.words)
        if name == "cat" and not arguments:
            return self._stdin(command, None)
        if name not in ("echo", "printf"):
            return None
        while name == "echo" and arguments and _ECHO_OPTION.fullmatch(arguments[0] or ""):
            del arguments[0]
        known = [argument for argument in arguments if argument is not None]
        if len(known) != len(arguments):
            return None
        if name == "echo":
            return " ".join(known)
        if len(known) == 2 and _LITERAL_FORMAT.fullmatch(known[0]):
            return known[1]
        return None if not known or "%" in known[0] else known[0].replace("\\n", "\n")

    def _stdin(self, command: Command, piped: str | None) -> str | None:
        for redirect in command.redirects:
            if redirect.body is not None:
                return self._value(redirect.body)
        return piped

    # --- simple commands

    def _command(self, command: Command, piped: str | None) -> None:
        self._spend()
        if not command.words:
            self._assignment(command)
            return
        for _name, word in command.assigns:
            key = self._reward_key(word)
            if key is not None:
                self._elsewhere.add(key)  # REWARD_FILE=... grader: the grader may write it
        words = list(command.words)
        values = [self._value(word) for word in words]
        while len(words) > 1 and values[0] in _WRAPPERS and values[1] not in ("-v", "-V"):
            skip = 1
            while skip < len(words) and _WRAPPER_ARGUMENT.fullmatch(values[skip] or ""):
                skip += 1
            words, values = words[skip:], values[skip:]
        printed, before = self._printed(command), self.status
        name = (values[0] or "").rsplit("/", 1)[-1] if values else "env"
        self.status = self._dispatch(name, words, values, command, piped)
        for redirect in command.redirects:
            self._write_to(redirect.op, redirect.target, printed)
        if name in ("exit", "return") and not self._stopped:
            self._stop(name, words[1:], before)

    def _assignment(self, command: Command) -> None:
        """``NAME=value`` without a command. Its status is that of a ``$(...)`` in the value."""
        runs = [w for _name, w in command.assigns if any(kind == "code" for kind, _ in w.parts)]
        says = max((self._says(word) for word in runs), default=_NOTHING)
        for name, word in command.assigns:
            self._assign(name, word, command)
        for redirect in command.redirects:
            self._write_to(redirect.op, redirect.target, "")
        self.status = _Status(None, says) if runs else _ZERO

    def _stop(self, how: str, words: list[Word], before: _Status) -> None:
        self.status = before
        if words:
            value = self._value(words[0])
            if value is None:
                self.status = _Status(None, self._says(words[0]))
            else:
                self.status = _Status(value.strip() == "0", why=before.why)
        if how == "exit" and words and self.status.always and self.test and not self.guard:
            self.forced_success = True
        self._stopped = how

    def _dispatch(
        self,
        name: str,
        words: list[Word],
        values: list[str | None],
        command: Command,
        piped: str | None,
    ) -> _Status:
        """Run one command. ``values`` holds the known values of ``words``."""
        if name in ("[", "test"):
            return self._test(words[1:-1] if name == "[" else words[1:])
        if name in self._functions:
            outer, (self._script, body) = self._script, self._functions[name]
            self._framed("function", body, tuple(values[1:]))
            self._script = outer
            return self.status
        if name in ("false", "wait"):
            return _Status(False) if name == "false" else _UNKNOWN
        if name == "exec" and len(words) > 1:
            self._command(Command(tuple(words[1:]), (), (), command.span), piped)
            self._stopped = "exit"
            return self.status
        if name == "set":
            self._set([value or "" for value in values[1:]])
        elif name in DECLARES:
            self._declare(name, words[1:], command)
        elif name == "trap":
            self._trap(values[1:])
        elif name == "eval":
            if not _ENVIRONMENT_HOOK.search(self._shown(command.span)):
                raise ShellSyntaxError("eval is not followed")
        elif name == "tee":
            for word in words[1:]:
                self._write_to(">", word, self._stdin(command, piped))
        elif name not in ("exit", "return"):
            return self._program(name, words, values, command)
        return _ZERO

    def _trap(self, values: list[str | None]) -> None:
        """``trap HANDLER SIGNAL...``. An EXIT handler runs last, whatever happened before."""
        if len(values) < 2 or values[0] == "":
            return
        handler, signals = values[0], {(value or "").upper() for value in values[1:]}
        if signals & {"EXIT", "0"}:
            if handler is None or self._maybe:
                raise ShellSyntaxError("a trap handler for EXIT is not always the same")
            self._at_exit = "" if handler == "-" else handler
        if signals & {"ERR", "DEBUG", "RETURN"} and handler != "-":
            # Any failing command may now change the verdict or end the script.
            self._errexit = self._on_error = True

    @property
    def always_passes(self) -> bool:
        """Whether every way out of the script leaves a constant success as the reward."""
        early = set().union(*self._early.values())
        return _final(self.verdict) == "pass" and early <= {"pass"}

    def finish(self) -> None:
        """Run the EXIT handler. It is reached on every way out of the script."""
        if not self._at_exit:
            return
        self.status = _UNKNOWN if self.guard else self.status
        self._frames, self._stopped, self._errexit = [_Frame("script")], "", False
        self._script = parse_script(self._at_exit)
        self._assigned.update(self._script.assigned)
        self.run(self._script.statements)

    def _program(
        self, name: str, words: list[Word], values: list[str | None], command: Command
    ) -> _Status:
        """Another script of the verifier, a familiar tool, or possibly a grader."""
        nested = self._nested_script(name, words, values)
        if nested is not None:
            return nested
        if name in _QUIET:
            return _ZERO
        named = {key for word in words[1:] if (key := self._reward_key(word)) is not None}
        if name in _PREPARES:
            if name == "rm":
                for key in named:
                    self.verdict.pop(key, None)
                    self._now.pop(key, None)
            elif name in ("cp", "mv", "install", "ln"):
                self._write_to(">", words[-1], None)
            return _Status(None, _SETUP)
        is_test = runs_tests([value for value in values if value is not None])
        self._ran(command, is_test=is_test)
        if not is_test and any("/logs/verifier" in word.raw for word in words[1:]):
            named |= {REWARD_TXT, REWARD_JSON}
        for key in named | self._elsewhere:
            self._write(key, "depends")
        return _UNKNOWN

    def _ran(self, command: Command, *, is_test: bool) -> None:
        self.command = self._shown(command.span)
        if not is_test:
            self.graded_after = bool(self.test)
            return
        self.test, self.why = self.command, ""
        self.graded_after = self.forced_success = False
        self._early[_SETUP].clear()
        for frame in self._frames:
            # Leaving early for want of a file or directory has nothing to do with this result.
            if frame.guard == _SETUP:
                frame.guard = _NOTHING
                frame.ends.clear()

    def _set(self, options: list[str]) -> None:
        for index, option in enumerate(options):
            if option[:1] not in ("-", "+") or option.startswith("--"):
                continue
            on = option[0] == "-"
            if self._maybe and not on:
                continue  # it may not happen, so a failure may still end the script
            named = options[index + 1] if "o" in option and index + 1 < len(options) else ""
            if "e" in option or named == "errexit":
                self._errexit = on
            if named == "pipefail":
                self._pipefail = on

    def _declare(self, name: str, words: list[Word], command: Command) -> None:
        for word in words:
            variable, equals, rest = word.raw.partition("=")
            if not equals or not word.parts or not word.parts[0][1].startswith(variable + "="):
                continue
            kind, first = word.parts[0]
            value = Word(rest, ((kind, first[len(variable) + 1 :]), *word.parts[1:]))
            self._assign(variable, value, command)
            key = self._reward_key(value)
            if key is not None and name != "local":
                self._elsewhere.add(key)  # exported: any later program may write it

    def _nested_script(
        self, name: str, words: list[Word], values: list[str | None]
    ) -> _Status | None:
        """Follow ``bash -c '...'`` and calls of the verifier's own scripts."""
        sources, at = name in ("source", "."), 0
        options: list[str] = []
        if sources or name in _SHELLS:
            at = 1
            while not sources and at < len(words) and (values[at] or " ")[0] in "-+":
                options.append(values[at] or "")
                at += 1
                if options[-1].endswith("o") and at < len(words):
                    options.append(values[at] or "")
                    at += 1
        if at >= len(words):
            return None
        text: str | None
        inline = any(re.fullmatch(r"-\w*c\w*", option) for option in options)
        if inline:
            text = values[at]
        else:
            path = re.sub(r"[\"']", "", words[at].raw[:_MAX_VALUE])
            text = self._scripts.get(path.rsplit("/", 1)[-1])
            if text is None and sources and "tests" in path:
                raise ShellSyntaxError(f"it sources {path[:80]}, which was not read")
        if text is None:
            return None
        self._scripts_followed += 1
        if self._scripts_followed > _MAX_SCRIPTS:
            raise ShellSyntaxError("it calls too many scripts to follow")
        outer = self._script, self._assigned, self._errexit, self._pipefail
        self._script = parse_script(text)
        if sources:
            self._assigned.update(self._script.assigned)
            self._framed("function", self._script.statements)
            self._script = outer[0]
            return self.status
        self._assigned = self._script.assigned
        self._errexit, self._pipefail = not inline and shebang_errexit(text), False
        self._set(options)
        self._framed("subshell", self._script.statements)
        self._script, self._assigned, self._errexit, self._pipefail = outer
        return self.status


def _final(rewards: Mapping[str, str]) -> str:
    """What Harbor reads: reward.json wins when both exist. Empty when there is none."""
    return rewards.get(REWARD_JSON) or rewards.get(REWARD_TXT) or ""


def _first_word(code: str) -> str:
    return next(iter(code[:200].split()), "").rsplit("/", 1)[-1]


def _alone(part: Command | Block) -> Chain:
    return Chain(Pipeline((part,), False, part.span), (), False, part.span)


def _is_checked(pipeline: Pipeline) -> bool:
    """Whether errexit looks at a pipeline as a whole. It already did inside ``if`` or ``{ }``."""
    part = pipeline.parts[0]
    inside = isinstance(part, Block) and part.kind in ("if", "loop", "case", "group", "function")
    return not pipeline.negated and not (inside and len(pipeline.parts) == 1)


def shebang_errexit(text: str) -> bool:
    return re.match(r"#![^\n]*\s-\w*e", text) is not None


def scan_test_sh(
    text: str,
    *,
    elsewhere: frozenset[str] = frozenset(),
    scripts: Mapping[str, str] | None = None,
) -> list[tuple[str, str]]:
    """``(kind, detail)`` for each problem. Raises ShellSyntaxError when it cannot be followed.

    ``elsewhere`` names the reward files that other verifier files mention, and ``scripts`` holds
    the verifier's other shell scripts by file name.
    """
    if not text.strip():
        return [("missing-test-sh", "tests/test.sh is empty")]
    shebang = re.match(r"#!([^\n]*)", text)
    if shebang is not None and not re.search(r"\b(?:ba|da|z|k)?sh\b", shebang.group(1)):
        raise ShellSyntaxError("it is not a shell script")
    script = parse_script(text)
    walk = _Walk(script, elsewhere, scripts or {})
    if shebang_errexit(text):
        walk._set(["-e"])
    walk.run(script.statements)
    guard, status = walk.guard, walk.status
    walk.finish()
    if walk.always_passes:
        ran = walk.test or walk.command
        if not ran:
            return [("reward-without-tests", "reward is written as success without running a test")]
        how = f"is discarded by {walk.why}" if walk.why else "is never checked"
        detail = f"reward 1 is always written: the result of `{ran}` {how}"
        return [("swallowed-failure", detail)]
    exits_zero = walk.test and walk.forced_success and status.always and not guard
    graded = walk.verdict or elsewhere or walk.graded_after or _START_MARK in text
    if exits_zero and not graded:
        detail = f"the script exits 0 whatever `{walk.test}` reports, and writes no reward"
        return [("swallowed-failure", detail)]
    return []
