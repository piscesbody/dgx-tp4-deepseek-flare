#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} != --enter ]]; then
    test "$#" = 2
    exec unshare --fork --kill-child --pid --mount --net --ipc --uts --propagation private \
        bash "$0" --enter "$1" "$2"
fi

directory=$2
program=$3
[[ "$directory" == /tmp/hf-20261206-grade.* ]]
mount -t tmpfs -o size=32m,nosuid,nodev tmpfs "$directory"
mkdir -m 755 "$directory/usr" "$directory/tmp"
chmod 1777 "$directory/tmp"
mount --bind /usr "$directory/usr"
mount -o remount,bind,ro,nosuid,nodev "$directory/usr"
ln -s usr/lib "$directory/lib"
ln -s usr/lib64 "$directory/lib64"
install -m 444 "$program" "$directory/program.py"
cat > "$directory/enter.py" <<'PY'
import ctypes
import errno
import os

libc = ctypes.CDLL(None, use_errno=True)


def prctl(option, first, second=0):
    return libc.prctl(option, first, second, 0, 0)


# PR_CAP_AMBIENT_CLEAR_ALL, PR_CAPBSET_DROP and PR_SET_NO_NEW_PRIVS.
assert prctl(47, 4) == 0
for capability in range(64):
    if prctl(24, capability):
        assert ctypes.get_errno() == errno.EINVAL
assert prctl(38, 1) == 0
os.setgroups([])
os.setgid(65534)
os.setuid(65534)
assert os.getuid() == os.geteuid() == 65534
os.chdir("/tmp")
os.execv("/usr/bin/python3", ["python3", "-B", "-I", "-S", "/program.py"])
PY
ulimit -v 524288 -t 13 -u 24 -f 8192 -n 32 -c 0
exec chroot "$directory" /usr/bin/env -i LANG=C.UTF-8 HOME=/tmp PATH=/usr/bin \
    /usr/bin/python3 -B -I -S /enter.py
