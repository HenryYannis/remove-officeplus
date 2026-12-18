"""检查图形界面的清理结果提示是否如实（不弹窗、不碰系统，任何系统都能跑）。

- 清理完成弹窗按复检结果区分：全部清除 / 部分完成 / 失败，并显示备份和日志路径；
- 统计卡片包含计划任务，各项加起来等于总数；
- 点「提权」被 UAC 拒绝时有提示，而不是什么都不发生；
- 检查更新优先调用 GitHub Releases API，失败时回退解析下载页；有新版打开下载页，已是最新或失败时弹窗提示；
  启动时不再自动检查更新。
没有 tkinter 或 winreg 的环境（如 Linux）会用假模块代替，只测逻辑。
"""
import importlib
import importlib.util
import os
import re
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
        self.answer = False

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
    """只带测试用到的属性，不创建窗口。"""

    def __init__(self):
        self.lines = []
        self.rescanned = None
        self.status_label = FakeLabel()
        self.buttons = None
        self.opened_download = False
        self.last_report = None
        self.is_admin_user = True
        self.nuked = False

    def start_nuke(self):
        self.nuked = True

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
        '<a href="Remove-OfficePlus-v1.9.2.exe">x</a>'
        '<a href="Remove-OfficePlus-v1.10.0.exe">x</a>'
        '<a href="Remove-OfficePlus-v1.3.0.exe">x</a>'
    )
    check(updater.parse_latest_version(html) == "1.10.0", "下载页里有多个版本时取最高版本")
    check(
        updater.parse_latest_version('<a href="Remove-OfficePlus-GUI-v9.9.9.exe">x</a>') is None,
        "不再识别旧版带 -GUI 的文件名",
    )
    check(updater.parse_latest_version("<html></html>") is None, "下载页里没有 exe 文件名时返回 None")
    check(updater.is_newer("1.10.0", "1.9.9"), "1.10.0 比 1.9.9 新")
    check(not updater.is_newer("1.3.0", "1.3.0"), "版本相同不算更新")
    check(not updater.is_newer("1.2.9", "1.3.0"), "旧版本不算更新")
    check(not updater.is_newer("abc", "1.3.0"), "版本号格式不对时不算更新")
    check(
        updater.parse_github_release_version('{"tag_name": "v1.10.0"}') == "1.10.0",
        "能从 GitHub Release 的 tag_name 解析版本号",
    )
    try:
        updater.parse_github_release_version('{"name": "v1.10.0"}')
        failed = False
    except ValueError:
        failed = True
    check(failed, "GitHub Release 缺少 tag_name 时报错")

    # 检查更新：用本机临时 HTTP 服务模拟 GitHub API 和下载页，不访问外网
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class UpdateHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/release":
                body = b'{"tag_name": "v1.10.0"}'
                content_type = "application/json; charset=utf-8"
            elif self.path == "/bad-release":
                body = b'{"name": "broken"}'
                content_type = "application/json; charset=utf-8"
            elif self.path == "/empty":
                body = b"<html></html>"
                content_type = "text/html; charset=utf-8"
            else:
                body = html.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), UpdateHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        check(updater.fetch_github_latest_version(url=base + "/release") == "1.10.0", "能从 GitHub API 获取最新版本")
        check(
            updater.fetch_latest_version(mirror_url=base + "/empty", api_url=base + "/release") == "1.10.0",
            "优先使用 GitHub API 的版本号",
        )
        check(
            updater.fetch_latest_version(mirror_url=base + "/", api_url=base + "/bad-release") == "1.10.0",
            "GitHub API 失败时回退到下载页解析版本",
        )
        try:
            updater.fetch_latest_version(mirror_url=base + "/empty", api_url=base + "/bad-release")
            failed = False
        except RuntimeError as e:
            failed = "GitHub API" in str(e) and "下载页" in str(e)
        check(failed, "GitHub API 和下载页都失败时报错并写明两边原因")
    finally:
        server.shutdown()
        server.server_close()

    # 检查更新：点击后直接跳转或弹窗提示
    def run_update_check(latest, error=None):
        box = FakeMessagebox()
        gui.messagebox = box
        app = FakeApp()
        gui.ModernGUI._on_update_checked(app, latest, error)
        return app, box.calls

    current = gui.__version__
    newer = f"{int(current.split('.')[0]) + 1}.0.0"

    app, calls = run_update_check(newer)
    check(app.opened_download, "发现新版本时打开下载页")
    check(not calls, "发现新版本时直接跳转，不额外弹窗")
    check(any("发现新版本" in m for _, m in app.lines), "发现新版本写进日志")

    app, calls = run_update_check(current)
    check(not app.opened_download, "已是最新版本时不打开下载页")
    check(calls and calls[0][0] == "showinfo" and current in calls[0][2], "已是最新版本时弹窗提示")

    app, calls = run_update_check(None, error="网络不可用")
    check(not app.opened_download, "检查更新失败时不打开下载页")
    check(calls and calls[0][0] == "showwarning" and "网络不可用" in calls[0][2], "检查更新失败时弹窗提示原因")

    # 清理前检查扫描结果：干净时只提示无需清理，有残留时才进入确认
    box = FakeMessagebox()
    gui.messagebox = box
    clean_app = FakeApp()
    clean_app.last_report = clean
    gui.ModernGUI.confirm_nuke(clean_app)
    check(box.calls and box.calls[0][0] == "showinfo" and box.calls[0][1] == "无需清理", "未发现残留时提示无需清理")
    check(not clean_app.nuked, "未发现残留时不执行清理")

    box = FakeMessagebox()
    box.answer = False
    gui.messagebox = box
    dirty_app = FakeApp()
    dirty_app.last_report = left
    gui.ModernGUI.confirm_nuke(dirty_app)
    check(box.calls and box.calls[0][0] == "askyesno", "发现残留时仍弹出清理确认")
    check(not dirty_app.nuked, "用户取消时不执行清理")

    box = FakeMessagebox()
    gui.messagebox = box
    empty_app = FakeApp()
    gui.ModernGUI.confirm_nuke(empty_app)
    check(box.calls and box.calls[0][0] == "showinfo" and box.calls[0][1] == "请稍候", "扫描尚未完成时提示稍候")

    # 右下角入口：手动检查更新，启动时不再自动检查
    check("下载最新版" not in src, "右下角不再显示「下载最新版」")
    check("text=\"检查更新\"" in src, "右下角显示「检查更新」")
    check(not re.search(r"self\.after\([^)]*start_update_check", src), "启动时不再自动检查更新")

    # 窗口图标：和 exe 共用同一个 .ico
    class FakeIconApp:
        def __init__(self):
            self.icon = None

        def iconbitmap(self, icon):
            self.icon = icon

    icon_app = FakeIconApp()
    gui.ModernGUI._set_window_icon(icon_app)
    check(icon_app.icon and os.path.exists(icon_app.icon), "窗口启动时加载与 exe 共用的图标文件")
    check(icon_app.icon.endswith(os.path.join("assets", "icon.ico")), "窗口图标指向 assets/icon.ico")

    if FAILS:
        print(f"\n{len(FAILS)} 项检查失败")
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
