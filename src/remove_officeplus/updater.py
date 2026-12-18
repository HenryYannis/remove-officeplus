"""检查下载页上是否有新版本。"""
import re
import urllib.request

from . import __version__, DOWNLOAD_URL

# 下载页里 exe 文件名形如 Remove-OfficePlus-GUI-v1.3.0.exe
_EXE_VERSION_RE = re.compile(r"Remove-OfficePlus-GUI-v(\d+(?:\.\d+)*)\.exe", re.IGNORECASE)


def parse_version(text):
    """把 "1.3.0" / "v1.3.0" 转成整数元组，格式不对返回 None。"""
    if not text:
        return None
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip(), re.IGNORECASE)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def parse_latest_version(html):
    """从下载页 HTML 里找出所有 exe 文件名中的最高版本号，找不到返回 None。"""
    versions = []
    for match in _EXE_VERSION_RE.finditer(html or ""):
        version = parse_version(match.group(1))
        if version is not None:
            versions.append(version)
    if not versions:
        return None
    return ".".join(str(part) for part in max(versions))


def is_newer(latest, current):
    """latest 是否比 current 新；任一版本号格式不对时返回 False。"""
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    if latest_parts is None or current_parts is None:
        return False
    length = max(len(latest_parts), len(current_parts))
    latest_parts += (0,) * (length - len(latest_parts))
    current_parts += (0,) * (length - len(current_parts))
    return latest_parts > current_parts


def fetch_latest_version(url=DOWNLOAD_URL, timeout=8):
    """抓取下载页并解析出最新版本号；网络错误或页面里没有版本信息时抛出异常。"""
    request = urllib.request.Request(url, headers={"User-Agent": f"Remove-OfficePlus/{__version__}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        html = response.read(2_000_000).decode("utf-8", errors="replace")
    latest = parse_latest_version(html)
    if latest is None:
        raise ValueError("下载页里没有找到 Remove-OfficePlus-GUI-v*.exe 文件名")
    return latest
