"""从阿里云 OSS 同步看板所需数据到 Streamlit 临时工作目录。

OSS 仍然保存私有对象；程序使用 Streamlit Secrets 中的只读凭证下载对象，
并把对象键按原目录结构写入项目目录。现有分析模块继续读取本地 Path，
因此不需要把所有 pandas/Excel 读取逻辑改写成远程流读取。
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Mapping, Any
from urllib.parse import unquote

from .config import PROJECT_DIR


MANIFEST_NAME = ".oss_data_manifest.json"
ALLOWED_SUFFIXES = {".csv", ".xlsx", ".xls", ".json", ".ndjson"}

# 这些文件是当前三个平台看板/余额计算的隐含输入，不包括可选的旧版成本工作簿。
REQUIRED_FILES = (
    "补充资料.xlsx",
    "美团外卖推广充值记录.xlsx",
    "学习输出/美团商品名称确认结果.xlsx",
    "outputs/meituan_bounds/costs.json",
)

SYNC_DIRECTORY_PREFIXES = ("源数据报表/", "补充资料/", "学习输出/", "outputs/")
SYNC_ROOT_FILES = {
    "补充资料.xlsx",
    "补充资料_成本日期更新版.xlsx",
    "美团外卖推广充值记录.xlsx",
}


class OSSDataError(RuntimeError):
    """OSS 配置、下载或本地数据结构不满足看板要求。"""


def _value(settings: Mapping[str, Any], key: str, default: Any = None) -> Any:
    value = settings.get(key, default)
    if value is None:
        return default
    if isinstance(value, str) and not value.strip():
        return default
    return value


def _local_data_ready(project_dir: Path) -> bool:
    source_dir = project_dir / "源数据报表"
    supplement = project_dir / "补充资料.xlsx"
    return source_dir.is_dir() and any(source_dir.rglob("*")) and supplement.is_file()


def _missing_required(project_dir: Path) -> list[str]:
    missing = [name for name in REQUIRED_FILES if not (project_dir / name).is_file()]
    source_dir = project_dir / "源数据报表"
    if not source_dir.is_dir() or not any(source_dir.rglob("*")):
        missing.insert(0, "源数据报表/（至少包含一个报表文件）")
    return missing


def _normalise_prefix(prefix: str | None) -> str:
    value = (prefix or "").strip().replace("\\", "/").strip("/")
    return f"{value}/" if value else ""


def _relative_object_key(object_key: str, prefix: str) -> str:
    key = unquote(object_key).replace("\\", "/")
    if prefix and not key.startswith(prefix):
        raise OSSDataError(f"OSS 对象不在指定前缀下：{object_key}")
    relative = key[len(prefix):].lstrip("/")
    parts = PurePosixPath(relative).parts
    if not relative or any(part in {"", ".", ".."} for part in parts):
        raise OSSDataError(f"OSS 对象路径不安全：{object_key}")
    return "/".join(parts)


def _destination(project_dir: Path, relative_key: str) -> Path:
    root = project_dir.resolve()
    destination = (project_dir / Path(*PurePosixPath(relative_key).parts)).resolve()
    if destination != root and root not in destination.parents:
        raise OSSDataError(f"OSS 对象不能写入项目目录之外：{relative_key}")
    return destination


def _is_syncable(relative_key: str) -> bool:
    """只同步当前分析链路使用的目录和根目录支持文件。"""
    return relative_key in SYNC_ROOT_FILES or relative_key.startswith(SYNC_DIRECTORY_PREFIXES)


def _bucket(settings: Mapping[str, Any]):
    try:
        import oss2
    except ImportError as error:  # pragma: no cover - 部署环境安装依赖后不会触发
        raise OSSDataError("缺少 oss2 依赖，请先安装 requirements-public.txt") from error

    endpoint = _value(settings, "endpoint")
    bucket_name = _value(settings, "bucket") or _value(settings, "bucket_name")
    access_key_id = _value(settings, "access_key_id")
    access_key_secret = _value(settings, "access_key_secret")
    security_token = _value(settings, "security_token")
    region = _value(settings, "region")
    missing = [
        name
        for name, value in {
            "endpoint": endpoint,
            "bucket/bucket_name": bucket_name,
            "access_key_id": access_key_id,
            "access_key_secret": access_key_secret,
        }.items()
        if not value
    ]
    if missing:
        raise OSSDataError(f"OSS Secrets 缺少字段：{', '.join(missing)}")

    auth = (
        oss2.StsAuth(access_key_id, access_key_secret, security_token)
        if security_token
        else oss2.Auth(access_key_id, access_key_secret)
    )
    kwargs = {"region": region} if region else {}
    return oss2.Bucket(auth, endpoint, bucket_name, **kwargs)


def _read_manifest(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def sync_oss_data(
    settings: Mapping[str, Any] | None,
    project_dir: Path = PROJECT_DIR,
    force: bool = False,
) -> str:
    """确保本地存在看板数据，返回当前数据版本。

    参数 settings 是 ``st.secrets["oss"]`` 对应的字典，建议包含：
    endpoint、bucket、access_key_id、access_key_secret、region、prefix、data_version。
    ``data_version`` 更新时会重新同步；这样可以避免每次 Streamlit 控件交互都下载整套报表。

    没有 OSS Secrets 时，如果本地已有数据则继续支持本地运行；如果本地也没有数据，
    则抛出清晰错误，避免页面只显示“没有提供门店日报文件”。
    """
    project_dir = project_dir.resolve()
    manifest_path = project_dir / MANIFEST_NAME

    if settings is None:
        if _local_data_ready(project_dir):
            missing = _missing_required(project_dir)
            if missing:
                raise OSSDataError("本地数据缺少看板依赖：" + "、".join(missing))
            return "local"
        raise OSSDataError(
            "未找到本地数据，也没有配置 OSS Secrets；请在 Streamlit Cloud 的 Secrets 中配置 [oss]。"
        )

    version = str(_value(settings, "data_version", "v1"))
    prefix = _normalise_prefix(_value(settings, "prefix", ""))
    manifest = _read_manifest(manifest_path)
    if (
        not force
        and manifest
        and manifest.get("data_version") == version
        and not _missing_required(project_dir)
    ):
        return version

    bucket = _bucket(settings)
    try:
        import oss2

        iterator = (
            oss2.ObjectIteratorV2(bucket, prefix=prefix)
            if hasattr(oss2, "ObjectIteratorV2")
            else oss2.ObjectIterator(bucket, prefix=prefix)
        )
        object_keys = []
        for obj in iterator:
            key = str(obj.key)
            # 跳过 OSS 控制台生成的目录占位对象，例如 data/
            if key.endswith("/"):
                continue
            relative_key = _relative_object_key(key, prefix)
            if key.endswith("/") or Path(relative_key).suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            if Path(relative_key).name.startswith("~$"):
                continue
            if not _is_syncable(relative_key):
                continue
            object_keys.append((key, relative_key))
    except Exception as error:  # OSS SDK 异常类型跨版本不完全一致
        raise OSSDataError(f"列出 OSS 数据对象失败：{error}") from error

    if not object_keys:
        raise OSSDataError(
            f"OSS 前缀 {prefix or '（根目录）'} 下没有找到可下载的数据文件。"
        )

    downloaded = []
    try:
        for object_key, relative_key in object_keys:
            destination = _destination(project_dir, relative_key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_name(destination.name + ".part")
            temporary.unlink(missing_ok=True)
            bucket.get_object_to_file(object_key, str(temporary))
            temporary.replace(destination)
            downloaded.append(relative_key)
    except Exception as error:
        raise OSSDataError(f"下载 OSS 数据失败：{relative_key}；{error}") from error

    missing = _missing_required(project_dir)
    if missing:
        raise OSSDataError(
            "OSS 数据已下载，但当前代码仍缺少必要文件：" + "、".join(missing)
        )

    manifest_path.write_text(
        json.dumps(
            {
                "data_version": version,
                "prefix": prefix,
                "object_count": len(downloaded),
                "objects": downloaded,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return version

