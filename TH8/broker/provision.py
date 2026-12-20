"""Tạo CA thử nghiệm, chứng chỉ broker theo SAN và tài khoản Mosquitto riêng."""

import argparse
import ipaddress
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


BROKER_DIR = Path(__file__).resolve().parent
USERS = ("node01", "node02", "ingest-service", "control-service")
HOST_LABEL = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")


def find_openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    git_bin = shutil.which("git")
    if git_bin:
        candidate = Path(git_bin).resolve().parents[1] / "usr" / "bin" / "openssl.exe"
        if candidate.exists():
            return str(candidate)
    return "openssl"


def subject_alt_name(host):
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or not all(HOST_LABEL.fullmatch(label) for label in host.split(".")):
            raise argparse.ArgumentTypeError("Dùng DNS hostname hoặc địa chỉ IP trong SAN")
        return f"DNS:{host}"
    if getattr(address, "scope_id", None):
        raise argparse.ArgumentTypeError("Địa chỉ IPv6 của SAN không được chứa scope ID")
    # mbedTLS 2.x (Arduino-ESP32 2.0.x) chỉ so hostname với dNSName, bỏ qua iPAddress trong SAN.
    # Thêm cả DNS:<ip> để ESP32 kiểm được tên; OpenSSL/Python vẫn kiểm theo mục IP:.
    return f"IP:{address},DNS:{address}"


def provision(host, san):
    private_dir = BROKER_DIR / "private"
    if private_dir.exists():
        raise FileExistsError(f"Đã có cấu hình riêng tại {private_dir}")
    openssl_bin = find_openssl()
    openssl_env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    with TemporaryDirectory(dir=BROKER_DIR, prefix=".provision-") as temp:
        working = Path(temp)
        output = working / "private"
        output.mkdir(mode=0o700)
        extensions = working / "server.ext"
        extensions.write_text(
            f"subjectAltName = {san}\n"
            "basicConstraints = critical,CA:FALSE\n"
            "keyUsage = critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage = serverAuth\n",
            encoding="ascii",
        )
        subprocess.run([
            openssl_bin, "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-sha256",
            "-days", "365", "-subj", "/CN=TH8 Test CA",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout", "ca.key", "-out", "private/ca.crt",
        ], cwd=working, env=openssl_env, check=True)
        subprocess.run([
            openssl_bin, "req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256",
            "-subj", f"/CN={host[:64]}", "-keyout", "private/server.key", "-out", "server.csr",
        ], cwd=working, env=openssl_env, check=True)
        subprocess.run([
            openssl_bin, "x509", "-req", "-sha256", "-days", "90",
            "-in", "server.csr", "-CA", "private/ca.crt", "-CAkey", "ca.key",
            "-CAcreateserial", "-CAserial", "ca.srl", "-extfile", "server.ext",
            "-out", "private/server.crt",
        ], cwd=working, env=openssl_env, check=True)

        for index, user in enumerate(USERS):
            env_key = "TH8_PW_" + user.upper().replace("-", "_")
            pw = os.environ.get(env_key)
            if pw:
                if index == 0:
                    (output / "passwords").write_text("", encoding="ascii")
                subprocess.run([
                    "docker", "run", "--rm",
                    "--mount", f"type=bind,source={output},target=/work",
                    "--entrypoint", "mosquitto_passwd", "eclipse-mosquitto:2",
                    "-b", "/work/passwords", user, pw,
                ], check=True)
            else:
                print(f"Nhập mật khẩu riêng cho {user}.", flush=True)
                subprocess.run([
                    "docker", "run", "--rm", "-it",
                    "--mount", f"type=bind,source={output},target=/work",
                    "--entrypoint", "mosquitto_passwd", "eclipse-mosquitto:2",
                    *(["-c"] if index == 0 else []), "/work/passwords", user,
                ], check=True)

        output.rename(private_dir)
    print(f"Chứng chỉ công khai để cấu hình client: {private_dir / 'ca.crt'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosts", nargs="+", help="DNS hostname hoặc IP mà client dùng để nối broker")
    args = parser.parse_args()
    try:
        san = ",".join(dict.fromkeys(subject_alt_name(h) for h in args.hosts))
        provision(args.hosts[0], san)
    except (argparse.ArgumentTypeError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
