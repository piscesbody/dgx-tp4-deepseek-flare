"""在 Linux 或 WSL 隔离命名空间中执行已冻结的 grade_sandbox.sh 判题器。父进程只接收枚举结果。

来源：dgx-spark-ops/bench/eval_v2/grade_wsl.py @ 5106e84a784af6002abb02ef35f997c810294231
脱敏改造：纯隔离判题包装器，零站点硬编码。
"""
import json
import os
import signal
import subprocess
import sys
import tempfile


def main():
    item = json.load(sys.stdin)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="hf-20261206-grade.") as folder:
        with (tempfile.NamedTemporaryFile(mode="w", encoding="utf8", suffix=".py") as program,
              tempfile.NamedTemporaryFile(mode="w", encoding="utf8", suffix=".sh") as runner,
              tempfile.TemporaryFile() as output):
            runner.write(item["runner"])
            runner.flush()
            program.write(item["program"])
            program.flush()
            with subprocess.Popen(["bash", runner.name, folder, program.name], stdin=subprocess.DEVNULL,
                                  stdout=output, stderr=subprocess.DEVNULL, start_new_session=True) as p:
                try:
                    p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
                    print("timeout")
                    return
                output.seek(0)
                print("pass" if p.returncode == 0 and output.read(8388608).rstrip().endswith(b"HARNESS_OK")
                      else "failed")


if __name__ == "__main__":
    main()
