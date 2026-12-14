"""
Smart Camera Modules.

This package contains the core components of the smart camera system:
- CameraStream: Video capture and frame distribution
- YoloProcessor: Object detection using YOLO models (torch or OpenCV DNN backend)
- FastFrameProcessor: Keyframe extraction based on motion detection
- SensorServer: UDP server for receiving sensor data (MCU path)
- I2cSensorReader: On-board AHT30 (temp/humidity) + VL6180X (distance) via I2C
- SpeechRecognizer: Offline speech recognition (vosk + arecord)
- VoiceCommandRouter: Maps recognized text to actions such as camera on/off
- DataStore: Lightweight storage for sensor, detection and speech history
"""
from .camera_stream import CameraStream
from .yolo_processor import YoloProcessor
from .frame_processor import FastFrameProcessor
from .sensor_server import SensorServer
from .i2c_sensors import I2cSensorReader, probe_i2c_sensors
from .speech_recognizer import SpeechRecognizer
from .voice_commands import VoiceCommandRouter, describe_commands
from .data_store import DataStore

__all__ = [
    "CameraStream",
    "YoloProcessor",
    "FastFrameProcessor",
    "SensorServer",
    "I2cSensorReader",
    "probe_i2c_sensors",
    "SpeechRecognizer",
    "VoiceCommandRouter",
    "describe_commands",
    "DataStore",
]
