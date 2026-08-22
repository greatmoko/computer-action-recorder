# -*- coding: utf-8 -*-
"""验证新 exe：录制开始后窗口自动最小化、停止后恢复，且最小化期间点击可录制。"""
import ctypes
import ctypes.wintypes
import json
import os
import subprocess
import sys
import time

import pynput.keyboard
import pynput.mouse

user32 = ctypes.windll.user32
PROJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
EXE = os.path.join(PROJ, "dist", "MacroRecorder.exe")
REC_DIR = os.path.join(PROJ, "dist", "recordings")
TITLE = "MyHome 鼠标键盘宏录制器"

for f in os.listdir(REC_DIR):
    if f.endswith(".mhrec"):
        os.remove(os.path.join(REC_DIR, f))

subprocess.run(["taskkill", "/IM", "MacroRecorder.exe", "/F"], capture_output=True)
time.sleep(1)
proc = subprocess.Popen([EXE])
print("[1] 启动 exe...")
time.sleep(4)

hwnd = user32.FindWindowW(None, TITLE)
if not hwnd:
    print("[!] 未找到主窗口"); proc.terminate(); sys.exit(1)
print("[2] 找到窗口，初始最小化状态:", bool(user32.IsIconic(hwnd)))

kb = pynput.keyboard.Controller()
ms = pynput.mouse.Controller()

def tap_f8():
    kb.press(pynput.keyboard.Key.f8); time.sleep(0.06)
    kb.release(pynput.keyboard.Key.f8); time.sleep(0.5)

# 开始录制
tap_f8()
time.sleep(0.8)   # 等 300ms 延迟最小化生效
min_state = bool(user32.IsIconic(hwnd))
print("[3] F8 开始后 0.8s，窗口最小化状态:", min_state, "(期望 True)")

# 最小化期间注入一个点击（应被录制，因为最小化后没有窗口过滤）
sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
cx, cy = sw // 2, max(sh - 120, 100)
ms.position = (cx, cy); time.sleep(0.1)
ms.press(pynput.mouse.Button.left); time.sleep(0.08)
ms.release(pynput.mouse.Button.left)
time.sleep(0.4)
print("[4] 已注入点击 (%d,%d)" % (cx, cy))

# 停止录制
tap_f8()
time.sleep(0.8)
restored = not bool(user32.IsIconic(hwnd))
print("[5] F8 停止后 0.8s，窗口恢复状态:", restored, "(期望 True)")

# 检查文件
found = [f for f in os.listdir(REC_DIR) if f.endswith(".mhrec")]
if not found:
    print("[结果] FAIL: 没有生成录制文件"); proc.terminate(); sys.exit(1)
path = os.path.join(REC_DIR, found[0])
obj = json.loads(open(path, "rb").read())
evs = obj.get("events", [])
clicks = [e for e in evs if e.get("type") == "mouse_down"]
print("[结果] OK: %s，事件数=%d" % (found[0], len(evs)))
for e in evs:
    print("   ", e)
ok = (len(evs) >= 2 and len(clicks) == 1 and min_state and restored)
print("[判定] 最小化=%s 恢复=%s 点击已录=%s -> %s"
      % (min_state, restored, bool(clicks), "通过" if ok else "失败"))

user32.PostMessageW(hwnd, 0x0010, 0, 0)
time.sleep(1.0)
proc.terminate()
