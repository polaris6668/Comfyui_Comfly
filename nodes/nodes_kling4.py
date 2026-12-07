"""Comfly adapter for the native Kling 4.0 / Flash video APIs."""
import base64
from collections import Counter
from io import BytesIO
import json
import mimetypes
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
from uuid import uuid4

import av
import folder_paths
import requests
from comfy.model_management import throw_exception_if_processing_interrupted as check_interrupt
from comfy.utils import ProgressBar

from ..comfly_config import get_config
from ..utils import tensor2pil
from .nodes_seedance25 import download, json_response

BASE = "https://ai.comfly.org"
MODELS = {"kling-video-4.0": "kling-4.0", "kling-video-4.0-flash": "kling-4.0-flash"}
ROUTES = {"文生视频": "text-to-video", "图生视频 / 关键帧": "image-to-video", "全能参考": "omni-video", "视频编辑": "omni-video"}
RATIOS = ("auto", "16:9", "9:16", "1:1", "21:9", "4:3", "3:4", "adaptive")
FRAMES = ("first_frame", "middle_frame", "last_frame")
IMAGES = (*FRAMES, "refer_image")
VIDEOS = ("base_video", "feature_video")
MEDIA = (*IMAGES, *VIDEOS, "element", "voice")
ORDER = ("first_frame", "middle_frame", "refer_image", "last_frame", *VIDEOS, "element", "voice")
VIDEO_PORTS = ("base_video", *(f"feature_video_{i}" for i in range(1, 6)))
REF_IMAGE_PORTS = tuple(f"refer_image_{i}" for i in range(1, 11))
MATCH_SOURCE_DURATION = "自适应（原片时长）"


def web_url(value):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return False
    url = urlsplit(value)
    return url.scheme in ("http", "https") and bool(url.hostname) and url.username is None


def parse_assets(value):
    try:
        assets = json.loads(value) if value.strip() else []
    except json.JSONDecodeError as exc:
        raise ValueError(f"assets_json 格式错误（第 {exc.lineno} 行，第 {exc.colno} 列）。") from None
    if not isinstance(assets, list):
        raise ValueError("assets_json 必须是 JSON 数组。")
    for i, item in enumerate(assets, 1):
        role = item.get("type") if isinstance(item, dict) else None
        if role not in MEDIA:
            raise ValueError(f"assets_json 第 {i} 项的 type 不受支持。")
        field = f"{role}_id" if role in ("element", "voice") else "url"
        if set(item) - {"type", "id", field}:
            raise ValueError(f"assets_json 第 {i} 项仅支持 type、id 和 {field}。")
        val = item.get(field)
        if not (web_url(val) if field == "url" else isinstance(val, str) and bool(val.strip())):
            raise ValueError(f"assets_json 第 {i} 项需要有效的 {field}；链接须为可公开访问的 HTTP(S)。")
    return assets


def local_assets(slots):
    assets = []
    for role in IMAGES:
        image = slots.get(role)
        if image is None:
            continue
        if image.ndim != 4 or not len(image) or (role in ("first_frame", "last_frame") and len(image) != 1):
            raise ValueError(f"{role} 需要有效 IMAGE；首帧、尾帧各只能传 1 张。")
        assets.extend({"type": role, "_local": image[i:i + 1]} for i in range(len(image)))
    for port in REF_IMAGE_PORTS:
        image = slots.get(port)
        if image is None:
            continue
        if image.ndim != 4 or len(image) != 1:
            raise ValueError(f"{port} 只接 1 张图；批次请接 refer_image。")
        assets.append({"type": "refer_image", "_local": image})
    for port in VIDEO_PORTS:
        if slots.get(port) is not None:
            role = "base_video" if port == "base_video" else "feature_video"
            assets.append({"type": role, "_local": slots[port]})
    return assets


def plan_request(model, mode, prompt, duration, resolution, aspect_ratio, dynamic_range, audio,
                 watermark, assets_json="", callback_url="", external_task_id="", **slots):
    if model not in MODELS or mode not in ROUTES:
        raise ValueError("未知的可灵模型或模式。")
    flash = model.endswith("-flash")
    route = ROUTES[mode]
    prompt = prompt.strip()
    ascii_count = sum(c.isascii() for c in prompt)
    if not prompt or ascii_count / 26000 + (len(prompt) - ascii_count) / 11000 > 1:
        raise ValueError("提示词不能为空；英文最多 26,000 字符，非英文最多 11,000，混合按比例折算。")
    limit = 20 if flash else 30
    if duration == MATCH_SOURCE_DURATION:
        if mode != "视频编辑":
            raise ValueError("自适应（原片时长）仅用于视频编辑。")
    elif type(duration) is not int or (duration != 0 and not 3 <= duration <= limit):
        raise ValueError(f"时长应为 3–{limit} 秒；0 交由模型决定。")
    if resolution not in (("720p",) if flash else ("720p", "1080p", "4k")):
        raise ValueError("Flash 仅支持 720p；标准版支持 720p、1080p 和 4k。")
    if dynamic_range not in ("sdr", "hdr") or (dynamic_range == "hdr" and (flash or resolution == "720p")):
        raise ValueError("HDR 仅支持标准版的 1080p 或 4k。")
    if aspect_ratio not in RATIOS or (route == "text-to-video" and aspect_ratio == "adaptive"):
        raise ValueError("画幅不受支持；adaptive 仅用于全能参考或视频编辑。")
    if audio not in ("native", "original") or (audio == "original" and route != "omni-video"):
        raise ValueError("保留原声仅用于全能参考或视频编辑。")
    assets = parse_assets(assets_json) + local_assets(slots)
    counts = Counter(a["type"] for a in assets)
    allowed = {"text-to-video": (), "image-to-video": FRAMES, "omni-video": MEDIA}[route]
    if flash:
        allowed = set(allowed) - {"middle_frame", "last_frame", "voice"}
    unsupported = counts.keys() - set(allowed)
    if unsupported:
        raise ValueError(f"该模型/模式不支持：{', '.join(sorted(unsupported))}。请清空相关输入或切换模式。")
    if route == "image-to-video" and not assets:
        raise ValueError("图生视频至少需要一张关键帧；Flash 仅支持首帧。")
    if mode == "视频编辑" and counts["base_video"] != 1:
        raise ValueError("视频编辑必须提供 1 段待编辑视频 base_video。")
    if any(counts[r] > 1 for r in ("first_frame", "last_frame", "base_video")):
        raise ValueError("首帧、尾帧和待编辑视频各不得超过 1 项。")
    video_count = sum(counts[r] for r in VIDEOS)
    if (sum(counts[r] for r in IMAGES) > 10 or video_count > 5 or counts["element"] > 7
            or counts["voice"] > 3 or len(assets) > 15):
        raise ValueError("素材超限：图 ≤10、视频 ≤5、主体 ≤7、音色 ≤3，合计 ≤15；视频主体另有平台限制。")
    if audio == "original" and (not video_count or counts["voice"]):
        raise ValueError("保留原声至少需要一段视频，且不能同时指定音色。")
    assets.sort(key=lambda item: ORDER.index(item["type"]))
    used = set()
    for item in assets:
        if "id" in item:
            ident = item["id"]
            if not isinstance(ident, str) or not ident or any(c.isspace() for c in ident) or ident in used:
                raise ValueError("素材 id 必须是无空白的非空字符串，在任务内不得重复。")
            used.add(ident)
    idx = Counter()
    for item in assets:
        kind = item["type"]
        group = "image" if kind in IMAGES else "video" if kind in VIDEOS else kind
        if kind == "first_frame" and flash and route == "image-to-video":
            if "id" in item:
                raise ValueError("Flash 的独立图生视频接口不接收首帧 id；请删除 id。")
            continue
        idx[group] += 1
        if "id" not in item:
            while f"{group}_{idx[group]}" in used:
                idx[group] += 1
            item["id"] = f"{group}_{idx[group]}"
            used.add(item["id"])
    settings = {"resolution": resolution}
    if duration and duration != MATCH_SOURCE_DURATION:
        settings["duration"] = duration
    if not flash:
        settings["dynamic_range"] = dynamic_range
    if route != "image-to-video" and aspect_ratio != "auto":
        settings["aspect_ratio"] = aspect_ratio
    if route == "omni-video":
        settings["audio"] = audio
    options = {"watermark_info": {"enabled": watermark}}
    if callback_url.strip():
        if not web_url(callback_url.strip()):
            raise ValueError("callback_url 必须是有效的 HTTP(S) URL。")
        options["callback_url"] = callback_url.strip()
    if external_task_id.strip():
        options["external_task_id"] = external_task_id.strip()
    payload = {"settings": settings, "options": options}
    if route == "text-to-video":
        payload["prompt"] = prompt
    else:
        payload["contents"] = [{"type": "prompt", "text": prompt}, *assets]
    return f"/kling/{route}/{MODELS[model]}", payload


def prepare_local(item, limit, video_seconds):
    role, value = item["type"], item.pop("_local")
    if role in IMAGES:
        _, h, w, _ = value.shape
        if min(w, h) < 300 or not 0.4 <= w / h <= 2.5:
            raise ValueError(f"{role} 图片宽高须 ≥300px，宽高比须为 2:5–5:2。")
        with BytesIO() as buf:
            tensor2pil(value)[0].convert("RGB").save(buf, "PNG")
            png = buf.getvalue()
        if len(png) > 30_000_000:
            raise ValueError(f"{role} PNG 超过 30MB，请缩小尺寸、用 JPEG 公网 URL 或转压缩图。")
        item["url"] = base64.b64encode(png).decode("ascii")
        return None, video_seconds
    source = value.get_stream_source()
    if isinstance(source, BytesIO):
        size, ext = source.getbuffer().nbytes, ".mp4"
        source.seek(0)
    else:
        source = Path(source)
        size, ext = source.stat().st_size, source.suffix.lower()
    if ext not in (".mov", ".mp4") or not 0 < size <= 300_000_000:
        raise ValueError(f"{role} 需要有效的 MP4/MOV，文件大小须 ≤300MB。")
    media = BytesIO(source.getbuffer()) if isinstance(source, BytesIO) else str(source)
    with av.open(media, "r") as container:
        if not container.streams.video or not {"mp4", "mov"}.intersection(container.format.name.split(",")):
            raise ValueError(f"{role} 不是有效的 MP4/MOV 视频。")
        stream = container.streams.video[0]
        w, h = stream.width, stream.height
        fps = float(stream.average_rate or 0)
        duration = float(stream.duration * stream.time_base) if stream.duration and stream.time_base else value.get_duration()
    if (not (700 <= min(w, h) <= max(w, h) <= 4553 and w * h <= 8_294_400 and 0.4 <= w / h <= 2.5)
            or not 24 <= fps <= 60 or not 3 <= duration <= limit + 0.001):
        raise ValueError(f"{role} 须为 MP4/MOV，≤300MB，24–60fps，3–{limit}s，宽高 700–4553px、面积 ≤8294400、宽高比 2:5–5:2。")
    if video_seconds + duration > limit + 0.001:
        raise ValueError(f"已连接的本地参考/编辑视频总时长超过 {limit}s。")
    return (source, ext), video_seconds + duration


def api_data(response, action):
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise RuntimeError(f"Comfly {action}：HTTP {response.status_code}，未返回 API JSON。")
    if not 200 <= response.status_code < 300:
        detail = body.get("message") or body.get("error") or "未提供详情"
        raise RuntimeError(f"Comfly {action}：HTTP {response.status_code}，{str(detail)[:500]}")
    if body.get("error") or body.get("code") not in (None, 0, "0"):
        detail = body.get("message") or body.get("error") or body.get("code") or "未提供详情"
        raise RuntimeError(f"Comfly {action}：{str(detail)[:500]}")
    return body.get("data")


def _source_size(source):
    if isinstance(source, Path):
        return source.stat().st_size
    if hasattr(source, "getbuffer"):
        return source.getbuffer().nbytes
    position = source.tell()
    source.seek(0, 2)
    size = source.tell()
    source.seek(position)
    return size


def _open_source(source):
    if isinstance(source, Path):
        return source.open("rb")
    return BytesIO(source.getvalue())


class MultipartUpload:
    """File-like multipart body whose read(n) never buffers the whole upload."""
    def __init__(self, source, filename, mime, boundary):
        preamble = (f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                    f"Content-Type: {mime}\r\n\r\n").encode("utf-8")
        suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
        self._parts = [BytesIO(preamble), source, BytesIO(suffix)]
        self._index = 0
        self._position = 0
        self._length = len(preamble) + _source_size(source) + len(suffix)

    def __len__(self):
        return self._length

    def read(self, amount=-1):
        if amount is None or amount < 0:
            amount = self._length - self._position
        remaining = min(amount, self._length - self._position)
        chunks = bytearray()
        while remaining and self._index < len(self._parts):
            chunk = self._parts[self._index].read(remaining)
            if not chunk:
                self._index += 1
                continue
            chunks.extend(chunk)
            remaining -= len(chunk)
            self._position += len(chunk)
        return bytes(chunks)


def upload_local_file(session, headers, prepared, label):
    """Stream a known-length multipart upload; retry only transient transport errors."""
    value, suffix = prepared
    name = f"kling4_{uuid4().hex}{suffix}"
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    last_error = None
    for attempt in range(3):
        check_interrupt()
        boundary = uuid4().hex
        try:
            with _open_source(value) as source:
                body = MultipartUpload(source, name, mime, boundary)
                upload_headers = {
                    **headers,
                    "Connection": "close",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Content-Length": str(len(body)),
                }
                response = session.post(BASE + "/v1/files", headers=upload_headers, data=body,
                                        timeout=(20, 300), allow_redirects=False)
            result = json_response(response, f"上传 {label}")
            url = result.get("url")
            if not web_url(url) or urlsplit(url).scheme != "https":
                raise RuntimeError(f"Comfly 上传 {label} 未返回 HTTPS 素材链接。")
            return url
        except (requests.exceptions.SSLError, requests.exceptions.Timeout,
                requests.exceptions.ConnectionError) as exc:
            last_error = exc
            if attempt == 2:
                break
            print(f"[Comfly Kling 4.0] {label} 上传遇到临时网络/TLS错误；{attempt + 1}/3 次失败，将从文件开头重试。")
            time.sleep(attempt + 1)
    raise RuntimeError(f"Comfly 上传 {label} 连续 3 次遇到网络/TLS错误（{type(last_error).__name__}）。"
                       "素材已通过本地校验，本次尚未提交视频生成任务；请检查到 ai.comfly.org 的网络或 TLS 代理后重试。") from last_error


def wait_for_task(session, headers, task_id):
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        check_interrupt()
        try:
            response = session.get(BASE + "/kling/tasks", headers=headers, params={"task_ids": task_id},
                                   timeout=(10, 25), allow_redirects=False)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            response = None
        if response is not None and response.status_code not in (429, 500, 502, 503, 504):
            try:
                data = api_data(response, f"查询 {task_id}")
            except RuntimeError as exc:
                if response.status_code == 200 and "未返回 API JSON" in str(exc):
                    print(f"[Comfly Kling 4.0] 任务 {task_id} 的状态接口暂时未返回 JSON；4 秒后重试查询。")
                    data = None
                else:
                    raise
            tasks = data.get("tasks") if isinstance(data, dict) and isinstance(data.get("tasks"), list) else data
            if isinstance(tasks, dict):
                tasks = [tasks]
            if isinstance(tasks, list):
                task = next((t for t in tasks if isinstance(t, dict) and str(t.get("id") or t.get("task_id")) == task_id), None)
            else:
                task = None
            if task is not None:
                status = str(task.get("status") or task.get("task_status") or "").strip().lower()
                if status in ("succeeded", "success", "completed", "succeed"):
                    output = next((v for v in (task.get("outputs") or [])
                                   if isinstance(v, dict) and v.get("type") == "video" and web_url(v.get("url"))), None)
                    if not output:
                        raise RuntimeError(f"任务 {task_id} 已成功，但未返回有效视频链接。任务详情：{json.dumps(task, ensure_ascii=False)[:1200]}")
                    return output, task
                if status not in ("submitted", "processing", "queued", "running", "pending", "in_progress"):
                    raise RuntimeError(f"Comfly 任务 {task_id}：{status or '未知状态'}；{str(task.get('message') or task.get('fail_reason') or '')[:500]}")
        for _ in range(4):
            check_interrupt()
            time.sleep(1)
    raise RuntimeError(f"等待任务 {task_id} 超过 30 分钟，云端任务可能仍在运行。请先查询，勿直接重提。")


class Comfly_Kling_Video_4:
    CATEGORY = "Comfly/Comfly_kling"
    DESCRIPTION = ("可灵 4.0 / Flash。一次执行仅提交当前模式；云端生成会计费。"
                   "参数以可灵官方文档为准；Comfly 部分路由的账号可用性尚未验证。")
    FUNCTION = "generate"
    RETURN_TYPES = ("VIDEO", "STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video", "video_url", "task_id", "watermark_url", "task_json")

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model": (list(MODELS),), "mode": (list(ROUTES),),
            "prompt": ("STRING", {"multiline": True, "default": ""}),
            "duration": ([0, *range(3, 31), MATCH_SOURCE_DURATION], {"default": 5,
                "tooltip": "0 = 模型自动；Flash 上限 20 秒。视频编辑可选自适应：本地原片四舍五入到整秒；公网原片由服务端推断。"}),
            "resolution": (["720p", "1080p", "4k"],),
            "aspect_ratio": (list(RATIOS), {"tooltip": "auto 不发送；图生视频不发送画幅；adaptive 仅限全能参考/视频编辑。"}),
            "dynamic_range": (["sdr", "hdr"],),
            "audio": (["native", "original"], {"tooltip": "默认生成配音；original 仅用于有输入视频且无音色 ID 的全能参考/编辑。"}),
            "watermark": ("BOOLEAN", {"default": False}),
        }, "optional": {
            "assets_json": ("STRING", {"multiline": True, "default": "", "tooltip": "公网素材或主体/音色 ID；格式见工作流便签。"}),
            "callback_url": ("STRING", {"default": "", "tooltip": "留空不发送。"}),
            "external_task_id": ("STRING", {"default": "", "tooltip": "留空自动生成并写入提交日志；连接中断时用它核查任务，勿复用。"}),
            "apikey": ("STRING", {"default": "", "tooltip": "推荐留空，由 COMFLY_API_KEY 或插件配置提供，勿把含密钥的工作流分享出去。"}),
            **{item: ("IMAGE",) for item in FRAMES},
            "refer_image": ("IMAGE", {"tooltip": "旧版批次口；单张参考图可分别接 refer_image_1 至 refer_image_10。"}),
            **{item: ("VIDEO",) for item in VIDEO_PORTS},
            **{item: ("IMAGE", {"tooltip": "单张参考图；用于全能参考或视频编辑。"}) for item in REF_IMAGE_PORTS},
        }}

    def generate(self, model, mode, prompt, duration, resolution, aspect_ratio, dynamic_range, audio,
                 watermark, assets_json="", callback_url="", external_task_id="", apikey="", **slots):
        route, payload = plan_request(model, mode, prompt, duration, resolution, aspect_ratio, dynamic_range,
                                      audio, watermark, assets_json, callback_url, external_task_id, **slots)
        key = apikey.strip() or os.getenv("COMFLY_API_KEY", "").strip() or str(get_config().get("api_key") or "").strip()
        if not key:
            raise RuntimeError("未配置 Comfly API Key。请设置 COMFLY_API_KEY、插件配置，或在节点填入 apikey。")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        seconds, pending = 0, []
        for item in payload.get("contents", []):
            if "_local" in item:
                check_interrupt()
                previous_seconds = seconds
                prepared, seconds = prepare_local(item, 20 if model.endswith("-flash") else 30, seconds)
                if duration == MATCH_SOURCE_DURATION and item["type"] == "base_video":
                    payload["settings"]["duration"] = int(seconds - previous_seconds + 0.5)
                if prepared is not None:
                    pending.append((item, prepared))
        progress = ProgressBar(3)
        with requests.Session() as session:
            for item, prepared in pending:
                check_interrupt()
                item["url"] = upload_local_file(session, {"Authorization": headers["Authorization"]}, prepared,
                                                item.get("id", item["type"]))
            check_interrupt()
            try:
                submit_options = payload.setdefault("options", {})
                if not submit_options.get("external_task_id"):
                    submit_options["external_task_id"] = f"comfly-kling4-{uuid4().hex}"
                external_id = submit_options["external_task_id"]
                print(f"[Comfly Kling 4.0] submitting external_task_id: {external_id}")
                data = api_data(session.post(BASE + route, headers=headers, json=payload,
                                             timeout=(120, 240), allow_redirects=False), f"提交 {model} ({route})")
            except requests.exceptions.RequestException as exc:
                raise RuntimeError(f"Comfly 提交连接异常（{type(exc).__name__}: {exc}）；external_task_id={external_id}；"
                                   "请先在 Comfly 任务记录中核查该 ID，再决定是否重跑。") from None
            task_id = data.get("id") if isinstance(data, dict) else None
            if not isinstance(task_id, str) or not task_id:
                raise RuntimeError("Comfly 提交未返回 data.id；不要盲目再次提交。")
            print(f"[Comfly Kling 4.0] task_id: {task_id}")
            progress.update_absolute(1)
            output, task = wait_for_task(session, headers, task_id)
        progress.update_absolute(2)
        url = output["url"]
        Path(folder_paths.get_temp_directory()).mkdir(parents=True, exist_ok=True)
        video = download(url, task_id)
        progress.update_absolute(3)
        return video, url, task_id, output.get("watermark_url") or "", json.dumps(task, ensure_ascii=False)
