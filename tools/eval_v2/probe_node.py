"""经 SSH 从 stdin 传入节点执行。仅输出白名单字段，不传原始 argv、日志或配置。

来源：dgx-spark-ops/bench/eval_v2/probe_node.py @ a77afb4 (v2.7.0)
脱敏改造：通过 sys.argv[2] 接收站点 $TP4F_V2_ROOT（缺省回退 ~/hyperflare-v2），移除固定家目录路径假设；同步输出 prefixDiskLimit。
"""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys


def command(*args):
    return subprocess.check_output(args, timeout=12, stderr=subprocess.DEVNULL).decode().strip()


def transients(scope):
    units = command("systemctl", scope, "list-units", "--type=service,timer,scope",
                    "--state=active,activating,deactivating,reloading", "--no-legend", "--plain", "--no-pager")
    names = [line.split()[0] for line in units.splitlines()
             if not re.fullmatch(r"(session-\d+|init)\.scope", line.split()[0])]
    if not names:
        return 0
    return command("systemctl", scope, "show", "-p", "Transient", *names).splitlines().count("Transient=yes")


def sha(path):
    if not 0 < path.stat().st_size < 96 * 2**20:
        raise ValueError("unexpected size")
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def unit(name):
    values = command("systemctl", "--user", "show", name + ".service", "-p",
                     "MainPID,ActiveState,NRestarts,MemorySwapCurrent,Restart")
    fields = dict(line.split("=", 1) for line in values.splitlines())
    return dict(pid=int(fields["MainPID"]), active=fields["ActiveState"] == "active",
                restarts=int(fields["NRestarts"]), swapBytes=int(fields["MemorySwapCurrent"]),
                restart=fields["Restart"])


def network():
    states, lanes, faults = {}, {}, {}
    for port in sorted(Path("/sys/class/infiniband").glob("roce*")):
        nic, = (port / "device/net").iterdir()
        states[nic.name] = (port / "ports/1/state").read_text().split()[-1]
        stats = command("ethtool", "-S", nic.name)
        for key, value in re.findall(r"(rx_err_lane_[0-3]_phy|rx_crc_errors_phy|rx_pcs_symbol_err_phy|link_down_events_phy):\s*(\d+)", stats):
            (lanes if "lane" in key else faults)[nic.name + "/" + key] = int(value)
    return dict(ports=states, lanes=lanes, faults=faults)


def service_transport(args):
    """闭环模式只用 --roce-ring，附加 --roce-proxy 时走 CPU 中继。"""
    if (args.count("--roce-ring") != 1 or args.count("--roce-proxy") > 1
            or any(arg.startswith(("--roce-chain", "--roce-hairpin", "--roce-ring=", "--roce-proxy="))
                   for arg in args)):
        raise ValueError("invalid service shape")
    return "proxy" if "--roce-proxy" in args else "hairpin"


def observe(rank, base_dir=None):
    base = Path(base_dir) if base_dir else (Path.home() / "hyperflare-v2")
    service = unit("hyperflare-tp4")
    proc = Path("/proc") / str(service["pid"])
    raw = (proc / "cmdline").read_bytes()
    args = raw.decode().strip("\0").split("\0")

    def option(key):
        if args.count(key) != 1:
            raise ValueError(key)
        return args[args.index(key) + 1]

    entry, = (Path(arg) for arg in args if arg.endswith("/model.safetensors"))
    prefix = Path(option("--prefix-cache-disk"))
    if (not entry.is_relative_to(base / "cores/models") or entry.resolve(strict=True) != entry
            or prefix.parent != base or prefix.resolve(strict=True) != prefix or not prefix.is_dir()):
        raise ValueError("path")
    own = foreign = 0
    for fd in (proc / "fd").iterdir():
        try:
            target = os.readlink(fd)
        except FileNotFoundError:
            continue
        if target.startswith(str(prefix) + "/"):
            own += 1
        elif "prefix-cache-" in target:
            foreign += 1

    mem = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M)}
    vm = {k: int(v) for k, v in re.findall(r"^(\w+) (\d+)", Path("/proc/vmstat").read_text(), re.M)}
    kernel = command("sudo", "-n", "journalctl", "-k", "-b", "--no-pager", "-o", "cat")
    if not kernel or kernel == "-- No entries --":
        raise ValueError("journal")
    log = base / "logs" / f"hyperflare-tp4-rank{rank}.log"
    ring = 0
    with log.open("rb") as stream:
        inode = os.fstat(stream.fileno()).st_ino
        for line in stream:
            if b"ring_bidir" in line.lower() and re.search(rb"time[ -]?out|timed[ -]out", line, re.I):
                ring += 1
        size = stream.tell()
    qps = [line for line in command("rdma", "res", "show", "qp").splitlines() if "state RTS" in line]
    return dict(host=socket.gethostname(), rank=int(option("--rank")),
                userTransient=transients("--user"), systemTransient=transients("--system"),
                boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                service=service, guard=unit("hyperflare-tp4-memguard"),
                runtimeHead=command("git", "-C", str(base / "src/runtime"), "rev-parse", "HEAD"),
                coreId=entry.parent.name, entryPath=str(entry), entrySha256=sha(entry),
                flareSha256=sha(proc / "exe"), argvHash=hashlib.sha256(raw).hexdigest(),
                prestaged="--prestaged" in args, prefixCacheDir=str(prefix),
                prefixDiskLimit=option("--prefix-cache-disk-limit"),
                prefixInode=prefix.stat().st_ino, ownFDs=own, foreignFDs=foreign,
                bind=option("--host") if rank == 0 else None,
                port=int(option("--port")) if rank == 0 else None,
                model=option("--served-model-name") if rank == 0 else None,
                memAvailableKiB=mem["MemAvailable"], swapKiB=mem["SwapTotal"] - mem["SwapFree"],
                vmSwapKiB=int(re.search(r"VmSwap:\s+(\d+)", (proc / "status").read_text())[1]),
                xid=len(re.findall(r"NVRM: Xid", kernel, re.I)),
                oomLines=len(re.findall(r"oom-killer|out of memory|killed process \d+", kernel, re.I)),
                logInode=inode, logBytes=size, ringTimeouts=ring,
                roceTransport=service_transport(args),
                serviceQPs=sum("comm flare" in x for x in qps),
                otherQPs=sum("comm flare" not in x and "type GSI" not in x for x in qps),
                **{k: vm[k] for k in ("pswpin", "pswpout", "oom_kill", "compact_fail")}, **network())


if __name__ == "__main__":
    v2_base = sys.argv[2] if len(sys.argv) > 2 else None
    print(json.dumps(observe(int(sys.argv[1]), v2_base)))
