"""gate の read 検証。接続は行わず、検証関数と拒否の終了コードだけを確認する。"""

import pytest

from env_builder.cli import gate


@pytest.mark.parametrize(
    "command",
    [
        "ls -la /opt",
        "cat /etc/os-release",
        "rpm -qa | grep gcc",
        "find /opt -name '*.so' | head -n 5",
        "ldconfig -p",
        "df -h /tmp",
        "find /opt -maxdepth 2 -type f -name '*.so' -print",
        "find /usr/lib64 -name 'libssl*' -printf '%p\\n'",
        "grep -rn 'a|b' /etc/hosts | sort -u | uniq -c",
        "sort -k2,2 -n /etc/hosts",
        "sort -t, -k1 /etc/hosts",
        "date +%Y%m%d",
        "date -u",
        "hostname -f",
        "rpm -q gcc",
        "rpm -qa --qf '%{NAME}-%{VERSION}\\n'",
        "rpm -V openssl",
        "file /bin/ls",
        "ls $HOME/neo_app",
        "readelf -d /bin/ls | grep NEEDED",
        "env",
    ],
)
def test_remote_command_allowed(command):
    assert gate.validate_remote_command(command) is None


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf /tmp/x",
        "ls; rm x",
        "ls && id",
        "cat a > b",
        "echo $(id)",
        "ls `id`",
        "find / -delete",
        "find . -exec rm {} +",
        "rpm -ivh x.rpm",
        "rpm -e foo",
        "sort -o out in",
        "env FOO=1 sh",
        "ldconfig",
        "sudo ls",
        "ls | sh",
        "",
        # 書き込み・実行ができる引数（略記・連結・クオートも含む）
        "find /opt -fprint0 /tmp/x",
        "find / '-delete'",
        "find / \\-delete",
        "find / -exec rm {} +",
        "sort -ofile /etc/hosts",
        "sort --output=/tmp/x /etc/hosts",
        "sort --out=/tmp/x /etc/hosts",
        "sort --compress-program=sh /etc/hosts",
        "uniq /etc/hosts /tmp/out",
        "date -s 2020-01-01",
        "date --set=2020-01-01",
        "hostname newname",
        "rpm -q --pipe sh pkg",
        "rpm -q --eval '%(id)' pkg",
        "rpm -q --qf '%(touch /tmp/x)' pkg",
        "rpm -q --qf '%{lua:os.execute(1)}' pkg",
        "rpm --import key",
        "file -C -m /tmp/x",
        "file --compile",
        # 実行・書き込みに使える語
        "ldd /bin/ls",
        "awk 'BEGIN{system(1)}'",
        "sed -i s/a/b/ f",
        "tee /tmp/x",
        "xargs rm",
        # シェル構文の回避
        "ls $'\\x3b'id",
        "echo $X",
        "echo ${HOME}",
        "ls 'a\nb'",
        "ls || id",
        "ls | | id",
        "ls (id)",
        "grep 'unclosed f",
    ],
)
def test_remote_command_rejected(command):
    assert gate.validate_remote_command(command) is not None


@pytest.mark.parametrize(
    "argv",
    [
        ["sync_tree", "--remote-src", "/x"],
        ["run_build"],
        ["apply_packages", "--target", "dst"],
        ["remote_exec", "--target", "dst", "ls"],
        ["remote_exec", "--bogus", "1", "--", "ls"],
        ["remote_exec", "--target", "dst", "--", "rm x"],
    ],
)
def test_read_rejects(argv, capsys):
    assert gate.main(["read", *argv]) == gate.EXIT_REJECTED


@pytest.mark.parametrize(
    "argv",
    [
        ["check_connectivity", "--project", "p"],
        ["apply_packages", "--check"],
        ["remote_exec", "--project", "p", "--target", "dst", "--save", "--", "ls -la"],
    ],
)
def test_read_accepts(argv):
    assert gate._validate_read(argv) is None


def test_bad_usage_and_unknown():
    assert gate.main([]) == 2
    assert gate.main(["exec", "x"]) == 2
    assert gate.main(["read", "nope"]) == 2
