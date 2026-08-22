# -*- coding: utf-8 -*-
"""实测：Alt+Tab 前后台切换，从注入到 GetForegroundWindow 真正变化的耗时波动。
用真实的目标窗口进程（跨进程输入队列），测量是否固定。"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk

import pynput.keyboard
import pynput.mouse

user32 = ctypes.windll.user32
kb = pynput.keyboard.Controller()
ms = pynput.mouse.Controller()

# --- 极简目标窗口（独立进程，模拟"另一个程序"）---
TARGET_TITLE = "TT_TEST_TARGET_937"
tgt = os.path.join(tempfile.gettempdir(), "tt_tgt.py")
with open(tgt, "w") as f:
    f.write(
        "import tkinter as tk\n"
        "r=tk.Tk(); r.geometry('300x150+800+100'); r.title('%s')\n"
        "r.after(60000, r.destroy)\n"
        "r.mainloop()\n" % TARGET_TITLE)
tproc = subprocess.Popen([sys.executable, tgt])
time.sleep(2.5)
tgt_hwnd = user32.FindWindowW(None, TARGET_TITLE)
if not tgt_hwnd:
    print("[!] 目标窗口未出现")
    tproc.terminate()
    sys.exit(1)
print("[0] 目标窗口 hwnd=%s（独立进程）" % tgt_hwnd)

# 我的当前窗口（宏窗口侧）
root = tk.Tk()
root.geometry("400x200+100+100")
root.title("MY_MACRO_HOME")
root.update()
main_hwnd = user32.GetAncestor(root.winfo_id(), 2)


def fg():
    return user32.GetForegroundWindow()


def warm_to_main():
    # 直接 SetForegroundWindow，比点击更可靠地把前台拿回宏窗口
    user32.SetForegroundWindow(main_hwnd)
    time.sleep(0.6)


def alt_tab():
    kb.press(pynput.keyboard.Key.alt_l)
    time.sleep(0.02)
    kb.press(pynput.keyboard.Key.tab)
    time.sleep(0.02)
    kb.release(pynput.keyboard.Key.tab)
    time.sleep(0.02)
    kb.release(pynput.keyboard.Key.alt_l)


def measure(target_hwnd, timeout=2.0):
    """注入一次 Alt+Tab，返回多久后前台变成 target（-1 若超时未变）。"""
    t0 = time.perf_counter()
    alt_tab()
    while time.perf_counter() - t0 < timeout:
        if fg() == target_hwnd:
            return (time.perf_counter() - t0) * 1000.0
        time.sleep(0.001)
    return -1.0


samples = []
for i in range(24):
    warm_to_main()
    dt_to_tgt = measure(tgt_hwnd)   # 切到目标
    samples.append(dt_to_tgt)
    print("  第%2d 次: 注入 Alt+Tab -> %.1f ms 前台才变成目标" % (i, dt_to_tgt))
    time.sleep(0.3)

root.destroy()
valid = [s for s in samples if s > 0]
print("\n===== 结论 =====")
if valid:
    print("  样本数=%d  最小=%.1fms  平均=%.1fms  最大=%.1fms  极差=%.1fms"
          % (len(valid), min(valid), sum(valid) / len(valid),
             max(valid), max(valid) - min(valid)))
    print("  -> 这个时间 %s（有系统负载/目标窗口响应波动，非固定值）"
          % ("不固定" if max(valid) - min(valid) > 30 else "基本固定"))
tproc.terminate()
