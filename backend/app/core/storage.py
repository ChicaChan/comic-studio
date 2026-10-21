"""统一将已验证的 PNG 写入本地资产目录，数据库回滚时由调用方清理。"""

import hashlib
from io import BytesIO
from uuid import uuid4

from PIL import Image

from app.core.config import settings
from app.models import Asset


def store_png(data: bytes, owner_id: int, kind: str) -> Asset:
    """验证真实格式和尺寸，文件名只由服务端生成。"""
    with Image.open(BytesIO(data)) as image:
        if image.format != "PNG":
            raise ValueError("资产必须是有效的 PNG 图片")
        image.load()
    settings.asset_directory.mkdir(parents=True, exist_ok=True)
    path = settings.asset_directory / f"{uuid4().hex}.png"
    try:
        path.write_bytes(data)
        # 大小、摘要和尺寸使用同一份实际落盘内容，不能使用预览或中间结果。
        stored_data = path.read_bytes()
        with Image.open(BytesIO(stored_data)) as stored_image:
            if stored_image.format != "PNG":
                raise ValueError("资产必须是有效的 PNG 图片")
            stored_image.load()
            width, height = stored_image.size
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return Asset(
        owner_id=owner_id,
        kind=kind,
        storage_path=str(path),
        mime="image/png",
        width=width,
        height=height,
        sha256=hashlib.sha256(stored_data).hexdigest(),
        bytes=len(stored_data),
    )
