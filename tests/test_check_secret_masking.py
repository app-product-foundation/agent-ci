"""Tests for action/check-secret-masking.

Run from the repository root: python3 -m unittest discover -s tests
"""
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
ACTION = ROOT / "action/check-secret-masking/action.yml"
SCRIPT = ROOT / "action/check-secret-masking/scripts/check-secret-masking.py"
FIXTURES = ROOT / "tests/fixtures/secret-masking"

spec = importlib.util.spec_from_file_location("check_secret_masking", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

SSM = "aws ssm get-parameter --name /example/app/token --with-decryption --query Parameter.Value --output text"
READ = f"A=$({SSM})\n"
MASK = 'echo "::add-mask::$A"\n'
LINE_MASK = 'while IFS= read -r line; do echo "::add-mask::$line"; done <<< "$A"\n'
WRITE = 'echo "TOKEN=$A" >> "$GITHUB_ENV"\n'


def workflow(script, header="|", extra=""):
    """A workflow with the script in one run block. The script starts on line 6."""
    body = "".join(f"          {line}\n" if line else "\n" for line in script.splitlines())
    return f"jobs:\n  a:\n    steps:\n      - name: Example\n        run: {header}\n{body}{extra}"


def scan(script, **options):
    """Return (lines of the failures, lines of the warnings, accepted) for a script; its first line is 1."""
    findings, accepted, _ = check.check_source(workflow(script, **options))
    return (
        [f.line - 5 for f in findings if not f.warning],
        [f.line - 5 for f in findings if f.warning],
        [(line - 5, reason) for line, reason in accepted],
    )


def run_main(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = check.main(list(args))
    return code, out.getvalue()


UNMASKED = {
    # name: (script, line of the write). A write in a loop is reported once for each name.
    "variable": (READ + WRITE, 2),
    "direct": (f'echo "X=$({SSM})" >> $GITHUB_ENV', 1),
    "output": (READ + 'echo "token=$A" >> "$GITHUB_OUTPUT"', 2),
    "braces": (READ + 'echo "X=${A}" >> "${GITHUB_ENV}"', 2),
    "no quotes": (READ + "echo X=$A >>$GITHUB_ENV", 2),
    "mixed quotes": (READ + "echo 'X='\"$A\" >> \"$GITHUB_ENV\"", 2),
    "redirect first": (READ + '>> "$GITHUB_ENV" echo "X=$A"', 2),
    "expression target": (READ + 'echo "X=$A" >> "${{ github.env }}"', 2),
    "target in a variable": (READ + 'out="$GITHUB_ENV"\necho "X=$A" >> "$out"', 3),
    "printf": (READ + "printf 'X=%s\\n' \"$A\" >> \"$GITHUB_ENV\"", 2),
    "backquotes": (f"A=`{SSM}`\n" + WRITE, 2),
    "mask after the write": (READ + WRITE + MASK, 2),
    "mask of another variable": (READ + "B=other\necho \"::add-mask::$B\"\n" + WRITE, 4),
    "mask of another secret": (
        READ + f"B=$({SSM.replace('token', 'other')})\n" + 'echo "::add-mask::$B"\n' + WRITE, 4),
    "mask with more text": (READ + 'echo "::add-mask::token $A"\n' + WRITE, 3),
    "mask in the env file": (READ + 'echo "::add-mask::$A" >> "$GITHUB_ENV"', 2),
    "mask captured": (READ + 'M=$(echo "::add-mask::$A")\n' + WRITE, 3),
    "mask discarded": (READ + 'echo "::add-mask::$A" > /dev/null\n' + WRITE, 3),
    "mask commented out": (READ + "# " + MASK + WRITE, 3),
    "mask in single quotes": (READ + "echo '::add-mask::$A'\n" + WRITE, 3),
    "mask in one branch": (READ + 'if [ "$CI" = x ]; then\n  ' + MASK + "fi\n" + WRITE, 5),
    "mask before a new read": (READ + MASK + READ.replace("token", "other") + WRITE, 4),
    "copy": (READ + 'B="$A"\necho "X=$B" >> "$GITHUB_ENV"', 3),
    "derived": (READ + 'B=$(echo "$A" | jq -r .password)\necho "X=$B" >> "$GITHUB_ENV"', 3),
    "derived, base masked": (READ + MASK + 'B=$(echo "$A" | jq -r .password)\necho "X=$B" >> "$GITHUB_ENV"', 4),
    "derived in place": (READ + MASK + 'A="${A#prefix-}"\n' + WRITE, 4),
    "derived twice": (READ + 'B=$(jq -r .a <<< "$A")\nC="x-$B"\necho "X=$C" >> "$GITHUB_ENV"', 4),
    "pipe on read": (f"A=$({SSM} | tr -d '\\n')\n" + WRITE, 2),
    "part of another string": (READ + 'echo "URL=postgres://app:$A@db.example/app" >> "$GITHUB_ENV"', 2),
    "heredoc value": (READ + '{\n  echo "X<<EOF"\n  echo "$A"\n  echo EOF\n} >> "$GITHUB_ENV"', 4),
    "heredoc value, separate writes": (
        READ + 'echo "X<<EOF" >> $GITHUB_ENV\necho "$A" >> $GITHUB_ENV\necho "EOF" >> $GITHUB_ENV', 3),
    "cat heredoc": (READ + 'cat <<EOF >> "$GITHUB_ENV"\nX=$A\nEOF', 2),
    "cat heredoc, target first": (READ + 'cat >> "$GITHUB_ENV" <<-"END"\nX=1\nEND\n' + WRITE, 5),
    "group on one line": (READ + '{ echo "Y=1"; echo "X=$A"; } >> "$GITHUB_ENV"', 2),
    "subshell": (READ + '( echo "X=$A" ) >> "$GITHUB_ENV"', 2),
    "tee": (READ + 'echo "X=$A" | tee -a "$GITHUB_ENV"', 2),
    "tee, output dropped": (READ + 'echo "X=$A" | tee -a "$GITHUB_ENV" > /dev/null', 2),
    "tee, several files": (READ + 'echo "x=$A" | tee -a log.txt "$GITHUB_OUTPUT"', 2),
    "piped": (f'{SSM} >> "$GITHUB_ENV"', 1),
    "piped through a filter": (f"{SSM} | sed 's/^/X=/' >> \"$GITHUB_ENV\"", 1),
    "piped through xargs": (f'{SSM} | xargs -I{{}} echo "X={{}}" >> "$GITHUB_ENV"', 1),
    "line continuation": (READ + 'echo \\\n  "X=$A" \\\n  >> "$GITHUB_ENV"', 2),
    "read into a variable": (f'read -r A < <({SSM})\n' + WRITE, 2),
    "read in a pipeline": (f'{SSM} | while read -r k v; do\n  echo "$k=$v" >> "$GITHUB_ENV"\ndone', 2),
    "export": (f"export A=$({SSM})\n" + WRITE, 2),
    "array": (f"A=($({SSM}))\n" + 'echo "X=${A[0]}" >> "$GITHUB_ENV"', 2),
    "through a file": (f"{SSM} > s.json\n" + 'echo "X=$(jq -r .a s.json)" >> "$GITHUB_ENV"', 2),
    "env file built first": (READ + 'echo "X=$A" > vars.env\ncat vars.env >> "$GITHUB_ENV"', 3),
    "env file copied": (READ + 'echo "X=$A" > vars.env\ncp vars.env "$GITHUB_ENV"', 3),
    "exec": (READ + 'exec >> "$GITHUB_ENV"\necho "X=$A"', 3),
    "function": ('put() {\n  echo "$1=$2" >> "$GITHUB_ENV"\n}\n' + READ + 'put X "$A"', 2),
    "function that reads": (f"get() {{ {SSM}; }}\n" + 'echo "X=$(get)" >> "$GITHUB_ENV"', 2),
    "function never called": ("load() {\n  " + READ + "  " + WRITE + "}\ntrap load EXIT", 3),
    "loop": ('for n in a b; do\n  A=$(aws ssm get-parameter --name "/example/$n" --with-decryption)\n'
             '  echo "$n=$A" >> "$GITHUB_ENV"\ndone', 3),
    "loop, mask of the round before": (
        'for n in a b; do\n  echo "::add-mask::$A"\n  A=$(aws ssm get-parameter --name "/example/$n" '
        '--with-decryption)\n  echo "$n=$A" >> "$GITHUB_ENV"\ndone', 4),
    "if": (READ + 'if [ -n "$A" ]; then\n  ' + WRITE + "fi", 3),
    "case": (READ + 'case "$X" in\n  a|b) echo "X=$A" >> "$GITHUB_ENV" ;;\n  *) exit 1 ;;\nesac', 3),
    "and list": (READ + 'test -n "$A" && echo "X=$A" >> "$GITHUB_ENV"', 2),
    "read in a condition": (f'if ! A=$({SSM}); then exit 1; fi\n' + WRITE, 2),
    "indirect": (READ + 'n=A\necho "X=${!n}" >> "$GITHUB_ENV"', 3),
    "bash -c": (f"bash -c 'echo \"X=$({SSM})\" >> \"$GITHUB_ENV\"'", 1),
    "eval of a secret": (f'eval "$({SSM})"\n' + 'echo "X=$DB_PASSWORD" >> "$GITHUB_ENV"', 2),
    "unknown command": (READ + 'echo "X=$(./decode "$A")" >> "$GITHUB_ENV"', 2),
    "python": (READ + 'export A\npython3 - <<\'PY\'\nimport os\n'
               'open(os.environ["GITHUB_ENV"], "a").write("X=" + os.environ["A"])\nPY', 3),
    "options before the service": (
        'echo "X=$(aws --region us-east-1 ssm get-parameters --names /example/a --with-decryption)" '
        '>> "$GITHUB_ENV"', 1),
    "command in a variable": (
        'AWS="aws --region us-east-1"\necho "X=$($AWS secretsmanager get-secret-value --secret-id a)" '
        '>> "$GITHUB_ENV"', 2),
    "by path": ('aws ssm get-parameters-by-path --path /example --with-decryption '
                '| jq -r \'.Parameters[]|"\\(.Name)=\\(.Value)"\' >> "$GITHUB_ENV"', 1),
    "overwrite": (READ + 'echo "X=$A" > "$GITHUB_ENV"', 2),
    "mask of another field": (
        f'read -r U P < <({SSM})\necho "::add-mask::$U"\necho "P=$P" >> "$GITHUB_ENV"', 3),
    "mask of the key in a loop": (
        f'{SSM} | while read -r k v; do\n  echo "::add-mask::$k"\n  echo "X=$v" >> "$GITHUB_ENV"\ndone', 3),
    "mask of one JSON field": (
        READ + "jq -r '\"::add-mask::\" + .password' <<< \"$A\"\n" + WRITE, 3),
    "after a command and exit": ("./done && exit 0\n" + READ + WRITE, 3),
    "after a command and continue": ("for i in 1 2; do\n./done && continue\n" + READ + WRITE + "done", 4),
    "read before break": (
        "for i in 1 2; do\nif ./up; then\n" + READ + "break\nfi\ndone\n" + WRITE, 7),
    "break before the mask": (
        "for i in 1 2; do\n" + READ + "if ./up; then break; fi\n" + MASK + "done\n" + WRITE, 6),
    "read before return": ("get() {\nif ./up; then\n" + READ + "return\nfi\nA=none\n}\nget\n" + WRITE, 9),
    "file descriptor": (READ + 'exec 3>>"$GITHUB_ENV"\necho "X=$A" >&3', 3),
    "file descriptor of a group": (READ + '{\n  echo "X=$A" >&3\n} 3>>"$GITHUB_ENV"', 3),
    "target as a default": (READ + 'out="${1:-$GITHUB_ENV}"\necho "X=$A" >> "$out"', 3),
    "env": (f'export APP_A=$({SSM})\nenv | grep ^APP_ >> "$GITHUB_ENV"', 2),
    "envsubst": (f'export A=$({SSM})\nenvsubst < vars.tpl >> "$GITHUB_ENV"', 2),
    "export of a secret": (f'export $({SSM} | xargs)\necho "X=$DB" >> "$GITHUB_ENV"', 2),
    "sed in place": (READ + 'sed -i "s/X/$A/" vars.env\ncat vars.env >> "$GITHUB_ENV"', 3),
    "bash -c argument": (READ + "bash -c 'echo \"X=$1\" >> \"$GITHUB_ENV\"' _ \"$A\"", 2),
    "mask of another array item": (
        f'declare -A S=([a]="$({SSM})" [b]="$({SSM.replace("token", "other")})")\n'
        'echo "::add-mask::${S[a]}"\necho "X=${S[b]}" >> "$GITHUB_ENV"', 3),
    "node": ("node -e 'new GetSecretValueCommand(x); fs.appendFileSync(process.env.GITHUB_ENV, v)'", 1),
}

MASKED = {
    "variable": READ + MASK + WRITE,
    "single quotes": READ + "echo '::add-mask::'\"$A\"\n" + WRITE,
    "no quotes": READ + "echo ::add-mask::$A\n" + WRITE,
    "printf": READ + "printf '::add-mask::%s\\n' \"$A\"\n" + WRITE,
    "on stderr": READ + 'echo "::add-mask::$A" >&2\n' + WRITE,
    "copy of the masked variable": READ + MASK + 'B="$A"\necho "X=$B" >> "$GITHUB_ENV"',
    "mask of a copy": READ + 'B="$A"\necho "::add-mask::$B"\n' + WRITE,
    "derived and masked": (
        READ + 'B=$(echo "$A" | jq -r .password)\necho "::add-mask::$B"\necho "X=$B" >> "$GITHUB_ENV"'),
    "inside another string": READ + MASK + 'echo "URL=postgres://app:$A@db.example" >> "$GITHUB_ENV"',
    "and list": f'A=$({SSM}) && echo "::add-mask::$A" && echo "X=$A" >> "$GITHUB_ENV"',
    "mask when not empty": READ + 'if [ -n "$A" ]; then\n  ' + MASK + "fi\n" + WRITE,
    "mask when not empty, test": READ + 'if test -n "$A"; then\n  ' + MASK + "fi\n" + WRITE,
    "mask when not empty, compare": READ + '[ "$A" != "" ] && ' + MASK + WRITE,
    "mask unless empty": READ + '[ -z "$A" ] || ' + MASK + WRITE,
    "mask when not empty, short": READ + '[[ -n "$A" ]] && ' + MASK + WRITE,
    "exit when empty": READ + 'if [ -z "$A" ]; then\n  echo "::error::empty"\n  exit 1\nfi\n' + MASK + WRITE,
    "else exits": READ + 'if [ "$A" != x ]; then\n  ' + MASK + "else\n  exit 1\nfi\n" + WRITE,
    "lines": READ + LINE_MASK + '{ echo "X<<EOF"; echo "$A"; echo EOF; } >> "$GITHUB_ENV"',
    "lines, piped": (
        READ + 'printf \'%s\\n\' "$A" | while read -r line; do\n  [ -n "$line" ] || continue\n'
        '  echo "::add-mask::$line"\ndone\n{ echo "X<<EOF"; echo "$A"; echo EOF; } >> "$GITHUB_ENV"'),
    "lines, sed": READ + "echo \"$A\" | sed 's/^/::add-mask::/'\n" + WRITE,
    "escaped": (
        READ + "E=\"${A//'%'/%25}\"\nE=\"${E//$'\\r'/%0D}\"\nE=\"${E//$'\\n'/%0A}\"\n"
        'echo "::add-mask::$E"\n{ echo "X<<EOF"; echo "$A"; echo EOF; } >> "$GITHUB_ENV"'),
    "loop over names": (
        'for n in a b; do\n  A=$(aws ssm get-parameter --name "/example/$n" --with-decryption)\n'
        '  echo "::add-mask::$A"\n  echo "$n=$A" >> "$GITHUB_ENV"\ndone'),
    "pairs": (
        f'{SSM} | while IFS== read -r k v; do\n  echo "::add-mask::$v"\n'
        '  echo "$k=$v" >> "$GITHUB_ENV"\ndone'),
    "every JSON value": (
        READ + 'echo "$A" | jq -r \'.[] | "::add-mask::\\(.)"\'\n'
        'echo "$A" | jq -r \'to_entries[] | "\\(.key)=\\(.value)"\' >> "$GITHUB_ENV"'),
    "function": 'mask() { echo "::add-mask::$1"; }\n' + READ + 'mask "$A"\n' + WRITE,
    "function that returns early": (
        'mask() {\n  [ -z "$1" ] && return\n  echo "::add-mask::$1"\n}\n' + READ + 'mask "$A"\n' + WRITE),
    "one of two reads": (
        f'A=$(if [ "$E" = a ]; then {SSM}; else {SSM.replace("token", "other")}; fi)\n' + MASK + WRITE),
    "read or else another": f'A=$({SSM} || {SSM.replace("token", "other")})\n' + MASK + WRITE,
    "retry": "for i in 1 2 3; do\n" + READ.strip() + " && break\nsleep 2\ndone\n" + MASK + WRITE,
    "value of KEY=value lines": (
        f'{SSM} > s.env\nwhile IFS= read -r l; do\n  [[ "$l" == "#"* ]] && continue\n'
        '  echo "::add-mask::${l#*=}"\n  echo "$l" >> "$GITHUB_ENV"\ndone < s.env'),
    "array items": (
        f'declare -A S=([a]="$({SSM})" [b]="$({SSM.replace("token", "other")})")\n'
        'for k in "${!S[@]}"; do\n  echo "::add-mask::${S[$k]}"\n  echo "$k=${S[$k]}" >> "$GITHUB_ENV"\ndone'),
    "env": f'export APP_A=$({SSM})\necho "::add-mask::$APP_A"\nenv | grep ^APP_ >> "$GITHUB_ENV"',
    "mask through a file descriptor": READ + 'exec 3>&1\necho "::add-mask::$A" >&3\n' + WRITE,
    "quote in a default": READ + MASK + 'echo "${X:-it\'s}"\n' + WRITE,
    "extglob": "shopt -s extglob\nrm -rf !(a|b)\n" + READ + MASK + WRITE,
}

UNRELATED = {
    "other write": READ + 'echo "sha=$(git rev-parse HEAD)" >> "$GITHUB_OUTPUT"\n./deploy "$A"',
    "secret used by curl": (
        READ + 'id=$(curl -fsS -H "Authorization: Bearer $A" https://api.example/id | jq -r .id)\n'
        'echo "id=$id" >> "$GITHUB_OUTPUT"'),
    "login": READ + 'echo "$A" | docker login --username app --password-stdin\necho "ok=1" >> "$GITHUB_OUTPUT"',
    "not decrypted": 'echo "X=$(aws ssm get-parameter --name /example/a)" >> "$GITHUB_ENV"',
    "metadata": f'echo "v=$({SSM.replace("Parameter.Value", "Parameter.Version")})" >> "$GITHUB_OUTPUT"',
    "test result": READ + 'if [ -n "$A" ]; then echo "found=true" >> "$GITHUB_OUTPUT"; fi',
    "length": READ + 'echo "length=${#A}" >> "$GITHUB_OUTPUT"',
    "in a comment": f"# A=$({SSM})\n" + WRITE,
    "in a message": f"echo 'run {SSM}'\necho \"X=1\" >> \"$GITHUB_ENV\"",
    "reassigned": READ + './deploy "$A"\nA=none\n' + WRITE,
    "unset": READ + "unset A\n" + WRITE,
    "names": (
        'n=$(aws ssm get-parameters-by-path --path /example --with-decryption --query "Parameters[*].Name")\n'
        'echo "names=$n" >> "$GITHUB_OUTPUT"'),
    "array keys": (
        f'declare -A S=([a]="$({SSM})")\nfor k in "${{!S[@]}}"; do echo "key=$k" >> "$GITHUB_OUTPUT"; done'),
    "env without a secret": 'env | sort >> "$GITHUB_ENV"',
    "no write": READ + './deploy "$A"',
    "written to a file": READ + 'echo "$A" > token.txt\necho "file=token.txt" >> "$GITHUB_OUTPUT"',
}


class ScriptTest(unittest.TestCase):
    def test_unmasked_writes_fail_on_the_line_of_the_write(self):
        for name, (script, line) in UNMASKED.items():
            with self.subTest(name):
                failures, warnings, accepted = scan(script)
                self.assertEqual((sorted(set(failures)), warnings, accepted), ([line], [], []))

    def test_masked_writes_pass(self):
        for name, script in MASKED.items():
            with self.subTest(name):
                self.assertEqual(scan(script), ([], [], []))

    def test_unrelated_writes_pass(self):
        for name, script in UNRELATED.items():
            with self.subTest(name):
                self.assertEqual(scan(script), ([], [], []))

    def test_every_store_command(self):
        for command in (
            "aws ssm get-parameter --name /example/a --with-decryption",
            "aws ssm get-parameters --names /example/a --with-decryption",
            "aws ssm get-parameters-by-path --path /example --with-decryption",
            "aws secretsmanager get-secret-value --secret-id example",
            "aws secretsmanager batch-get-secret-value --secret-id-list example",
            "gcloud secrets versions access latest --secret=example",
            "az keyvault secret show --vault-name example --name example --query value -o tsv",
            "vault read -field=token secret/example",
            "vault kv get -field=token secret/example",
            "op read op://example/app/token",
            "sudo -E aws secretsmanager get-secret-value --secret-id example",
            "retry 3 aws secretsmanager get-secret-value --secret-id example",
        ):
            with self.subTest(command):
                self.assertEqual(scan(f"A=$({command})\n" + WRITE)[0], [2])
                self.assertEqual(scan(f"A=$({command})\n" + MASK + WRITE)[0], [])

    def test_whole_mask_of_a_value_with_lines_is_a_warning(self):
        heredoc = '{ echo "X<<EOF"; echo "$A"; echo EOF; } >> "$GITHUB_ENV"'
        self.assertEqual(scan(READ + MASK + heredoc), ([], [3], []))
        loop = 'while read -r l; do\n  echo "$l" >> "$GITHUB_ENV"\ndone <<< "$A"'
        self.assertEqual(scan(READ + MASK + loop), ([], [4], []))

    def test_shell_syntax_is_followed(self):
        for script in (
            'd="$((60 * (1 << (n - 1)) + RANDOM % 20))"',
            "(( n << 2 )) || true",
            "for ((i = 0; i < (3 + 1); i++)); do echo $i; done",
            'if [[ "$X" =~ ^(a|b)$ && x < y ]]; then echo; fi',
            "x=${y##*/} # it's a comment",
            "cat <<'EOF'\n$(not run \"\nEOF",
            "case $x in (a) echo ;; b | c) echo ;; esac",
            "f() (\n  echo )\nf &",
            'x="$(echo "a b" "$(echo ")")")"',
            "a=(1 # one\n  2)\necho ${a[*]} {a,b}",
        ):
            with self.subTest(script):
                block = check.find_blocks(workflow(script + "\n" + READ + MASK + WRITE))[0][0]
                check.Evaluator(block).run()  # raises ParseError when it cannot follow the script
                line = script.count("\n") + 3
                self.assertEqual(scan(script + "\n" + READ + WRITE)[0], [line])

    def test_both_writes_of_a_block_are_reported(self):
        self.assertEqual(scan(READ + WRITE + 'echo "t=$A" >> "$GITHUB_OUTPUT"')[0], [2, 3])

    def test_a_block_that_cannot_be_parsed_is_reported(self):
        self.assertEqual(scan(READ + WRITE + "if true; then")[0], [2])
        self.assertEqual(scan("echo 'x\n")[0], [])

    def test_a_warning_does_not_hide_that_the_rest_was_not_followed(self):
        heredoc = '{ echo "X<<EOF"; echo "$A"; echo EOF; } >> "$GITHUB_ENV"\n'
        failures, _, _ = scan(READ + MASK + heredoc + 'eval "if"\n' + READ + WRITE)
        self.assertEqual(failures, [3])

    def test_an_exception_does_not_hide_that_the_rest_was_not_followed(self):
        allowed = "echo $GITHUB_ENV\n" + READ + "# agent-ci: allow-unmasked-secret -- public\n" + WRITE
        failures, _, accepted = scan(allowed + 'eval "if"\n' + READ + WRITE)
        self.assertEqual((failures, accepted), ([1], [(4, "public")]))

    def test_output_of_an_unknown_command_on_a_masked_value_is_a_warning(self):
        write = 'url=$(./deploy "$A")\necho "url=$url" >> "$GITHUB_OUTPUT"'
        self.assertEqual(scan(READ + MASK + write), ([], [4], []))
        self.assertEqual(scan(READ + write), ([3], [], []))

    def test_hostile_scripts_end(self):
        # Each took minutes or more before there was a limit; a broken limit shows as a hang.
        step = 'A=$(jq 1 <<< "$A")$(jq 2 <<< "$A")\nA=$(jq 3 <<< "$A")\n'
        for name, script in {
            "text that doubles in eval": "A=xxxxxxxxxx\n" + 'eval "A=\\"$A$A\\""\n' * 40,
            "values made from each other": READ + step * 40,
            "loops over many variables": (
                "".join(f"v{i}=1\n" for i in range(3000)) + "for a in 1 2 3 4 5 6 7 8; do\n" * 6
                + "[ x ] && b=1\n" + "done\n" * 6),
        }.items():
            with self.subTest(name):
                self.assertTrue(scan(script + READ + WRITE)[0])

    def test_a_block_that_is_too_complex_ends(self):
        loops = "for i in 1 2 3 4 5 6 7 8 9; do\n" * 7 + ":\n" + "done\n" * 7
        self.assertEqual(scan(loops + READ + WRITE)[0], [17])


class YamlTest(unittest.TestCase):
    def lines(self, source):
        findings, _, count = check.check_source(source)
        return [f.line for f in findings], count

    def test_folded(self):
        script = f'echo "X=$({SSM})"\n>> "$GITHUB_ENV"'
        self.assertEqual(scan(script, header=">-")[0], [1])
        self.assertEqual(scan(READ + "\n" + WRITE, header=">")[0], [3])

    def test_headers(self):
        for header in ("|", "|-", "|+", "|2-", "| # comment", "&load |"):
            with self.subTest(header):
                self.assertEqual(scan(READ + WRITE, header=header)[0], [2])

    def test_one_line(self):
        direct = f'echo X=$({SSM}) >> $GITHUB_ENV'
        for value in (direct, f'"{direct}"', f"'{direct}'", f"{direct} # comment", f"\n          {direct}"):
            with self.subTest(value):
                line = 2 if value.startswith("\n") else 1
                self.assertEqual(self.lines(f"      - run: {value}\n"), ([line], 1))

    def test_quoted_over_several_lines(self):
        source = f'- run: "A=$({SSM})\n\n    echo \\"X=$A\\" >> $GITHUB_ENV"\n- run: echo\n'
        self.assertEqual(self.lines(source), ([3], 2))

    def test_quoted_on_the_next_line(self):
        self.assertEqual(self.lines(f"- run:\n    'echo X=$({SSM}) >> $GITHUB_ENV'\n"), ([2], 1))

    def test_long_blank_runs_are_fast(self):
        self.assertEqual(self.lines("a" + " " * 200_000 + "x\n"), ([], 0))

    def test_plain_over_several_lines(self):
        self.assertEqual(self.lines(f"- run: echo X=$({SSM})\n    >> $GITHUB_ENV\n"), ([1], 1))

    def test_quoted_key_and_crlf(self):
        source = workflow(READ + WRITE).replace("run:", '"run":').replace("\n", "\r\n")
        self.assertEqual(self.lines(source), ([7], 1))

    def test_alias(self):
        script = "".join(f"  {line}\n" for line in (READ + WRITE).splitlines())
        source = f"x-load: &load |\n{script}steps:\n  - run: *load\n"
        self.assertEqual(self.lines(source), ([3], 1))

    def test_flow_mapping_is_reported(self):
        source = f"steps:\n  - {{run: 'echo X=$({SSM}) >> $GITHUB_ENV'}}\n"
        self.assertEqual(self.lines(source), ([2], 1))

    def test_yaml_inside_a_script_is_not_a_step(self):
        script = f"cat > w.yml <<'EOF'\nrun: |\n  {READ}  {WRITE}EOF"
        self.assertEqual(scan(script), ([], [], []))

    def test_other_keys_are_not_scripts(self):
        self.assertEqual(self.lines(workflow(READ + WRITE).replace("run:", "script:")), ([], 0))

    def test_defaults_run(self):
        self.assertEqual(self.lines("defaults:\n  run:\n    shell: bash\n" + workflow(READ + WRITE))[0], [10])

    def test_other_shells(self):
        pwsh = f'$a = {SSM}\n"X=$a" >> $env:GITHUB_ENV\n'
        self.assertEqual(scan(pwsh)[0], [2])
        self.assertEqual(scan(pwsh, extra="        shell: pwsh\n")[0], [2])
        self.assertEqual(scan("print('hello')\n", extra="        shell: python\n")[0], [])
        # The shell of the next step is not the shell of this one.
        following = "      - shell: pwsh\n        run: echo\n"
        self.assertEqual(scan(READ + MASK + WRITE, extra=following)[0], [])


class ExceptionTest(unittest.TestCase):
    ALLOW = "# agent-ci: allow-unmasked-secret"

    def test_above_and_on_the_line(self):
        for script, line in (
            (f"{READ}{self.ALLOW} -- not a secret\n{WRITE}", 3),
            (f"{READ}{self.ALLOW} -- not a secret\n# more words\n{WRITE}", 4),
            (f"{READ}{WRITE.strip()} {self.ALLOW} -- not a secret", 2),
        ):
            with self.subTest(script):
                self.assertEqual(scan(script), ([], [], [(line, "not a secret")]))

    def test_above_a_group(self):
        script = f'{READ}{self.ALLOW} -- public\n{{\n  echo "X=$A"\n}} >> "$GITHUB_ENV"'
        self.assertEqual(scan(script), ([], [], [(4, "public")]))

    def test_above_a_one_line_run(self):
        source = f"{self.ALLOW} -- public\n- run: echo X=$({SSM}) >> $GITHUB_ENV\n"
        findings, accepted, _ = check.check_source(source)
        self.assertEqual((findings, accepted), ([], [(2, "public")]))

    def test_without_a_reason_fails(self):
        for comment in (self.ALLOW, f"{self.ALLOW} --", f"{self.ALLOW} because"):
            with self.subTest(comment):
                self.assertEqual(scan(f"{READ}{comment}\n{WRITE}"), ([2, 3], [], []))
        self.assertEqual(scan(f"{self.ALLOW}\necho")[0], [1])

    def test_does_not_cover_other_lines(self):
        script = f"{READ}{self.ALLOW} -- public\n{WRITE}{WRITE}"
        self.assertEqual(scan(script), ([4], [], [(3, "public")]))

    def test_unused_is_a_warning(self):
        self.assertEqual(scan(f"{READ}{MASK}{self.ALLOW} -- old\n{WRITE}"), ([], [3], []))

    def test_other_directive_is_ignored(self):
        self.assertEqual(scan(f"{READ}{self.ALLOW}s -- x\n{WRITE}")[0], [3])


class CommandTest(unittest.TestCase):
    def repository(self, files):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for name, content in files.items():
            path = Path(directory.name) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return directory.name

    def test_unmasked_fixture(self):
        code, out = run_main("--root", str(FIXTURES / "unmasked"))
        self.assertEqual(code, 1)
        places = re.findall(r"^::error file=([^,]+),line=(\d+),", out, re.M)
        self.assertEqual(
            places,
            [
                (".github/actions/load/action.yml", "10"),
                (".github/workflows/deploy.yml", "14"),
                (".github/workflows/deploy.yml", "16"),
            ],
        )
        for text in ("CERT is written to GITHUB_ENV", "TOKEN is written", "KEY is written",
                     "The mask comes after the write", check.SHARED_ACTION):
            self.assertIn(text, out)
        self.assertIn("  .github/workflows/deploy.yml:14: error: TOKEN is written", out)

    def test_masked_fixture(self):
        code, out = run_main("--root", str(FIXTURES / "masked"))
        self.assertEqual(code, 0)
        self.assertIn("2 file(s) and 2 run block(s) scanned, 0 finding(s), 0 warning(s)", out)

    def test_this_repository_is_clean(self):
        code, out = run_main("--root", str(ROOT), "--extra-paths", "action")
        self.assertEqual(code, 0, out)
        self.assertNotIn(" 0 file(s)", out)

    def test_extra_paths(self):
        root = self.repository({"action.yml": workflow(READ + WRITE), "sub/action.yaml": workflow(READ + WRITE)})
        self.assertEqual(run_main("--root", root)[0], 0)
        code, out = run_main("--root", root, "--extra-paths", "action.yml\n\n  sub\n")
        self.assertEqual(code, 1)
        self.assertIn("file=action.yml,line=7", out)
        self.assertIn("file=sub/action.yaml,line=7", out)

    def test_bad_extra_paths_are_errors(self):
        root = self.repository({"action.yml": ""})
        self.assertEqual(run_main("--root", root, "--extra-paths", "missing.yml")[0], 2)
        self.assertEqual(run_main("--root", root, "--extra-paths", "../")[0], 2)
        self.assertEqual(run_main("--root", root + "/missing")[0], 2)

    def test_no_files_is_visible(self):
        code, out = run_main("--root", self.repository({}))
        self.assertEqual(code, 0)
        self.assertIn("::warning", out)
        self.assertIn("0 file(s) and 0 run block(s) scanned", out)

    def test_unreadable_files_are_errors(self):
        root = self.repository({".github/workflows/a.yml": b"\xff\xfe", ".github/workflows/b.yml": ""})
        os.symlink("missing.yml", os.path.join(root, ".github/workflows/c.yml"))
        code, out = run_main("--root", root)
        self.assertEqual(code, 2)
        self.assertIn("a.yml: error: cannot read the file", out)
        self.assertIn("c.yml: error: cannot read the file", out)

    def test_error_wins_over_findings(self):
        root = self.repository({".github/workflows/a.yml": b"\xff", ".github/workflows/b.yml": workflow(READ + WRITE)})
        code, out = run_main("--root", root)
        self.assertEqual(code, 2)
        self.assertIn("b.yml,line=7", out)

    def test_a_crash_is_a_scan_error(self):
        root = self.repository({".github/workflows/a.yml": workflow(READ + MASK + WRITE)})
        with mock.patch.object(check, "check_source", side_effect=KeyError("x")):
            code, out = run_main("--root", root)
        self.assertEqual(code, 2)
        self.assertIn("internal error in the check: KeyError", out)

    def test_accepted_exceptions_are_listed(self):
        script = f"{READ}# agent-ci: allow-unmasked-secret -- public ##[group]key\n{WRITE}"
        code, out = run_main("--root", self.repository({".github/workflows/a.yml": workflow(script)}))
        self.assertEqual(code, 0)
        self.assertIn("  .github/workflows/a.yml:8: public ## [group]key", out)
        self.assertIn("1 accepted exception(s)", out)

    def test_annotations_are_escaped(self):
        root = self.repository({".github/workflows/a,b:c%.yml": workflow(READ + WRITE)})
        self.assertIn("::error file=.github/workflows/a%2Cb%3Ac%25.yml,line=7,", run_main("--root", root)[1])
        self.assertEqual(check.escape_data("50%\n::error::x"), "50%25 ::error::x")

    def test_nothing_is_run(self):
        root = self.repository({".github/workflows/a.yml": workflow("touch ran\n$(touch ran)\n" + READ + WRITE)})
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--root", root], cwd=root, capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(os.path.exists(os.path.join(root, "ran")))

    def test_action_runs_the_script(self):
        # Run the action's own run block, as the runner does.
        blocks, _ = check.find_blocks(ACTION.read_text(encoding="utf-8"))
        self.assertEqual(len(blocks), 1)
        self.assertNotIn("${{", blocks[0].text)
        for fixture, expected in (("masked", 0), ("unmasked", 1)):
            env = {
                "PATH": os.environ["PATH"],
                "GITHUB_ACTION_PATH": str(ACTION.parent),
                "GITHUB_WORKSPACE": str(FIXTURES / fixture),
                "EXTRA_PATHS": "",
            }
            result = subprocess.run(
                ["bash", "-e", "-o", "pipefail", "-c", blocks[0].text],
                env=env, capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, expected, result.stderr)


if __name__ == "__main__":
    unittest.main()
