#!/usr/bin/env python3
"""Find secrets read at run time that reach GITHUB_ENV or GITHUB_OUTPUT without a mask.

GitHub masks `secrets.*` by itself. It does not mask a value a step reads from a secret store, so
the step must print `::add-mask::<value>` before it writes the value to $GITHUB_ENV or
$GITHUB_OUTPUT. This script reads every `run:` block of the workflows and composite actions, follows
the values through the shell code without running any of it, and reports the writes with no mask
before them.

Usage: check-secret-masking.py [--root <dir>] [--extra-paths <newline-separated paths>]
Exit codes: 0 no findings, 1 findings, 2 usage or scan error.

Reads it knows: aws ssm get-parameter, get-parameters, get-parameters-by-path and
get-parameter-history with --with-decryption; aws secretsmanager get-secret-value and
batch-get-secret-value; gcloud secrets versions access; az keyvault secret show and download; vault
read and vault kv get; op read and op item get.

Exception: a comment on the line of the write, or directly above it:
    # agent-ci: allow-unmasked-secret -- <reason>
Without a reason the check fails. An exception that matches no write gives a warning.

How values are followed:
- A mask counts for the value it masks, from where it is printed. A value derived from it (jq, cut,
  ${X#...}) is another value and needs its own mask.
- A mask must reach the step's log. One that is captured or redirected to a file does nothing.
- A mask in only one branch of an `if` does not count after it, unless the condition only tests
  that the value is not empty.
- When a secret goes through a command this script does not know, or a block cannot be parsed, the
  write is reported as "may". Commands that use a secret but do not print it (curl, docker, gh,
  ...) are not reported. When the unknown command got a value that is masked, it is a warning.
- When a block cannot be followed to its end, it is reported if it has both a read and a write,
  whatever was found before that point.

Known limits:
- Scripts that a workflow calls (`run: ./load.sh`) are not read, nor is JavaScript in
  actions/github-script.
- Values are followed inside one `run:` block only, not between steps or jobs.
- PowerShell and other shells than bash and sh are not followed. A block that has both a known read
  and a mention of GITHUB_ENV or GITHUB_OUTPUT is reported, masked or not.
- `echo "::add-mask::$X"` masks only the first line of a value with several lines, and the runner
  prints the other lines in the log. How many lines a value has is not known here, so this form is
  accepted as a mask. It gives a warning, not a failure, when the block then writes the value in the
  NAME<<EOF form or reads it in a line loop. Use app-product-foundation/agent-ci/action/load-ssm-secret
  for a value with several lines, or mask it line by line.
- A mask of a whole KEY=value line does not cover the value alone. This is not detected.
- Reads that are not in the list above, and a secret printed straight to the log (echo, or `set -x`
  before the read), are not detected.
- `::stop-commands::` is not followed: a mask printed while commands are stopped counts as a mask.
- After `eval` or `export $(...)` of a secret, every variable that is not set in the block is
  reported as "may".
"""
import argparse
import os
import re
import sys
from collections import namedtuple

SHARED_ACTION = "app-product-foundation/agent-ci/action/load-ssm-secret"
TITLE = "Unmasked secret"


class ScanError(Exception):
    """The scan could not be done; never reported as a pass."""


class ParseError(Exception):
    """A run block this script cannot follow."""


# --- YAML: find the run blocks -------------------------------------------------------------------

# text: the script as the shell gets it. lines: the file line of each character of text.
# key_line: the line of the `run:` key. literal: a `|` block. shell: the step's `shell:`, or None.
Block = namedtuple("Block", "text lines key_line literal shell")

KEY = re.compile(
    r"""^(?P<lead>\s*(?:-\s+)*)(?P<key>"[^"]*"|'[^']*'|(?:[^\s'"#{}\[\],&*!|>%@`:-]|-[^\s:])[^:\s]*(?:\s+[^:\s]+)*)"""
    r"""\s*:(?=\s|$)\s*(?P<value>.*)$"""
)
BLOCK_HEADER = re.compile(r"^([|>])(?:([1-9])[+-]?|[+-]([1-9])?)?\s*(?:\s#.*)?$")
PROPERTIES = re.compile(r"^(?:(?:&(?P<anchor>[^\s,\[\]{}]+)|![^\s]*)(?:\s+|$))+")
FLOW_RUN = re.compile(r"""[{,]\s*["']?run["']?\s*:""")


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


class Text:
    """A string under construction, with the file line of each character."""

    def __init__(self):
        self.chars = []
        self.lines = []

    def add(self, text, line):
        self.chars.append(text)
        self.lines.extend([line] * len(text))

    def result(self):
        return "".join(self.chars), self.lines


def read_block_scalar(rows, index, parent, style, explicit):
    """Read a | or > scalar whose header is on row index. Return (text, lines, next index)."""
    end = index + 1
    while end < len(rows) and (not rows[end].strip() or indent_of(rows[end]) > parent):
        end += 1
    body = list(range(index + 1, end))
    while body and not rows[body[-1]].strip():
        body.pop()
    first = next((i for i in body if rows[i].strip()), None)
    text = Text()
    if first is None:
        return "", [], end
    indent = parent + int(explicit) if explicit else indent_of(rows[first])
    contents = [(i, rows[i][indent:]) for i in body]
    for position, (i, content) in enumerate(contents):
        text.add(content, i + 1)
        following = contents[position + 1][1] if position + 1 < len(contents) else None
        folds = (
            style == ">"
            and following
            and content
            and content[0] not in " \t"
            and following[0] not in " \t"
        )
        text.add(" " if folds else "\n", i + 1)
    return text.result() + (end,)


ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "e": "\x1b", "a": "\a", "b": "\b",
           "f": "\f", "v": "\v", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}


def read_quoted(rows, index, column):
    """Read a quoted scalar that opens at rows[index][column]. Return (text, lines, last row)."""
    quote = rows[index][column]
    text = Text()
    row, i = index, column + 1
    while row < len(rows):
        line = rows[row]
        while i < len(line):
            char = line[i]
            if char == quote:
                if quote == "'" and line[i + 1:i + 2] == "'":
                    text.add("'", row + 1)
                    i += 2
                    continue
                return text.result() + (row,)
            if quote == '"' and char == "\\" and i + 1 < len(line):
                code = line[i + 1]
                width = {"x": 2, "u": 4, "U": 8}.get(code)
                if width:
                    try:
                        text.add(chr(int(line[i + 2:i + 2 + width], 16)), row + 1)
                    except (ValueError, OverflowError) as error:
                        raise ScanError(f"line {row + 1}: bad escape in a quoted string") from error
                    i += 2 + width
                else:
                    text.add(ESCAPES.get(code, code), row + 1)
                    i += 2
                continue
            if char in " \t" and not line[i:].strip():
                break
            text.add(char, row + 1)
            i += 1
        escaped = quote == '"' and line.endswith("\\") and i >= len(line) - 1
        blanks = 0
        row += 1
        while row < len(rows) and not rows[row].strip():
            blanks += 1
            row += 1
        if escaped:
            if text.chars and text.chars[-1] == "\\":
                text.chars.pop()
                text.lines.pop()
        else:
            text.add("\n" * blanks or " ", row)
        i = indent_of(rows[row]) if row < len(rows) else 0
    raise ScanError(f"line {index + 1}: a quoted string is not closed")


def strip_comment(value):
    found = re.search(r"(?:^|\s)#", value)
    return (value[:found.start()].rstrip(), True) if found else (value.rstrip(), False)


def read_plain(rows, index, value, parent):
    """Read a plain scalar that starts with value and may go on over more-indented rows."""
    text = Text()
    value, ended = strip_comment(value)
    text.add(value, index + 1)
    row, blanks = index + 1, 0
    while row < len(rows) and not ended:
        if not rows[row].strip():
            blanks += 1
        elif indent_of(rows[row]) <= parent:
            break
        else:
            value, ended = strip_comment(rows[row].strip())
            if value:
                text.add("\n" * blanks or (" " if text.chars[0] else ""), row + 1)
                text.add(value, row + 1)
            blanks = 0
        row += 1
    return text.result()


def find_blocks(source):
    """Return the run blocks of a workflow or composite action, and the flow-style ones.

    This reads the subset of YAML that workflows use. A `run:` inside a flow mapping ({run: ...})
    is returned separately, as text that is not followed.
    """
    rows = [row.rstrip("\r") for row in source.split("\n")]
    keys = []  # (row, column, starts a list item, key, scalar, literal, anchor, alias)
    flows = []
    index = 0
    while index < len(rows):
        row = rows[index]
        following = index + 1
        if not row.strip() or row.lstrip().startswith("#"):
            index = following
            continue
        found = KEY.match(row)
        if not found:
            # A list item that is a block scalar: skip its text, it is not YAML.
            item = re.match(r"^(\s*)(?:-\s+)+(\S.*)$", row)
            header = BLOCK_HEADER.match(PROPERTIES.sub("", item.group(2))) if item else None
            if header:
                following = read_block_scalar(rows, index, len(item.group(1)), "|", None)[2]
            elif FLOW_RUN.search(row):
                following = add_flow(rows, index, flows)
            index = following
            continue
        column = len(found.group("lead"))
        key = found.group("key").strip("\"'")
        value, start = found.group("value"), found.start("value")
        anchor = None
        properties = PROPERTIES.match(value)
        if properties:
            anchor = properties.group("anchor")
            value, start = value[properties.end():], start + properties.end()
        header = BLOCK_HEADER.match(value)
        scalar, literal, alias = None, False, None
        if header:
            literal = header.group(1) == "|"
            text, lines, following = read_block_scalar(
                rows, index, column, header.group(1), header.group(2) or header.group(3)
            )
            scalar = (text, lines)
        elif value[:1] in ("'", '"'):
            text, lines, last = read_quoted(rows, index, start)
            scalar = (text, lines)
            following = last + 1
        elif value.startswith("*"):
            alias = strip_comment(value[1:])[0]
        elif value[:1] in ("{", "["):
            if FLOW_RUN.search(value):
                following = add_flow(rows, index, flows)
        elif not value and KEY.match(next((r for r in rows[following:] if r.strip()), "")):
            pass  # a mapping, as in defaults.run
        elif key == "run" and not value and following < len(rows) and rows[following].lstrip()[:1] in ("'", '"'):
            text, lines, last = read_quoted(rows, following, indent_of(rows[following]))
            scalar = (text, lines)
            following = last + 1
        elif key in ("run", "shell") or anchor:
            scalar = read_plain(rows, index, value, column)
        keys.append((index, column, "-" in found.group("lead"), key, scalar, literal, anchor, alias))
        index = following

    aliases = {entry[7] for entry in keys if entry[3] == "run" and entry[7]}
    blocks = []
    for position, entry in enumerate(keys):
        row, _, _, key, scalar, literal, anchor, _ = entry
        if scalar and scalar[0].strip() and (key == "run" or anchor in aliases):
            blocks.append(Block(scalar[0], scalar[1], row + 1, literal, step_shell(keys, position)))
    return blocks, flows


def add_flow(rows, index, flows):
    """Keep a flow mapping with a run key as text, up to the row that closes its brackets."""
    depth, end = 0, index
    while end < len(rows):
        depth += sum(rows[end].count(c) for c in "{[") - sum(rows[end].count(c) for c in "}]")
        end += 1
        if depth <= 0:
            break
    text = Text()
    for row in range(index, end):
        text.add(rows[row] + "\n", row + 1)
    flows.append(Block(*text.result(), index + 1, False, None))
    return end


def step_shell(keys, position):
    """Return the `shell:` next to the run key at position, or None."""
    column = keys[position][1]
    for step in (-1, 1):
        i = position
        while True:
            if step == -1 and keys[i][1] == column and keys[i][2]:
                break  # the first key of the step
            i += step
            if not 0 <= i < len(keys) or keys[i][1] < column:
                break
            if step == 1 and keys[i][1] == column and keys[i][2]:
                break  # the next step
            if keys[i][1] == column and keys[i][3] == "run":
                break  # not valid YAML; without this, many of them take quadratic time
            if keys[i][1] == column and keys[i][3] == "shell" and keys[i][4]:
                return keys[i][4][0].strip()
    return None


# --- Shell: parse ----------------------------------------------------------------------------------

# Parts of a word. Quoted is not kept: word splitting does not change where a value goes.
Lit = namedtuple("Lit", "text")
# ${name[index] op default}, flag: "", "!" or "#"
Var = namedtuple("Var", "name op default flag index", defaults=("",))
Sub = namedtuple("Sub", "body raw at")           # $(...) and `...`
Proc = namedtuple("Proc", "direction body raw at")  # <(...) and >(...)
Array = namedtuple("Array", "words")             # NAME=(...)
Expr = namedtuple("Expr", "text")                # ${{ ... }} and $((...))
Word = namedtuple("Word", "parts raw line")

Redirect = namedtuple("Redirect", "fd op target line")  # target: a Word; for << the body
Simple = namedtuple("Simple", "assigns words redirects first last")
Group = namedtuple("Group", "body subshell redirects first last")
If = namedtuple("If", "clauses otherwise redirects first last")
Loop = namedtuple("Loop", "condition name words body redirects first last")
Case = namedtuple("Case", "word arms redirects first last")
Function = namedtuple("Function", "name body")
Pipeline = namedtuple("Pipeline", "commands negated")
AndOr = namedtuple("AndOr", "first rest")  # rest: [(operator, Pipeline)]

ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)(?:\[[^\]]*\])?(\+?)=")
OPERATORS = (";;&", ";;", ";&", "&&", "||", "|&", ";", "|", "&", "(", ")", "\n")
REDIRECTS = ("&>>", "&>", "<<<", "<<-", "<<", "<>", "<&", ">>", ">&", ">|", "<", ">")
CLOSERS = {"then", "elif", "else", "fi", "do", "done", "esac", "}"}
WORD_END = " \t\n;|&()<>"


class Parser:
    def __init__(self, text, lines):
        self.text = text
        self.lines = lines
        self.i = 0
        self.heredocs = []

    def line(self, at=None):
        at = self.i if at is None else at
        if not self.lines:
            return 1
        return self.lines[max(0, min(at, len(self.lines) - 1))]

    def fail(self, message):
        raise ParseError(f"line {self.line()}: {message}")

    def peek(self, text):
        return self.text.startswith(text, self.i)

    def parse(self):
        body = self.command_list(())
        if self.i < len(self.text):
            self.fail("unexpected text")
        return body

    # Blanks, comments, newlines and here-documents.

    def blanks(self, newlines=False):
        text = self.text
        while self.i < len(text):
            char = text[self.i]
            if char in " \t\r":
                self.i += 1
            elif text.startswith("\\\n", self.i):
                self.i += 2
            elif char == "#":
                end = text.find("\n", self.i)
                self.i = len(text) if end < 0 else end
            elif char == "\n" and newlines:
                self.newline()
            else:
                return

    def newline(self):
        self.i += 1
        pending, self.heredocs = self.heredocs, []
        for holder, delimiter, quoted, tabs in pending:
            start = self.i
            body, at = [], []
            while self.i < len(self.text):
                end = self.text.find("\n", self.i)
                end = len(self.text) if end < 0 else end
                row = self.text[self.i:end]
                offset = len(row) - len(row.lstrip("\t")) if tabs else 0
                self.i = min(end + 1, len(self.text))
                if row[offset:] == delimiter:
                    break
                body.append(row[offset:] + "\n")
                at.extend([self.line(end - 1 if end else 0)] * (len(row) - offset + 1))
            content = "".join(body)
            if quoted:
                holder.append(Word([Lit(content)], content, self.line(start)))
            else:
                holder.append(Parser(content, at).double_quoted_text())

    def double_quoted_text(self):
        """The whole text as one word, read as inside double quotes (a here-document)."""
        parts = []
        while self.i < len(self.text):
            self.quoted_piece(parts, '\\$`\n')
        return Word(join(parts), self.text, self.line(0))

    # Lists and pipelines.

    def command_list(self, closers):
        """Read commands up to one of closers (reserved words, `)` or `;;`), which is not read."""
        items = []
        while True:
            self.blanks(newlines=True)
            if self.i >= len(self.text) or self.at_closer(closers):
                return items
            items.append(self.and_or())
            self.blanks()
            if self.i < len(self.text):
                if self.peek(";;") or self.peek(";&"):
                    if not self.at_closer(closers):
                        self.fail("unexpected ;;")
                elif self.text[self.i] in ";&":
                    self.i += 1
                elif self.text[self.i] != "\n" and not self.at_closer(closers):
                    self.fail("unexpected text after a command")

    def at_closer(self, closers):
        if ")" in closers and self.peek(")"):
            return True
        if ";;" in closers and (self.peek(";;") or self.peek(";&")):
            return True
        word = self.reserved()
        if word in closers:
            return True
        if word in CLOSERS:
            self.fail(f"unexpected {word}")
        return False

    def reserved(self):
        found = re.compile(r"[a-z]+(?=[\s;|&()<>]|$)|[{}!](?=[\s;)]|$)|\[\[(?=\s)").match(self.text, self.i)
        return found.group() if found else ""

    def expect(self, word):
        self.blanks(newlines=True)
        if self.reserved() != word:
            self.fail(f"expected {word}")
        self.i += len(word)

    def and_or(self):
        first = self.pipeline()
        rest = []
        while True:
            self.blanks()
            operator = self.text[self.i:self.i + 2]
            if operator not in ("&&", "||"):
                return AndOr(first, rest)
            self.i += 2
            self.blanks(newlines=True)
            rest.append((operator, self.pipeline()))

    def pipeline(self):
        negated = False
        while self.reserved() in ("!", "time"):
            negated ^= self.reserved() == "!"
            self.i += len(self.reserved())
            self.blanks()
        commands = [self.command()]
        while True:
            self.blanks()
            if not self.peek("|") or self.peek("||"):
                return Pipeline(commands, negated)
            merge = self.peek("|&")
            self.i += 2 if merge else 1
            if merge:
                last = commands[-1]
                if isinstance(last, Function):
                    self.fail("unexpected |&")
                line = self.line()
                extra = Redirect("2", ">&", Word([Lit("1")], "1", line), line)
                commands[-1] = last._replace(redirects=last.redirects + [extra])
            self.blanks(newlines=True)
            commands.append(self.command())

    # Commands.

    def command(self):
        start = self.i
        first = self.line()
        word = self.reserved()
        if self.peek("(("):
            save = self.i
            self.i += 1
            end = self.matching_paren()
            if self.text[end:end + 2] == "))":
                raw = self.text[save:end + 2]
                self.i = end + 2
                words = [Word([Lit("((")], "((", first), Word([Lit(raw)], raw, first)]
                return Simple([], words, self.redirects(), first, self.line(self.i - 1))
            self.i = save
        if self.peek("("):
            self.i += 1
            body = self.command_list((")",))
            self.close(")")
            return Group(body, True, self.redirects(), first, self.line(self.i - 1))
        if word == "{":
            self.i += 1
            body = self.command_list(("}",))
            self.expect("}")
            return Group(body, False, self.redirects(), first, self.line(self.i - 1))
        if word == "if":
            return self.if_command(first)
        if word in ("while", "until"):
            self.i += len(word)
            condition = self.command_list(("do",))
            return self.loop_body(condition, None, [], first)
        if word in ("for", "select"):
            return self.for_command(first)
        if word == "case":
            return self.case_command(first)
        if word == "[[":
            return self.double_bracket(first)
        found = re.compile(r"(?:function\s+([^\s(){}]+)\s*(?:\(\s*\))?|([\w.:-]+)[ \t]*\([ \t]*\))\s*").match(
            self.text, self.i
        )
        if found:
            self.i = found.end()
            self.blanks(newlines=True)
            return Function(found.group(1) or found.group(2), self.command())
        simple = self.simple(first)
        if self.i == start:
            self.fail("expected a command")
        return simple

    def close(self, char):
        self.blanks(newlines=True)
        if not self.peek(char):
            self.fail(f"expected {char}")
        self.i += len(char)

    def if_command(self, first):
        clauses, otherwise = [], []
        self.expect("if")
        while True:
            condition = self.command_list(("then",))
            self.expect("then")
            clauses.append((condition, self.command_list(("elif", "else", "fi"))))
            word = self.reserved()
            self.i += len(word)
            if word == "else":
                otherwise = self.command_list(("fi",))
                self.expect("fi")
            elif not word:
                self.fail("expected fi")
            if word != "elif":
                return If(clauses, otherwise, self.redirects(), first, self.line(self.i - 1))

    def loop_body(self, condition, name, words, first):
        self.expect("do")
        body = self.command_list(("done",))
        self.expect("done")
        return Loop(condition, name, words, body, self.redirects(), first, self.line(self.i - 1))

    def for_command(self, first):
        self.i += len(self.reserved())
        self.blanks()
        name, words = None, []
        if self.peek("(("):
            self.i += 1
            self.i = self.matching_paren() + 2
        else:
            name = self.word().raw
            self.blanks(newlines=True)
            if self.reserved() == "in":
                self.i += 2
                self.blanks()
                while self.i < len(self.text) and self.text[self.i] not in ";\n":
                    words.append(self.word())
                    self.blanks()
            else:
                words = [Word([Var("@", "", None, "")], "$@", first)]
        self.blanks()
        if self.peek(";"):
            self.i += 1
        return self.loop_body(None, name, words, first)

    def case_command(self, first):
        self.i += len("case")
        self.blanks()
        subject = self.word()
        self.expect("in")
        arms = []
        while True:
            self.blanks(newlines=True)
            if self.reserved() == "esac":
                self.i += len("esac")
                return Case(subject, arms, self.redirects(), first, self.line(self.i - 1))
            if self.peek("("):
                self.i += 1
            patterns = []
            while True:
                self.blanks()
                patterns.append(self.word().raw)
                self.blanks()
                if not self.peek("|"):
                    break
                self.i += 1
            self.close(")")
            arms.append((patterns, self.command_list((";;", "esac"))))
            for operator in (";;&", ";;", ";&"):
                if self.peek(operator):
                    self.i += len(operator)
                    break

    def double_bracket(self, first):
        words = [Word([Lit("[[")], "[[", first)]
        self.i += 2
        while True:
            self.blanks(newlines=True)
            if self.i >= len(self.text):
                self.fail("expected ]]")
            if re.compile(r"\]\](?=[\s;|&)]|$)").match(self.text, self.i):
                self.i += 2
                words.append(Word([Lit("]]")], "]]", self.line(self.i - 1)))
                return Simple([], words, self.redirects(), first, self.line(self.i - 1))
            if self.text[self.i] in WORD_END:
                words.append(Word([Lit(self.text[self.i])], self.text[self.i], self.line()))
                self.i += 1
            else:
                words.append(self.word())

    def redirects(self):
        """Read the redirections after a compound command."""
        found = []
        while True:
            self.blanks()
            redirect = self.redirect()
            if not redirect:
                return found
            found.append(redirect)

    def redirect(self):
        """Read one redirection here, or return None."""
        number = re.compile(r"(\d+|\{\w+\})(?=[<>])").match(self.text, self.i)
        at = number.end() if number else self.i
        operator = next((op for op in REDIRECTS if self.text.startswith(op, at)), None)
        if not operator or self.text.startswith(("<(", ">("), at):
            return None
        line = self.line()
        self.i = at + len(operator)
        self.blanks()
        fd = number.group(1) if number else ("0" if operator[0] == "<" else "1")
        if operator in ("<<", "<<-"):
            delimiter = self.word()
            quoted = any(char in delimiter.raw for char in "'\"\\")
            holder = []
            self.heredocs.append((holder, re.sub(r"['\"\\]", "", delimiter.raw), quoted, operator == "<<-"))
            return Redirect(fd, "<<", holder, line)
        return Redirect(fd, operator, self.word(), line)

    def simple(self, first):
        assigns, words, redirects = [], [], []
        while True:
            self.blanks()
            if self.i >= len(self.text) or self.text[self.i] == "\n":
                break
            redirect = self.redirect()
            if redirect:
                redirects.append(redirect)
                continue
            if self.text[self.i] in WORD_END and not self.text.startswith(("<(", ">("), self.i):
                break
            word = self.word()
            if not words and ASSIGNMENT.match(word.raw):
                assigns.append(word)
            else:
                words.append(word)
        return Simple(assigns, words, redirects, first, self.line(self.i - 1))

    # Words.

    def word(self):
        start = self.i
        line = self.line()
        parts = []
        text = self.text
        while self.i < len(text):
            char = text[self.i]
            if text.startswith(("<(", ">("), self.i):
                self.i += 2
                body, raw = self.substitution()
                parts.append(Proc(char, body, raw, start))
            elif char == "(" and ASSIGNMENT.match(text[start:self.i]) and text[self.i - 1] == "=":
                self.i += 1
                words = []
                while True:
                    self.blanks(newlines=True)
                    if self.peek(")"):
                        self.i += 1
                        break
                    words.append(self.word())
                parts.append(Array(words))
            elif char == "(" and self.i > start and text[self.i - 1] in "?*+@!":  # extglob: !(a|b)
                end = self.matching_paren() + 1
                parts.append(Lit(text[self.i:end]))
                self.i = end
            elif char in WORD_END:
                break
            elif char == "'":
                end = text.find("'", self.i + 1)
                if end < 0:
                    self.fail("a single quote is not closed")
                parts.append(Lit(text[self.i + 1:end]))
                self.i = end + 1
            elif char == '"' or text.startswith('$"', self.i):
                self.i += 1 if char == '"' else 2
                while not self.peek('"'):
                    if self.i >= len(text):
                        self.fail("a double quote is not closed")
                    self.quoted_piece(parts, '\\$`"\n')
                self.i += 1
            elif text.startswith("$'", self.i):
                found = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S).match(text, self.i)
                if not found:
                    self.fail("a $' quote is not closed")
                parts.append(Lit(unescape(found.group(1))))
                self.i = found.end()
            else:
                self.quoted_piece(parts, None)
        if self.i == start:
            self.fail("expected a word")
        return Word(join(parts), text[start:self.i], line)

    def quoted_piece(self, parts, escapable):
        """Read one piece of a word. escapable: what a backslash escapes here; None for all."""
        text = self.text
        char = text[self.i]
        if char == "\\" and self.i + 1 < len(text):
            following = text[self.i + 1]
            self.i += 2
            if following == "\n":
                return
            keep = escapable is not None and following not in escapable
            parts.append(Lit("\\" + following if keep else following))
        elif char == "`":
            end = self.i + 1
            while end < len(text) and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            if end >= len(text):
                self.fail("a backquote is not closed")
            raw = re.sub(r"\\([\\`$])", r"\1", text[self.i + 1:end])
            body = Parser(raw, [self.line()] * len(raw)).parse()
            parts.append(Sub(body, raw, self.i))
            self.i = end + 1
        elif char == "$":
            self.dollar(parts, escapable is not None)
        else:
            parts.append(Lit(char))
            self.i += 1

    def dollar(self, parts, quoted):
        text = self.text
        at = self.i
        if text.startswith("${{", at):
            end = text.find("}}", at)
            if end < 0:
                self.fail("a ${{ is not closed")
            parts.append(Expr(text[at:end + 2]))
            self.i = end + 2
        elif text.startswith("$((", at):
            self.i = at + 2
            end = self.matching_paren()
            if text[end:end + 2] == "))":
                parts.append(Expr(text[at:end + 2]))
                self.i = end + 2
            else:
                body, raw = self.substitution()
                parts.append(Sub(body, raw, at))
        elif text.startswith("$(", at):
            self.i = at + 2
            body, raw = self.substitution()
            parts.append(Sub(body, raw, at))
        elif text.startswith("${", at):
            self.i = at + 2
            # In "${X:-it's}" the single quote is text.
            literal_quote = quoted and re.compile(r"\w+:?[-=+?]").match(text, self.i)
            end = self.matching("{", "}", '"' if literal_quote else "'\"")
            parts.append(self.expansion(text[at + 2:end], at + 2))
            self.i = end + 1
        else:
            found = re.compile(r"\$([A-Za-z_]\w*|[0-9@*#?$!-])").match(text, at)
            if found:
                parts.append(Var(found.group(1), "", None, ""))
                self.i = found.end()
            else:
                parts.append(Lit("$"))
                self.i += 1

    def expansion(self, inner, at):
        found = re.match(r"([!#]?)([A-Za-z_]\w*|[0-9]+|[@*?$!#-])(\[[^\]]*\])?(.*)$", inner, re.S)
        if not found:
            self.fail("cannot read a ${...}")
        flag, name, subscript, operation = found.groups()
        if flag == "!" and (subscript in ("[@]", "[*]") or operation in ("@", "*")):
            return Expr(f"${{{inner}}}")  # the keys of an array, or names of variables
        default = None
        use = re.match(r":?[-=+]", operation)
        if use:
            start = at + found.start(4) + use.end()
            word = operation[use.end():]
            lines = self.lines[start:start + len(word)] if self.lines else []
            default = Parser(word.replace('"', " "), lines).double_quoted_text().parts
            operation = use.group()
        return Var(name, operation, default, flag, subscript or "")

    def substitution(self):
        """Read the body of $( or <( after its parenthesis, and the closing one."""
        start = self.i
        pending, self.heredocs = self.heredocs, []
        body = self.command_list((")",))
        self.heredocs = pending
        raw = self.text[start:self.i]
        self.close(")")
        return body, raw

    def skip_quotes(self, i, quotes):
        """Return the end of the quoted or escaped piece at i, or i when there is none."""
        text = self.text
        if text[i] == "\\":
            return i + 2
        if text[i] in quotes:
            end = i + 1
            while end < len(text) and text[end] != text[i]:
                end += 2 if text[end] == "\\" and text[i] == '"' else 1
            return end + 1
        return i

    def matching(self, opening, closing, quotes):
        depth, i = 1, self.i
        if opening == "(":
            i += 1  # self.i is on the opening parenthesis
        while i < len(self.text):
            after = self.skip_quotes(i, quotes)
            if after != i:
                i = after
                continue
            if self.text[i] == opening:
                depth += 1
            elif self.text[i] == closing:
                depth -= 1
                if not depth:
                    return i
            i += 1
        self.fail(f"expected {closing}")
        return None

    def matching_paren(self):
        return self.matching("(", ")", "'\"")


def join(parts):
    """Merge literals that follow each other."""
    merged = []
    for part in parts:
        if isinstance(part, Lit) and merged and isinstance(merged[-1], Lit):
            merged[-1] = Lit(merged[-1].text + part.text)
        else:
            merged.append(part)
    return merged


def unescape(text):
    """The escapes of $'...', printf and echo -e that matter here."""
    codes = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "e": "\x1b"}
    return re.sub(r"\\(.)", lambda m: codes.get(m.group(1), m.group(1)), text, flags=re.S)


# --- Shell: follow the values ----------------------------------------------------------------------

# A value is a tuple of pieces: str, Unknown (not a secret), EnvFile, or Secret.
Unknown = namedtuple("Unknown", "label")
EnvFile = namedtuple("EnvFile", "name")
# key: two secrets with the same key hold the same text. kind: how it was made from bases:
#   read     the output of a secret store command
#   derived  the output of a command on the bases, or ${X#...}
#   escaped  the bases with %, CR and LF escaped for a workflow command
#   line     a line or field of the bases
#   pick     one of the bases, not known which
#   maskline ::add-mask:: in front of each line of the bases
# sure: False when a command this script does not know is on the way.
class Secret(namedtuple("Secret", "key kind bases text command line sure")):
    """Compared by key: comparing or hashing the bases as well takes exponential time."""

    __slots__ = ()

    def __eq__(self, other):
        return isinstance(other, Secret) and (self.key, self.sure) == (other.key, other.sure)

    def __ne__(self, other):
        return not self == other

    def __hash__(self):
        return hash(self.key)


Finding = namedtuple("Finding", "line anchors message warning")

ENV_FILES = ("GITHUB_ENV", "GITHUB_OUTPUT")
ENV_MENTION = re.compile(r"\bGITHUB_(?:ENV|OUTPUT)\b|\bgithub\.(?:env|output)\b")

# Reads in text that is not followed: other shells, and code passed to an interpreter.
READ_IN_TEXT = re.compile(
    r"\bssm\b.{0,200}?\bget-parameter.{0,400}?with-decryption"
    r"|\bsecretsmanager\b.{0,200}?get-secret-value"
    r"|\bgcloud\b.{0,100}?\bsecrets\W+versions\W+access\b"
    r"|\bkeyvault\W+secret\W+(?:show|download)\b"
    r"|\bvault\W+(?:read|kv\W+get)\b"
    r"|\bop\W+(?:read\b.{0,40}?op://|item\W+get\b)"
    r"|\bget_secret_value\s*\(|\bGetSecretValueCommand\b|\bWithDecryption\s*[=:]\s*[Tt]rue"
    r"|\bGet-SSMParameter\w*\b.{0,200}?-WithDecryption|\bGet-SECSecretValue\b|\bGet-AzKeyVaultSecret\b",
    re.S,
)

STORE_COMMANDS = (
    ("aws", ("ssm", ("get-parameter", "get-parameters", "get-parameters-by-path", "get-parameter-history"))),
    ("aws", ("secretsmanager", ("get-secret-value", "batch-get-secret-value"))),
    ("gcloud", ("secrets", "versions", "access")),
    ("az", ("keyvault", "secret", ("show", "download"))),
    ("vault", ("kv", "get")),
    ("vault", ("read",)),
    ("op", ("read",)),
    ("op", ("item", "get")),
)
# aws --query expressions that select metadata, not the value.
METADATA_QUERY = re.compile(
    r"^(?:Parameters?(?:\[[\d*]*\])?\.)?(?:Version|ARN|Name|Type|DataType|LastModifiedDate|VersionId|CreatedDate|Tier)$"
)

# Commands whose output is made of their input text.
TEXT_TOOLS = {
    "jq", "yq", "sed", "awk", "gawk", "mawk", "cut", "tr", "base64", "head", "tail", "grep", "egrep",
    "fgrep", "rg", "sort", "uniq", "rev", "tac", "fold", "paste", "column", "envsubst", "xargs",
    "openssl", "xxd", "od", "hexdump", "gzip", "gunzip", "zcat", "iconv", "dos2unix", "expr",
    "basename", "dirname", "nl", "strings", "sha256sum", "shasum", "md5sum", "sha1sum", "sha512sum",
    "python", "python3", "node", "perl", "ruby", "php", "deno", "bun",
}
# Text tools that can read the environment or run code.
INTERPRETERS = {"jq", "yq", "awk", "gawk", "mawk", "envsubst", "python", "python3", "node", "perl",
                "ruby", "php", "deno", "bun", "bash", "sh", "dash", "zsh"}
# Commands that use a secret but do not print it.
CONSUMERS = {
    "curl", "wget", "docker", "podman", "buildah", "skopeo", "gh", "git", "kubectl", "helm",
    "terraform", "tofu", "pulumi", "cdk", "npm", "npx", "pnpm", "yarn", "pip", "pip3", "uv", "cargo", "go",
    "psql", "mysql", "sqlite3", "redis-cli", "mongosh", "ssh", "scp", "sftp", "rsync", "ssh-add",
    "ssh-keygen", "gpg", "aws", "gcloud", "az", "vault", "op", "wc", "mkdir", "rm", "rmdir", "chmod",
    "chown", "touch", "ls", "stat", "sleep", "date", "cd", "pushd", "popd", "set", "shopt", "trap", "wait",
    "kill", "test", "[", "[[", "((", "true", "false", ":", "diff", "cmp", "mktemp", "uuidgen", "id", "let",
    "whoami", "hostname", "uname", "which", "type", "pwd", "make", "tar", "zip", "unzip", "umask", "ulimit",
}
# Consumers that print nothing.
SILENT = {"test", "[", "[[", "((", "true", "false", ":", "mkdir", "rm", "chmod", "touch", "sleep", "cd", "set",
          "shopt", "trap", "wait"}
# Commands that only read a file named in their arguments.
READERS = {"cat", "grep", "egrep", "fgrep", "rg", "head", "tail", "sort", "uniq", "cut", "jq", "wc", "ls",
           "stat", "test", "[", "[[", "touch", "chmod", "chown", "rm", "basename", "dirname", "sha256sum",
           "diff", "cmp", "mkdir", "xxd", "od", "tac", "nl"}
WRAPPERS = {"sudo", "command", "builtin", "nohup", "env", "time", "exec"}
TESTS = {"[", "[[", "((", "test", "grep", "egrep", "command", "which", "type", "false", "cmp", "diff"}
# Commands that print the environment, or a template filled from it.
ENVIRONMENT = {"env", "printenv", "envsubst"}
LOOP_TEXTS = ("", "for")  # the text of a "line" secret that stands for every line, as in a loop
# Limits that keep a hostile block from running for long. Beyond them the block is not followed.
MAX_STEPS = 200_000
MAX_NESTED = 100_000
MAX_PIECES = 2_000


class State:
    """What changes as the block runs. A branch works on a copy."""

    def __init__(self):
        self.vars = {}  # name -> (value, version)
        self.files = {}  # file name -> value
        self.masks = {}  # secret key -> "whole", "lines" or "deep" (every value inside it)
        self.unread = ()  # secrets a shell read as code (eval, source): any variable may hold them
        self.empty = frozenset()  # keys of the secrets a test found empty in this branch
        self.ended = False  # exit, return, break or continue

    def copy(self):
        new = State()
        new.vars, new.files, new.masks = dict(self.vars), dict(self.files), dict(self.masks)
        new.unread, new.empty, new.ended = self.unread, self.empty, self.ended
        return new


class Streams:
    def __init__(self, stdin, out, err, others=None):
        self.stdin, self.out, self.err = stdin, out, err
        self.others = dict(others or {})  # file descriptor from 3 up -> sink

    def copy(self, **changes):
        new = Streams(self.stdin, self.out, self.err, self.others)
        for name, value in changes.items():
            setattr(new, name, value)
        return new


class Capture:
    """The output of $(...), <(...) or a stage of a pipeline."""

    def __init__(self):
        self.value = []

    def write(self, value):
        self.value.extend(value)


class Discard:
    def write(self, value):
        pass


class Call:
    """A sink made of a function."""

    def __init__(self, function):
        self.write = function


def secrets_in(value):
    return tuple(piece for piece in value if isinstance(piece, Secret))


def literal(value):
    """The text of a value, with a placeholder for what is not known."""
    shown = []
    for piece in value:
        if isinstance(piece, str):
            shown.append(piece)
        elif isinstance(piece, EnvFile):
            shown.append("$" + piece.name)
        elif isinstance(piece, Unknown):
            shown.append(f"${{{piece.label}}}")
        else:
            shown.append(f"${{secret {piece.key}}}")
    return "".join(shown)


def known(value):
    """The value without the pieces whose text is not known."""
    return tuple(piece for piece in value if isinstance(piece, (str, EnvFile)))


def strip_newlines(value):
    value = list(value)
    while value and isinstance(value[-1], str):
        value[-1] = value[-1].rstrip("\n")
        if value[-1]:
            break
        value.pop()
    return tuple(value)


class Evaluator:
    """Follow the values through one run block, and collect the findings."""

    def __init__(self, block):
        self.block = block
        self.state = State()
        self.findings = {}
        self.keys = {}
        self.names = {}  # secret key -> the shell variable that held it first
        self.versions = 0
        self.steps = 0
        self.functions = {}
        self.called = set()
        self.calls = []
        self.current = (block.key_line, block.key_line)
        self.log_line = []
        self.env_lines = {}  # env file -> the line being written
        self.env_heredocs = {}  # env file -> (name, delimiter)
        self.in_loop = 0
        self.scopes = []  # the open loops and functions: (kind, states that left it early)

    def spend(self, steps):
        self.steps += steps
        if self.steps > MAX_STEPS:
            raise ParseError("the block is too complex to follow")

    def run(self):
        body = Parser(self.block.text, self.block.lines).parse()
        log = Call(self.to_log)
        self.run_list(body, Streams((), log, log))
        # A function that is never called here may be called in a way that is not followed (trap).
        self.state.ended = False
        for name, function in list(self.functions.items()):
            if name not in self.called:
                self.call_function(name, function, [], Streams((), log, log))
                self.state.ended = False
        return list(self.findings.values())

    # Secrets.

    def secret(self, kind, bases, text, command="", line=0, sure=True):
        bases = tuple(sorted(set(bases), key=lambda base: base.key))
        if kind == "pick" and len(bases) == 1 and sure:
            return bases[0]
        if bases:
            command, line = bases[0].command, bases[0].line
            sure = sure and all(base.sure for base in bases)
        identity = (kind, text, tuple(base.key for base in bases))
        key = self.keys.setdefault(identity, len(self.keys) + 1)
        return Secret(key, kind, bases, text, command, line, sure)

    def versioned(self, text):
        """The text with the versions of its variables: equal results mean equal values."""
        names = sorted(set(re.findall(r"\$\{?[!#]?(\w+)", text)))
        found = [(name, self.state.vars[name][1]) for name in names if name in self.state.vars]
        return f"{' '.join(text.split())} {found}" if found else " ".join(text.split())

    def mask(self, secret, how, seen=None):
        order = ("whole", "lines", "deep")
        seen = set() if seen is None else seen
        if (secret.key, how) in seen:
            return
        seen.add((secret.key, how))
        now = self.state.masks.get(secret.key)
        if now is None or order.index(how) > order.index(now):
            self.state.masks[secret.key] = how
        if covers_bases(secret):
            for base in secret.bases:
                self.mask(base, "lines" if how == "whole" else how, seen)
        elif secret.kind == "maskline" and not picks_field(secret.text):
            for base in secret.bases:
                self.mask(base, how, seen)
        if how in ("lines", "deep") and secret.kind == "derived" and every_value(secret.text):
            for base in secret.bases:
                self.mask(base, "deep", seen)

    def masked(self, secret, known_masks=None):
        """Return how the secret is masked now, or None."""
        known_masks = {} if known_masks is None else known_masks
        if secret.key not in known_masks:
            known_masks[secret.key] = self.find_mask(secret, known_masks)
        return known_masks[secret.key]

    def find_mask(self, secret, known_masks):
        how = self.state.masks.get(secret.key)
        if how:
            return how
        found = [self.masked(base, known_masks) for base in secret.bases]
        if not found or None in found:
            return None
        if secret.kind == "pick":
            return min(found, key=("first", "whole", "lines", "deep").index)
        if secret.kind in ("line", "escaped", "maskline") and "whole" not in found:
            return "lines"
        if secret.kind == "line" and secret.text in LOOP_TEXTS:
            return "first"  # lines of a value that is masked as a whole: only the first line is
        if secret.kind == "derived" and set(found) == {"deep"}:
            return "deep"
        return None

    # Where output goes.

    def to_log(self, value):
        """Output that reaches the runner, which reads its ::add-mask:: lines."""
        for piece in value:
            if isinstance(piece, str):
                rows = piece.split("\n")
                self.log_line.append(rows[0])
                for row in rows[1:]:
                    self.end_log_line()
                    self.log_line = [row]
            elif isinstance(piece, Secret) and piece.kind == "maskline":
                self.mask(piece, "deep" if every_value(piece.text) else "lines")
            else:
                self.log_line.append(piece)

    def end_log_line(self):
        pieces = [piece for piece in self.log_line if piece != ""]
        text = []
        while pieces and isinstance(pieces[0], str):
            text.append(pieces.pop(0))
        # Something before or after the value would be part of the mask, which then never matches.
        if "".join(text).lstrip() == "::add-mask::" and len(pieces) == 1 and isinstance(pieces[0], Secret):
            self.mask(pieces[0], "whole")

    def env_file(self, name, first, line):
        """A sink for $GITHUB_ENV or $GITHUB_OUTPUT, opened on these lines."""

        def write(value):
            row = self.env_lines.setdefault(name, [])
            for piece in value:
                if not isinstance(piece, str):
                    row.append(piece)
                    if isinstance(piece, Secret):
                        self.env_write(piece, name, self.target_name(name, row[:20]), (first, line))
                    continue
                texts = piece.split("\n")
                row.append(texts[0])
                for text in texts[1:]:
                    self.end_env_line(name, literal(row))
                    row[:] = [text]

        return Call(write)

    def end_env_line(self, name, row):
        open_heredoc = self.env_heredocs.get(name)
        if open_heredoc:
            if row == open_heredoc[1]:
                del self.env_heredocs[name]
            return
        found = re.match(r"^\s*([A-Za-z_][\w-]*)<<(.+)$", row)
        if found:
            self.env_heredocs[name] = found.groups()

    def target_name(self, name, row):
        if name in self.env_heredocs:
            return self.env_heredocs[name][0]
        found = re.match(r"^\s*([A-Za-z_][\w-]*)=", literal(row))
        return found.group(1) if found else None

    def env_write(self, secret, name, target, anchors, sure=True):
        how = self.masked(secret)
        heredoc = name in self.env_heredocs
        if how and how != "first" and not (how == "whole" and heredoc):
            return
        line = self.current[0]
        subject = target or "A value"
        variable = self.names.get(secret.key)
        if variable and variable != target:
            subject += f" (from the shell variable {variable})"
        origin = f"a value read at run time ({secret.command}, line {secret.line})"
        if how:
            form = "line by line" if how == "first" else "in the NAME<<EOF form"
            message = (
                f"{subject} is written to {name} {form}, but {origin} is masked only as a whole. "
                "::add-mask:: takes one line, so the runner prints the other lines of a value with several "
                f"lines, unmasked. Mask it line by line, or load it with {SHARED_ACTION}."
            )
        else:
            verb = "is" if sure and secret.sure else "may be"
            message = f"{subject} {verb} written to {name} from {origin} without being masked first."
        # The output of an unknown command that got a masked value: often a URL or an id.
        weak = not secret.sure and bool(secret.bases) and all(self.masked(base) for base in secret.bases)
        lines = frozenset(self.current + tuple(anchors))
        finding = Finding(line, lines, message, bool(how) or weak)
        self.findings.setdefault((line, name, target, secret.key), (finding, secret))

    def report(self):
        """The findings, with a hint where the mask comes too late. One per line and message."""
        found = {}
        for finding, secret in self.findings.values():
            message = finding.message
            if not finding.warning:
                try:
                    late = self.masked(secret)
                except RecursionError:
                    late = None
                if late:
                    message += " The mask comes after the write."
                message += (
                    f" Print ::add-mask:: for this value before the write, or load it with {SHARED_ACTION}."
                )
            found.setdefault((finding.line, message), finding._replace(message=message))
        return list(found.values())

    def open(self, word, streams, first, line):
        """The sink for a file name, from a redirection or an argument of tee."""
        for part in word.parts:
            if isinstance(part, Proc) and part.direction == ">":
                def run(value, body=part.body):
                    self.subshell(body, streams.copy(stdin=tuple(value)))

                return Call(run)
        return self.open_value(self.expand(word, streams), streams, first, line)

    def open_value(self, value, streams, first, line, append=True):
        for piece in value:
            if isinstance(piece, EnvFile):
                return self.env_file(piece.name, first, line)
        name = literal(value)
        if name == "/dev/null":
            return Discard()
        if name in ("/dev/stdout", "/dev/fd/1"):
            return streams.out
        if name in ("/dev/stderr", "/dev/fd/2", "/dev/tty"):
            return streams.err

        if not append:
            self.state.files[name] = ()

        def write(text):
            self.state.files[name] = self.limit(self.state.files.get(name, ()) + tuple(text))

        return Call(write)

    def limit(self, value):
        if len(value) <= MAX_PIECES:
            return value
        found = secrets_in(value)
        return (self.secret("derived", found, "a long value"),) if found else (Unknown("long"),)

    def redirect(self, redirects, streams, first):
        streams = streams.copy()
        for item in redirects:
            if item.op == "<<":
                streams.stdin = self.expand(item.target[0], streams) if item.target else ()
                continue
            if item.op == "<<<":
                streams.stdin = self.expand(item.target, streams) + ("\n",)
                continue
            if item.op in ("<", "<>"):
                value = self.expand(item.target, streams)
                if any(isinstance(part, Proc) for part in item.target.parts):
                    streams.stdin = value
                else:
                    streams.stdin = self.state.files.get(literal(value), (Unknown("file"),))
                continue
            if item.op == "<&":
                continue
            target = item.target.raw
            if item.op == ">&" and re.fullmatch(r"\d*-?", target):
                open_sinks = {**streams.others, "1": streams.out, "2": streams.err}
                sink = open_sinks.get(target.rstrip("-"), Discard())
            else:
                if any(isinstance(part, Proc) for part in item.target.parts):
                    sink = self.open(item.target, streams, first, item.line)
                else:
                    value = self.expand(item.target, streams)
                    sink = self.open_value(value, streams, first, item.line, append=item.op.endswith(">>"))
            both = item.op.startswith("&") or (item.op == ">&" and not target.rstrip("-").isdigit())
            if item.fd == "1" or both:
                streams.out = sink
            if item.fd == "2" or both:
                streams.err = sink
            if item.fd not in ("0", "1", "2"):
                streams.others[item.fd] = sink
        return streams

    # Words.

    def expand(self, word, streams):
        return self.expand_parts(word.parts, streams)

    def expand_parts(self, parts, streams):
        value = []
        for part in parts:
            if isinstance(part, Lit):
                value.append(part.text)
            elif isinstance(part, Var):
                value.extend(self.variable(part, streams))
            elif isinstance(part, (Sub, Proc)):
                if isinstance(part, Proc) and part.direction == ">":
                    continue
                output = strip_newlines(self.capture(part.body, streams))
                found = secrets_in(output)
                if len(found) > 1 and not "".join(p for p in output if isinstance(p, str)).strip():
                    if len(found) == sum(not isinstance(p, str) for p in output):
                        output = (self.secret("pick", found, ""),)  # $(if a; then read x; else read y; fi)
                if not output:
                    output = (Unknown(f"{self.versioned(part.raw)} @{part.at}"),)
                value.extend(output)
            elif isinstance(part, Array):
                for index, item in enumerate(part.words):
                    value.extend((" ",) if index else ())
                    piece = self.expand(item, streams)
                    if piece and isinstance(piece[0], str):  # ([key]=value)
                        piece = (re.sub(r"^\[[^\]]*\]=", "", piece[0]),) + piece[1:]
                    value.extend(p for p in piece if p != "")
            else:
                mention = re.search(r"\bgithub\.(env|output)\b|\bGITHUB_(ENV|OUTPUT)\b", part.text)
                if mention:
                    value.append(EnvFile("GITHUB_" + (mention.group(1) or mention.group(2)).upper()))
                else:
                    value.append(Unknown(part.text))
        return self.limit(tuple(value))

    def variable(self, part, streams):
        if part.flag == "#":
            return (Unknown("length"),)
        name = part.name
        if name in ENV_FILES:
            return (EnvFile(name),)
        if part.flag == "!":
            pointed = literal(self.state.vars[name][0]) if name in self.state.vars else ""
            if pointed in self.state.vars:
                return self.state.vars[pointed][0]
            held = [s for value, _ in self.state.vars.values() for s in secrets_in(value)]
            return (self.secret("pick", held, "", sure=False),) if held else (Unknown("!" + name),)
        if name in self.state.vars:
            value = self.state.vars[name][0]
            found = secrets_in(value)
            if part.index not in ("", "[@]", "[*]") and len(found) > 1:  # one of them, not known which
                value = (self.secret("pick", found, self.versioned(f"${name}{part.index}")),)
        elif self.state.unread and re.match(r"[A-Za-z_]", name):
            value = (self.secret("line", self.state.unread, name, sure=False),)
        else:
            value = (Unknown(name),)
        if part.default is not None:
            default = self.expand_parts(part.default, streams)
            if "+" in part.op:
                return default if secrets_in(default) else (Unknown(name + "+"),)
            if not secrets_in(value) and any(isinstance(p, (Secret, EnvFile)) for p in default):
                value = default
            if "=" in part.op:
                self.assign(name, value)
            return value
        if part.op and not part.op.startswith((":?", "?")):
            found = secrets_in(value)
            if found:
                kind = "escaped" if escapes(part.op) else "derived"
                return (self.secret(kind, found, self.versioned(part.op)),)
            if part.op.startswith("@"):
                return value
            return (Unknown(f"{name}{part.op} {self.state.vars.get(name, (0, 0))[1]}"),)
        return value

    def assign(self, name, value, append=False):
        if name in ENV_FILES:
            return
        if append and name in self.state.vars:
            value = self.limit(self.state.vars[name][0] + tuple(value))
        self.versions += 1
        self.state.vars[name] = (tuple(value), self.versions)
        if len(value) == 1 and isinstance(value[0], Secret):
            self.names.setdefault(value[0].key, name)

    def assignment(self, word, streams):
        found = ASSIGNMENT.match(word.raw)
        value = list(self.expand(word, streams))
        # The word starts with NAME= as literal text, except for NAME[$i]=.
        prefix = found.group(0)
        if value and isinstance(value[0], str) and value[0].startswith(prefix):
            value[0] = value[0][len(prefix):]
        elif value:
            value = list(secrets_in(value)) or [Unknown(found.group(1))]
        self.assign(found.group(1), [piece for piece in value if piece != ""], bool(found.group(2)) or "[" in prefix)

    # Control flow.

    def subshell(self, body, streams):
        """Run a list whose variables do not survive. Its masks and files do."""
        before, ended = dict(self.state.vars), self.state.ended
        self.spend(len(before) // 50)
        scopes, self.scopes = self.scopes, []
        self.run_list(body, streams)
        self.scopes = scopes
        self.state.vars, self.state.ended = before, ended

    def capture(self, body, streams):
        output = Capture()
        # $(< file)
        if len(body) == 1 and not body[0].rest and len(body[0].first.commands) == 1:
            only = body[0].first.commands[0]
            if isinstance(only, Simple) and not only.words and not only.assigns and only.redirects:
                return self.redirect(only.redirects, streams, only.first).stdin
        current = self.current
        self.subshell(body, streams.copy(out=output))
        self.current = current
        return self.limit(tuple(output.value))

    def run_list(self, items, streams):
        for item in items:
            if self.state.ended:
                return
            self.run_and_or(item, streams)

    def run_and_or(self, item, streams):
        previous = item.first
        self.run_pipeline(previous, streams)
        for operator, pipeline in item.rest:
            test = is_test(previous)
            skipped = self.state.copy()
            if test:
                positive = (operator == "&&") != previous.negated
                self.assume_empty(self.state, previous, not positive)
                self.assume_empty(skipped, previous, positive)
            if self.state.ended:
                return
            self.run_pipeline(pipeline, streams)
            if test or operator == "||" or self.state.ended:
                self.state = self.merge([self.state, skipped])
            previous = pipeline

    def assume_empty(self, state, condition, outcome_is_false):
        """Record in state that a variable is empty: what `[ -n "$X" ]` means where it is false."""
        raw = " ".join(
            word.raw for command in condition.commands if isinstance(command, Simple) for word in command.words
        )
        variable = r'"?\$\{?(\w+)(?::?-)?\}?"?'
        not_empty = re.findall(rf"-n\s+{variable}", raw) + re.findall(rf"\[\[?\s+{variable}\s*\]", raw)
        not_empty += re.findall(rf"{variable}\s+!=\s*(?:\"\"|'')", raw)
        empty = re.findall(rf"-z\s+{variable}", raw) + re.findall(rf"{variable}\s+==?\s*(?:\"\"|'')", raw)
        if " -o " in raw or " -a " in raw or "||" in raw or "| |" in raw or "& &" in raw:
            return
        for name in not_empty if outcome_is_false else empty:
            if name in state.vars:
                keys, found = set(), list(secrets_in(state.vars[name][0]))
                while found:
                    secret = found.pop()
                    keys.add(secret.key)
                    if covers_bases(secret):
                        found.extend(secret.bases)
                state.empty |= keys
                self.versions += 1
                state.vars[name] = ((), self.versions)

    def merge(self, states):
        """The state after branches of which one ran."""
        alive = [state for state in states if not state.ended]
        if not alive:
            return states[0]
        merged = alive[0]
        for other in alive[1:]:
            merged = self.merge_two(merged, other)
        return merged

    def merge_two(self, one, two):
        self.spend((len(one.vars) + len(two.vars)) // 5)
        new = State()
        for name in list(one.vars) + [name for name in two.vars if name not in one.vars]:
            a, b = one.vars.get(name), two.vars.get(name)
            if a == b or b is None:
                new.vars[name] = a
            elif a is None:
                new.vars[name] = b
            else:
                self.versions += 1
                new.vars[name] = (self.either(a[0], b[0]), self.versions)
        for name in list(one.files) + [name for name in two.files if name not in one.files]:
            a, b = one.files.get(name), two.files.get(name)
            new.files[name] = a if a == b or b is None else b if a is None else self.either(a, b)
        # A mask made in one branch counts when the other branch does not have the value.
        for mine, other in ((one, two), (two, one)):
            held = {
                secret.key
                for value in [value for value, _ in other.vars.values()] + list(other.files.values())
                for secret in secrets_in(value)
            }
            for key, how in mine.masks.items():
                if key in other.masks or key in other.empty or key not in held:
                    new.masks.setdefault(key, how)
        new.unread = one.unread + tuple(s for s in two.unread if s not in one.unread)
        return new

    def leave(self, kind):
        """break, continue or return: keep the state for the end of the loop or function."""
        for scope, states in reversed(self.scopes):
            if scope == kind:
                states.append(self.state.copy())
                self.spend(len(self.state.vars) // 5)
                break
            if scope == "function":
                break
        self.state.ended = True

    def enter(self, kind, run, older):
        """Run a loop round or a function, and merge the states that left it early.

        older: the highest key of a secret from before the loop or function.
        """
        self.scopes.append((kind, []))
        run()
        _, states = self.scopes.pop()
        for state in states:
            # `[ "$line" = x ] && continue` before a mask: the mask still counts for a value from
            # before the loop, as the skipped round is one that has nothing to mask.
            for key, how in self.state.masks.items():
                if key <= older:
                    state.masks.setdefault(key, how)
        self.state = self.merge([self.state] + states)
        self.state.ended = False

    def either(self, a, b):
        if a == b:
            return a
        in_a, in_b = secrets_in(a), secrets_in(b)
        if not in_b:
            return a if in_a else (Unknown(f"either {self.versions}"),)
        if not in_a or set(in_a) == set(in_b):
            return b
        return (self.secret("pick", in_a + in_b, ""),)

    def run_pipeline(self, pipeline, streams):
        if len(pipeline.commands) == 1:
            self.run_command(pipeline.commands[0], streams)
            return
        stdin = streams.stdin
        for index, command in enumerate(pipeline.commands):
            before, ended = dict(self.state.vars), self.state.ended
            self.spend(len(before) // 50)
            scopes, self.scopes = self.scopes, []
            if index == len(pipeline.commands) - 1:
                self.run_command(command, streams.copy(stdin=stdin))
            else:
                output = Capture()
                self.run_command(command, streams.copy(stdin=stdin, out=output))
                stdin = self.limit(tuple(output.value))
            self.scopes = scopes
            self.state.vars, self.state.ended = before, ended

    def run_command(self, command, streams):
        self.spend(1)
        if isinstance(command, Function):
            self.functions[command.name] = command.body
            return
        if isinstance(command, Simple):
            self.current = (command.first, command.last)
            self.run_simple(command, streams)
            return
        self.current = (command.first, command.last)
        streams = self.redirect(command.redirects, streams, command.first)
        if isinstance(command, Group):
            if command.subshell:
                self.subshell(command.body, streams)
            else:
                self.run_list(command.body, streams)
        elif isinstance(command, If):
            self.run_if(command.clauses, command.otherwise, streams)
        elif isinstance(command, Loop):
            self.run_loop(command, streams)
        else:
            self.run_case(command, streams)

    def run_if(self, clauses, otherwise, streams):
        if not clauses:
            self.run_list(otherwise, streams)
            return
        condition, body = clauses[0]
        self.run_list(condition, streams)
        if self.state.ended:
            return
        other = self.state.copy()
        if len(condition) == 1 and not condition[0].rest:
            test = condition[0].first
            self.assume_empty(self.state, test, test.negated)
            self.assume_empty(other, test, not test.negated)
        self.run_list(body, streams)
        taken = self.state
        self.state = other
        self.run_if(clauses[1:], otherwise, streams)
        self.state = self.merge([taken, self.state])

    def run_loop(self, command, streams):
        rounds = [None, None]
        if command.name:
            values = [self.expand(word, streams) for word in command.words]
            rounds = []
            for value in values[:50]:
                found = secrets_in(value)
                rounds.append((self.secret("line", found, "for"),) if found else value)
            rounds = rounds or [None]
        self.in_loop += 1
        older = len(self.keys)
        # Twice at least, for what one round leaves to the next.
        for value in rounds if len(rounds) > 1 else rounds * 2:
            if value is not None:
                self.assign(command.name, value)
            if command.condition is not None:
                self.run_list(command.condition, streams)
            self.enter("loop", lambda: self.run_list(command.body, streams), older)
        self.in_loop -= 1

    def run_case(self, command, streams):
        self.expand(command.word, streams)
        before = self.state
        after = [] if any("*" in patterns for patterns, _ in command.arms) else [before.copy()]
        for _, body in command.arms:
            self.state = before.copy()
            self.run_list(body, streams)
            after.append(self.state)
        self.state = self.merge(after) if after else before

    def call_function(self, name, body, arguments, streams):
        if self.calls.count(name) >= 2 or len(self.calls) > 20:
            return
        self.called.add(name)
        saved = {key: self.state.vars.get(key) for key in list("123456789@*")}
        for key in saved:
            self.state.vars.pop(key, None)
        for index, value in enumerate(arguments[:9]):
            self.assign(str(index + 1), value)
        everything = []
        for value in arguments:
            everything.extend(value + (" ",))
        for key in "@*":
            self.assign(key, tuple(everything[:-1]))
        self.calls.append(name)
        self.enter("function", lambda: self.run_command(body, streams), len(self.keys))
        self.calls.pop()
        for key, value in saved.items():
            self.state.vars.pop(key, None)
            if value:
                self.state.vars[key] = value

    # Simple commands.

    def run_simple(self, command, streams):
        words = command.words
        if not words:
            for word in command.assigns:
                self.assignment(word, streams)
            self.redirect(command.redirects, streams, command.first)
            return
        before = dict(self.state.vars)
        prefix = []
        for word in command.assigns:
            self.assignment(word, streams)
            prefix.append(ASSIGNMENT.match(word.raw).group(1))
        inner = self.redirect(command.redirects, streams, command.first)
        values = [self.expand(word, inner) for word in words]
        self.current = (command.first, command.last)
        if words[0].raw == "exec" and len(words) == 1:
            streams.stdin, streams.out, streams.err = inner.stdin, inner.out, inner.err
            streams.others = inner.others
            return
        while len(words) > 1 and words[0].raw in WRAPPERS:
            words, values = words[1:], values[1:]
            while len(words) > 1 and (words[0].raw.startswith("-") or ASSIGNMENT.match(words[0].raw)):
                if ASSIGNMENT.match(words[0].raw):
                    self.assignment(words[0], inner)
                    prefix.append(ASSIGNMENT.match(words[0].raw).group(1))
                words, values = words[1:], values[1:]
        self.dispatch(command, words, values, inner)
        for name in prefix:  # NAME=value command: only the command has it
            self.state.vars.pop(name, None)
            if name in before:
                self.state.vars[name] = before[name]

    def dispatch(self, command, words, values, streams):
        name = os.path.basename(literal(values[0])) or words[0].raw
        arguments = values[1:]
        if name in self.functions:
            self.call_function(name, self.functions[name], arguments, streams)
        elif name in ("echo", "printf"):
            self.echo(name, arguments, streams)
        elif name == "exit":
            self.state.ended = True
        elif name in ("return", "break", "continue"):
            self.leave("function" if name == "return" else "loop")
        elif name in ("export", "local", "declare", "typeset", "readonly"):
            for word, value in zip(words[1:], arguments):
                if ASSIGNMENT.match(word.raw):
                    self.assignment(word, streams)
                else:  # export $(...): any variable may hold it
                    self.add_unread(secrets_in(value))
        elif name == "unset":
            for value in arguments:
                self.state.vars.pop(literal(value), None)
        elif name == "shift":
            for index in range(1, 9):
                following = self.state.vars.get(str(index + 1))
                self.state.vars.pop(str(index), None)
                if following:
                    self.state.vars[str(index)] = following
        elif name in ("read", "mapfile", "readarray"):
            self.read(name, words[1:], streams)
        elif name in ("eval", "source", "."):
            self.evaluate(name, arguments, streams)
        elif name == "tee":
            for word, value in zip(words[1:], arguments):
                if not word.raw.startswith("-"):
                    append = any(w.raw in ("-a", "--append") for w in words)
                    if any(isinstance(part, Proc) for part in word.parts):
                        sink = self.open(word, streams, command.first, command.first)
                    else:
                        sink = self.open_value(value, streams, command.first, command.first, append)
                    sink.write(streams.stdin)
            streams.out.write(streams.stdin)
        elif name == "cat":
            files = [value for word, value in zip(words[1:], arguments) if not re.match(r"-\w|--\w", word.raw)]
            for value in files or [("-",)]:
                if literal(value) == "-":
                    streams.out.write(streams.stdin)
                elif secrets_in(value):  # cat <(...)
                    streams.out.write(value + ("\n",))
                else:
                    streams.out.write(self.state.files.get(literal(value), (value[0], "\n") if not
                                      isinstance(value[0], str) else (Unknown("file"), "\n")))
        else:
            self.other(name, words, values, streams)

    def echo(self, name, arguments, streams):
        if name == "echo":
            newline, escapes_on = ("\n",), False
            while arguments and re.fullmatch(r"-[neE]+", literal(arguments[0])):
                option = literal(arguments[0])
                newline = () if "n" in option else newline
                escapes_on = escapes_on or "e" in option
                arguments = arguments[1:]
            output = []
            for index, value in enumerate(arguments):
                output.extend((" ",) if index else ())
                output.extend(unescape(p) if escapes_on and isinstance(p, str) else p for p in value)
            streams.out.write(tuple(output) + newline)
            return
        target = None
        if arguments and literal(arguments[0]) == "-v" and len(arguments) > 1:
            target, arguments = literal(arguments[1]), arguments[2:]
        if arguments and literal(arguments[0]) == "--":
            arguments = arguments[1:]
        output = self.format(arguments[0], list(arguments[1:])) if arguments else ()
        if target:
            self.assign(target, output)
        else:
            streams.out.write(output)

    def format(self, template, arguments):
        """printf: put the arguments in the template, again while arguments are left."""
        output = []
        while True:
            left = len(arguments)
            for piece in template:
                if not isinstance(piece, str):
                    output.append(piece)
                    continue
                for text in re.split(r"(%%|%[-+ #0]*[\d*]*(?:\.[\d*]+)?[a-zA-Z])", piece):
                    if text == "%%":
                        output.append("%")
                    elif len(text) > 1 and text[0] == "%":
                        value = arguments.pop(0) if arguments else ()
                        found = secrets_in(value)
                        if found and text not in ("%s", "%b"):
                            value = (self.secret("derived", found, text),)
                        output.extend(value)
                    else:
                        output.append(unescape(text))
            if not arguments or len(arguments) == left or len(output) > MAX_PIECES:
                for value in arguments:  # a template without a place for them
                    if len(output) > MAX_PIECES:
                        output.extend(secrets_in(value))
                return self.limit(tuple(output))

    def read(self, name, words, streams):
        names, skip = [], False
        for word in words:
            if skip:
                skip = False
            elif word.raw.startswith("-"):
                skip = word.raw[-1] in "dnNptuiOsCc" and word.raw not in ("-s", "-rs", "-t") or (
                    word.raw == "-t" and name == "read"
                )
            else:
                names.append(word.raw.strip("\"'"))
        value = strip_newlines(streams.stdin)
        found = secrets_in(value)
        # One name outside a loop takes the value as it is; it has one line or is cut to one.
        whole = len(names) == 1 and name == "read" and not self.in_loop
        names = names or (["REPLY"] if name == "read" else ["MAPFILE"])
        for target in names:
            if not found:
                self.assign(target, (Unknown(f"{target} read {self.versions}"),))
            elif whole:
                self.assign(target, value)
            else:
                # Masking one field does not mask the others. In a loop, `read key value` is taken
                # to mask the whole line when it masks the last field.
                every_line = name != "read" or self.in_loop and target == names[-1]
                self.assign(target, (self.secret("line", found, "" if every_line else target),))

    def add_unread(self, found):
        self.state.unread += tuple(s for s in found if s not in self.state.unread)

    def evaluate(self, name, arguments, streams):
        joined = []
        for value in arguments:
            joined.extend(value + (" ",))
        text = literal(joined)
        found = secrets_in(joined)
        if name != "eval":
            found += secrets_in(self.state.files.get(text.strip(), ()))
        if found:
            self.add_unread(found)
        elif name == "eval":
            self.nested(text, streams)

    def nested(self, text, streams):
        """Run a script given as text (eval, bash -c, bash with a here-document)."""
        if len(self.calls) > 20:
            return
        if len(text) > MAX_NESTED:
            raise ParseError("the block is too complex to follow")
        self.spend(len(text) // 20)
        body = Parser(text, [self.current[0]] * len(text)).parse()
        self.calls.append("")
        self.run_list(body, streams)
        self.calls.pop()

    def other(self, name, words, values, streams):
        """A command that is not built in: a read of a secret store, or something that uses one."""
        raw = " ".join(word.raw for word in words)
        store = store_command(values)
        if store:
            line = words[0].line
            secret = self.secret("read", (), self.versioned(raw), store, line)
            target = output_file(values)
            if target:
                self.open_value(target, streams, line, line).write((secret,))
            else:
                streams.out.write((secret, "\n"))
            return

        if name in ("bash", "sh", "dash", "zsh"):
            script, positional = None, []
            options = [literal(value) for value in values[1:]]
            flag = next((i for i, o in enumerate(options) if re.fullmatch(r"-\w*c", o)), None)
            if flag is not None and flag + 1 < len(options):
                script, positional = values[flag + 2], values[flag + 4:]
            elif all(o.startswith("-") for o in options):
                script = streams.stdin
            if script is not None and not secrets_in(script):
                before, ended = dict(self.state.vars), self.state.ended
                scopes, self.scopes = self.scopes, []
                for index, value in enumerate(positional[:9]):
                    self.assign(str(index + 1), value)
                self.nested(literal(script), streams)
                self.scopes = scopes
                self.state.vars, self.state.ended = before, ended
                return

        base = re.sub(r"[\d.]+$", "", name) or name
        arguments = [secret for value in values[1:] for secret in secrets_in(value)]
        stdin = list(secrets_in(streams.stdin))
        named = [
            secret
            for value in values[1:]
            for key in {literal(value), literal(value).split("=", 1)[-1], literal(value).lstrip("@")}
            for secret in secrets_in(self.state.files.get(key, ()))
        ]
        code = "\n".join(literal(known(value)) for value in (*values[1:], streams.stdin))
        consumer = name in CONSUMERS
        text_tool = name in TEXT_TOOLS or base in TEXT_TOOLS
        held = []
        if name in INTERPRETERS or base in INTERPRETERS or not (consumer or text_tool):
            for variable, (value, _) in self.state.vars.items():
                if secrets_in(value) and re.search(rf"\b{re.escape(variable)}\b", code):
                    held.extend(secrets_in(value))
            if READ_IN_TEXT.search(code):
                held.append(self.secret("read", (), self.versioned(raw), f"in {base} code", words[0].line, False))
        if name in ENVIRONMENT:
            held = [secret for value, _ in self.state.vars.values() for secret in secrets_in(value)]
            if held:  # not known which variables are exported and printed
                streams.out.write((self.secret("pick", held + stdin, "env", sure=False), "\n"))
                return
        if name in ("grep", "egrep", "sort") and stdin and all(s.kind == "pick" and s.text == "env" for s in stdin):
            streams.out.write(streams.stdin)  # whole KEY=value lines
            return
        inputs = arguments + stdin + named + held

        # An env file named in the arguments, or in code: cp, sed -i, python.
        in_place = any(re.match(r"-\w*i|--in-place", word.raw) for word in words[1:]) and name == "sed"
        mentions = ENV_MENTION.search(code)
        if mentions and inputs and (in_place or name not in READERS and name != "sed"):
            env = "GITHUB_ENV" if "ENV" in mentions.group().upper() else "GITHUB_OUTPUT"
            for secret in inputs:
                self.env_write(secret, env, None, (), sure=name in ("cp", "mv", "install", "dd"))

        if name in ("cp", "mv", "install") and len(values) > 2:
            if named:
                self.state.files[literal(values[-1])] = tuple(named)
            return
        if name in SILENT:
            return
        if consumer or name in ("grep", "egrep", "fgrep", "rg") and re.search(r"\s-\w*[qcl]", raw):
            streams.out.write((Unknown(f"{self.versioned(raw)} {words[0].line}"), "\n"))
            return
        if not inputs:
            # Literal text stays as it is through sort, sed and so on; its content does not matter.
            streams.out.write((Unknown(f"{self.versioned(raw)} {words[0].line}"), "\n"))
            return
        text = self.versioned(raw)
        if "::add-mask::" in code:
            output = self.secret("maskline", inputs, text)
        else:
            output = self.secret("escaped" if escapes(raw) else "derived", inputs, text, sure=text_tool)
        if in_place:
            edited = [literal(value) for value in values[1:] if literal(value) in self.state.files]
            for file in edited or [literal(values[-1])]:
                self.state.files[file] = (output,)
            return
        streams.out.write((output, "\n"))


def covers_bases(secret):
    """Whether a mask of this value also hides the value it was made from."""
    if secret.kind == "derived":  # ${line#*=} is the value of a KEY=value line
        return secret.text == "#*="
    return secret.kind == "escaped" or secret.kind == "line" and secret.text in LOOP_TEXTS


def picks_field(text):
    """Whether a jq filter that prints masks does so for one field only, as in .password."""
    return bool(re.match(r"\s*(?:jq|yq)\b", text)) and not every_value(text) and bool(
        re.search(r"\.[A-Za-z_\[\"]", text))


def every_value(text):
    """Whether a jq filter goes through every value, so that its lines are all of them."""
    return bool(re.match(r"\s*(?:jq|yq)\b", text)) and bool(re.search(r"\[\]|\bto_entries\b|\.\.|\bvalues\b", text))


def escapes(text):
    """Whether a replacement escapes a value for a workflow command."""
    return bool(re.search(r"%25|%0[AaDd]", text))


def is_test(pipeline):
    command = pipeline.commands[-1]
    return isinstance(command, Simple) and bool(command.words) and command.words[0].raw in TESTS


def store_command(values):
    """Return the name of the secret store command in the argv, or None."""
    argv = [text for value in values for text in literal(value).split() or [""]]
    tried = set()
    for index, text in enumerate(argv):
        program = re.sub(r"-cli$", "", os.path.basename(text).split(":")[0])
        for command, path in STORE_COMMANDS:
            # What does not match after the first `aws` does not match after a later one either.
            if program != command or path in tried:
                continue
            short_verb = command in ("vault", "op")  # only options may come before it
            if not short_verb:
                tried.add(path)
            rest = argv[index + 1:]
            position, matched = 0, []
            for step in path:
                options = step if isinstance(step, tuple) else (step,)
                while position < len(rest) and rest[position] not in options:
                    if short_verb and not matched and not rest[position].startswith("-"):
                        position = len(rest)
                        break
                    position += 1
                if position == len(rest):
                    break
                matched.append(rest[position])
                position += 1
            if len(matched) != len(path):
                continue
            if matched[0] == "ssm" and not any(t.split("=")[0] == "--with-decryption" for t in rest):
                continue
            if command == "aws":
                query = next((rest[i + 1] for i, t in enumerate(rest[:-1]) if t == "--query"), None)
                query = query or next((t[8:] for t in rest if t.startswith("--query=")), "")
                if METADATA_QUERY.match(query):
                    continue
            return " ".join([command] + matched)
    return None


def output_file(values):
    """The file a secret store command writes to instead of its output, or None."""
    for index, value in enumerate(values):
        first = value[0] if value and isinstance(value[0], str) else ""
        if first in ("--out-file", "--file", "-o") and index + 1 < len(values):
            return values[index + 1] if first != "-o" or literal(values[0]).endswith("op") else None
        found = re.match(r"--(?:out-)?file=", first)
        if found:
            return (first[found.end():],) + tuple(value[1:])
    return None


# --- Files, exceptions and output ------------------------------------------------------------------

EXCEPTION = re.compile(r"(?:^|\s)#\s*agent-ci:\s*allow-unmasked-secret(?![\w-])\s*(.*)$")


def opaque_finding(block, why):
    """A finding for a block that is not followed, when it has both a read and a write."""
    text = re.sub(r"(?m)^(\s*)#.*$", lambda m: " " * len(m.group()), block.text)
    read, write = READ_IN_TEXT.search(text), ENV_MENTION.search(text)
    if not read or not write:
        return []
    line = block.lines[write.start()]
    name = "GITHUB_ENV" if "ENV" in write.group().upper() else "GITHUB_OUTPUT"
    message = (
        f"This block reads a secret at run time (line {block.lines[read.start()]}) and uses {name}, but the "
        f"check cannot follow it ({why}). Load the secret with {SHARED_ACTION}, or add an exception with a reason."
    )
    return [Finding(line, frozenset([line]), message, False)]


def check_block(block):
    shell = os.path.basename((block.shell or "bash").split()[0]) if (block.shell or "bash").split() else "bash"
    if shell not in ("bash", "sh", "dash", "zsh") and not shell.startswith("$"):
        return opaque_finding(block, f"shell: {shell}")
    if re.search(r"\$env:\w", block.text, re.I):
        return opaque_finding(block, "it looks like PowerShell")
    evaluator = Evaluator(block)
    why = None
    try:
        evaluator.run()
    except ParseError as error:
        why = str(error)
    except RecursionError:
        why = "it is nested too deeply"
    findings = evaluator.report()
    if why:  # the rest of the block was not followed, so what was found before is not all
        reported = {f.line for f in findings if not f.warning}
        findings += [f for f in opaque_finding(block, why) if f.line not in reported]
    if not block.literal:
        # A one-line or folded script has no place for a comment of its own.
        findings = [f._replace(anchors=f.anchors | {block.key_line}) for f in findings]
    return findings


def find_exceptions(source):
    """Return {comment line: (reason or None, the lines it covers)}."""
    rows = source.split("\n")
    found = {}
    after = len(rows)  # the next row that is not a comment
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        comment = row.lstrip().startswith("#")
        after = after if comment else index
        match = EXCEPTION.search(row.rstrip("\r"))
        if not match:
            continue
        reason = re.match(r"--\s*(\S.*)$", match.group(1).strip())
        found[index + 1] = (reason.group(1).strip() if reason else None, after + 1)
    return found


def check_source(source):
    """Return (findings, accepted, number of run blocks). accepted: [(line, reason)]."""
    blocks, flows = find_blocks(source)
    findings = [finding for block in blocks for finding in check_block(block)]
    for block in flows:
        findings.extend(opaque_finding(block, "a {run: ...} mapping"))
    exceptions = find_exceptions(source)
    covers = {}
    for line, (_, covered) in sorted(exceptions.items()):
        covers.setdefault(covered, []).append(line)
    kept, accepted, used = [], [], set()
    for finding in findings:
        covering = [line for anchor in sorted(finding.anchors) for line in covers.get(anchor, ())]
        used.update(covering)
        reasons = [exceptions[line][0] for line in covering if exceptions[line][0]]
        if reasons:
            if (finding.line, reasons[0]) not in accepted:
                accepted.append((finding.line, reasons[0]))
        else:
            kept.append(finding)
    for line, (reason, _) in exceptions.items():
        if not reason:
            message = "This exception has no reason. Write # agent-ci: allow-unmasked-secret -- <reason>."
            kept.append(Finding(line, frozenset(), message, False))
        elif line not in used:
            message = "This allow-unmasked-secret exception matches no unmasked write. Remove it."
            kept.append(Finding(line, frozenset(), message, True))
    return sorted(kept, key=lambda f: (f.line, f.message)), sorted(accepted), len(blocks) + len(flows)


def is_yaml(name):
    return name.endswith((".yml", ".yaml"))


def find_files(root, start):
    """The workflows (in a workflows/ directory) and the composite actions below start."""

    def failed(error):
        raise ScanError(f"cannot read the directory {error.filename}: {error.strerror}")

    found, seen = [], set()
    for directory, names, files in os.walk(start, onerror=failed, followlinks=True):
        real = os.path.realpath(directory)
        if real in seen or not inside(root, real):
            names[:] = []
            continue
        seen.add(real)
        names[:] = sorted(name for name in names if name not in (".git", "node_modules"))
        workflows = os.path.basename(directory) == "workflows"
        for name in sorted(files):
            if is_yaml(name) and (workflows or name in ("action.yml", "action.yaml")):
                found.append(os.path.join(directory, name))
    return found


def inside(root, path):
    root = os.path.realpath(root)
    return os.path.commonpath([root, os.path.realpath(path)]) == root


def collect(root, extra_paths):
    if not os.path.isdir(root):
        raise ScanError(f"{root} is not a directory")
    files = []
    github = os.path.join(root, ".github")
    if os.path.lexists(github):
        files.extend(find_files(root, github))
    for extra in extra_paths:
        path = os.path.join(root, extra)
        if not inside(root, path):
            raise ScanError(f"extra path {extra} is outside the repository")
        if os.path.isdir(path):
            files.extend(find_files(root, path))
        elif os.path.exists(path):
            files.append(path)
        else:
            raise ScanError(f"extra path {extra} does not exist")
    unique = {}
    for path in files:
        unique.setdefault(os.path.normpath(os.path.relpath(path, root)), path)
    return unique


def read_source(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        reason = error.strerror if isinstance(error, OSError) else "it is not UTF-8"
        raise ScanError(f"cannot read the file: {reason}") from error


def plain(text):
    """Text for the log: one line, and nothing the runner reads as a command."""
    text = "".join(char if char.isprintable() else "?" for char in str(text))
    return text.replace("##[", "## [")


def escape_data(text):
    return plain(str(text).replace("\r", " ").replace("\n", " ")).replace("%", "%25")


def escape_property(text):
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def annotate(level, message, path=None, line=None):
    place = f"file={escape_property(path)},line={line}," if path and line else (
        f"file={escape_property(path)}," if path else "")
    print(f"::{level} {place}title={escape_property(TITLE)}::{escape_data(message)}")
    where = f"{plain(path)}:{line}: " if path and line else f"{plain(path)}: " if path else ""
    print(f"  {where}{level}: {plain(message)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--root", default=".", help="repository to scan (default: the current directory)")
    parser.add_argument("--extra-paths", default="", help="more files or directories, one per line")
    args = parser.parse_args(argv)
    extra = [line.strip() for line in args.extra_paths.splitlines() if line.strip()]
    try:
        files = collect(args.root, extra)
    except ScanError as error:
        annotate("error", str(error))
        return 2
    errors = failures = warnings = blocks = 0
    accepted = []
    for path in sorted(files):
        try:
            findings, exceptions, count = check_source(read_source(files[path]))
        except ScanError as error:
            annotate("error", str(error), path)
            errors += 1
            continue
        except Exception as error:  # a bug in this script must not look like a finding or a pass
            annotate("error", f"internal error in the check: {type(error).__name__}", path)
            errors += 1
            continue
        blocks += count
        accepted.extend((path, line, reason) for line, reason in exceptions)
        for finding in findings:
            annotate("warning" if finding.warning else "error", finding.message, path, finding.line)
            warnings += finding.warning
            failures += not finding.warning
    if accepted:
        print("Accepted exceptions:")
        for path, line, reason in accepted:
            print(f"  {plain(path)}:{line}: {plain(reason)}")
    if not files:
        annotate("warning", "No workflow or composite action was found, so nothing was checked.")
    print(
        f"Secret masking: {len(files)} file(s) and {blocks} run block(s) scanned, {failures} finding(s), "
        f"{warnings} warning(s), {len(accepted)} accepted exception(s), {errors} scan error(s)."
    )
    return 2 if errors else 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
