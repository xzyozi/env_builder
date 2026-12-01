"""実行形式を固定し、読み取り専用の操作だけを自動承認できる形にするゲート。

Kiro の Trusted Commands には、次の1行だけを登録する（`read` のみ）。

    uv run python -m env_builder gate read *

`write` は登録しない。これにより、読み取りは承認なしで流れ、状態を変える操作は毎回承認になる。
`read` は、コード側で次を検証し、満たさないものは接続の前に拒否する（終了コード 3）。

- 許可コマンドのみ: check_connectivity / probe_src / remote_exec / apply_packages(--check のみ)
- remote_exec のリモートコマンドは、許可した読み取り系の語だけ。
  - `;` `&` `<` `>` バッククォート `$(` `${` 改行は、クオート内でも拒否する。
  - `$` は `$HOME` `$PWD` `$USER` `$TMPDIR` だけ許可する（`$'...'` による引数の組み立てを防ぐ）。
  - `|` は、各区間が許可した読み取り系のときだけ許可する。
  - 先頭語ごとに引数を許可リストで検証する（find / sort / uniq / date / hostname / file / rpm など）。
    書き換え・実行ができる引数は、略記や連結（`-ofile`、`--out=`）も含めて通らない。
- 実行や書き込みに使える語（ldd / awk / sed / tee など）は許可しない。必要なときは `gate write` を使う。

使い方:
    uv run python -m env_builder gate read check_connectivity --project p1
    uv run python -m env_builder gate read remote_exec --project p1 --target dst -- "ls -la /opt"
    uv run python -m env_builder gate write sync_tree --project p1 ...   # 承認が必要（登録しない）
"""

from __future__ import annotations

import argparse
import re
import shlex
import sys
from typing import Callable, Dict, List, Optional, Sequence

from env_builder.cli._common import add_project_argument

EXIT_REJECTED = 3

# 引数が何であっても、リモートの状態を変えない語（出力は標準出力だけ）。
SIMPLE_VERBS = frozenset(
    {
        "ls", "cat", "head", "tail", "wc", "stat", "grep", "egrep", "fgrep",
        "du", "df", "ps", "uname", "whoami", "id", "pwd", "uptime",
        "which", "readlink", "realpath", "basename", "dirname", "cut",
        "printenv", "echo", "test", "free", "lsblk", "sha256sum", "md5sum",
        "readelf",
    }
)  # fmt: skip

FORBIDDEN_CHARS = re.compile(r"[;&<>`\n\r]|\$\(|\$\{")
# `$` の後に許可する変数名。それ以外（`$'...'`、`$X` など）は拒否する。
_DOLLAR_OK = re.compile(r"\$(?:HOME|PWD|USER|TMPDIR)(?![A-Za-z0-9_])")
_OPERATOR_CHARS = frozenset("|;&<>()")

# リモートの状態を変えない、または変更が dry-run に限られるコマンド。
READ_COMMANDS = ("check_connectivity", "probe_src", "remote_exec", "apply_packages")
ALLOWED_REMOTE_EXEC_FLAGS = {"--target", "--project", "--save", "--timeout"}


def _check_shell_syntax(command: str) -> Optional[str]:
    """クオートを考慮して、シェルが追加の処理を行う構文を拒否する。"""
    if FORBIDDEN_CHARS.search(command):
        return "禁止された文字（; & < > ` $( ${ 改行）を含みます"
    in_single = in_double = False
    i = 0
    while i < len(command):
        ch = command[i]
        if in_single:
            if ch == "'":
                in_single = False
        elif ch == "\\":
            i += 1
        elif ch == "'" and not in_double:
            in_single = True
        elif ch == '"':
            in_double = not in_double
        elif ch == "$" and not _DOLLAR_OK.match(command, i):
            return "`$` は $HOME $PWD $USER $TMPDIR 以外を許可しません"
        i += 1
    return None


def _split_segments(command: str) -> List[List[str]]:
    """`|` で区切った区間ごとの語に分ける。`|` 以外の演算子と、閉じていないクオートは ValueError。"""
    lexer = shlex.shlex(command, posix=True, punctuation_chars="|;&<>()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    segments: List[List[str]] = [[]]
    for token in lexer:
        if token == "|":
            segments.append([])
        elif token and all(ch in _OPERATOR_CHARS for ch in token):
            raise ValueError(f"使えない演算子です: {token}")
        else:
            segments[-1].append(token)
    return segments


# --- 先頭語ごとの引数検証（許可リスト方式）。問題があれば理由、なければ None。---

_FIND_VALUE_OPTS = frozenset(
    {
        "-name", "-iname", "-path", "-ipath", "-wholename", "-type", "-xtype", "-maxdepth", "-mindepth",
        "-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin", "-newer", "-size", "-user", "-group",
        "-perm", "-regex", "-iregex", "-links", "-printf",
    }
)  # fmt: skip
_FIND_FLAG_OPTS = frozenset(
    {
        "-print", "-print0", "-ls", "-empty", "-readable", "-writable", "-executable", "-xdev",
        "-depth", "-prune", "-o", "-a", "-not", "!", "-nouser", "-nogroup",
    }
)  # fmt: skip
_FIND_GLOBAL_OPTS = frozenset({"-L", "-H", "-P"})


def _check_find(args: Sequence[str]) -> Optional[str]:
    started = False  # 式（-name など）が始まった後は、パスを置けない
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _FIND_VALUE_OPTS:
            if i + 1 >= len(args):
                return f"find の {arg} に値がありません"
            started = True
            i += 2
            continue
        if arg in _FIND_GLOBAL_OPTS:
            i += 1
            continue
        if arg in _FIND_FLAG_OPTS:
            started = True
            i += 1
            continue
        if arg.startswith("-") or arg in ("(", ")"):
            return f"find の許可していない引数です: {arg}"
        if started:
            return f"find の式の後に予期しない引数があります: {arg}"
        i += 1
    return None


_SORT_FLAGS = re.compile(r"^-[bcCdfghiMnrRsuVz]+$")
_SORT_KEY_ATTACHED = re.compile(r"^-k[0-9.,bdfghiMnrR]+$")
_SORT_KEY_VALUE = re.compile(r"^[0-9.,bdfghiMnrR]+$")
_SORT_LONG = frozenset(
    {
        "--reverse", "--numeric-sort", "--unique", "--ignore-case", "--human-numeric-sort",
        "--version-sort", "--general-numeric-sort", "--month-sort", "--ignore-leading-blanks",
        "--dictionary-order", "--stable", "--ignore-nonprinting",
    }
)  # fmt: skip


def _check_sort(args: Sequence[str]) -> Optional[str]:
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "-" or not arg.startswith("-"):
            i += 1  # 標準入力、または入力ファイル
        elif _SORT_FLAGS.match(arg) or _SORT_KEY_ATTACHED.match(arg) or arg in _SORT_LONG:
            i += 1
        elif re.match(r"^-t.$", arg):
            i += 1
        elif arg == "-k" and i + 1 < len(args) and _SORT_KEY_VALUE.match(args[i + 1]):
            i += 2
        elif arg == "-t" and i + 1 < len(args) and len(args[i + 1]) == 1:
            i += 2
        else:
            return f"sort の許可していない引数です: {arg}"
    return None


_UNIQ_FLAGS = re.compile(r"^-[cdDiu]+$")
_UNIQ_SKIP_ATTACHED = re.compile(r"^-[fsw][0-9]+$")


def _check_uniq(args: Sequence[str]) -> Optional[str]:
    positionals = 0
    i = 0
    while i < len(args):
        arg = args[i]
        if _UNIQ_FLAGS.match(arg) or _UNIQ_SKIP_ATTACHED.match(arg):
            i += 1
        elif arg in ("-f", "-s", "-w") and i + 1 < len(args) and args[i + 1].isdigit():
            i += 2
        elif arg.startswith("-"):
            return f"uniq の許可していない引数です: {arg}"
        else:
            positionals += 1  # 2つ目の位置引数は出力ファイルになる
            if positionals > 1:
                return "uniq は入力ファイルを1つまでにしてください（2つ目は出力先になります）"
            i += 1
    return None


def _check_date(args: Sequence[str]) -> Optional[str]:
    for arg in args:
        if not (arg.startswith("+") or arg in ("-u", "--utc", "--universal")):
            return f"date は表示（+FORMAT / -u）だけ許可します: {arg}"
    return None


_HOSTNAME_FLAGS = frozenset(
    {
        "-s", "--short", "-f", "--fqdn", "--long", "-i", "--ip-address",
        "-I", "--all-ip-addresses", "-d", "--domain", "-A", "--all-fqdns",
    }
)  # fmt: skip


def _check_hostname(args: Sequence[str]) -> Optional[str]:
    for arg in args:
        if arg not in _HOSTNAME_FLAGS:
            return f"hostname は表示用のオプションだけ許可します: {arg}"
    return None


def _check_file(args: Sequence[str]) -> Optional[str]:
    for arg in args:
        # -C / --compile は magic のコンパイル結果をファイルへ書く。
        if arg.startswith("--c") or (arg.startswith("-") and not arg.startswith("--") and "C" in arg):
            return f"file の書き込みを伴う引数は許可しません: {arg}"
    return None


def _check_env(args: Sequence[str]) -> Optional[str]:
    return "env は引数なしのみ許可します" if args else None


def _check_ldconfig(args: Sequence[str]) -> Optional[str]:
    return None if list(args) == ["-p"] else "ldconfig は -p のみ許可します"


_RPM_FLAGS = re.compile(r"^-[qVaAiplfRcdsg]+$")
_RPM_LONG = frozenset(
    {
        "--query", "--verify", "--all", "--info", "--list", "--file", "--requires", "--provides",
        "--whatprovides", "--whatrequires", "--configfiles", "--docfiles", "--scripts",
        "--changelog", "--last", "--state", "--package", "--dump",
    }
)  # fmt: skip
# queryformat は、マクロ展開（%(...) や %{lua:...}）でコマンドを実行できるため、単純な文字だけ許可する。
_RPM_FORMAT_SAFE = re.compile(r"^[A-Za-z0-9%{}_.,\\\[\] -]+$")


def _check_rpm(args: Sequence[str]) -> Optional[str]:
    is_query = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("--qf", "--queryformat"):
            if i + 1 >= len(args) or not _RPM_FORMAT_SAFE.match(args[i + 1]):
                return "rpm の --qf は単純な書式だけ許可します（マクロ展開は不可）"
            i += 2
            continue
        if _RPM_FLAGS.match(arg):
            is_query = is_query or "q" in arg or "V" in arg
        elif arg in _RPM_LONG:
            is_query = is_query or arg in ("--query", "--verify")
        elif arg.startswith("-"):
            return f"rpm の許可していない引数です: {arg}"
        i += 1
    return None if is_query else "rpm は照会（-q）または検証（-V）のみ許可します"


VERB_CHECKS: Dict[str, Callable[[Sequence[str]], Optional[str]]] = {
    "find": _check_find,
    "sort": _check_sort,
    "uniq": _check_uniq,
    "date": _check_date,
    "hostname": _check_hostname,
    "file": _check_file,
    "env": _check_env,
    "ldconfig": _check_ldconfig,
    "rpm": _check_rpm,
}


def validate_remote_command(command: str) -> Optional[str]:
    """リモートコマンドが読み取り専用か検証する。問題があれば理由、なければ None。"""
    if not command.strip():
        return "コマンドが空です"
    reason = _check_shell_syntax(command)
    if reason:
        return reason
    try:
        segments = _split_segments(command)
    except ValueError as exc:
        return str(exc)
    for words in segments:
        if not words:
            return "パイプの区間が空です"
        verb, rest = words[0], words[1:]
        if verb in VERB_CHECKS:
            reason = VERB_CHECKS[verb](rest)
            if reason:
                return reason
        elif verb not in SIMPLE_VERBS:
            return f"読み取り系ではないコマンドです: {verb}"
    return None


def _validate_read(argv: Sequence[str]) -> Optional[str]:
    if not argv:
        return "コマンド名がありません"
    name = argv[0].replace("-", "_")
    rest = list(argv[1:])
    if name not in READ_COMMANDS:
        return f"read では実行できないコマンドです: {argv[0]}（許可: {', '.join(READ_COMMANDS)}）"
    if name == "apply_packages":
        if "--check" not in rest:
            return "apply_packages は --check（dry-run）が必須です"
        return None
    if name != "remote_exec":
        return None
    if "--" not in rest:
        return "remote_exec は `--` の後にコマンドを書いてください"
    index = rest.index("--")
    flags, command_parts = rest[:index], rest[index + 1 :]
    expects_value = False
    for flag in flags:
        if expects_value:
            expects_value = False
            continue
        if flag not in ALLOWED_REMOTE_EXEC_FLAGS:
            return f"remote_exec で許可されないオプションです: {flag}"
        expects_value = flag != "--save"
    return validate_remote_command(" ".join(command_parts))


def _build_help_parser() -> argparse.ArgumentParser:
    """--help 表示専用。実際の引数は、検証後に対象コマンドがそのまま解釈する。"""
    parser = argparse.ArgumentParser(
        prog="env_builder gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "tier", choices=["read", "write"], help="read: 検証を通れば実行 / write: 検証なしで実行（承認前提）"
    )
    parser.add_argument("command", help="実行するコマンド名と、その引数")
    add_project_argument(parser)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args: List[str] = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        _build_help_parser().print_help()
        return 0
    if len(args) < 2 or args[0] not in ("read", "write"):
        print("usage: python -m env_builder gate <read|write> <command> [args...]", file=sys.stderr)
        return 2
    tier, command_args = args[0], args[1:]

    # 循環 import を避けるため、実行時に import する。
    from env_builder.cli import COMMANDS, normalize_command, run

    if normalize_command(command_args[0]) not in COMMANDS:
        print(f"unknown command: {command_args[0]}", file=sys.stderr)
        return 2
    if tier == "read":
        reason = _validate_read(command_args)
        if reason:
            print(f"[gate] read で拒否しました: {reason}", file=sys.stderr)
            print("[gate] 状態を変える操作は `gate write` で承認を取って実行してください。", file=sys.stderr)
            return EXIT_REJECTED
    return run(command_args)
