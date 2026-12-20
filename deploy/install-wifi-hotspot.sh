#!/usr/bin/env bash
# 在树莓派上安装 SmartCamera WiFi 热点（AP+STA 并发，开机自启）
#
# 用法（树莓派上，仓库根目录）：
#   sudo ./deploy/install-wifi-hotspot.sh
#
# 做四件事：
#   1) 装 hostapd（dnsmasq 用系统已有的 dnsmasq-base）
#   2) 把 hotspot 脚本装到 /usr/local/sbin，systemd 单元装到 /etc/systemd/system
#   3) 让 NetworkManager 不管理 uap0
#   4) 启用并启动 smartcamera-hotspot.service
#
# 可调参数：在 /etc/default/smartcamera-hotspot 里改 AP_SSID / AP_PASS / AP_IP 等
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi

echo '=== 1) 依赖 ==='
$SUDO apt-get install -y hostapd >/dev/null 2>&1 || true
# hostapd 软件包自带的服务我们不使用，由自己的单元管理实例
$SUDO systemctl disable --now hostapd >/dev/null 2>&1 || true
[ -f /usr/sbin/hostapd ] && echo '  hostapd: 已安装' || { echo '  hostapd 安装失败'; exit 1; }
[ -f /usr/sbin/dnsmasq ] && echo '  dnsmasq: 已安装' || echo '  dnsmasq 缺失（apt install dnsmasq-base）'

echo '=== 2) 安装脚本与 systemd 单元 ==='
$SUDO install -m 755 "$HERE/wifi-hotspot/hotspot.sh" /usr/local/sbin/smartcamera-hotspot
$SUDO install -m 644 "$HERE/wifi-hotspot/smartcamera-hotspot.service" /etc/systemd/system/smartcamera-hotspot.service
$SUDO systemctl daemon-reload

echo '=== 3) 默认参数（/etc/default/smartcamera-hotspot）==='
if [ ! -f /etc/default/smartcamera-hotspot ]; then
    $SUDO tee /etc/default/smartcamera-hotspot >/dev/null <<'EOF'
# SmartCamera WiFi 热点参数；改完执行:
#   sudo systemctl restart smartcamera-hotspot.service
AP_SSID=SmartCamera
AP_PASS=12345678
AP_IP=10.10.0.1
AP_PREFIX=24
DHCP_START=10.10.0.10
DHCP_END=10.10.0.100
EOF
    echo '  已写入默认参数（SSID=SmartCamera / 密码=12345678 / IP=10.10.0.1）'
else
    echo '  已存在，保留现有参数'
fi

echo '=== 4) NetworkManager 不管理 uap0 ==='
if [ ! -f /etc/NetworkManager/conf.d/99-smartcamera-uap0.conf ]; then
    $SUDO tee /etc/NetworkManager/conf.d/99-smartcamera-uap0.conf >/dev/null <<'EOF'
# uap0 是 smartcamera-hotspot 自管的 AP 接口，别让 NetworkManager 碰它
[keyfile]
unmanaged-devices=interface-name:uap0
EOF
    $SUDO systemctl reload NetworkManager 2>/dev/null || true
    echo '  已写入'
else
    echo '  已存在'
fi

echo '=== 5) 启用并启动热点 ==='
$SUDO systemctl enable smartcamera-hotspot.service >/dev/null 2>&1
$SUDO systemctl restart smartcamera-hotspot.service
sleep 3
$SUDO systemctl is-active smartcamera-hotspot.service
echo
/usr/local/sbin/smartcamera-hotspot status
