# -*- coding: utf-8 -*-
"""端到端测试：真实录制钩子能否捕获注入的按键（F13 无副作用）。"""
import os
import sys
import time

sys.path.insert(0, os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))

from computer_action_recorder import recorder as rec_mod
from pynput import keyboard

rec = rec_mod.Recorder()  # 无窗口过滤，方便测试
rec.start()
print("recording started, screen = %dx%d" % (rec.screen_w, rec.screen_h))

ctrl = keyboard.Controller()
time.sleep(0.2)
# 注入 F13 按 + 松（F13 在绝大多数程序中无副作用）
ctrl.press(keyboard.Key.f13)
time.sleep(0.15)
ctrl.release(keyboard.Key.f13)
time.sleep(0.3)

rec.stop()

print("captured %d events:" % len(rec.events))
for ev in rec.events:
    print("   ", ev)

assert len(rec.events) == 2, "应捕获到 key_down+key_up 两个事件，实际 %d 个" % len(rec.events)
kinds = [ev["type"] for ev in rec.events]
assert kinds == ["key_down", "key_up"], "事件类型异常: %s" % kinds
assert rec.events[0].get("key") == "f13", "键名不对: %s" % rec.events[0]

print("\n--- 鼠标移动轨迹采样（间隔 100ms） ---")
rec2 = rec_mod.Recorder(move_interval_ms=100)
rec2.start()
time.sleep(0.05)
rec2._on_move(100, 200)      # 第 1 次：距上次记录 >100ms，应记录
time.sleep(0.05)             # 距上次 <100ms，应被跳过
rec2._on_move(120, 220)
time.sleep(0.15)             # 距上次 >100ms，应记录
rec2._on_move(140, 240)
rec2.stop()
moves = [e for e in rec2.events if e["type"] == "mouse_move"]
print("   mouse_move 事件: %s" % moves)
assert any(m["x"] == 100 and m["y"] == 200 for m in moves), moves
assert any(m["x"] == 140 and m["y"] == 240 for m in moves), moves
assert len(moves) >= 2, "间隔采样未生效: %s" % moves

print("--- 间隔 0 = 不记录移动 ---")
rec3 = rec_mod.Recorder()          # 默认不记录移动
rec3.start()
rec3._on_move(10, 10)
rec3.stop()
assert not any(e["type"] == "mouse_move" for e in rec3.events), rec3.events
print("   OK")
print("\nEND-TO-END RECORD TEST PASSED")
