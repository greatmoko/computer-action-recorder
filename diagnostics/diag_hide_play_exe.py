# -*- coding: utf-8 -*-
"""端到端验证新 exe：播放含 Alt+Tab 的真实录制时，窗口被彻底隐藏(withdraw)、
前台绝不切到宏窗口、播放结束后恢复可见。"""
import ctypes
import ctypes.wintypes
import json
import os
import shutil
import subprocess
import sys
import time

import pynput.keyboard
import pynput.mouse

user32 = ctypes.windll.user32
PROJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
EXE = os.path.join(PROJ, "dist", "MacroRecorder.exe")
REC_DIR = os.path.join(PROJ, "dist", "recordings")
USER_REC = r"C:\Users\MOKO\Desktop\recordings\录制_20260823_020331.mhrec"
TITLE = "MyHome 鼠标键盘宏录制器"

# 0) 清空并复制用户的真实录制（含 Alt+Tab）
os.makedirs(REC_DIR, exist_ok=True)
for f in os.listdir(REC_DIR):
    if f.endswith(".mhrec"):
        os.remove(os.path.join(REC_DIR, f))
if not os.path.exists(USER_REC):
    print("[!] 找不到用户录制:", USER_REC); sys.exit(1)
dst = os.path.join(REC_DIR, "录制_20260823_020331.mhrec")
shutil.copy(USER_REC, dst)
obj = json.loads(open(dst, "rb").read())
dur = sum(e.get("delay_ms", 0) for e in obj.get("events", [])) / 1000.0
n_alt = sum(1 for e in obj.get("events", [])
            if e.get("type") == "key_down" and e.get("key") == "tab")
print("[0] 已复制真实录制，事件=%d 总时长≈%.1fs（其中 Alt+Tab 切换 %d 次）"
      % (len(obj["events"]), dur, n_alt))

subprocess.run(["taskkill", "/IM", "MacroRecorder.exe", "/F"], capture_output=True)
time.sleep(1)
proc = subprocess.Popen([EXE])
time.sleep(4)

hwnd = user32.FindWindowW(None, TITLE)
if not hwnd:
    print("[!] 未找到主窗口"); proc.terminate(); sys.exit(1)

# 找列表控件
children = []
@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
def cb(h, lp):
    children.append(h); return True
user32.EnumChildWindows(hwnd, cb, 0)
lbh, lbr = None, None
for h in children:
    r = ctypes.wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    if 400 <= w <= 600 and hh >= 400:
        lbh, lbr = h, r; break
if not lbh:
    print("[!] 未找到列表控件"); proc.terminate(); sys.exit(1)

ms = pynput.mouse.Controller()
kb = pynput.keyboard.Controller()

# 点击列表第一项选中并加载
ms.position = (lbr.left + 80, lbr.top + 12); time.sleep(0.1)
ms.press(pynput.mouse.Button.left); time.sleep(0.08)
ms.release(pynput.mouse.Button.left)
time.sleep(0.6)
print("[1] 已选中列表项 (%d,%d)" % (lbr.left + 80, lbr.top + 12))

kb.press(pynput.keyboard.Key.f9); time.sleep(0.06)
kb.release(pynput.keyboard.Key.f9)
print("[2] 已按 F9 播放，开始轮询 (%.1fs)..." % (dur + 4))

# 轮询：可见性 / 最小化 / 前台
timeline = []
fg_hits = 0
t0 = time.time()
while time.time() - t0 < dur + 4:
    vis = bool(user32.IsWindowVisible(hwnd))
    ico = bool(user32.IsIconic(hwnd))
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        fg_hits += 1
    timeline.append((time.time() - t0, vis, ico))
    time.sleep(0.1)

def first(cond):
    for t, v, i in timeline:
        if cond(t, v, i):
            return t
    return None
hide_t = first(lambda t, v, i: not v)            # 首次不可见
restore_t = first(lambda t, v, i: v and hide_t and t > hide_t + 0.3)  # 之后恢复可见
hidden_window = [t for t, v, i in timeline if not v]
print("[3] 播放开始后 %.2fs 窗口首次不可见 (期望≈0.1)" % (hide_t or -1))
print("[4] %.2fs 处窗口恢复可见 (期望≈%.1f)" % (restore_t or -1, dur))
print("[5] 播放期间前台切到宏窗口次数 = %d (期望 0)" % fg_hits)

ok = (hide_t is not None and hide_t < 1.0
      and restore_t is not None and restore_t > dur - 0.5
      and fg_hits == 0)
print("[判定]", "通过" if ok else "失败")
user32.PostMessageW(hwnd, 0x0010, 0, 0)
time.sleep(1); proc.terminate()
