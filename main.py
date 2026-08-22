# -*- coding: utf-8 -*-
"""程序入口：把 src 加入模块路径后启动 GUI。

运行：   python main.py
打包：   build.bat（或 pyinstaller ... main.py）
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from computer_action_recorder.app import main

if __name__ == "__main__":
    main()
