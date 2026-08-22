# -*- coding: utf-8 -*-
"""端到端验证新 exe：播放时窗口最小化、播放结束恢复（不抢前台）。"""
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

# 清空旧录制，写入一份约5秒的 F13 录制（无害按键）
for f in os.listdir(REC_DIR):
    if f.endswith(".mhrec"):
        os.remove(os.path.join(REC_DIR, f))
evs = []
for i in range(5):
    evs.append({"type": "key_down", "key": "f13", "vk": 124, "delay_ms": 500})
    evs.append({"type": "key_up", "key": "f13", "vk": 124, "delay_ms": 500})
data = {"app": "MyHome Macro Recorder", "format": 2,
        "screen_w": 2160, "screen_h": 1440, "events": evs}
rec_path = os.path.join(REC_DIR, "录制_测试.mhrec")
json.dump(data, open(rec_path, "w", encoding="utf-8"), ensure_ascii=False)
print("[0] 已写入测试录制 %d 事件（约5秒）" % len(evs))

subprocess.run(["taskkill", "/IM", "MacroRecorder.exe", "/F"], capture_output=True)
time.sleep(1)
proc = subprocess.Popen([EXE])
time.sleep(4)   # 等列表自动刷新

hwnd = user32.FindWindowW(None, TITLE)
if not hwnd:
    print("[!] 未找到主窗口"); proc.terminate(); sys.exit(1)

# 找到列表控件（左侧 507x448 的大子窗口）
children = []
@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
def cb(h, lp):
    children.append(h); return True
user32.EnumChildWindows(hwnd, cb, 0)
listbox = None
for h in children:
    r = ctypes.wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    if 400 <= w <= 600 and hh >= 400:
        listbox = (h, r)
        break
if not listbox:
    print("[!] 未找到列表控件"); proc.terminate(); sys.exit(1)
lbh, lbr = listbox
print("[1] 列表控件 hwnd=%s 区域=(%d,%d)-(%d,%d)" % (lbh, lbr.left, lbr.top, lbr.right, lbr.bottom))

ms = pynput.mouse.Controller()
kb = pynput.keyboard.Controller()

# 点击列表第一项（选中 + 自动加载）
fx, fy = lbr.left + 80, lbr.top + 12
ms.position = (fx, fy); time.sleep(0.1)
ms.press(pynput.mouse.Button.left); time.sleep(0.08)
ms.release(pynput.mouse.Button.left)
time.sleep(0.6)
print("[2] 已点击列表第一项 (%d,%d)" % (fx, fy))

# 按 F9 播放
kb.press(pynput.keyboard.Key.f9); time.sleep(0.06)
kb.release(pynput.keyboard.Key.f9)
print("[3] 已按 F9 播放")

# 观察 IsIconic：0.8s 后应最小化，7.5s 后应恢复（录制约5秒）
time.sleep(0.8)
minimized = bool(user32.IsIconic(hwnd))
print("[4] F9 后 0.8s：窗口最小化 =", minimized, "(期望 True)")
time.sleep(6.7)
restored = not bool(user32.IsIconic(hwnd))
print("[5] F9 后 7.5s：窗口已恢复 =", restored, "(期望 True)")

ok = minimized and restored
print("[判定]", "通过" if ok else "失败")
user32.PostMessageW(hwnd, 0x0010, 0, 0)
time.sleep(1); proc.terminate()
