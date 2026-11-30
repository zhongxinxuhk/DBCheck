# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Tk progress shared by the launcher and its detached update helper."""

import queue
import threading


class UpdateProgressBar:
    def __init__(self, parent, *, wraplength=460):
        from tkinter import ttk

        self.frame = ttk.Frame(parent)
        self.label = ttk.Label(self.frame, anchor="w", wraplength=wraplength)
        self.label.pack(fill="x", pady=(0, 6))
        self.bar = ttk.Progressbar(self.frame, maximum=100)
        self.bar.pack(fill="x")
        self.mode = "determinate"

    def show(self, message, percent=None):
        self.label.configure(text=message)
        if not self.frame.winfo_manager():
            self.frame.pack(fill="x", pady=(10, 0))
        mode = "indeterminate" if percent is None else "determinate"
        if self.mode != mode:
            self.bar.stop()
            self.bar.configure(mode=mode, value=0)
            self.mode = mode
            if mode == "indeterminate":
                self.bar.start(20)
        if percent is not None:
            self.bar.configure(value=percent)

    def finish(self, success):
        self.bar.stop()
        self.mode = "determinate"
        self.bar.configure(mode=self.mode, value=100 if success else 0)
        if success:
            self.label.configure(text="更新完成，新版本服务已启动")

    def hide(self):
        self.bar.stop()
        self.mode = "determinate"
        self.bar.configure(mode=self.mode, value=0)
        self.frame.pack_forget()


def run_update_window(execute):
    """Run one helper transaction, with a log-only fallback if Tk cannot start."""
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        return execute(None)
    try:
        root = tk.Tk()
    except tk.TclError:
        return execute(None)

    root.title("DBPulse 更新")
    root.resizable(False, False)
    panel = ttk.Frame(root, padding=20, width=520)
    panel.pack(fill="both", expand=True)
    progress = UpdateProgressBar(panel)
    progress.show("正在准备安装更新…")
    progress.bar.configure(length=440)
    close = ttk.Button(panel, text="关闭", command=root.destroy, state="disabled")
    close.pack(anchor="e", pady=(16, 0))
    root.protocol("WM_DELETE_WINDOW", lambda: None)
    events = queue.Queue()
    result = 1

    def worker():
        try:
            outcome = execute(lambda message: events.put(("progress", message)))
        except Exception as error:
            events.put(("progress", "更新未完成：" + str(error)))
            outcome = 1
        events.put(("result", outcome))

    def poll():
        nonlocal result
        while True:
            try:
                kind, value = events.get_nowait()
            except queue.Empty:
                root.after(80, poll)
                return
            if kind == "progress":
                progress.show(value)
            else:
                result = value
                progress.finish(result == 0)
                close.state(["!disabled"])
                root.protocol("WM_DELETE_WINDOW", root.destroy)
                if result == 0:
                    root.after(2500, root.destroy)
                return

    threading.Thread(target=worker, daemon=False).start()
    root.after(80, poll)
    root.mainloop()
    return result
