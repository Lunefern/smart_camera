#!/usr/bin/env bash
# SmartCamera WiFi 热点（AP+STA 并发）
#
# wlan0 继续连接上级 WiFi（上网 / SSH），另建虚拟接口 uap0 做热点，
# 这样树莓派既保持原有网络，又能给手机/笔记本提供独立局域网看后台页面。
#
# 安装： sudo ./deploy/install-wifi-hotspot.sh
# 用法： smartcamera-hotspot up|down|status
# 配置： /etc/default/smartcamera-hotspot（SSID/密码/IP 等）
set -u
export PATH="$PATH:/usr/sbin:/sbin"

# ── 默认配置（可被 /etc/default/smartcamera-hotspot 覆盖）──
STA_IF=${STA_IF:-wlan0}
AP_IF=${AP_IF:-uap0}
AP_SSID=${AP_SSID:-SmartCamera}
AP_PASS=${AP_PASS:-12345678}
AP_IP=${AP_IP:-10.10.0.1}
AP_PREFIX=${AP_PREFIX:-24}
DHCP_START=${DHCP_START:-10.10.0.10}
DHCP_END=${DHCP_END:-10.10.0.100}
HOSTAPD_CONF=${HOSTAPD_CONF:-/etc/smartcamera-hotspot/hostapd.conf}
DNSMASQ_CONF=${DNSMASQ_CONF:-/etc/smartcamera-hotspot/dnsmasq.conf}
HOSTAPD_PID=${HOSTAPD_PID:-/run/smartcamera-hostapd.pid}
DNSMASQ_PID=${DNSMASQ_PID:-/run/smartcamera-dnsmasq.pid}
HOSTAPD_LOG=${HOSTAPD_LOG:-/var/log/smartcamera-hotspot.log}

[ -f /etc/default/smartcamera-hotspot ] && . /etc/default/smartcamera-hotspot

log() { logger -t smartcamera-hotspot "$*" 2>/dev/null; echo "[hotspot] $*"; }

# 热点信道必须和 wlan0 当前所在信道一致（单射频不能同时跨信道工作）
detect_channel() {
    iw dev "$STA_IF" info 2>/dev/null \
        | awk '/channel/ {for (i = 1; i <= NF; i++) if ($i == "channel") {print $(i + 1); exit}}'
}

stop_pid() {
    local pidfile="$1" name="$2"
    if [ -f "$pidfile" ]; then
        local pid
        pid=$(cat "$pidfile" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null
            log "已停止 $name (pid $pid)"
        fi
        rm -f "$pidfile"
    fi
}

stop_all() {
    stop_pid "$HOSTAPD_PID" hostapd
    stop_pid "$DNSMASQ_PID" dnsmasq
    # 兜底：pid 文件丢了也要把旧实例清掉
    pkill -f "hostapd.*$HOSTAPD_CONF" 2>/dev/null || true
    pkill -f "dnsmasq.*$DNSMASQ_CONF" 2>/dev/null || true
}

write_configs() {
    local channel="$1" hw_mode="$2"
    # 这台系统只装了 dnsmasq-base，没有 /etc/dnsmasq.d，配置统一放自建目录
    mkdir -p "$(dirname "$HOSTAPD_CONF")" "$(dirname "$DNSMASQ_CONF")"
    cat > "$HOSTAPD_CONF" <<EOF
# 由 smartcamera-hotspot up 生成，改参数请编辑 /etc/default/smartcamera-hotspot
interface=$AP_IF
driver=nl80211
ctrl_interface=/run/hostapd-smartcamera
ssid=$AP_SSID
hw_mode=$hw_mode
channel=$channel
country_code=CN
ieee80211d=1
wmm_enabled=1
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=$AP_PASS
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
EOF

    cat > "$DNSMASQ_CONF" <<EOF
# 由 smartcamera-hotspot up 生成
interface=$AP_IF
bind-interfaces
dhcp-range=$DHCP_START,$DHCP_END,255.255.255.0,12h
dhcp-option=option:router,$AP_IP
dhcp-option=option:dns-server,$AP_IP
address=/smartcamera.local/$AP_IP
EOF
    log "配置已写入（信道 $channel / $hw_mode）"
}

start_up() {
    stop_all
    sleep 1

    # 等上级连接就绪（最多 20 秒），拿不到就用默认信道 6
    local channel="" tries=0
    while [ -z "$channel" ] && [ "$tries" -lt 20 ]; do
        channel=$(detect_channel)
        [ -n "$channel" ] && break
        sleep 1
        tries=$((tries + 1))
    done
    [ -z "$channel" ] && channel=6

    local hw_mode="g"
    if [ "$channel" -gt 14 ] 2>/dev/null; then hw_mode="a"; fi

    # 虚拟 AP 接口（已存在就复用）
    if ! iw dev "$AP_IF" info >/dev/null 2>&1; then
        iw dev "$STA_IF" interface add "$AP_IF" type __ap || {
            log "创建 $AP_IF 失败（驱动可能不支持 AP+STA）"; return 1
        }
    fi

    write_configs "$channel" "$hw_mode"
    if [ ! -s "$HOSTAPD_CONF" ] || [ ! -s "$DNSMASQ_CONF" ]; then
        log "写配置文件失败（$HOSTAPD_CONF / $DNSMASQ_CONF）"
        return 1
    fi
    mkdir -p /run/hostapd-smartcamera

    ip link set dev "$AP_IF" up 2>/dev/null || true
    ip addr flush dev "$AP_IF" 2>/dev/null || true
    ip addr add "$AP_IP/$AP_PREFIX" dev "$AP_IF"
    ip link set dev "$AP_IF" up

    # DHCP/DNS（dnsmasq）与 AP（hostapd）
    dnsmasq --conf-file="$DNSMASQ_CONF" --pid-file="$DNSMASQ_PID" \
        || { log "dnsmasq 启动失败"; return 1; }
    if ! hostapd -B -P "$HOSTAPD_PID" -f "$HOSTAPD_LOG" "$HOSTAPD_CONF"; then
        log "hostapd 启动失败，详见 $HOSTAPD_LOG"
        return 1
    fi
    sleep 1
    if [ -f "$HOSTAPD_PID" ] && kill -0 "$(cat "$HOSTAPD_PID")" 2>/dev/null; then
        log "热点已启动: SSID=$AP_SSID  IP=$AP_IP  (信道 $channel)"
    else
        log "hostapd 没有存活，详见 $HOSTAPD_LOG"
        tail -5 "$HOSTAPD_LOG" 2>/dev/null
        return 1
    fi

    # 转发 + NAT（让客户端也能上网；不影响局域网访问网页）
    sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
    if command -v nft >/dev/null 2>&1; then
        nft delete table ip smartcam_hotspot 2>/dev/null || true
        nft add table ip smartcam_hotspot 2>/dev/null || true
        nft 'add chain ip smartcam_hotspot postrouting { type nat hook postrouting priority srcnat; policy accept; }' 2>/dev/null || true
        nft add rule ip smartcam_hotspot postrouting ip saddr "$AP_IP/$AP_PREFIX" oifname "$STA_IF" masquerade 2>/dev/null || true
        nft 'add chain ip smartcam_hotspot forward { type filter hook forward priority filter; policy accept; }' 2>/dev/null || true
        nft add rule ip smartcam_hotspot forward iifname "$AP_IF" oifname "$STA_IF" accept 2>/dev/null || true
        nft add rule ip smartcam_hotspot forward iifname "$STA_IF" oifname "$AP_IF" ct state established,related accept 2>/dev/null || true
    fi
    return 0
}

start_down() {
    stop_all
    ip link del dev "$AP_IF" 2>/dev/null || true
    if command -v nft >/dev/null 2>&1; then
        nft delete table ip smartcam_hotspot 2>/dev/null || true
    fi
    log "热点已停止"
}

show_status() {
    echo "=== 热点接口 $AP_IF ==="
    iw dev "$AP_IF" info 2>&1 | sed -n '1,12p'
    echo "=== 地址 ==="
    ip -4 addr show "$AP_IF" 2>/dev/null | grep inet || echo "  (无地址)"
    echo "=== 进程 ==="
    for p in "$HOSTAPD_PID" "$DNSMASQ_PID"; do
        [ -f "$p" ] && printf '  %s: pid %s\n' "$(basename "$p")" "$(cat "$p")" || echo "  $p: 无"
    done
    echo "=== 进程存活 ==="
    pgrep -af 'hostapd.*smartcamera|dnsmasq.*smartcamera' || echo "  (未运行)"
    echo "=== 上级连接 ==="
    iw dev "$STA_IF" link 2>/dev/null | head -3
    echo "=== 配置 ==="
    echo "  SSID=$AP_SSID  PASSWORD=$AP_PASS  IP=$AP_IP/$AP_PREFIX"
    echo "  DHCP=$DHCP_START ~ $DHCP_END"
}

case "${1:-}" in
    up) start_up ;;
    down) start_down ;;
    status) show_status ;;
    *) echo "用法: $0 up|down|status"; exit 2 ;;
esac
