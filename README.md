# Smart Camera

基于 Flask + Socket.IO ，前端可以实时查看 YOLO 识别画面、视频源状态、关键帧处理结果和传感器数据。

当前默认使用仓库内置的 [`YOLOModel/best.pt`](/E:/DOC2/PyCharm/smart_camera/YOLOModel/best.pt) 做识别，默认输入源是本地摄像头 `0`。接 RTSP、文件流或其它摄像头编号，可以直接在页面里切换。

> **接手项目请先读 [HANDOVER.md](HANDOVER.md)**：里面有当前部署现状、开机自启配置、
> 踩坑记录、排障速查表和交接清单。开发流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 功能

- Web 页面展示 YOLO 识别后的带框画面
- 支持本地摄像头、RTSP 和本地视频文件切换
- 关键帧抽取与本地保存
- 关键帧自动清理和手动清理
- 传感器数据面板与趋势图
- 离线语音识别（vosk）与语音指令「打开/关闭摄像头」
- systemd 开机自启，断电重启后自动恢复
- WebSocket 实时推送
- 预留 YOLO 分类、分割等后续扩展入口

## 项目结构

```text
smart_camera/
├─ app.py
├─ run.sh                   # 启动脚本：自动使用 .venv 里的解释器
├─ HANDOVER.md              # 交接文档：部署现状 / 踩坑记录 / 排障清单
├─ CONTRIBUTING.md          # 协作流程：分支模型、提交、树莓派同步
├─ diagnose_env.py          # 运行环境自检（定位 Illegal instruction 之类崩溃）
├─ requirements.txt         # PC：含 ultralytics + torch
├─ requirements-pi.txt      # 树莓派：不含 torch，走 OpenCV DNN + vosk
├─ README.md
├─ modules/
│  ├─ camera_stream.py
│  ├─ data_store.py
│  ├─ frame_processor.py
│  ├─ i2c_sensors.py        # 板载 AHT30 + TOF050C(VL6180X) 驱动
│  ├─ sensor_server.py
│  ├─ speech_recognizer.py  # 离线语音识别（vosk + arecord）
│  ├─ voice_commands.py     # 语音指令匹配（打开/关闭摄像头）
│  └─ yolo_processor.py
├─ scripts/
│  └─ download_vosk_model.sh  # 下载 vosk 中文模型（模型不进仓库）
├─ deploy/
│  ├─ smart-camera.service    # systemd 开机自启服务
│  ├─ enable-i2c-sensors.sh   # 打开 i2c_arm + i2c-gpio（板载传感器用）
│  ├─ install-wifi-hotspot.sh # 安装演示用 WiFi 热点（开机自启）
│  └─ wifi-hotspot/
│     ├─ hotspot.sh           # 热点 up/down/status 脚本
│     └─ smartcamera-hotspot.service
├─ templates/
│  └─ index.html
├─ YOLOModel/
│  ├─ best.pt               # torch 后端权重
│  ├─ best.onnx             # OpenCV DNN 后端权重
│  └─ classes.json          # 类别名
├─ vosk-model-small-cn-0.22/  # 语音模型（约 66MB，gitignore，需自己下载）
└─ AviToFrame/
   ├─ tmp.avi
   ├─ main.py
   └─ README.md
```

## 环境要求

- Python 3.9+（当前已在 Windows + Python 3.14、树莓派 4B + Python 3.13 上验证）
- Windows 下建议直接使用本地摄像头编号 `0~3` 或 RTSP 方式接入
- 没有独立显卡也能跑，`torch` 会自动使用 CPU 推理；树莓派等 ARM 设备用 `dnn` 后端
- 树莓派部署见下面的「树莓派 4B（2GB）部署」一节

## 安装依赖

在项目根目录执行：

```bash
python -m pip install -r requirements.txt
```

当前验证通过的依赖组合（Windows + Python 3.14 64 位，CPU 推理）：

- `flask 3.1.3`
- `flask-socketio 5.7.0` + `flask-cors 6.0.5`
- `numpy 2.5.4`
- `opencv-python 4.14.0.94`
- `ultralytics 8.4.193`
- `torch 2.15.0+cpu` + `torchvision 0.29.2`

关于版本选择：

- 不要再把 `numpy` 固定成 `numpy<2`。`numpy 1.x` 没有 Python 3.13+ 的预编译轮子，
  在 Python 3.14 上会退化成源码编译并直接失败；同时 `torch` / `ultralytics` 现在都已支持 `numpy 2.x`。
- `opencv-python` 需要 `>=4.12`，更早的版本不提供对应新解释器的轮子。
- `numpy` 和 `torch` 必须安装互相兼容的版本，否则推理时会报
  `RuntimeError: Numpy is not available`。如果遇到这个报错，先卸载两者再按
  `requirements.txt` 重装，而不是只降级 `numpy`。
- `eventlet` 不是必需项，当前项目使用的是 `threading` 模式。

## 本地运行

确认依赖装好之后，在项目根目录启动：

```bash
python app.py
```

启动后访问：

```text
http://127.0.0.1:5000
```

默认行为：

- 自动优先读取本地摄像头 `0`
- 自动启动视频采集
- 自动启动 YOLO 推理
- 自动启动关键帧处理
- 页面会直接显示 YOLO 识别后的带框画面
- 页面顶部会显示当前视频源和 YOLO 状态
- 页面支持调整关键帧本地保留数量，并可手动触发清理

## 视频源配置

默认视频源由环境变量 `SMART_CAMERA_SOURCE` 控制，也可以在页面里切换。

可用输入包括：

- 本地摄像头编号，例如 `0`
- RTSP 地址，例如 `rtsp://localhost:8554/webcam`
- 其他 RTSP 地址，例如 `rtsp://192.168.1.10/stream`
- 本地视频文件路径，例如 `D:\video\test.avi`

示例：

```powershell
$env:SMART_CAMERA_SOURCE="0"
python app.py
```

页面上的视频源面板支持：

- 查看当前请求源、活动源和打开后端
- 预留 `0~3` 本地摄像头切换
- 输入自定义 RTSP 或本地文件路径

## RTSP 推流示例

先启动本地 MediaMTX，再用 `ffmpeg` 把摄像头推到默认地址：

```bash
ffmpeg -f dshow -rtsp_transport tcp -i video="icspring camera" -vcodec libx264 -preset ultrafast -tune zerolatency -pix_fmt yuv420p -g 30 -bf 0 -f rtsp rtsp://localhost:8554/webcam
```

把 `video="icspring camera"` 改成实际设备。如果仍然看到 H.264 解码报错，优先检查推流端是否稳定输出了关键帧，以及 MediaMTX 是否收到了完整的 TCP 连接。

## YOLO 说明

当前 YOLO 识别流程是：

1. 摄像头采集线程持续输出最新帧
2. `YoloProcessor` 从队列中读取帧
3. 按所选后端推理（`best.pt` 走 torch，`best.onnx` 走 OpenCV DNN）
4. 前端展示带框结果图和检测列表

### 两种推理后端

| 后端 | 依赖 | 适用场景 |
| --- | --- | --- |
| `torch` | `ultralytics` + `torch` | PC / 有正常 torch 轮子的平台，精度和功能最全 |
| `dnn` | 只要 `opencv-python` | 树莓派等 ARM 设备，不需要 torch，内存占用小 |
| `off` | 无 | 只做采集 / 关键帧 / 网页，不跑识别 |

后端由环境变量 `SMART_CAMERA_YOLO_BACKEND` 控制，默认 `auto`：
ARM 设备（`aarch64`）自动选 `dnn`，其余平台自动选 `torch`。

```bash
SMART_CAMERA_YOLO_BACKEND=dnn python app.py   # 强制用 OpenCV DNN
SMART_CAMERA_YOLO_BACKEND=off python app.py   # 完全不跑识别
```

`YOLOModel/best.onnx` 是 `best.pt` 的等价格权重（`imgsz=640`），类别名放在
`YOLOModel/classes.json`。两份权重保持一致，切换后端时检测结果基本一致。

### 输入尺寸与速度（树莓派实测）

ONNX 模型的输入尺寸在导出时就固定了，运行时不能改；但可以从 `best.pt` 按不同
尺寸导出多份权重，用 `SMART_CAMERA_YOLO_ONNX` 选择（`SMART_CAMERA_YOLO_IMGSZ`
会自动探测为模型真实输入）：

| 权重 | 输入 | 树莓派 4B 前向耗时 (cv2.dnn, 4 线程) | 实测检测速率 |
| --- | --- | --- | --- |
| `best.onnx` | 640 | ~2.0 s | ~0.6 fps |
| `best_416.onnx`（自行导出） | 416 | ~0.8 s | ~1.2 fps |
| `best_320.onnx` | 320 | **~0.4 s** | **~2.1 fps** |

`deploy/smart-camera.service` 里已经给树莓派设了 320 模型（`best_320.onnx`）。
想换回来改 service 里的环境变量即可。重新导出的方法：

```python
from ultralytics import YOLO
YOLO("YOLOModel/best.pt").export(format="onnx", imgsz=320, opset=12, simplify=True)
# 注意：导出会写成同名的 best.onnx，先复制一份改个名字再导
```

> `onnxruntime` 在树莓派上实测并不比 `cv2.dnn` 快（640 输入 2.5s vs 2.1s），所以不需要换后端。

页面里会显示：

- YOLO 当前状态
- 模型路径
- 输入源
- 当前任务类型

如果模型加载失败，页面会显示状态提示，前端仍然会回退显示原始画面，方便排查摄像头链路。

## 树莓派 4B（2GB）部署

### 1. 系统要求

- 必须是 **64 位系统**：`uname -m` 输出 `aarch64`
  （32 位 `armv7l` 上很多轮子不完整，YOLO 相关依赖基本装不上）
- 建议开启 swap 或 zram，避免 2GB 内存被推理峰值打满：
  `sudo apt install -y zram-tools`（或扩大 `/etc/dphys-swapfile` 里的 `CONF_SWAPSIZE`）

### 2. 安装依赖（不装 torch）

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-pi.txt
```

如果 pip 编译 OpenCV 太慢或失败，直接用系统包更省事：

```bash
sudo apt install -y python3-opencv python3-numpy
```

### 3. 启动

**推荐用 `./run.sh`**：它总是用项目内 `.venv` 的解释器启动，不依赖你有没有 `source .venv/bin/activate`。

```bash
./run.sh
```

也可以手动指定解释器（效果相同）：

```bash
.venv/bin/python app.py
```

如果你习惯先激活再启动：

```bash
source .venv/bin/activate
python app.py
```

⚠️ 树莓派系统自带的 `/usr/bin/python` 里**没有装依赖**（依赖只在 `.venv` 里）。
在没激活 venv 的 shell 里直接 `python app.py` 会看到 `[启动失败] 缺少 Python 依赖: flask`，
提示里会指出 `.venv` 的位置和可用命令。

两个默认行为已经适配好：

- `SMART_CAMERA_YOLO_BACKEND=auto` 在 `aarch64` 上自动选 `dnn`，不会碰 torch
- 传感器端口 `333` 绑不上时自动回退到 `1333`，并在日志里提示

后台常驻：

```bash
setsid nohup ./run.sh > run.log 2>&1 < /dev/null &
```

2GB 机型如果想再省 CPU，可以把推理改成隔帧（`imgsz` 保持 640，因为 ONNX 是固定输入）：

```bash
SMART_CAMERA_YOLO_INTERVAL=2 ./run.sh
```

### 4. 传感器端口权限

`333` 是 1024 以下的特权端口，普通用户绑定会被拒绝。现在的行为是**自动回退到 1333**，
所以你只需要把单片机推送的目标端口改成 `1333` 即可。其它几种做法：

1. 想让程序继续监听 `333`：只给 Python 授权绑定低位端口（不用整体提权）：
   ```bash
   sudo setcap 'cap_net_bind_service=+ep' $(readlink -f $(which python))
   ```
2. 换一个自定义端口：`SENSOR_PORT=2333 SENSOR_PORT_FALLBACK=2333 python app.py`
3. `sudo python app.py`（不推荐，整个程序都变成 root）

绑定失败时传感器线程只会打印提示并退出，摄像头 / YOLO / 网页不受影响。

### 5. 出现 `Illegal instruction`

这是 C 扩展（numpy / OpenCV / torch）用到了当前 CPU 不支持的指令，Python 捕获不到。
先跑自检定位是哪一个库：

```bash
python diagnose_env.py
```

常见结论：

- 只有 `torch` 相关检查崩溃 → 用 `SMART_CAMERA_YOLO_BACKEND=dnn`，或直接
  `pip uninstall -y ultralytics torch torchvision`
- numpy / OpenCV 也崩溃 → 改用系统包：`sudo apt install -y python3-opencv python3-numpy`
- 全部正常但仍有问题 → 看 `/api/system/status` 接口返回的模块状态

### 6. 运行状态自查

```bash
curl -s http://127.0.0.1:5000/api/system/status | python -m json.tool
```

会返回 Python 版本、CPU 架构、YOLO 后端、传感器绑定状态和摄像头状态。

## 板载 I2C 传感器（AHT30 + TOF050C）

树莓派可以直接读板载传感器，不再依赖单片机通过 UDP 转发。两种数据源二选一，
默认 `auto`：板载传感器都在线就用 I2C，否则退回 UDP。

| 传感器 | 接口 | 引脚 | 地址 | 说明 |
| --- | --- | --- | --- | --- |
| **AHT30** | 硬件 I2C-1 | GPIO2 (SDA) / GPIO3 (SCL) | `0x38` | 温湿度，带 CRC8 校验 |
| **TOF050C** | 软件 I2C-3 | GPIO23 (SDA) / GPIO24 (SCL) | `0x29` | 激光测距，**芯片是 VL6180X**（`MODEL_ID=0xB4`） |

> ⚠️ TOF050C 用的**不是** VL53L0X，寄存器协议完全不同：触发测距写 `0x0018=0x01`，
> 距离读 `0x0062`（1mm 步长），状态在 `0x004D` 的 bit[6:3]。VL6180X 是**短距**芯片
> （有效量程约 5~200mm），远距离型号要换 TOF200C/TOF400C（VL53L1X）。

### 启用

```bash
./deploy/enable-i2c-sensors.sh   # 打开 i2c_arm + 追加 i2c-gpio(bus=3, GPIO23/24)
sudo reboot
```

重启后验证：

```bash
i2cdetect -y 1     # 0x38 → AHT30
i2cdetect -y 3     # 0x29 → TOF050C
curl -s http://127.0.0.1:5000/api/sensor/source | python3 -m json.tool
```

### 数据格式

`/api/sensor/latest` 和 `sensor_update` 事件在原有三个字段基础上多了三个：

```json
{
  "timestamp": "2026-12-14T18:10:56.508380",
  "source": "i2c",
  "distance": 63.0,
  "distance_ok": true,
  "humidity": 47.1,
  "temperature": 19.51,
  "climate_ok": true
}
```

- `distance_ok`：最近 1.5 秒内是否有有效测距（无目标/超量程时为 `false`，此时保留上次滤波值）
- `climate_ok`：本轮温湿度是否读取成功（失败时沿用上一次的值，避免前端拿到 `null`）

### 数据处理

- AHT30 每帧做 CRC8 校验，失败丢弃
- VL6180X 量程状态非 0 或距离为 0（无目标/超量程）视为无效样本
- 距离做 **5 点中值 + 3mm 死区** 滤波，仪表盘数字不会乱跳
- I2C 从机 NAK（`OSError: [Errno 5]`）在 AHT30 测量期和软件 I2C 时序抖动时都会出现，
  按瞬时错误重试（默认 3 次）；连续 10 轮失败才停掉读取线程

### 数据源切换

```bash
# 环境变量（重启生效）
SMART_CAMERA_SENSOR_SOURCE=auto|i2c|udp

# 运行时切换
curl -X POST http://127.0.0.1:5000/api/sensor/source \
     -H 'Content-Type: application/json' -d '{"source": "udp"}'
```

### 实测数据（树莓派 4B）

```
温度 19.49~19.53 °C   湿度 47.06~47.12 %RH   距离 63.0 mm（滤波后）
I2C 采样 1Hz，连续运行 0 次失败；sensor_log 正常落库
```

## 关键帧清理

关键帧默认保存在 `AviToFrame/frames_local/`，并且只保留最新的一定数量。

- 默认保留数量：`50`
- 可通过页面上的“关键帧本地存储”面板调整
- 也可以通过环境变量 `FRAME_STORAGE_LIMIT` 在启动时修改默认保留值
- 可以在页面里直接点“立即清理”

## 关键帧处理

项目把 `AviToFrame` 里的快速抽帧思路接入到了主程序中，核心逻辑是：

1. 先把帧缩小到较低分辨率
2. 再转成灰度图
3. 用相邻帧的 `absdiff` 计算平均差异
4. 当差异超过阈值时保存并推送为关键帧

默认参数：

- 比较分辨率：`320 x 180`
- 差异阈值：`4.0`（可用 `SMART_CAMERA_DIFF_THRESHOLD` 覆盖）
- JPEG 质量：`80`
- 保存目录：`AviToFrame/frames_local/`

注意：摄像头刚启动的几秒内自动曝光/白平衡还在收敛，画面变化很大，会一次性写较多关键帧
（实测树莓派 4B 上启动瞬间 10 秒内可达 60+ 张，稳态只有约 3 张）。如果设备噪声大、
光线抖得厉害，可以把 `SMART_CAMERA_DIFF_THRESHOLD` 调到 `8~12` 以减少写盘。

## 环境变量一览

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `SMART_CAMERA_SOURCE` | `0` | 视频源：摄像头编号、RTSP 地址或本地视频文件 |
| `SMART_CAMERA_PORT` | `5000` | Web 服务端口 |
| `SMART_CAMERA_DEBUG` | `1` | 是否开启 Flask debug（`0` 关闭） |
| `SMART_CAMERA_YOLO_BACKEND` | `auto` | `auto` / `torch` / `dnn` / `off`；ARM 设备自动选 `dnn` |
| `SMART_CAMERA_YOLO_ONNX` | `YOLOModel/best.onnx` | DNN 后端使用的 ONNX 权重路径（如 `best_320.onnx`） |
| `SMART_CAMERA_YOLO_IMGSZ` | `640` | 推理分辨率；DNN 后端会按 ONNX 固定输入自动纠正 |
| `SMART_CAMERA_YOLO_INTERVAL` | `1` | 每 N 帧推理一次，低算力设备可设 `2~3` |
| `SENSOR_PORT` | `333` | 传感器 UDP 监听端口 |
| `SENSOR_PORT_FALLBACK` | `1333` | Linux 上 `SENSOR_PORT` 需要特权时自动回退到的端口 |
| `SMART_CAMERA_SENSOR_SOURCE` | `auto` | 传感器数据源：`auto`（板载 I2C 优先）/ `i2c` / `udp` |
| `SMART_CAMERA_I2C_INTERVAL` | `1.0` | I2C 采样周期（秒） |
| `SMART_CAMERA_I2C_AHT_BUS` | `1` | AHT30 所在 I2C 总线号 |
| `SMART_CAMERA_I2C_TOF_BUS` | `3` | TOF050C 所在 I2C 总线号（i2c-gpio） |
| `SMART_CAMERA_I2C_FILTER_WINDOW` | `5` | 距离中值滤波窗口 |
| `SMART_CAMERA_I2C_DEADBAND_MM` | `3` | 距离死区（变化小于此值不更新） |
| `FRAME_STORAGE_LIMIT` | `50` | 关键帧本地保留数量 |
| `SMART_CAMERA_DIFF_THRESHOLD` | `4.0` | 关键帧判定阈值，越大越省盘 |
| `SMART_CAMERA_SPEECH` | `auto` | 语音识别开关：`auto`（模型+设备都在就开）/ `1` / `0` |
| `SMART_CAMERA_SPEECH_MODEL` | `vosk-model-small-cn-0.22` | vosk 模型目录 |
| `SMART_CAMERA_SPEECH_DEVICE` | 自动 | ALSA 录音设备，如 `plughw:4,0`；留空自动选外接麦克风 |
| `SMART_CAMERA_SPEECH_MIN_DBFS` | `-50` | 电平门限，低于此值不产出识别结果（防环境噪声被解成乱码） |
| `SMART_CAMERA_SPEECH_MAX_WORDS` | `5` | 识别文本最多保留几个词 |
| `SMART_CAMERA_SPEECH_MAX_CHARS` | `10` | 识别文本最多保留几个字符（含词间空格） |

## 语音识别（vosk，离线）

不需要联网，全部在本机算。流程：

1. `arecord` 从 USB 麦克风读 16kHz / 16bit / 单声道裸 PCM
2. vosk `KaldiRecognizer` 做流式识别
3. 中间结果通过 `speech_partial` 实时推送，一句话结束时通过 `speech_result` 推送并写入数据库

### 安装

```bash
# 1) Python 依赖（requirements-pi.txt 里已包含 vosk）
pip install -r requirements-pi.txt

# 2) 录音工具（树莓派一般自带，没有就装）
sudo apt install -y alsa-utils

# 3) 下载中文 small 模型（约 42MB，解压后 66MB）
./scripts/download_vosk_model.sh
```

模型太大不进仓库（`.gitignore` 已排除 `vosk-model-*/`）。如果目标机器下载慢，
可以在一台快的机器上跑 `./scripts/download_vosk_model.sh`，再把整个
`vosk-model-small-cn-0.22/` 目录拷过去：

```bash
scp -r vosk-model-small-cn-0.22 admin@<pi>:~/smart_camera/
```

### 麦克风

程序会自动跳过“摄像头 / HDMI / 板载声卡”的录音节点，选第一个外接 USB 麦克风
（实测树莓派上是 `plughw:4,0`）。可以用下面的命令确认实际设备：

```bash
arecord -l                                       # 列出录音设备
curl -s http://127.0.0.1:5000/api/speech/status  # 看程序选中的设备
```

电平偏低时（`arecord` 录出来的 RMS 比环境噪声高不了多少），说话离麦克风近一点，
或者用 `SMART_CAMERA_SPEECH_DEVICE` 显式指定设备。

### 电平门限（避免噪声被识别成乱码）

麦克风灵敏度不够时，vosk 会把环境噪声“强行”解码成随机汉字（实测出现过
「而是」「口号」「呃 地方」这类输出）。所以识别层加了**电平门限**：
每个音频片段先算峰值，低于 `SMART_CAMERA_SPEECH_MIN_DBFS`（默认 `-50` dBFS）
就丢弃这次结果，不进数据库也不推给前端。

- 噪声误识别太多 → 调高（如 `-40`）
- 小声说话经常漏掉 → 调低（如 `-60`）

被丢弃的结果会在日志里留一行，方便判断门限是否合适：

```
[Speech] 忽略低电平结果 (-61 dBFS < -50): 而是
```

### 识别文本长度上限

vosk 会一直把一句话累积到停顿才结束，长时间有人说话时会吐出一大串文本（噪声被
强行解码时更是如此）。现在识别文本统一裁剪到**最多 5 个词、且不超过 10 个字符**，
先到先算：

- 按空格分词裁剪，不会把一个词切成两半（只有第一个词本身超长时才按字符截断）
- 裁剪发生在推送 / 存库 / 语音指令匹配**之前**，三处拿到的是同一份短文本
- 语音指令只有 4~5 个字（`打开 摄像头` 才 2 个词 5 个字），不受影响

可调环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `SMART_CAMERA_SPEECH_MAX_WORDS` | `5` | 最多保留几个词（空格分隔） |
| `SMART_CAMERA_SPEECH_MAX_CHARS` | `10` | 最多保留几个字符（含词间空格） |

`/api/speech/status` 和 `speech_status` 事件里也会带上当前生效的 `max_words` / `max_chars`。

### 资源占用（树莓派 4B）

实测 small 模型解码实时率约 **1.0x**（5.85 秒音频耗时 5.60 秒），
和 YOLO 同时跑时进程约 **276% CPU / 318MB 内存**，装散热片后温度约 **52°C**。
2GB 内存够用，但 CPU 会比较满；不需要语音时可以：

```bash
SMART_CAMERA_SPEECH=0 ./run.sh      # 完全不加载语音
# 或运行中调用接口临时关掉
curl -X POST http://127.0.0.1:5000/api/speech/stop
```

### 实测效果

用中文 TTS 生成「你好，智能摄像头已经启动。请打开灯光。」送进识别链路：

```
识别结果: 你好 智能 摄像头 已经 启动 请 打开 灯光
```

vosk 输出不带标点、词间带空格，属正常现象。

## 语音指令

识别出来的整句话会先过一层指令匹配（`modules/voice_commands.py`），命中就执行动作，
没命中才当普通识别结果处理。

| 指令 | 触发短语（归一化后） | 动作 |
| --- | --- | --- |
| 打开摄像头 | `打开摄像头` `开启摄像头` `启动摄像头` `打开相机` `开摄像头` `摄像头打开` | 启动采集链路（摄像头 + YOLO + 关键帧） |
| 关闭摄像头 | `关闭摄像头` `关掉摄像头` `停止摄像头` `关闭相机` `关摄像头` `摄像头关闭` | 停止采集链路并释放摄像头 |

### 匹配为什么做得这么保守

vosk 输出是「打开 摄像头」这种带空格的词串，所以先去掉空格和标点再比对。
短语必须出现在**句首、句尾或整句**，且多出来的字不超过 **2 个**：

- 「打开 摄像头」「打开摄像头吧」「请打开摄像头」→ 命中
- 「我待会儿去关掉那个摄像头再试试看」「把摄像头打开一点角度吧」→ **不命中**

这样能避免背景人声里顺口提到「摄像头」就误关/误开设备。

### 加新指令

1. 在 `modules/voice_commands.py` 的 `COMMANDS` 里加一条（id、描述、短语）
2. 在 `app.py` 的 `voice_router` 注册对应动作函数：

```python
voice_router = VoiceCommandRouter(socketio, {
    "camera_on": start_camera_pipeline,
    "camera_off": stop_camera_pipeline,
    # "take_photo": take_photo,
})
```

### 接口与前端

- `GET /api/voice/commands`：当前支持的指令 + 最近一次执行结果
- `POST /api/voice/command`：用文本模拟指令，**不用开口就能测整条链路**
  ```bash
  curl -X POST http://127.0.0.1:5000/api/voice/command \
       -H 'Content-Type: application/json' -d '{"text": "打开 摄像头"}'
  ```
- WebSocket：`voice_command` 推送执行结果（含成功/失败与错误信息）
- 前端「语音识别」卡片最后一行显示最近一次指令结果，失败时同时写进告警日志

## 后台运行

`nohup`、`setsid`、systemd 这类方式启动时 stdin 不是终端，flask-socketio 默认会拒绝
用 Werkzeug 开发服务器运行。本项目已在 `app.py` 里传了 `allow_unsafe_werkzeug=True`，
所以可以直接后台跑：

```bash
setsid nohup python app.py > run.log 2>&1 < /dev/null &
```

## 开机自启（systemd）

树莓派上部署成系统服务，断电重启后自动拉起。service 文件已放在
`deploy/smart-camera.service`。

### 安装

```bash
sudo install -m 644 deploy/smart-camera.service /etc/systemd/system/smart-camera.service
sudo systemctl daemon-reload
sudo systemctl enable smart-camera.service   # 开机自启
sudo systemctl start smart-camera.service    # 立刻启动一次
```

### 常用命令

```bash
systemctl status smart-camera.service        # 运行状态 + 进程树
sudo systemctl restart smart-camera.service  # 改完代码后重启
sudo systemctl stop smart-camera.service     # 停止
sudo systemctl disable smart-camera.service  # 取消开机自启
journalctl -u smart-camera.service -b -f     # 实时看日志（-b 只看本次开机）
```

### 这个 unit 做了哪些处理

- `ExecStartPre`：开机时 USB 枚举可能比 systemd 慢，先等 `/dev/video0` 和声卡出现
  （最多 30 秒），避免摄像头/麦克风还没就绪就启动
- `ExecStart=/home/admin/smart_camera/run.sh`：自动使用 `.venv` 解释器
- `Restart=always` + `RestartSec=5`：进程异常退出后自动拉起
- `KillMode=mixed` + `TimeoutStopSec=20`：停止时先 SIGTERM，让 `arecord` 子进程
  和摄像头句柄正常释放，避免设备被占住
- 输出同时进 journal 和项目里的 `run.log`

### 注意事项

- **服务运行时不要再手动 `./run.sh`**：摄像头和 5000 端口都是独占的，
  手动实例会因为端口占用直接退出（会打印明确提示）
- 需要手动调试时先 `sudo systemctl stop smart-camera.service`，调完再 `start`
- 实测（树莓派 4B）：重启后 **9 秒**服务起来，首页 200、摄像头/YOLO/语音/传感器
  全部正常，`NRestarts=0`、日志无 Traceback

## WiFi 热点（演示用，开机自启）

树莓派自己广播一个 WiFi，手机/笔记本连上就能打开后台页面。
采用 **AP+STA 并发**：`wlan0` 继续连接上级 WiFi（上网 / SSH 不受影响），
另建虚拟接口 `uap0` 做热点。

| 项目 | 值（默认，可在 `/etc/default/smartcamera-hotspot` 里改） |
| --- | --- |
| SSID | `SmartCamera` |
| 密码 | `12345678`（WPA2） |
| 热点网关 | `10.10.0.1` |
| DHCP 范围 | `10.10.0.10 ~ 10.10.0.100` |
| 后台地址 | `http://10.10.0.1:5000` |
| 主机名地址 | `http://smartcamera.local:5000`（dnsmasq 做了本地解析） |

### 安装

```bash
sudo ./deploy/install-wifi-hotspot.sh
```

脚本会：装 `hostapd` → 把 `deploy/wifi-hotspot/hotspot.sh` 装到
`/usr/local/sbin/smartcamera-hotspot` → 写 `/etc/default/smartcamera-hotspot`
→ 让 NetworkManager 不管理 `uap0` → 启用并启动 `smartcamera-hotspot.service`。

### 常用命令

```bash
systemctl status smartcamera-hotspot.service        # 热点服务状态
sudo systemctl restart smartcamera-hotspot.service  # 改完 SSID/密码/信道后重启
sudo systemctl stop smartcamera-hotspot.service     # 关热点（wlan0 的联网不受影响）
sudo systemctl disable smartcamera-hotspot.service  # 取消开机自启
/usr/local/sbin/smartcamera-hotspot status          # AP 接口 / 地址 / 进程 / 上级连接
```

### 工作原理

- 开机时 `smartcamera-hotspot.service` 启动 → 等 `wlan0` 拿到信道（最多 20 秒）
- 热点信道必须和 `wlan0` 当前信道一致（单射频不能跨信道）：脚本会动态读取，
  读不到时默认信道 6
- 用 `hostapd` 在 `uap0` 上起 AP（WPA2-PSK），用 `dnsmasq` 提供 DHCP + DNS
  （并把 `smartcamera.local` 解析到 `10.10.0.1`）
- nftables 做转发和 NAT，客户端也能顺带上网
- 配置由脚本生成在 `/etc/smartcamera-hotspot/`（每次 `up` 覆盖）

### 排查

```bash
iw dev uap0 info                 # AP 是否在广播（应看到 ssid SmartCamera、type AP）
cat /etc/smartcamera-hotspot/hostapd.conf
sudo tail /var/log/smartcamera-hotspot.log
pgrep -af 'hostapd|dnsmasq'
```

> ⚠️ 这台系统只装了 `dnsmasq-base`，**没有 `/etc/dnsmasq.d/` 目录**。
> 生成配置时统一放在自建的 `/etc/smartcamera-hotspot/` 下，不要写回 `/etc/dnsmasq.d`。
>
> ⚠️ 不要给热点单元设成无限重启（`StartLimitIntervalSec=0` + `Restart=on-failure`）：
> 配置写失败时它会每 5 秒重启一次，把 `uap0` 反复建/删，最终连 `wlan0` 的 STA 连接一起拖断，
> SSH 就失联了。现在限制为 5 分钟内最多 5 次。

## 后端接口

### 页面

- `GET /`：主页

### 传感器

- `GET /api/sensor/latest`：最新一条（I2C 源会带 `source` / `distance_ok` / `climate_ok`）
- `GET /api/sensor/history?n=50`
- `GET /api/sensor/source`：当前数据源、硬件探测结果、各源状态
- `POST /api/sensor/source`：运行时切换 `{"source": "i2c"|"udp"|"auto"}`

### 摄像头控制

- `GET /api/camera/source`
- `POST /api/camera/source`
- `POST /api/camera/start`
- `POST /api/camera/stop`

### 关键帧存储

- `GET /api/frame/storage`
- `POST /api/frame/storage`
- `POST /api/frame/cleanup`

### 检测记录

- `GET /api/detections?n=20`

### 语音识别

- `GET /api/speech/status`：状态、模型目录、当前录音设备、可用设备列表
- `GET /api/speech/latest`：最近一条最终识别结果
- `GET /api/speech/history?n=20`：识别历史
- `POST /api/speech/start` / `POST /api/speech/stop`：运行时启停语音识别

### 语音指令

- `GET /api/voice/commands`：支持的指令列表 + 最近一次执行结果
- `POST /api/voice/command`：`{"text": "打开 摄像头"}`，用文本模拟一条指令

### 运行状态

- `GET /api/system/status`：Python 版本、CPU 架构、YOLO 后端、传感器绑定状态、摄像头状态、语音识别状态

## WebSocket 事件

- `sensor_update`：推送传感器数据（I2C 或 UDP，字段见「板载 I2C 传感器」一节）
- `sensor_source_update`：推送当前数据源（`{"active":"i2c"|"udp","reason","probe",...}`）
- `sensor_status`：推送 I2C 传感器状态（running / error 等）
- `camera_source_update`：推送视频源状态
- `yolo_status_update`：推送 YOLO 状态
- `frame_storage_update`：推送关键帧存储状态
- `frame_update`：推送关键帧处理结果
- `frame`：推送单帧快照
- `detection_result`：推送 YOLO 检测结果
- `speech_status`：推送语音识别状态（加载中 / 监听中 / 异常等）
- `speech_partial`：推送识别中间结果（说半句时的文本）
- `speech_result`：推送一句话的最终识别结果
- `voice_command`：推送语音指令执行结果（`{"command","description","ok","error"}`）

## 传感器输入格式

传感器数据有两个来源，由 `SMART_CAMERA_SENSOR_SOURCE` 决定（默认 `auto`，板载优先）：

1. **板载 I2C**（推荐）：AHT30 温湿度 + TOF050C 测距，见「板载 I2C 传感器」一节
2. **单片机 UDP**（旧方案）：单片机发 JSON 到本机 UDP 端口

UDP 方案默认地址 `0.0.0.0:333`，端口可用 `SENSOR_PORT` 覆盖
（Linux 上小于 1024 需要特权，绑不上会自动回退 `1333`）。

单片机通过 UDP 发送 JSON，后端只接收这三个字段：

```json
{"distance": 12.4, "humidity": 60.1, "temperature": 25.3}
```

说明：

- `distance`：距离，单位 `mm`
- `humidity`：湿度
- `temperature`：温度

其它字段会被忽略。

## 常见问题

### 1. 打开页面后没有画面

- **页面一直显示「暂无信号」但 YOLO 在运行**：之前有一个前端 bug ——
  `detection_result` 处理里「没检测到目标就 `return`」在 `showFrame()` 之前，
  画面里没有目标时带 `frame_b64` 的画面永远不显示。已修复：先显示画面再渲染检测列表，
  `frame_update` 也补上了 `frame_b64` 的显示。**刷新页面**即可看到实时画面
- 检查摄像头是否被其它程序占用
- 如果想连真摄像头，设置 `SMART_CAMERA_SOURCE=0`
- 如果是 RTSP，确认地址可以被 OpenCV 打开
- 查看页面上的 YOLO 状态和视频源状态

### 2. 切换摄像头失败

- Windows 下默认后端有时不稳定，项目已经自动尝试 `DirectShow` 和 `Media Foundation`
- 如果 `0~3` 都打不开，先确认设备驱动是否正常
- 也可以先切到 RTSP 或本地文件验证采集链路

### 3. 端口被占用

- Web 服务默认端口：`5000`，可用 `SMART_CAMERA_PORT` 覆盖
- 传感器监听端口：默认 `333`，可用 `SENSOR_PORT` 覆盖

Linux / 树莓派上 `333` 属于特权端口：绑不上会自动回退到 `1333`。
如果希望继续用 `333`，给 Python 授权即可（详见树莓派部署一节）：

```bash
sudo setcap 'cap_net_bind_service=+ep' $(readlink -f $(which python3))
```

### 4. YOLO 没有结果

- 确认 `YOLOModel/best.pt`（torch 后端）或 `YOLOModel/best.onnx`（DNN 后端）存在
- `torch` 后端确认已安装 `ultralytics`；`dnn` 后端只需要 `opencv-python`
- 确认 `numpy` / `opencv-python` / `torch` 是 README 里写的兼容组合
- 如果日志里出现 `RuntimeError: Numpy is not available`，说明 `numpy` 和 `torch` 的版本互相不匹配（常见于 numpy 2.x 配了只支持 numpy 1.x 的 torch），按 `requirements.txt` 重装这两个包即可
- 如果进程直接退出、日志最后一行是 `Illegal instruction`，见上面的“树莓派部署 → 出现 Illegal instruction”

### 5. 启动时报 `[启动失败] 缺少 Python 依赖: flask`

说明依赖没装到当前解释器里。启动时的提示已经会打印「当前解释器」和「是否在虚拟环境中」，
最省事的做法是直接用项目里的启动脚本：

```bash
./run.sh
```

树莓派上最常见的坑：依赖装在 `.venv` 里，但新开的 SSH 会话没有激活 venv，
于是 `python` 指向了没装依赖的 `/usr/bin/python`。三种正确启动方式：

```bash
source .venv/bin/activate && python app.py     # 先激活
.venv/bin/python app.py                        # 直接用 venv 的解释器
./run.sh                                       # 用项目脚本（推荐）
```

Windows / PC 上如果确实没装依赖，按提示执行：

```bash
python -m pip install -r requirements.txt
```

如果 PyCharm 里运行，检查 `Settings → Project → Python Interpreter` 是否指向同一个环境。

## TODO

- 把前端 CDN 依赖改成本地静态资源
- 增加检测结果统计卡片
- 增加模型切换菜单
- 把关键帧列表做成可视化历史页面
- 增加命令行参数，方便切换输入源和阈值
