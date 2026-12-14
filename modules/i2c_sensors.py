"""
modules/i2c_sensors.py

本地 I2C 传感器读取层：**AHT30（温湿度）+ TOF050C/VL6180X（激光测距）**。

这两颗传感器直接接在树莓派上，不再依赖单片机通过 UDP 转发数据。
为了不改前端，本模块沿用 `SensorServer` 的数据格式和事件名：

- 数据 payload：{"distance", "humidity", "temperature", "timestamp", ...}
- WebSocket 事件：`sensor_update`（和 UDP 版本完全一致）
- 另加 `sensor_source_update` 让页面知道当前数据来自 I2C 还是 UDP

硬件与总线（实测确认）：
- AHT30       : 硬件 I2C-1（GPIO2=SDA / GPIO3=SCL），地址 0x38
- TOF050C     : 软件 I2C-3（GPIO23=SDA / GPIO24=SCL，`dtoverlay=i2c-gpio`），地址 0x29
- TOF050C 的芯片其实是 **VL6180X**（MODEL_ID=0xB4），不是 VL53L0X，寄存器协议完全不同：
  触发测距写 0x0018=0x01，距离在 0x0062（1mm 步长），状态在 0x004D 的 bit[6:3]

数据可靠性处理：
- AHT30 带 CRC8 校验，校验失败直接丢弃这一帧
- VL6180X 的量程状态非 0 或距离为 0（无目标/超量程）视为无效样本
- 距离做「5 点中值 + 3mm 死区」滤波（参考成熟做法），避免仪表盘数字乱跳
- 超过 `stale_seconds` 没有有效样本时把 `distance_ok` 置 False，但不拿 0 或旧值冒充
"""
from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from datetime import datetime

try:
    from smbus2 import SMBus, i2c_msg
except ImportError:  # 没装 smbus2 时模块仍可导入，启动后显示状态提示
    SMBus = None
    i2c_msg = None

# ── 默认硬件参数（与树莓派实际接线一致）──
AHT30_BUS = 1
AHT30_ADDR = 0x38
TOF_BUS = 3
TOF_ADDR = 0x29

# VL6180X 寄存器
_REG_MODEL_ID = 0x0000
_REG_SYSRANGE_START = 0x0018
_REG_INTERRUPT_CLEAR = 0x0015
_REG_RANGE_STATUS = 0x004D
_REG_RANGE_VAL = 0x0062


def _crc8_aht(data: bytes) -> int:
    """AHT20/AHT30 的 CRC8（多项式 0x31，初值 0xFF）。"""
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class I2cSensorReader:
    """周期读取 AHT30 + VL6180X，并把结果按传感器模块的格式推送出去。"""

    def __init__(
        self,
        socketio,
        store=None,
        interval: float = 1.0,
        aht_bus: int = AHT30_BUS,
        aht_addr: int = AHT30_ADDR,
        tof_bus: int = TOF_BUS,
        tof_addr: int = TOF_ADDR,
        filter_window: int = 5,
        deadband_mm: float = 3.0,
        stale_seconds: float = 1.5,
        enabled: bool = True,
    ):
        self.socketio = socketio
        self.store = store
        self.interval = max(0.2, float(interval))
        self.aht_bus = int(aht_bus)
        self.aht_addr = int(aht_addr)
        self.tof_bus = int(tof_bus)
        self.tof_addr = int(tof_addr)
        self.filter_window = max(1, int(filter_window))
        self.deadband_mm = float(deadband_mm)
        self.stale_seconds = float(stale_seconds)
        self.enabled = bool(enabled)

        self._thread = None
        self._running = False
        self._latest: dict = {}
        # 距离滤波状态
        self._distance_window: deque = deque(maxlen=self.filter_window)
        self._distance_out: float | None = None
        self._distance_last_ok_at: float | None = None
        # 最近一次读数（用于状态展示/调试）
        self._last_aht_at: float | None = None
        self._last_tof_at: float | None = None
        # 温湿度失败时用于沿用上一次的有效值
        self._last_temperature: float | None = None
        self._last_humidity: float | None = None
        self._consecutive_errors = 0
        self._status = {
            "state": "idle",
            "message": "等待启动",
            "source": "i2c",
            "aht30": {"bus": self.aht_bus, "addr": f"0x{self.aht_addr:02X}"},
            "tof": {"bus": self.tof_bus, "addr": f"0x{self.tof_addr:02X}", "chip": "VL6180X"},
            "interval": self.interval,
        }

    # ── 生命周期 ──────────────────────────────────────────────
    def start(self):
        if self._running or not self.enabled:
            return
        if SMBus is None:
            self._fail("未安装 smbus2（pip install smbus2）")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print("[I2C] 传感器读取线程启动")

    def stop(self):
        self._running = False
        self._emit_status("stopped", "I2C 传感器已停止")
        print("[I2C] 传感器读取线程停止")

    def get_status(self) -> dict:
        status = dict(self._status)
        status.update({
            "running": self._running,
            "latest": dict(self._latest),
            "distance_window": len(self._distance_window),
        })
        return status

    def get_latest(self) -> dict:
        return dict(self._latest)

    # ── 内部实现 ──────────────────────────────────────────────
    def _run(self):
        # 打开两条总线；任意一条失败都要给出可执行的提示
        try:
            aht = SMBus(self.aht_bus)
        except Exception as exc:
            self._fail(f"打不开 I2C 总线 {self.aht_bus}（AHT30）: {exc}")
            return
        try:
            tof = SMBus(self.tof_bus)
        except Exception as exc:
            aht.close()
            self._fail(
                f"打不开 I2C 总线 {self.tof_bus}（TOF）: {exc}\n"
                "  检查 config.txt 是否已有 dtoverlay=i2c-gpio,bus=3,... 并重启"
            )
            return

        try:
            # 芯片校验失败不致命：I2C 从机偶尔 NAK（AHT30 测量中 / 软件 I2C 时序）是正常的，
            # 交给采样循环按重试与连续失败计数处理。
            try:
                self._verify_chips(aht, tof)
            except Exception as exc:
                print(f"[I2C] 启动校验未通过，仍继续尝试采样: {exc}")

            self._emit_status("running", "开始周期采样（AHT30 + VL6180X）")
            failures = 0
            while self._running:
                started = time.time()
                try:
                    self._sample_once(aht, tof)
                    failures = 0
                except Exception as exc:
                    failures += 1
                    print(f"[I2C] 采样失败（连续 {failures} 次）: {type(exc).__name__}: {exc}")
                    if failures >= 10:
                        self._fail(f"连续 {failures} 次采样失败，已停止: {exc}")
                        break
                    time.sleep(min(0.3 * failures, 2.0))
                elapsed = time.time() - started
                time.sleep(max(0.05, self.interval - elapsed))
        finally:
            try:
                aht.close()
            except Exception:
                pass
            try:
                tof.close()
            except Exception:
                pass

    @staticmethod
    def _retry(fn, what: str, attempts: int = 3, delay: float = 0.05):
        """带重试地执行一次 I2C 读操作。

        树莓派的 I2C 从机 NAK 会被内核映射成 OSError(EIO)，AHT30 在测量周期内、
        软件 I2C（i2c-gpio）在时序抖动时都会出现，属于可重试的瞬时错误。
        """
        last = None
        for i in range(attempts):
            try:
                return fn()
            except Exception as exc:
                last = exc
                if i + 1 < attempts:
                    time.sleep(delay)
        raise RuntimeError(f"{what} 重试 {attempts} 次仍失败: {last}")

    def _verify_chips(self, aht, tof):
        """启动时确认两颗芯片在预期的地址上，避免默默读到垃圾数据。"""
        model = self._retry(lambda: self._tof_read(tof, _REG_MODEL_ID, 1)[0], "读 TOF MODEL_ID")
        if model != 0xB4:
            raise RuntimeError(
                f"TOF 芯片 MODEL_ID=0x{model:02X}，期望 0xB4(VL6180X)。"
                " 若换成 VL53L0X/TOF200C 需要另一套寄存器协议"
            )
        # AHT30 读一次，确认 CRC 能通过
        self._retry(lambda: self._read_aht30(aht), "读 AHT30")

    def _sample_once(self, aht, tof):
        distance = None
        distance_ok = False
        humidity = None
        temperature = None

        # AHT30
        try:
            temperature, humidity = self._retry(lambda: self._read_aht30(aht), "读 AHT30")
            self._last_aht_at = time.time()
        except Exception as exc:
            print(f"[I2C] AHT30 读取失败: {exc}")

        # VL6180X
        try:
            raw = self._retry(lambda: self._read_tof_distance(tof), "读 TOF 距离", attempts=2)
            self._last_tof_at = time.time()
            if raw is not None:
                self._distance_window.append(raw)
                distance = self._filtered_distance()
                self._distance_last_ok_at = time.time()
                distance_ok = True
        except Exception as exc:
            print(f"[I2C] TOF 读取失败: {exc}")

        # 没有新的有效距离时，保留滤波后的旧值但标记无效（不拿 0 冒充）
        if distance is None:
            distance = self._distance_out
            fresh = self._distance_last_ok_at and (time.time() - self._distance_last_ok_at) <= self.stale_seconds
            distance_ok = bool(fresh)

        # 温湿度偶发读失败时沿用上一次的值，并标记 climate_ok=False，
        # 避免前端拿到 null 去做 toFixed() 报错
        climate_ok = temperature is not None and humidity is not None
        if not climate_ok:
            temperature = self._last_temperature
            humidity = self._last_humidity
        else:
            self._last_temperature = temperature
            self._last_humidity = humidity

        if temperature is None and humidity is None and not distance_ok and self._latest:
            # 整轮都没有有效数据：不覆盖上一帧，避免前端闪成空值
            return

        payload = {
            "timestamp": datetime.now().isoformat(),
            "source": "i2c",
            "distance": distance if distance is not None else 0,
            "distance_ok": distance_ok,
            "humidity": humidity,
            "temperature": temperature,
            "climate_ok": climate_ok,
        }
        self._latest = payload
        if self.store is not None:
            try:
                self.store.save_sensor(payload)
            except Exception as exc:
                print(f"[I2C] 保存传感器数据失败: {exc}")
        try:
            self.socketio.emit("sensor_update", payload)
        except Exception as exc:
            print(f"[I2C] 推送传感器数据失败: {exc}")

    # ── AHT30 ────────────────────────────────────────────────
    def _read_aht30(self, bus) -> tuple[float, float]:
        bus.i2c_rdwr(i2c_msg.write(self.aht_addr, [0xAC, 0x33, 0x00]))
        time.sleep(0.1)  # 测量约 80ms
        read = i2c_msg.read(self.aht_addr, 7)
        bus.i2c_rdwr(read)
        data = list(read)
        if _crc8_aht(bytes(data[:6])) != data[6]:
            raise ValueError("CRC 校验失败")
        raw_h = (data[1] << 12) | (data[2] << 4) | (data[3] >> 4)
        raw_t = ((data[3] & 0x0F) << 16) | (data[4] << 8) | data[5]
        humidity = round(raw_h / (1 << 20) * 100.0, 2)
        temperature = round(raw_t / (1 << 20) * 200.0 - 50.0, 2)
        return temperature, humidity

    # ── VL6180X ──────────────────────────────────────────────
    def _tof_read(self, bus, reg: int, n: int = 1) -> list:
        read = i2c_msg.read(self.tof_addr, n)
        bus.i2c_rdwr(
            i2c_msg.write(self.tof_addr, [(reg >> 8) & 0xFF, reg & 0xFF]),
            read,
        )
        return list(read)

    def _tof_write(self, bus, reg: int, value: int):
        bus.i2c_rdwr(
            i2c_msg.write(self.tof_addr, [(reg >> 8) & 0xFF, reg & 0xFF, value & 0xFF])
        )

    def _read_tof_distance(self, bus) -> float | None:
        """触发一次单次测距，返回有效距离（mm）；无目标/超量程返回 None。"""
        self._tof_write(bus, _REG_SYSRANGE_START, 0x01)
        time.sleep(0.03)  # 等待收敛（实测默认 ~49ms 上限，30ms 足够）
        distance = self._tof_read(bus, _REG_RANGE_VAL, 1)[0]
        status = self._tof_read(bus, _REG_RANGE_STATUS, 1)[0]
        self._tof_write(bus, _REG_INTERRUPT_CLEAR, 0x07)

        code = (status >> 3) & 0x0F
        if code != 0 or distance == 0:
            return None
        return float(distance)

    def _filtered_distance(self) -> float:
        """5 点中值滤波 + 死区：变化小于死区就保持上一次输出，避免数字乱跳。"""
        values = list(self._distance_window)
        median = statistics.median(values)
        if self._distance_out is None or abs(median - self._distance_out) >= self.deadband_mm:
            self._distance_out = median
        return round(self._distance_out, 1)

    # ── 状态 ─────────────────────────────────────────────────
    def _fail(self, message: str):
        self._running = False
        self._emit_status("error", message)
        print(f"[I2C] {message}")

    def _emit_status(self, state: str, message: str):
        self._status = {
            "state": state,
            "message": message,
            "source": "i2c",
            "aht30": {"bus": self.aht_bus, "addr": f"0x{self.aht_addr:02X}"},
            "tof": {"bus": self.tof_bus, "addr": f"0x{self.tof_addr:02X}", "chip": "VL6180X"},
            "interval": self.interval,
            "running": self._running,
        }
        try:
            self.socketio.emit("sensor_status", self._status)
        except Exception as exc:
            print(f"[I2C] 推送传感器状态失败: {exc}")


def probe_i2c_sensors(aht_bus: int = AHT30_BUS, tof_bus: int = TOF_BUS) -> dict:
    """探测两颗传感器是否在线（供启动时决定数据源、以及 /api/sensor/source 使用）。"""
    result = {
        "available": False,
        "aht30": False,
        "tof": False,
        "detail": "",
    }
    if SMBus is None:
        result["detail"] = "未安装 smbus2"
        return result
    try:
        with SMBus(aht_bus) as bus:
            bus.i2c_rdwr(i2c_msg.write(AHT30_ADDR, [0xAC, 0x33, 0x00]))
            time.sleep(0.1)
            read = i2c_msg.read(AHT30_ADDR, 7)
            bus.i2c_rdwr(read)
            data = list(read)
            result["aht30"] = _crc8_aht(bytes(data[:6])) == data[6]
    except Exception as exc:
        result["detail"] += f"AHT30(bus{aht_bus}) 探测失败: {exc}; "
    try:
        with SMBus(tof_bus) as bus:
            read = i2c_msg.read(TOF_ADDR, 1)
            bus.i2c_rdwr(i2c_msg.write(TOF_ADDR, [0x00, 0x00]), read)
            result["tof"] = list(read)[0] == 0xB4
    except Exception as exc:
        result["detail"] += f"TOF(bus{tof_bus}) 探测失败: {exc}; "
    result["available"] = result["aht30"] and result["tof"]
    if result["available"]:
        result["detail"] = "AHT30 + VL6180X 均在线"
    return result
