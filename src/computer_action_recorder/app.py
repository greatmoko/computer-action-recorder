# -*- coding: utf-8 -*-
"""电脑动作录制播放器 —— 主界面。

录制：全局捕获鼠标点击 / 滚轮 / 键盘按键（含位置与相对延时）。
回放：从 .mhrec 文件按顺序注入，支持速度、循环、坐标缩放、可停止。
热键：默认 F8 = 开始/停止录制，F9 = 播放选中项/停止回放；可在「快捷键设置」里修改。
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from pynput import keyboard as pynput_keyboard

from computer_action_recorder import adjust as adj
from computer_action_recorder import format as fmt
from computer_action_recorder import hotkeys as hk
from computer_action_recorder import player as player_mod
from computer_action_recorder import recorder as rec_mod



def app_dir():
    """程序数据目录：recordings/ 与 hotkeys.json 的落点。

    打包(exe)后为 exe 所在目录；源码运行时为项目根（src 上两级）。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir))


class App:
    def __init__(self, root):
        self.root = root
        self.rec_dir = os.path.join(app_dir(), "recordings")
        try:
            os.makedirs(self.rec_dir, exist_ok=True)
        except OSError:
            pass

        self.hotkeys_path = os.path.join(app_dir(), "hotkeys.json")
        self._bindings = hk.load_bindings(self.hotkeys_path)
        self._mods_held = set()          # 当前按住的修饰键（Ctrl/Alt/Shift）
        self._held_down = set()          # 当前按住的普通键（用于过滤系统自动重复）
        self._capture_cb = None          # 设置快捷键时的“等待下一次按键”回调
        self._hk_dlg = None              # 快捷键设置窗口
        self._hk_dlg_rows = None         # 设置窗口里的显示行（action -> label）
        self._adjust_dlg = None          # 调整窗口（有则避免重复打开）
        self._adjust_events = None       # 调整窗口里的工作副本事件列表

        self.recorder = rec_mod.Recorder(
            excluded_window_getter=self._window_rect,
            our_hwnd_getter=self._our_hwnd,
            excluded_keys={b[1] for b in self._bindings.values() if b},
        )
        self.player = player_mod.Player()
        self._play_thread = None
        self._current_data = None
        self._current_path = None
        self._dirty = False
        self._rec_polling = False
        self._file_paths = []
        self._external_paths = []   # 通过“打开录制文件...”加载的外部文件
        self._last_list_snapshot = set()

        self._build_ui()
        self._refresh_file_list()
        self.root.after(2000, self._auto_refresh_list)   # 每 2 秒同步外部改动
        self._start_hotkey_listener()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ==================== 界面 ====================
    def _build_ui(self):
        self.root.title("电脑动作录制播放器")
        self.root.geometry("960x930")      # 初始界面在 640x620 基础上放大 50%
        self.root.minsize(640, 620)

        frm_mid = ttk.LabelFrame(self.root, text="  回放  ")
        frm_mid.pack(fill="both", expand=True, padx=10, pady=(8, 4))

        # 左侧：录制文件列表
        lst_wrap = ttk.Frame(frm_mid)
        lst_wrap.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        self.listbox = tk.Listbox(lst_wrap, font=("Microsoft YaHei", 10),
                                  selectmode=tk.SINGLE, exportselection=False)
        sb = ttk.Scrollbar(lst_wrap, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.listbox.bind("<Double-Button-1>", lambda e: self.load_selected())
        self.listbox.bind("<<ListboxSelect>>", lambda e: self.load_selected())
        self.listbox.bind("<Button-3>", self._show_list_menu)

        # 右侧：录制 + 回放操作
        frm_ctrl = ttk.Frame(frm_mid)
        frm_ctrl.pack(side="left", fill="y", padx=8, pady=6)
        self.btn_record = ttk.Button(frm_ctrl,
                                     text="●  开始录制 (%s)" % hk.describe(
                                         self._bindings.get("record_toggle")),
                                     command=self.toggle_record, width=18)
        self.btn_record.pack(fill="x", pady=3)
        self.lbl_rec_info = ttk.Label(frm_ctrl, text="状态：空闲")
        self.lbl_rec_info.pack(anchor="w", pady=(0, 2))
        self.move_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frm_ctrl, text="记录鼠标移动轨迹",
                        variable=self.move_var).pack(anchor="w", pady=2)
        frm_intv = ttk.Frame(frm_ctrl)
        frm_intv.pack(fill="x", pady=2)
        ttk.Label(frm_intv, text="采样间隔(毫秒)").pack(side="left")
        self.move_interval_var = tk.StringVar(value="50")
        ttk.Spinbox(frm_intv, from_=0, to=1000, increment=10,
                    textvariable=self.move_interval_var, width=6)\
            .pack(side="left", padx=(4, 0))
        ttk.Label(frm_intv, text="(0=关闭)").pack(side="left", padx=4)
        self.minimize_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frm_ctrl, text="录制时自动最小化本窗口",
                        variable=self.minimize_var).pack(anchor="w", pady=2)

        ttk.Separator(frm_ctrl).pack(fill="x", pady=6)
        ttk.Button(frm_ctrl, text="打开录制文件...", command=self.open_file)\
            .pack(fill="x", pady=3)
        self.btn_play = ttk.Button(frm_ctrl,
                                   text="▶  播放 (%s)" % hk.describe(
                                       self._bindings.get("play_toggle")),
                                   command=self.toggle_play)
        self.btn_play.pack(fill="x", pady=3)
        ttk.Button(frm_ctrl, text="快捷键设置...", command=self.open_hotkey_settings)\
            .pack(fill="x", pady=3)
        self.btn_adjust = ttk.Button(frm_ctrl, text="调整", command=self.open_adjust,
                                     state="disabled")
        self.btn_adjust.pack(fill="x", pady=3)

        ttk.Separator(frm_ctrl).pack(fill="x", pady=8)
        ttk.Label(frm_ctrl, text="回放速度 (倍)").pack(anchor="w")
        self.speed_var = tk.StringVar(value="1.0")
        ttk.Spinbox(frm_ctrl, from_=0.1, to=10.0, increment=0.1,
                    textvariable=self.speed_var, width=8).pack(fill="x", pady=2)
        ttk.Label(frm_ctrl, text="循环次数").pack(anchor="w")
        self.loops_var = tk.StringVar(value="1")
        ttk.Spinbox(frm_ctrl, from_=1, to=999, textvariable=self.loops_var,
                    width=8).pack(fill="x", pady=2)
        self.scale_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frm_ctrl, text="自动缩放坐标",
                        variable=self.scale_var).pack(anchor="w", pady=2)
        self.play_minimize_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frm_ctrl, text="播放时自动隐藏本窗口",
                        variable=self.play_minimize_var).pack(anchor="w", pady=2)

        # 日志区
        frm_log = ttk.LabelFrame(self.root, text="  日志  ")
        frm_log.pack(fill="both", expand=True, padx=10, pady=4)
        self.txt_log = tk.Text(frm_log, height=8, font=("Consolas", 9),
                               state="disabled", wrap="word",
                               bg="#1e1e2e", fg="#cdd6f4")
        self.txt_log.pack(fill="both", expand=True, padx=4, pady=4)

        self.lbl_status = ttk.Label(self.root, anchor="w")
        self.lbl_status.pack(fill="x", padx=10, pady=(0, 6))
        self._update_status_bar()

    # ==================== 录制 ====================
    def toggle_record(self):
        if self._play_thread and self._play_thread.is_alive():
            self._log("正在回放中，请先停止回放再开始录制")
            return
        if self.recorder.recording:
            self.stop_record()
        else:
            self.start_record()

    def start_record(self):
        if self._dirty:
            if not messagebox.askyesno("未保存", "当前有一段尚未保存的录制，是否丢弃并开始新的录制？"):
                return
        self._dirty = False
        try:
            interval = int(self.move_interval_var.get())
        except (ValueError, AttributeError):
            interval = 50
        if not self.move_var.get():
            interval = 0
        self.recorder.set_move_interval_ms(interval)
        self.recorder.start()
        ma, ka = self.recorder.listeners_alive()
        focus_note = ("本窗口在前台（按键将被过滤）"
                      if self.recorder._our_window_focused()
                      else "其他窗口在前台（按键可录制）")
        self._log("监听器：鼠标%s、键盘%s；本窗口区域=%s；%s" % (
            "正常" if ma else "失败", "正常" if ka else "失败",
            self._window_rect(), focus_note))
        self._log("开始录制 ...（按 %s 或点击按钮停止）" %
                  hk.describe(self._bindings.get("record_toggle")))
        self._update_hotkey_labels()
        self._rec_polling = True
        self._poll_rec_info()
        if self.minimize_var.get():
            # 延迟片刻再最小化：让"点击开始录制按钮"产生的 mouse_up 落在窗口内
            # 被正常过滤，避免把这一下释放误录成第一个事件。
            self.root.after(300, self._minimize_for_record)

    def _minimize_for_record(self):
        try:
            if self.recorder.recording and self.root.state() != "iconic":
                self.root.iconify()
        except Exception:
            pass

    def stop_record(self):
        if not self.recorder.recording:
            return
        self.recorder.stop()
        self._rec_polling = False
        n = len(self.recorder.events)
        self._dirty = n > 0
        self._update_hotkey_labels()
        self.lbl_rec_info.configure(text="状态：已停止（%d 个事件）" % n)
        self._log("停止录制，共 %d 个事件，录制屏幕 %dx%d；被过滤：%s" %
                  (n, self.recorder.screen_w, self.recorder.screen_h,
                   self.recorder.filter_stats_text()))
        self._auto_save()
        try:
            if self.root.state() == "iconic":
                # SW_SHOWNOACTIVATE=4：恢复窗口但不抢前台，焦点留在目标程序上
                ctypes.windll.user32.ShowWindow(self._our_hwnd(), 4)
        except Exception:
            pass

    def _auto_save(self):
        """停止录制后自动保存到 recordings 目录，不弹窗询问。"""
        if not self.recorder.events:
            return
        path = os.path.join(
            self.rec_dir,
            time.strftime("录制_%Y%m%d_%H%M%S") + fmt.FILE_EXT)
        base, ext = os.path.splitext(path)
        i = 1
        while os.path.exists(path):          # 同一秒内多次录制则加序号
            path = "%s_%d%s" % (base, i, ext)
            i += 1
        data = fmt.build(self.recorder.events, self.recorder.screen_w,
                         self.recorder.screen_h)
        try:
            fmt.save(data, path)
        except Exception as e:
            self._log("自动保存失败: %s" % e)
            self._dirty = True
            return
        self._dirty = False
        self._log("已自动保存: %s（%d 个事件）" %
                  (os.path.basename(path), len(self.recorder.events)))
        self._refresh_file_list()

    def _poll_rec_info(self):
        try:
            if not self._rec_polling or not self.recorder.recording:
                return
            n = len(self.recorder.events)
            el = self.recorder.elapsed_seconds()
            self.lbl_rec_info.configure(text="状态：录制中 · %d 个事件 · %.1f 秒" % (n, el))
            self.root.after(300, self._poll_rec_info)
        except Exception:
            pass

    # ==================== 文件列表 ====================
    def _refresh_file_list(self, keep_selection=False):
        """重建文件列表。

        任何单个文件在列举过程中被外部删除/暂不可用都不应导致崩溃，
        直接跳过即可（外部删除后列表自动同步掉它）。
        """
        sel_path = self._selected_path() if keep_selection else None
        self.listbox.delete(0, "end")
        self._file_paths = []
        seen = set()
        paths = []
        try:
            names = os.listdir(self.rec_dir)
        except OSError:
            names = []
        for name in names:
            if name.lower().endswith(fmt.FILE_EXT):
                p = os.path.join(self.rec_dir, name)
                if not os.path.isfile(p):      # 已被外部删除 / 是目录,跳过
                    continue
                seen.add(os.path.normcase(p))
                paths.append(p)
        # 追加通过“打开录制文件...”加载的外部文件
        for p in list(self._external_paths):
            if os.path.exists(p) and os.path.normcase(p) not in seen:
                paths.append(p)

        def _ctime(p):
            try:
                return os.path.getctime(p)     # 文件刚被删除时可能报错,不崩溃
            except OSError:
                return 0.0

        # 按创建时间倒序（最新录制的排在最上面）
        paths.sort(key=_ctime, reverse=True)
        self._file_paths = paths
        for p in self._file_paths:
            self.listbox.insert("end", os.path.basename(p))
        if not self._file_paths:
            self.listbox.insert("end", "（还没有录制文件，先在“录制”区录制一段）")
        # 尽量恢复原选中项
        if sel_path:
            for i, q in enumerate(self._file_paths):
                if os.path.normcase(q) == os.path.normcase(sel_path):
                    self.listbox.selection_clear(0, "end")
                    self.listbox.selection_set(i)
                    self.listbox.see(i)
                    break
        # 记录当前文件快照，供自动同步检测使用
        self._last_list_snapshot = self._file_snapshot()

    def _file_snapshot(self):
        """当前目录 + 外部文件 的文件键集合，用于检测列表是否需刷新。"""
        keys = set()
        try:
            for name in os.listdir(self.rec_dir):
                if name.lower().endswith(fmt.FILE_EXT):
                    keys.add(os.path.normcase(os.path.join(self.rec_dir, name)))
        except OSError:
            pass
        for p in self._external_paths:
            keys.add(os.path.normcase(p))
        return keys

    def _auto_refresh_list(self):
        """每 2 秒执行后台维护：同步外部文件改动；热键监听线程退出则自动重启。"""
        try:
            if self._file_snapshot() != self._last_list_snapshot:
                self._refresh_file_list(keep_selection=True)
        except Exception:
            pass
        try:
            ln = self._hotkey_listener
            if ln is None or not ln.is_alive():
                self._start_hotkey_listener()
        except Exception:
            pass
        try:
            self.root.after(2000, self._auto_refresh_list)
        except Exception:
            pass

    def _selected_path(self):
        sel = self.listbox.curselection()
        if not sel:
            return None
        idx = sel[0]
        if idx >= len(self._file_paths):
            return None
        return self._file_paths[idx]

    def _update_adjust_state(self):
        """「调整」按钮仅在已加载一段记录时可用。"""
        try:
            self.btn_adjust.configure(state="normal" if self._current_data else "disabled")
        except Exception:
            pass

    def _select_path(self, path):
        """在列表里选中并滚动到指定文件。"""
        for i, q in enumerate(self._file_paths):
            if os.path.normcase(q) == os.path.normcase(path):
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(i)
                self.listbox.see(i)
                return

    def load_selected(self):
        p = self._selected_path()
        if not p:
            return
        self.load_file(p)

    def load_file(self, path):
        try:
            data = fmt.load(path)
        except Exception as e:
            messagebox.showerror("打开失败", str(e))
            self._log("打开失败: %s" % e)
            return False
        self._current_data = data
        self._current_path = path
        self._update_adjust_state()
        n = len(data.get("events", []))
        self._log("已加载: %s（%d 个事件，录制屏幕 %sx%s）" %
                  (os.path.basename(path), n, data.get("screen_w"), data.get("screen_h")))
        return True

    def open_file(self):
        p = filedialog.askopenfilename(
            title="选择录制文件", initialdir=self.rec_dir,
            filetypes=[("宏录制文件", "*" + fmt.FILE_EXT), ("所有文件", "*.*")])
        if not p:
            return
        if not self.load_file(p):
            return
        rec_dir_norm = os.path.normcase(os.path.abspath(self.rec_dir))
        if os.path.normcase(os.path.abspath(os.path.dirname(p))) != rec_dir_norm:
            if p not in self._external_paths:
                self._external_paths.append(p)
        self._refresh_file_list()
        for i, q in enumerate(self._file_paths):
            if os.path.normcase(q) == os.path.normcase(p):
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(i)
                self.listbox.see(i)
                break

    def delete_selected(self):
        p = self._selected_path()
        if not p:
            self._log("请先在列表中选择要删除的录制文件")
            return
        if not messagebox.askyesno("删除", "确定删除这个录制文件吗？\n%s" % os.path.basename(p)):
            return
        try:
            os.remove(p)
            self._log("已删除: %s" % os.path.basename(p))
            self._refresh_file_list()
            if self._current_path == p:
                self._current_data = None
                self._current_path = None
            self._update_adjust_state()
        except Exception as e:
            messagebox.showerror("删除失败", str(e))

    # ==================== 调整记录 ====================
    def open_adjust(self):
        """打开调整窗口：以按钮形式逐条展示记录的操作，可修改参数后另存为新记录。"""
        if self._current_data is None:
            messagebox.showinfo("提示", "请先在列表中选择一个录制文件")
            return
        if self._adjust_dlg is not None and self._adjust_dlg.winfo_exists():
            self._adjust_dlg.lift()
            self._adjust_dlg.focus_force()
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("调整")
        dlg.transient(self.root)
        dlg.geometry("620x640")
        dlg.minsize(420, 400)
        self._adjust_dlg = dlg
        # 工作副本：编辑只改这里，保存时才据此生成新文件（不动原文件）
        self._adjust_events = [dict(e) for e in self._current_data.get("events", [])]

        # 顶部工具条
        top = ttk.Frame(dlg)
        top.pack(fill="x", padx=8, pady=(8, 4))
        self._adjust_show_move = tk.BooleanVar(value=False)   # 默认过滤鼠标移动
        # 用 trace 而非仅 command：任何状态变化（点击或程序改动）都确保重绘
        self._adjust_show_move.trace_add("write", lambda *a: self._render_adjust())
        ttk.Checkbutton(top, text="显示鼠标移动",
                        variable=self._adjust_show_move).pack(side="left")
        ttk.Button(top, text="保存为新记录", command=self.save_adjust)\
            .pack(side="left", padx=(12, 0))
        ttk.Button(top, text="关闭", command=lambda: self._close_adjust(dlg))\
            .pack(side="right")
        self._adjust_info = ttk.Label(top, text="", foreground="#666666")
        self._adjust_info.pack(side="left", padx=(14, 8))

        # 可滚动区域（Canvas + 内嵌 Frame，按顺序渲染操作按钮）
        wrap = ttk.Frame(dlg)
        wrap.pack(fill="both", expand=True, padx=8, pady=4)
        canvas = tk.Canvas(wrap, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        inner = ttk.Frame(canvas)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(inner_id, width=e.width))
        self._adjust_canvas = canvas
        self._adjust_inner = inner
        dlg.bind("<MouseWheel>", self._adjust_on_wheel)   # 整窗滚动，子控件也能滚

        dlg.protocol("WM_DELETE_WINDOW", lambda: self._close_adjust(dlg))
        self._render_adjust()

    def _adjust_on_wheel(self, event):
        try:
            self._adjust_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        except Exception:
            pass

    def _render_adjust(self):
        """重建操作按钮列表，默认跳过被过滤的鼠标移动。"""
        try:
            inner = self._adjust_inner
            for child in inner.winfo_children():
                child.destroy()
        except Exception:
            return
        show_move = self._adjust_show_move.get()
        n_move = sum(1 for e in self._adjust_events if e.get("type") == "mouse_move")
        try:
            self._adjust_info.configure(
                text="共 %d 个事件 · 鼠标移动 %d 个%s" % (
                    len(self._adjust_events), n_move,
                    "（已隐藏）" if n_move and not show_move else ""))
        except Exception:
            pass
        num = 0
        for idx, ev in enumerate(self._adjust_events):
            if ev.get("type") == "mouse_move" and not show_move:
                continue
            num += 1
            bg, fg = adj.event_color(ev)
            label = adj.event_label(ev)
            tk.Button(inner, text="%02d  %s" % (num, label), anchor="w",
                      bg=bg, fg=fg, activebackground=bg, activeforeground=fg,
                      relief="groove", highlightthickness=0,
                      command=lambda i=idx: self._edit_event(i))\
                .pack(fill="x", pady=1, padx=2)
        if num == 0:
            tk.Label(inner, text="（没有可显示的操作）").pack(padx=8, pady=8)

    def _edit_event(self, index):
        """弹出编辑弹层，展示并可修改一个事件的参数。"""
        ev = self._adjust_events[index]
        dlg = tk.Toplevel(self._adjust_dlg)
        dlg.title("修改参数")
        dlg.transient(self._adjust_dlg)
        dlg.resizable(False, False)
        dlg.grab_set()
        dlg.geometry("+%d+%d" % (self._adjust_dlg.winfo_rootx() + 60,
                                 self._adjust_dlg.winfo_rooty() + 60))
        ttk.Label(dlg, text=adj.event_label(ev)).pack(padx=12, pady=(10, 4))
        entries = {}
        for field, label, kind in adj.edit_fields(ev):
            frm = ttk.Frame(dlg)
            frm.pack(fill="x", padx=12, pady=3)
            ttk.Label(frm, text=label, width=12).pack(side="left")
            if kind == "button":
                var = tk.StringVar(value=ev.get(field, "left"))
                ttk.Combobox(frm, textvariable=var, state="readonly",
                             values=["left", "right", "middle"], width=10)\
                    .pack(side="left", padx=6)
            else:
                var = tk.StringVar(value=str(ev.get(field, "")))
                ttk.Entry(frm, textvariable=var, width=14).pack(side="left", padx=6)
            entries[field] = (kind, var)

        def on_ok():
            new_ev = dict(ev)
            for field, (kind, var) in entries.items():
                val = var.get()
                if kind == "int":
                    try:
                        new_ev[field] = int(val)
                    except ValueError:
                        messagebox.showerror("错误", "「%s」请输入整数" % field,
                                             parent=dlg)
                        return
                elif kind == "text":
                    new_ev[field] = val.strip()
                elif kind == "button":
                    new_ev[field] = val
            # 改按键名称时自动同步 vk；但只改 vk 时必须保留用户输入的值。
            # 旧实现无论用户改了什么都会按 key 重算 vk，导致“虚拟键码”
            # 字段实际上不可编辑。
            if ev.get("type") in ("key_down", "key_up"):
                old_name = ev.get("key")
                kname = new_ev.get("key")
                if kname != old_name:
                    vk = adj.resolve_vk(kname)
                    if vk is not None:
                        new_ev["vk"] = vk
                    if kname and len(kname) == 1:
                        new_ev["char"] = kname
                    else:
                        new_ev.pop("char", None)
            self._adjust_events[index] = new_ev
            dlg.destroy()
            self._render_adjust()
            self._log("已修改第 %d 项操作（%s）" % (index + 1, adj.event_label(new_ev)))

        btns = ttk.Frame(dlg)
        btns.pack(pady=(8, 10))
        ttk.Button(btns, text="确定", command=on_ok).pack(side="left", padx=8)
        ttk.Button(btns, text="取消", command=dlg.destroy).pack(side="left", padx=8)

    def save_adjust(self):
        """把调整后的事件另存为一个新的记录文件，不改动原文件。"""
        if not self._adjust_events:
            return
        try:
            data = dict(self._current_data)
            data["events"] = [dict(e) for e in self._adjust_events]
            data["recorded_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return
        base = os.path.splitext(os.path.basename(self._current_path or ""))[0] or "录制"
        path = os.path.join(self.rec_dir, base + "_调整" + fmt.FILE_EXT)
        i = 1
        while os.path.exists(path):
            path = os.path.join(self.rec_dir, "%s_调整_%d%s" % (base, i, fmt.FILE_EXT))
            i += 1
        try:
            fmt.save(data, path)
        except Exception as e:
            messagebox.showerror("保存失败", str(e))
            self._log("保存调整后的记录失败: %s" % e)
            return
        # 另存为后立即把“当前记录”切换到新文件。否则列表虽然出现了
        # 新文件，回放仍可能继续使用保存前的 self._current_data。
        self._current_data = data
        self._current_path = path
        self._log("已另存为调整后的记录: %s（%d 个事件）" %
                  (os.path.basename(path), len(data["events"])))
        self._refresh_file_list()
        self._select_path(path)

    def _close_adjust(self, dlg):
        self._adjust_dlg = None
        self._adjust_events = None
        try:
            dlg.destroy()
        except Exception:
            pass

    # ==================== 右键菜单 ====================
    def _show_list_menu(self, event):
        """在列表上右键弹出菜单：重命名 / 打开文件位置 / 记事本编辑。"""
        idx = self.listbox.nearest(event.y)
        if idx >= len(self._file_paths):
            return
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(idx)
        self.listbox.activate(idx)
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="删除选中文件", command=self.delete_selected)
        menu.add_separator()
        menu.add_command(label="重命名", command=self.rename_selected)
        menu.add_command(label="打开文件位置", command=self.open_location)
        menu.add_command(label="用记事本编辑", command=self.edit_notepad)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def rename_selected(self):
        p = self._selected_path()
        if not p:
            return
        new_base = simpledialog.askstring(
            "重命名", "新的文件名：", initialvalue=os.path.basename(p),
            parent=self.root)
        if not new_base:
            return
        new_base = new_base.strip()
        if not new_base.lower().endswith(fmt.FILE_EXT):
            new_base += fmt.FILE_EXT
        new_path = os.path.join(os.path.dirname(p), new_base)
        if os.path.normcase(new_path) == os.path.normcase(p):
            return
        if os.path.exists(new_path):
            messagebox.showerror("重命名失败", "同名文件已存在：%s" % new_base)
            return
        try:
            os.rename(p, new_path)
        except Exception as e:
            messagebox.showerror("重命名失败", str(e))
            return
        self._log("已重命名: %s -> %s" % (os.path.basename(p), new_base))
        if self._current_path and os.path.normcase(self._current_path) == os.path.normcase(p):
            self._current_path = new_path
        if p in self._external_paths:
            self._external_paths[self._external_paths.index(p)] = new_path
        self._refresh_file_list()
        for i, q in enumerate(self._file_paths):
            if os.path.normcase(q) == os.path.normcase(new_path):
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(i)
                self.listbox.see(i)
                break

    def open_location(self):
        p = self._selected_path()
        if not p:
            return
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
        except Exception as e:
            messagebox.showerror("打开失败", str(e))

    def edit_notepad(self):
        p = self._selected_path()
        if not p:
            return
        try:
            subprocess.Popen(["notepad.exe", os.path.normpath(p)])
        except Exception as e:
            messagebox.showerror("打开失败", str(e))

    # ==================== 回放 ====================
    def play_selected(self):
        if self._play_thread and self._play_thread.is_alive():
            return
        if self.recorder.recording:
            self._log("正在录制中，请先停止录制再回放")
            return
        data = self._current_data
        if data is None:
            if not self.load_selected():
                return
            data = self._current_data
        if data is None or not data.get("events"):
            messagebox.showinfo("提示", "请先在列表中打开 / 选择一个录制文件")
            return
        try:
            speed = float(self.speed_var.get())
            loops = int(self.loops_var.get())
        except ValueError:
            messagebox.showerror("错误", "速度或循环次数格式不正确")
            return
        if speed <= 0 or loops < 1:
            messagebox.showerror("错误", "速度必须大于 0，循环次数至少为 1")
            return

        scale_to = None
        if self.scale_var.get():
            rec_w, rec_h = data.get("screen_w"), data.get("screen_h")
            if rec_w and rec_h:
                cur_w, cur_h = rec_mod.screen_size()
                if (cur_w, cur_h) != (rec_w, rec_h):
                    scale_to = (cur_w / rec_w, cur_h / rec_h)

        msg = "准备回放: %.1fx，%d 遍%s" % (
            speed, loops,
            "，坐标缩放 %.2fx%.2f" % (scale_to[0], scale_to[1]) if scale_to else "")
        self._log(msg)
        self._set_play_ui(True)
        thr = threading.Thread(target=self._play_worker,
                               args=(data, speed, loops, scale_to),
                               daemon=True)
        self._play_thread = thr
        thr.start()

    def _play_worker(self, data, speed, loops, scale_to):
        try:
            self.player.play(data, speed=speed, loops=loops, scale_to=scale_to,
                             on_stage=self._on_play_stage)
            if self.player.is_cancelled():
                self._log("回放已手动停止")
            else:
                self._log("回放完成")
        except Exception as e:
            self._log("回放出错: %s" % e)
        finally:
            self.root.after(0, self._set_play_ui, False)

    def _on_play_stage(self, msg):
        self._log(msg)

    def _set_play_ui(self, playing):
        p = hk.describe(self._bindings.get("play_toggle"))
        self.btn_play.configure(
            text=("■  停止回放 (%s)" % p) if playing else ("▶  播放 (%s)" % p))
        self.btn_record.configure(state="disabled" if playing else "normal")
        if playing:
            # 播放期间禁止本窗口被激活：即使回放注入的点击落到本窗口上，
            # Windows 也不会把它激活到前台（否则会破坏用户正在进行的 Alt+Tab 切换）
            self._set_noactivate(True)
            if self.play_minimize_var.get():
                # 立即隐藏（下一帧生效）。不能延迟——5倍速下第一次 Alt+Tab
                # 可能在几百毫秒内就发生，窗口必须在此之前退出 Alt+Tab 循环。
                self.root.after(0, self._hide_for_play)
        else:
            # 先恢复窗口（此时仍带 WS_EX_NOACTIVATE，恢复动作不会抢前台），再解除
            self._restore_after_play()
            self._set_noactivate(False)

    def _set_noactivate(self, on):
        """给主窗口加/去 WS_EX_NOACTIVATE 扩展样式。"""
        try:
            hwnd = self._our_hwnd()
            if not hwnd:
                return
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            ex = (ex | WS_EX_NOACTIVATE) if on else (ex & ~WS_EX_NOACTIVATE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex)
        except Exception:
            pass

    def _hide_for_play(self):
        """播放期间彻底隐藏本窗口（withdraw）。

        用 withdraw 而不是最小化：隐藏的窗口不会出现在 Alt+Tab 切换列表里。
        录制内容若包含 Alt+Tab，最小化仍会让本窗口被切到前台，隐藏则彻底退出。
        """
        try:
            if (self._play_thread and self._play_thread.is_alive()
                    and self.root.state() not in ("withdrawn", "iconic")):
                self.root.withdraw()
        except Exception:
            pass

    def _restore_after_play(self):
        try:
            if self.root.state() in ("iconic", "withdrawn"):
                # SW_SHOWNOACTIVATE=4：恢复窗口但绝不激活，避免回放结束抢走前台
                ctypes.windll.user32.ShowWindow(self._our_hwnd(), 4)
        except Exception:
            pass

    def toggle_play(self):
        """播放选中项 / 停止回放（共用一个快捷键，播放中再按一次即停止）。"""
        if self._play_thread and self._play_thread.is_alive():
            self.stop_playback()
            return
        if self.recorder.recording:
            self._log("正在录制中，请先停止录制再回放")
            return
        self.play_selected()

    def stop_playback(self):
        self.player.cancel()
        self._log("已请求停止回放")

    def stop_all(self):
        """紧急停止：停止回放，若正在录制也停止录制。"""
        self.player.cancel()
        if self.recorder.recording:
            self.stop_record()
        self._log("已请求停止（回放/录制）")

    # ==================== 全局热键 ====================
    _MODIFIER_VKS = {
        "ctrl": (0xA2, 0xA3),      # 左/右 Ctrl
        "alt": (0xA4, 0xA5),       # 左/右 Alt
        "shift": (0xA0, 0xA1),     # 左/右 Shift
        "cmd": (0x5B, 0x5C),       # 左/右 Win
    }

    def _sync_mods_held(self):
        """用系统物理键盘状态校正修饰键集合。

        全局钩子偶尔会漏掉修饰键的松开事件（典型：Alt+Tab 切换、Win 键弹起），
        导致 _mods_held 残留修饰键，此后 F8/F9 等无修饰热键全部失效。
        每次按键时用 GetAsyncKeyState 校准，从根源上杜绝这类失效。
        顺带清理 _held_down 中已松开但漏收 release 的键，避免该键热键被永久忽略。
        """
        try:
            user32 = ctypes.windll.user32
            for name, vks in self._MODIFIER_VKS.items():
                held = any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in vks)
                if held:
                    self._mods_held.add(name)
                else:
                    self._mods_held.discard(name)
            for key in list(self._held_down):
                vk = self._key_vk(key)
                if vk and not (user32.GetAsyncKeyState(vk) & 0x8000):
                    self._held_down.discard(key)
        except Exception:
            pass

    @staticmethod
    def _key_vk(key):
        """返回按键的虚拟键码（无法确定时返回 None）。"""
        try:
            v = key.value   # keyboard.Key 枚举 -> 其 KeyCode 值
            if v is not None and getattr(v, "vk", None):
                return v.vk
        except AttributeError:
            pass
        return getattr(key, "vk", None)

    def _start_hotkey_listener(self):
        def on_press(key):
            self._sync_mods_held()
            m = hk.mod_name(key)
            if m:
                self._mods_held.add(m)
                self._held_down.add(key)
                return
            if key in self._held_down:   # 系统自动重复（按住不放），只算一次
                return
            self._held_down.add(key)
            if self._capture_cb is not None:   # 处于“设置快捷键”捕获模式
                if key == pynput_keyboard.Key.esc:
                    cb, self._capture_cb = self._capture_cb, None
                    self.root.after(0, cb, None)
                else:
                    cb, self._capture_cb = self._capture_cb, None
                    self.root.after(0, cb, (frozenset(self._mods_held), key))
                return
            for action, b in dict(self._bindings).items():
                if b is None:
                    continue
                if (b[0] == frozenset(self._mods_held)
                        and hk.key_name(b[1]) == hk.key_name(key)):
                    # 回放注入的同名按键不当作真实热键，避免播放中自触发热键打断自己
                    if self.player.recently_injected(hk.key_name(key)):
                        return
                    self.root.after(0, self._hotkey_action, action)
                    return

        def on_release(key):
            self._sync_mods_held()
            m = hk.mod_name(key)
            if m:
                self._mods_held.discard(m)
            self._held_down.discard(key)

        try:
            ln = pynput_keyboard.Listener(on_press=on_press,
                                          on_release=on_release)
            ln.daemon = True
            ln.start()
            self._hotkey_listener = ln
        except Exception as e:
            self._log("热键监听启动失败（不影响录制）：%s" % e)

    def _hotkey_action(self, action):
        if action == "record_toggle":
            self.toggle_record()
        elif action == "play_toggle":
            self.toggle_play()
        elif action == "stop_all":
            self.stop_all()

    # ==================== 快捷键管理 ====================
    def open_hotkey_settings(self):
        if self._hk_dlg is not None and self._hk_dlg.winfo_exists():
            self._hk_dlg.lift()
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("快捷键设置")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.geometry("+%d+%d" % (self.root.winfo_rootx() + 80,
                                 self.root.winfo_rooty() + 80))
        ttk.Label(dlg,
                  text="点击「设置」后直接按下新的快捷键（支持 Ctrl/Alt/Shift 组合），\n"
                       "按 Esc 取消本次设置。").pack(padx=12, pady=(10, 4))
        rows = {}
        for action, label in hk.ACTIONS.items():
            frm = ttk.Frame(dlg)
            frm.pack(fill="x", padx=12, pady=3)
            ttk.Label(frm, text=label, width=22).pack(side="left")
            val = ttk.Label(frm, text=hk.describe(self._bindings[action]),
                            width=18, anchor="center", relief="sunken")
            val.pack(side="left", padx=6)
            ttk.Button(frm, text="设置", width=6,
                       command=lambda a=action, v=val: self._begin_capture(a, v))\
                .pack(side="left")
            rows[action] = val
        self._hk_dlg_rows = rows
        btns = ttk.Frame(dlg)
        btns.pack(pady=(8, 10))
        ttk.Button(btns, text="恢复默认", command=self._reset_hotkeys)\
            .pack(side="left", padx=8)
        ttk.Button(btns, text="关闭", command=lambda: self._close_hk_dlg(dlg))\
            .pack(side="left", padx=8)
        self._hk_dlg = dlg
        dlg.protocol("WM_DELETE_WINDOW", lambda: self._close_hk_dlg(dlg))

    def _close_hk_dlg(self, dlg):
        self._capture_cb = None
        self._hk_dlg = None
        self._hk_dlg_rows = None
        dlg.destroy()

    def _begin_capture(self, action, val_widget):
        if self._capture_cb is not None:
            return
        val_widget.configure(text="请按新快捷键...")
        self._capture_cb = lambda binding: self._apply_hotkey_change(
            action, binding, val_widget)

    def _apply_hotkey_change(self, action, binding, val_widget=None):
        if binding is None:              # 用户按了 Esc 取消
            if val_widget is not None:
                val_widget.configure(text=hk.describe(self._bindings[action]))
            return
        for a, b in self._bindings.items():
            if a != action and b is not None and b == binding:
                messagebox.showwarning(
                    "快捷键冲突",
                    "该快捷键已被「%s」占用，请换一个" % hk.ACTIONS[a])
                if val_widget is not None:
                    val_widget.configure(text=hk.describe(self._bindings[action]))
                return
        self._bindings[action] = binding
        try:
            hk.save(self.hotkeys_path, self._bindings)
        except Exception as e:
            self._log("保存快捷键配置失败: %s" % e)
        self.recorder.set_excluded_keys(
            {b[1] for b in self._bindings.values() if b})
        self._update_hotkey_labels()
        self._update_status_bar()
        self._log("快捷键已更新：%s = %s" % (hk.ACTIONS[action],
                                          hk.describe(binding)))
        if val_widget is not None:
            val_widget.configure(text=hk.describe(binding))

    def _reset_hotkeys(self):
        self._bindings = {a: hk.parse(hk.DEFAULT_HOTKEYS[a]) for a in hk.ACTIONS}
        try:
            hk.save(self.hotkeys_path, self._bindings)
        except Exception as e:
            self._log("保存快捷键配置失败: %s" % e)
        self.recorder.set_excluded_keys(
            {b[1] for b in self._bindings.values() if b})
        self._update_hotkey_labels()
        self._update_status_bar()
        self._log("快捷键已恢复为默认")
        if self._hk_dlg_rows:
            for action, val in self._hk_dlg_rows.items():
                val.configure(text=hk.describe(self._bindings[action]))

    def _update_hotkey_labels(self):
        r = hk.describe(self._bindings.get("record_toggle"))
        p = hk.describe(self._bindings.get("play_toggle"))
        if self.recorder.recording:
            self.btn_record.configure(text="■  停止录制 (%s)" % r)
        else:
            self.btn_record.configure(text="●  开始录制 (%s)" % r)
        playing = bool(self._play_thread and self._play_thread.is_alive())
        self.btn_play.configure(
            text=("■  停止回放 (%s)" % p) if playing else ("▶  播放 (%s)" % p))

    def _update_status_bar(self):
        r = hk.describe(self._bindings.get("record_toggle"))
        p = hk.describe(self._bindings.get("play_toggle"))
        self.lbl_status.configure(
            text="就绪。%s 开始/停止录制，%s 播放选中项/停止回放；"
                 "录制时点击本窗口或按热键不会被记录。" % (r, p))

    # ==================== 窗口信息 ====================
    def _window_rect(self):
        """返回本窗口的屏幕区域（略带上/下边距，用于过滤对本窗口的点击）。"""
        try:
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = self.root.winfo_width()
            h = self.root.winfo_height()
        except Exception:
            return None
        if w < 20 or h < 20:
            return None
        return (x, y - 40, w, h + 40)

    def _our_hwnd(self):
        """返回本窗口的顶层句柄（GA_ROOT）。"""
        try:
            child = self.root.winfo_id()
            return ctypes.windll.user32.GetAncestor(child, 2)
        except Exception:
            return None

    # ==================== 日志 / 关闭 ====================
    def _log(self, msg):
        try:
            self.root.after(0, self._append_log, msg)
        except Exception:
            pass

    def _append_log(self, msg):
        try:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", "[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
        except Exception:
            pass

    def on_close(self):
        self._capture_cb = None
        try:
            if self._adjust_dlg is not None and self._adjust_dlg.winfo_exists():
                self._adjust_dlg.destroy()
                self._adjust_dlg = None
        except Exception:
            pass
        try:
            self.player.cancel()
        except Exception:
            pass
        try:
            self.recorder.stop()   # 录制中关闭也会残留 pynput 监听线程，必须停止
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


def main():
    # 单实例互斥锁：避免双击多次启动多个实例（会争抢同一组全局热键）
    mutex = ctypes.windll.kernel32.CreateMutexW(
        None, False, "MyHome_MacroRecorder_SingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
        # 已有实例在运行：把它的主窗口调到前台，本实例直接退出
        try:
            hwnd = ctypes.windll.user32.FindWindowW(None, "电脑动作录制播放器")
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 9)   # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        return
    root = tk.Tk()
    App(root)
    root.mainloop()
    try:
        ctypes.windll.kernel32.ReleaseMutex(mutex)
        ctypes.windll.kernel32.CloseHandle(mutex)
    except Exception:
        pass


if __name__ == "__main__":
    main()
