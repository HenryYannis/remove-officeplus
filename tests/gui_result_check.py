"""检查图形界面的清理结果提示是否如实（不弹窗、不碰系统，任何系统都能跑）。

- 清理完成弹窗按复检结果区分：全部清除 / 部分完成 / 失败，并显示备份和日志路径；
- 统计卡片包含计划任务，各项加起来等于总数；
- 点「提权」被 UAC 拒绝时有提示，而不是什么都不发生；
- 检查更新能解析下载页版本号、发现新版本时弹窗询问，用户同意才打开下载页。
没有 tkinter 或 winreg 的环境（如 Linux）会用假模块代替，只测逻辑。
"""
import importlib
import importlib.util
import os
import sys
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

if importlib.util.find_spec("winreg") is None:
    fake = types.ModuleType("winreg")
    for name in ("HKEY_LOCAL_MACHINE", "HKEY_CURRENT_USER", "HKEY_USERS", "KEY_READ",
                 "KEY_WOW64_64KEY", "KEY_ALL_ACCESS", "KEY_WRITE"):
        setattr(fake, name, 0)
    sys.modules["winreg"] = fake
try:
    # tkinter 本身能找到，但缺 Tk 库时导入 _tkinter 才会报错
    importlib.import_module("_tkinter")
    tk_ok = True
except ImportError:
    tk_ok = False
if not tk_ok:
    tk = types.ModuleType("tkinter")
    tk.Tk = object
    tk.NORMAL, tk.DISABLED, tk.END, tk.WORD = "normal", "disabled", "end", "word"
    for sub in ("ttk", "messagebox", "scrolledtext"):
        m = types.ModuleType("tkinter." + sub)
        setattr(tk, sub, m)
        sys.modules["tkinter." + sub] = m
    sys.modules["tkinter"] = tk

from remove_officeplus import gui, updater  # noqa: E402
from remove_officeplus.scanner import ScanReport  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("[OK] " if cond else "[FAIL] ") + msg)
    if not cond:
        FAILS.append(msg)


class FakeMessagebox:
    def __init__(self):
        self.calls = []
        self.answer = True

    def askyesno(self, title, message):
        self.calls.append(("askyesno", title, message))
        return self.answer

    def __getattr__(self, kind):
        if not kind.startswith("show"):
            raise AttributeError(kind)
        return lambda title, message: self.calls.append((kind, title, message))


class FakeLabel:
    def __init__(self):
        self.text = None

    def config(self, **kw):
        self.text = kw.get("text", self.text)


class FakeApp:
    """只带 _on_nuke_finished 用到的属性，不创建窗口。"""

    def __init__(self):
        self.lines = []
        self.rescanned = None
        self.status_label = FakeLabel()
        self.buttons = None
        self.opened_download = False

    def log(self, message, tag="info"):
        self.lines.append((tag, message))

    def _open_download(self):
        self.opened_download = True

    def _on_scan_finished(self, report):
        self.rescanned = report

    def set_buttons_state(self, enabled):
        self.buttons = enabled


def run_finish(nuke_result, report, backup="C:\\backup\\b.reg", log="C:\\backup\\log.txt"):
    box = FakeMessagebox()
    gui.messagebox = box
    gui.cleaner.LAST_BACKUP_PATH = backup
    gui.runlog.LAST_LOG_PATH = log
    app = FakeApp()
    gui.ModernGUI._on_nuke_finished(app, *nuke_result, report)
    return app, box.calls


def main():
    clean = ScanReport(is_admin=True)
    left = ScanReport(is_admin=True, registry_keys=["HKLM\\x"], scheduled_tasks=["\\OfficePLUS"])

    app, calls = run_finish((["a.exe"], ["svc"], ["HKLM\\k"], ["\\t"], ["C:\\d"]), clean)
    check(calls and calls[0][0] == "showinfo" and calls[0][1] == "清理完成", "复检干净时弹出「清理完成」")
    check(calls and "b.reg" in calls[0][2] and "log.txt" in calls[0][2], "成功弹窗里有备份和日志路径")
    check(app.rescanned is clean, "复检结果显示在卡片和日志里")

    app, calls = run_finish(([], [], ["HKLM\\k"], [], []), left)
    check(calls and calls[0][0] == "showwarning" and calls[0][1] == "部分完成", "删掉一部分、仍有残留时提示「部分完成」")
    check(calls and "2 处残留" in calls[0][2], "部分完成时写明剩余残留数")

    app, calls = run_finish(([], [], [], [], []), left)
    check(calls and calls[0][0] == "showerror" and calls[0][1] == "清理失败", "什么都没删掉时提示「清理失败」")
    check(calls and "log.txt" in calls[0][2], "失败弹窗里有日志路径")
    check(not any("已清理完成" in m for _, m in app.lines), "失败时日志里没有谎报“已清理完成”")

    app, calls = run_finish((["a.exe"], [], [], [], []), None, backup=None, log=None)
    check(calls and calls[0][0] == "showerror", "复检出错时不当作成功")
    check(app.buttons is True, "复检出错时按钮恢复可用，界面不卡住")

    # 统计卡片：总数等于各项之和（含计划任务）
    r = ScanReport(is_admin=True, processes=["p"], services=["s"], registry_keys=["r"],
                   directories=["d"], scheduled_tasks=["t1", "t2"])
    src = open(gui.__file__, encoding="utf-8").read()
    check("card_task_val" in src and "report.scheduled_tasks" in src, "界面有计划任务卡片")
    parts = len(r.processes) + len(r.services) + len(r.registry_keys) + len(r.scheduled_tasks) + len(r.directories)
    check(parts == r.total_threats, "五张卡片加起来等于总数")

    # 提权被拒绝时要有提示
    box = FakeMessagebox()
    gui.messagebox = box
    gui.elevate = lambda: False
    gui.ModernGUI._do_elevate(object())
    check(box.calls and box.calls[0][0] == "showwarning" and "UAC" in box.calls[0][2], "UAC 被拒绝时弹出提示")

    def broken():
        raise OSError("ShellExecute 失败")
    box = FakeMessagebox()
    gui.messagebox = box
    gui.elevate = broken
    gui.ModernGUI._do_elevate(object())
    check(box.calls and box.calls[0][0] == "showerror", "提权出错时弹出错误提示")

    # 检查更新：版本号解析和比较
    html = (
        '<a href="Remove-OfficePlus-GUI-v1.9.2.exe">x</a>'
        '<a href="Remove-OfficePlus-GUI-v1.10.0.exe">x</a>'
        '<a href="Remove-OfficePlus-GUI-v1.3.0.exe">x</a>'
    )
    check(updater.parse_latest_version(html) == "1.10.0", "下载页里有多个版本时取最高版本")
    check(updater.parse_latest_version("<html></html>") is None, "下载页里没有 exe 文件名时返回 None")
    check(updater.is_newer("1.10.0", "1.9.9"), "1.10.0 比 1.9.9 新")
    check(not updater.is_newer("1.3.0", "1.3.0"), "版本相同不算更新")
    check(not updater.is_newer("1.2.9", "1.3.0"), "旧版本不算更新")
    check(not updater.is_newer("abc", "1.3.0"), "版本号格式不对时不算更新")

    # 检查更新：抓取下载页（用本机临时 HTTP 服务，不访问外网）
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class UpdateHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<html></html>" if self.path == "/empty" else html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), UpdateHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        check(updater.fetch_latest_version(url=base + "/") == "1.10.0", "能从下载页抓取并解析最新版本")
        try:
            updater.fetch_latest_version(url=base + "/empty")
            failed = False
        except ValueError:
            failed = True
        check(failed, "下载页没有版本信息时报错而不是当作最新版")
    finally:
        server.shutdown()
        server.server_close()

    # 检查更新：GUI 提示与打开下载页
    def run_update_check(latest, answer=True):
        box = FakeMessagebox()
        box.answer = answer
        gui.messagebox = box
        app = FakeApp()
        gui.ModernGUI._on_update_checked(app, latest)
        return app, box.calls

    current = gui.__version__
    newer = f"{int(current.split('.')[0]) + 1}.0.0"

    app, calls = run_update_check(newer, answer=True)
    check(calls and calls[0][0] == "askyesno" and newer in calls[0][2], "发现新版本时弹窗询问")
    check(app.opened_download, "用户同意后打开下载页")
    check(any("[更新]" in m for _, m in app.lines), "检查更新结果写进日志")

    app, calls = run_update_check(newer, answer=False)
    check(calls and calls[0][0] == "askyesno", "发现新版本时弹窗询问")
    check(not app.opened_download, "用户拒绝时不打开下载页")

    app, calls = run_update_check(current, answer=True)
    check(not calls, "已是最新版本时不弹窗")
    check(not app.opened_download, "已是最新版本时不打开下载页")

    if FAILS:
        print(f"\n{len(FAILS)} 项检查失败")
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
