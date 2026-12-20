#!/usr/bin/env bash
set -euo pipefail
if (($# != 1)); then
    printf 'Cách dùng: bash %s /duong/dan/docker-offline\n' "$0" >&2
    exit 1
fi
script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
bundle=$(cd -- "$1" && pwd)
unit_template=$script_dir/docker-offline.service
engine_dir=/opt/th10-docker-29.10.2
service=/etc/systemd/system/docker.service
plugin=/usr/local/lib/docker/cli-plugins/docker-compose
local_docker=(docker --host unix:///var/run/docker.sock)
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"
unset DOCKER_CONTEXT DOCKER_HOST

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

has_iptables() {
    command -v iptables >/dev/null && command -v ip6tables >/dev/null
}

ensure_iptables() {
    if has_iptables; then
        sudo iptables --version
        sudo ip6tables --version
        return
    fi
    source /etc/os-release
    case ${VERSION_CODENAME:-} in
        bookworm|trixie) ;;
        *) die 'Pi thiếu iptables và phiên bản OS chưa có bộ phụ thuộc ngoại tuyến tương ứng.' ;;
    esac
    local deps=$bundle/deps/$VERSION_CODENAME deb pkg
    local missing=()
    (cd "$deps" && sha256sum -c SHA256SUMS)
    for deb in "$deps"/*.deb; do
        pkg=$(dpkg-deb -f "$deb" Package)
        if [[ $(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null || true) != installed ]]; then
            missing+=("$deb")
        fi
    done
    ((${#missing[@]})) || die 'iptables đã được ghi nhận là đã cài nhưng không chạy được.'
    local apt_options=(--no-remove --no-install-recommends -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=/dev/null)
    sudo apt-get -s "${apt_options[@]}" install "${missing[@]}"
    sudo apt-get -y "${apt_options[@]}" install "${missing[@]}"
    has_iptables || die 'iptables hoặc ip6tables vẫn chưa được cài.'
    sudo iptables --version
    sudo ip6tables --version
}

[[ $(uname -s) == Linux && $(uname -m) == aarch64 && $(getconf LONG_BIT) == 64 ]] || die 'Cần Raspberry Pi OS/Linux ARM64 64-bit.'
((EUID != 0)) || die 'Hãy chạy script bằng tài khoản thường trên Pi; script sẽ dùng sudo khi cần.'
(cd "$bundle" && sha256sum -c SHA256SUMS)

if command -v docker >/dev/null && "${local_docker[@]}" info >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    printf 'Docker Engine và Docker Compose đã hoạt động; có thể chạy bash setup_pi.sh.\n'
    exit 0
fi

sudo -v
owned_service=false
if sudo test -f "$engine_dir/.th10-offline" && sudo cmp -s "$unit_template" "$service"; then
    owned_service=true
fi
if ! command -v docker >/dev/null; then
    if [[ -e /usr/local/bin/docker || -L /usr/local/bin/docker ]]; then
        die 'Đường dẫn /usr/local/bin/docker đã tồn tại nhưng không chạy được.'
    fi
    if [[ $owned_service == true ]]; then
        sudo test -x "$engine_dir/docker" || die 'Bản Docker static đã cài dở và thiếu binary docker.'
    elif command -v dockerd >/dev/null || systemctl cat docker.service >/dev/null 2>&1 || [[ -e /var/run/docker.sock || -e $service || -L $service ]]; then
        die 'Máy đã có một phần của Docker. Cần kiểm tra phiên bản đang cài trước khi bổ sung Engine.'
    else
        [[ $(ps -p 1 -o comm=) == systemd ]] || die 'Bộ cài Engine cần systemd.'
        mountpoint -q /sys/fs/cgroup || die 'Kernel chưa mount cgroups.'
        command -v ip >/dev/null || die 'Thiếu iproute2 (lệnh ip).'
        ensure_iptables
        if sudo test -e "$engine_dir" && ! sudo test -f "$engine_dir/.th10-offline"; then
            die "Thư mục $engine_dir đã tồn tại. Cần kiểm tra trước khi cài."
        fi
        sudo install -d -m 0755 "$engine_dir"
        sudo touch "$engine_dir/.th10-offline"
        sudo tar --no-same-owner -xzf "$bundle/docker-29.10.2.tgz" --strip-components=1 -C "$engine_dir"
        printf '{}\n' | sudo tee "$engine_dir/daemon.json" >/dev/null
        sudo groupadd -f docker
        sudo install -m 0644 "$unit_template" "$service"
    fi
    sudo ln -s "$engine_dir/docker" /usr/local/bin/docker
    sudo systemctl daemon-reload
    sudo systemctl enable --now docker.service
fi

if ! "${local_docker[@]}" info >/dev/null 2>&1 && ! sudo "${local_docker[@]}" info >/dev/null 2>&1; then
    if [[ $owned_service == true ]]; then
        sudo systemctl daemon-reload
    fi
    systemctl cat docker.service >/dev/null 2>&1 || die 'Docker CLI có sẵn nhưng chưa có dịch vụ Docker cục bộ.'
    sudo systemctl start docker.service
    sudo "${local_docker[@]}" info >/dev/null
fi

if ! docker compose version >/dev/null 2>&1; then
    [[ ! -e $plugin && ! -L $plugin ]] || die 'Đã có plugin Compose nhưng không chạy được; cần kiểm tra plugin hiện hữu.'
    sudo install -D -m 0755 "$bundle/docker-compose-linux-aarch64" "$plugin"
fi
docker compose version

if ! "${local_docker[@]}" info >/dev/null 2>&1; then
    [[ $(stat -c '%G' /var/run/docker.sock) == docker ]] || die 'Socket Docker có quyền riêng; cần chủ Pi cấp quyền truy cập.'
    sudo usermod -aG docker "$(id -un)"
    printf 'Đã cài Docker. Hãy đăng nhập lại SSH/terminal hoặc chạy newgrp docker, rồi bash setup_pi.sh.\n'
else
    printf 'Đã cài Docker. Tiếp theo chạy bash setup_pi.sh.\n'
fi
