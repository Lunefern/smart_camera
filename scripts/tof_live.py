#!/usr/bin/env python3
"""
tof_live.py — TOF050C(VL6180X) 实时距离显示，用于现场排查安装位置。

在树莓派上运行：

    cd ~/smart_camera && . .venv/bin/activate
    python scripts/tof_live.py

每 0.2 秒刷新一行，Ctrl+C 退出。

用途：
- 安装/调整传感器角度时，直接看数值是否跟着目标变化
- 如果数值长时间卡在某个固定值，说明光路里已有别的东西挡着（外壳/支架/线材）
- 数值为 0 表示无目标或超出量程（VL6180X 是短距芯片，量程约 5~200mm）
"""
import time

from smbus2 import SMBus, i2c_msg

BUS = 3      # GPIO23(SDA)/GPIO24(SCL) 的软件 I2C 总线
ADDR = 0x29  # TOF050C 默认地址


def read_reg(bus, reg, n=1):
    read = i2c_msg.read(ADDR, n)
    bus.i2c_rdwr(i2c_msg.write(ADDR, [(reg >> 8) & 0xFF, reg & 0xFF]), read)
    return list(read)


def write_reg(bus, reg, value):
    bus.i2c_rdwr(i2c_msg.write(ADDR, [(reg >> 8) & 0xFF, reg & 0xFF, value & 0xFF]))


def main():
    print("TOF050C 实时距离（Ctrl+C 退出）")
    print("把纸板/手放到镜头正前方，看数值是否跟着变；")
    print("如果数值长时间卡在某个固定值，说明光路里已有别的东西挡着。")
    print()
    print("  距离(mm)  状态   刻度 0 ───── 100 ───── 250")
    print("  " + "-" * 58)

    with SMBus(BUS) as bus:
        model = read_reg(bus, 0x0000)[0]
        print(f"  芯片 ID = 0x{model:02X}  (0xB4 = VL6180X)\n")
        try:
            while True:
                write_reg(bus, 0x0018, 0x01)   # SYSRANGE_START：单次测距
                time.sleep(0.03)
                distance = read_reg(bus, 0x0062)[0]        # RESULT_RANGE_VAL（mm）
                status = read_reg(bus, 0x004D)[0]          # RESULT_RANGE_STATUS
                write_reg(bus, 0x0015, 0x07)               # 清中断

                code = (status >> 3) & 0x0F
                if distance == 0:
                    bar = "（无有效目标 / 超出量程）"
                else:
                    width = min(50, max(1, round(distance / 250 * 50)))
                    bar = "|" + "#" * width
                verdict = "有效" if code == 0 else f"码{code}"
                print(f"  {distance:7d}   {verdict:4s}  {bar}")
                time.sleep(0.17)
        except KeyboardInterrupt:
            print("\n已退出")


if __name__ == "__main__":
    main()
