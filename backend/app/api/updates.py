"""A request mailbox, never Docker access or command execution inside the web app."""

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.dependencies import CurrentUser
from app.core.config import settings

router = APIRouter(prefix="/api/studio/updates")
TAG = r"^v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$"
MAINTENANCE = {"draining", "installing", "rolling_back", "recovery_required"}
BUSY = MAINTENANCE | {"preparing"}
PHASES = BUSY | {"idle", "done", "failed", "checking_error"}


class UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[str, StringConstraints(pattern=TAG)]


def read_state() -> dict:
    try:
        if not settings.update_status_path.is_file():
            return {}
        with settings.update_status_path.open("rb") as file:
            value = json.loads(file.read(4096))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def status() -> dict:
    state = read_state()
    phase = state.get("phase")

    def tag(value):
        return value if isinstance(value, str) and re.fullmatch(TAG, value) else None

    return {
        "enabled": bool(
            settings.update_admin_user_id
            and settings.update_inbox.is_dir()
            and state.get("current")
            and isinstance(phase, str)
            and phase in PHASES
        ),
        "current": tag(state.get("current")) or settings.app_version,
        "available": tag(state.get("available")),
        "phase": phase if isinstance(phase, str) and phase in PHASES else "idle",
        "queued": (settings.update_inbox / "request.json").exists(),
    }


def maintenance() -> bool:
    if not settings.update_admin_user_id:
        return False
    state = read_state()
    return state.get("phase") in MAINTENANCE


@router.get("")
async def check(user: CurrentUser):
    if user.id != settings.update_admin_user_id:
        return {
            "enabled": False,
            "current": settings.app_version,
            "available": None,
            "phase": "idle",
            "queued": False,
        }
    return status()


@router.post("", status_code=202)
async def request(body: UpdateRequest, user: CurrentUser):
    if user.id != settings.update_admin_user_id:
        raise HTTPException(status_code=403, detail="仅指定的管理员能请求更新")
    current = status()
    if not current["enabled"]:
        raise HTTPException(status_code=503, detail="服务器未启用更新服务")
    if current["queued"] or current["phase"] in BUSY or current["available"] != body.version:
        raise HTTPException(status_code=409, detail="版本已变化或有更新在进行，请刷新后重试")
    path = settings.update_inbox
    temp = None
    try:
        # Atomic publish without replacing an already queued request.
        with tempfile.NamedTemporaryFile(dir=path, delete=False) as file:
            temp = Path(file.name)
            file.write(body.model_dump_json().encode())
            file.flush()
            os.fsync(file.fileno())
        os.link(temp, path / "request.json", follow_symlinks=False)
    except FileExistsError:
        raise HTTPException(status_code=409, detail="已有更新请求") from None
    except OSError:
        raise HTTPException(status_code=503, detail="服务器暂时无法接收更新请求") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return {"queued": True}
