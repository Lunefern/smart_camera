#!/usr/bin/env bash
# 在树莓派上启用板载 I2C 传感器所需的两条总线，然后重启生效。
#
#   AHT30    → 硬件 I2C-1：GPIO2(SDA) / GPIO3(SCL)，地址 0x38
#   TOF050C  → 软件 I2C-3：GPIO23(SDA) / GPIO24(SCL)，地址 0x29（芯片 VL6180X）
#
# 用法： ./deploy/enable-i2c-sensors.sh
set -eu

CONFIG=/boot/firmware/config.txt
[ -f "$CONFIG" ] || CONFIG=/boot/config.txt

echo "配置文件: $CONFIG"
sudo cp -a "$CONFIG" "${CONFIG}.bak-$(date +%Y%m%d_%H%M%S)"

# 1) 打开硬件 I2C（去掉 dtparam=i2c_arm=on 前的注释）
if grep -q '^#dtparam=i2c_arm=on' "$CONFIG"; then
    sudo sed -i 's/^#dtparam=i2c_arm=on/dtparam=i2c_arm=on/' "$CONFIG"
    echo "已启用硬件 I2C（dtparam=i2c_arm=on）"
elif grep -q '^dtparam=i2c_arm=on' "$CONFIG"; then
    echo "硬件 I2C 已经是启用状态"
else
    printf '\ndtparam=i2c_arm=on\n' | sudo tee -a "$CONFIG" >/dev/null
    echo "已追加 dtparam=i2c_arm=on"
fi

# 2) 软件 I2C（GPIO23/24 → 总线 3），已存在就跳过
if grep -q 'i2c-gpio' "$CONFIG"; then
    echo "软件 I2C（i2c-gpio）已存在，跳过"
else
    printf '\n[all]\n# TOF050C（芯片为 VL6180X）走软件 I2C：SDA=GPIO23, SCL=GPIO24, 总线号 3\ndtoverlay=i2c-gpio,bus=3,i2c_gpio_sda=23,i2c_gpio_scl=24,i2c_gpio_delay_us=2\n' \
        | sudo tee -a "$CONFIG" >/dev/null
    echo "已追加 i2c-gpio 配置（总线 3）"
fi

# 3) 装 Python 依赖
if [ -d .venv ]; then
    . .venv/bin/activate
    pip install --no-input --progress-bar off smbus2 >/dev/null 2>&1 && echo "smbus2 已就绪"
fi

echo
echo "相关配置行："
grep -n -iE 'i2c' "$CONFIG" || true
echo
echo "需要重启生效： sudo reboot"
echo "重启后验证："
echo "  i2cdetect -y 1     # 应看到 0x38（AHT30）"
echo "  i2cdetect -y 3     # 应看到 0x29（TOF050C / VL6180X）"
echo "  curl -s http://127.0.0.1:5000/api/sensor/source | python3 -m json.tool"
