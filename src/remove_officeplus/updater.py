"""检查是否有新版本：优先 GitHub Releases API，访问不了 GitHub 时回退到国内下载页。"""
import json
import re
import urllib.request

from . import DOWNLOAD_URL, EXE_NAME, __version__

GITHUB_REPO = "HenryYannis/remove-officeplus"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
DEFAULT_TIMEOUT = 8
_MAX_RESPONSE_BYTES = 2_000_000

# 下载页里 exe 文件名形如 {EXE_NAME}-v<版本号>.exe
_EXE_VERSION_RE = re.compile(rf"{re.escape(EXE_NAME)}-v(\d+(?:\.\d+)*)\.exe", re.IGNORECASE)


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


def parse_github_release_version(payload):
    """从 GitHub Releases API 返回的 JSON 里取出 tag_name 并解析版本号。"""
    try:
        data = json.loads(payload)
    except (TypeError, ValueError) as e:
        raise ValueError(f"GitHub API 返回的不是有效 JSON：{e}") from e
    tag = data.get("tag_name") if isinstance(data, dict) else None
    version = parse_version(tag)
    if version is None:
        raise ValueError("GitHub Release 里没有可识别的版本号")
    return ".".join(str(part) for part in version)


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


def _read_text(url, headers, timeout):
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(_MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")


def fetch_github_latest_version(url=GITHUB_LATEST_API, timeout=DEFAULT_TIMEOUT):
    """调用 GitHub Releases API 获取最新正式版版本号。"""
    payload = _read_text(url, {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{EXE_NAME}/{__version__}",
    }, timeout)
    return parse_github_release_version(payload)


def fetch_mirror_latest_version(url=DOWNLOAD_URL, timeout=DEFAULT_TIMEOUT):
    """抓取国内下载页，从 exe 文件名解析最新版本号。"""
    html = _read_text(url, {"User-Agent": f"{EXE_NAME}/{__version__}"}, timeout)
    latest = parse_latest_version(html)
    if latest is None:
        raise ValueError(f"下载页里没有找到 {EXE_NAME}-v*.exe 文件名")
    return latest


def fetch_latest_version(mirror_url=DOWNLOAD_URL, timeout=DEFAULT_TIMEOUT, api_url=GITHUB_LATEST_API):
    """返回最新版本号：优先 GitHub API，失败时回退到下载页；两种方式都失败则抛出异常。"""
    errors = []
    try:
        return fetch_github_latest_version(api_url, timeout=timeout)
    except Exception as e:
        errors.append(f"GitHub API：{e}")
    try:
        return fetch_mirror_latest_version(mirror_url, timeout=timeout)
    except Exception as e:
        errors.append(f"下载页：{e}")
    raise RuntimeError("；".join(errors))
