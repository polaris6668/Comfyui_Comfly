"""Seedance 2.5 for the Comfly native-format video endpoint."""
import mimetypes
import os
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import uuid4

import av
import requests
import folder_paths
from comfy.model_management import throw_exception_if_processing_interrupted as check_interrupt
from comfy.utils import ProgressBar
from comfy_api.latest import VideoFromFile

from ..comfly_config import get_config
from ..utils import tensor2pil
from .nodes_doubao import _comfy_waveform_to_wav_bytes

BASE = "https://ai.comfly.org"
TASKS = BASE + "/seedance/v3/contents/generations/tasks"
MODEL = "doubao-seedance-2.5"
RATIOS = ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "adaptive")
RESOLUTIONS = ("720p", "480p", "1080p", "2k", "4k")
MEDIA = (("image", "ref_image", "IMAGE", 30), ("video", "video", "VIDEO", 10), ("audio", "audio", "AUDIO", 10))
MB = 1_000_000


def is_https(url):
    if not isinstance(url, str) or any(c.isspace() for c in url):
        return False
    p = urlsplit(url)
    return p.scheme == "https" and bool(p.hostname) and p.username is None and p.password is None


def plan_inputs(prompt, duration, ratio, resolution, seed, first_frame, last_frame, slots):
    if ratio not in RATIOS or resolution not in RESOLUTIONS:
        raise ValueError("画幅或分辨率不在允许列表中。")
    if type(duration) is not int or (duration != -1 and not 4 <= duration <= 30):
        raise ValueError("duration 仅支持 -1 或 4–30 的整数。")
    if type(seed) is not int or not -1 <= seed <= 2147483647:
        raise ValueError("seed 必须在 -1 至 2147483647 之间。")

    references = []
    for kind, prefix, _, limit in MEDIA:
        local = []
        for i in range(1, limit + 1):
            name = f"{prefix}{i}"
            value = slots.get(name)
            if value is None:
                continue
            if kind == "image":
                if value.ndim != 4 or not len(value):
                    raise ValueError(f"{name} 需要非空 IMAGE 批次。")
                local.extend((kind, f"reference_{kind}", name, value[j:j+1]) for j in range(len(value)))
            else:
                local.append((kind, f"reference_{kind}", name, value))
        count = len(local)
        if count > limit:
            raise ValueError(f"{kind} 参考素材 {count} 项，最多 {limit} 项；图像批次按实际张数计数。")
        references.extend(local)

    frames = [("image", name, name, value) for name, value in (("first_frame", first_frame), ("last_frame", last_frame)) if value is not None]
    if frames:
        if references:
            raise ValueError("首尾帧不能与参考图、视频或音频混接。")
        if first_frame is None:
            raise ValueError("Seedance 2.5 不支持单独提交原生尾帧。请同时连接 first_frame 和 last_frame，或将该图接到 ref_image 并在提示词描述结尾。")
        if any(value.ndim != 4 or len(value) != 1 for _, _, _, value in frames):
            raise ValueError("首帧和尾帧各只能是一张图，不能接图像批次。")
        return "Frames", frames
    if references:
        return "Omni", references
    if not prompt.strip():
        raise ValueError("未连接素材时，请填写文生视频提示词。")
    return "Text", []


def check_duration(kind, label, seconds, totals):
    if not 2 <= seconds <= 30:
        raise ValueError(f"{label} 时长 {seconds:.2f}s；单段须为 2–30s。")
    totals[kind] += seconds
    if totals[kind] > 30.001:
        raise ValueError(f"{kind} 本地素材总时长超过 30s。")


def prepare_local(kind, label, value, totals):
    if kind == "image":
        _, h, w, _ = value.shape
        if not (300 <= w <= 6000 and 300 <= h <= 6000 and 0.4 <= w / h <= 2.5):
            raise ValueError(f"{label} 图像 {w}×{h}；宽高各须为 300–6000，宽高比 0.4–2.5。")
        with BytesIO() as buf:
            tensor2pil(value)[0].convert("RGB").save(buf, "PNG")
            data = buf.getvalue()
        if len(data) >= 30 * MB:
            raise ValueError(f"{label} PNG 达到 30MB，请缩小图片或使用合规公网链接。")
        return data, ".png"
    if kind == "audio":
        waveform, rate = value["waveform"], int(value["sample_rate"])
        if rate <= 0 or waveform.ndim not in (1, 2, 3) or (waveform.ndim == 3 and len(waveform) != 1):
            raise ValueError(f"{label} 需要单段有效的 ComfyUI AUDIO。")
        check_duration(kind, label, waveform.shape[-1] / rate, totals)
        data = _comfy_waveform_to_wav_bytes(waveform, rate)
        if len(data) > 15 * MB:
            raise ValueError(f"{label} 转为 WAV 后超过 15MB。")
        return data, ".wav"

    source = value.get_stream_source()
    if isinstance(source, BytesIO):
        size = source.getbuffer().nbytes
        source.seek(0)
        ext = ".mp4"
    else:
        source = Path(source)
        ext = source.suffix.lower()
        if ext not in (".mp4", ".mov"):
            raise ValueError(f"{label} 只接受 MP4 / MOV。")
        size = source.stat().st_size
    if not 0 < size <= 200 * MB:
        raise ValueError(f"{label} 文件为空或超过 200MB。")
    with av.open(BytesIO(source.getbuffer()) if isinstance(source, BytesIO) else str(source)) as container:
        if not container.streams.video or not {"mp4", "mov"}.intersection(container.format.name.split(",")):
            raise ValueError(f"{label} 不是有效 MP4 / MOV 视频。")
        stream = container.streams.video[0]
        w, h = stream.width, stream.height
        fps = float(stream.average_rate or 0)
        if stream.codec_context.name not in ("h264", "hevc") or not 24 <= fps <= 60:
            raise ValueError(f"{label} 需为 H.264 / H.265、24–60 FPS。")
        if not (300 <= w <= 6000 and 300 <= h <= 6000 and 0.4 <= w / h <= 2.5 and 407696 <= w * h <= 8847360):
            raise ValueError(f"{label} 视频尺寸 {w}×{h} 不在支持范围内，请先转为标准 480p/720p/1080p/4K。")
    seconds = float(value.get_duration())
    check_duration(kind, label, seconds, totals)
    return source, ext


def json_response(response, action):
    try:
        body = response.json()
    except ValueError:
        raise RuntimeError(f"Comfly {action}：HTTP {response.status_code}，未返回 JSON。") from None
    if not isinstance(body, dict):
        raise RuntimeError(f"Comfly {action}：响应格式异常。")
    if not 200 <= response.status_code < 300:
        raise RuntimeError(f"Comfly {action}：HTTP {response.status_code}；{error_detail(body)}")
    return body


def error_detail(body):
    error = body.get("error") or body.get("fail_reason") or body.get("message") or "未提供错误详情"
    if isinstance(error, dict):
        error = f"{error.get('code', '')} {error.get('message', '')}".strip()
    return str(error)[:500]


def upload(session, headers, prepared, label):
    value, suffix = prepared
    name = f"seedance25_{uuid4().hex}{suffix}"
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    def send(file):
        return json_response(session.post(BASE + "/v1/files", headers=headers,
                                           files={"file": (name, file, mime)}, timeout=(15, 160),
                                           allow_redirects=False), f"上传 {label}")
    if isinstance(value, Path):
        with value.open("rb") as handle:
            result = send(handle)
    else:
        result = send(value)
    url = result.get("url")
    if not is_https(url):
        raise RuntimeError(f"Comfly 上传 {label} 未返回 HTTPS 素材 URL。")
    return url


def wait_for_result(session, headers, task_id):
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        check_interrupt()
        try:
            response = session.get(f"{TASKS}/{quote(task_id, safe='')}", headers=headers,
                                   timeout=(10, 25), allow_redirects=False)
        except (requests.Timeout, requests.ConnectionError):
            response = None
        if response is not None and response.status_code not in (429, 500, 502, 503, 504):
            body = json_response(response, f"查询 {task_id}")
            data = body.get("data") if isinstance(body.get("data"), dict) else body
            status = str(body.get("status") or data.get("status") or "").lower()
            if status in ("succeeded", "success", "completed"):
                content = data.get("content")
                url = (content.get("video_url") if isinstance(content, dict) else None) or data.get("video_url")
                if not url and isinstance(content, list):
                    for item in content:
                        if isinstance(item, dict) and item.get("type") == "video_url":
                            media = item.get("video_url")
                            url = media.get("url") if isinstance(media, dict) else media
                            if url:
                                break
                if not is_https(url):
                    raise RuntimeError(f"任务 {task_id} 成功，但返回中没有 HTTPS 视频地址。")
                return url
            if status in ("failed", "failure", "fail", "expired", "canceled", "cancelled"):
                raise RuntimeError(f"Comfly 任务 {task_id} {status}：{error_detail(data)}")
            if status not in ("queued", "running", "pending", "processing", "submitted", "in_progress"):
                raise RuntimeError(f"Comfly 任务 {task_id} 返回未知状态：{status or '空'}")
        for _ in range(5):
            check_interrupt()
            time.sleep(1)
    raise RuntimeError(f"等待任务 {task_id} 超过 30 分钟；远端任务可能仍在运行，请先查任务，勿直接重提。")


def download(url, task_id):
    path = Path(folder_paths.get_temp_directory()) / f"comfly_seedance25_{uuid4().hex}.mp4"
    part = path.with_suffix(".part")
    try:
        # Never attach the Comfly token when fetching a signed result URL.
        with requests.get(url, stream=True, timeout=(15, 90)) as response:
            response.raise_for_status()
            with part.open("wb") as handle:
                for chunk in response.iter_content(1024 * 1024):
                    check_interrupt()
                    handle.write(chunk)
        if part.stat().st_size == 0:
            raise RuntimeError(f"Comfly 任务 {task_id} 返回了空视频。")
        with av.open(str(part)) as container:
            if not container.streams.video:
                raise RuntimeError(f"Comfly 任务 {task_id} 返回的文件不含视频流。")
        part.replace(path)
        return VideoFromFile(str(path))
    except (requests.RequestException, av.FFmpegError) as exc:
        raise RuntimeError(f"任务 {task_id} 视频下载或解析失败（{type(exc).__name__}）。") from None
    finally:
        part.unlink(missing_ok=True)


class Comfly_Doubao_Seedance2_5:
    CATEGORY = "Comfly/Doubao"
    DESCRIPTION = ("Comfly Seedance 2.5 标准版（调用会计费），参考图 30 / 视频 10 / 音频 10。"
                   "按接线自动识别文生、首尾帧和多模态参考，视频以原文件上传。")
    FUNCTION = "generate_video"
    RETURN_TYPES = ("VIDEO", "STRING", "STRING")
    RETURN_NAMES = ("video", "task_id", "video_url")

    @classmethod
    def INPUT_TYPES(cls):
        required = {
            "prompt": ("STRING", {"multiline": True, "default": ""}),
            "duration": ("INT", {"default": 5, "min": -1, "max": 30, "tooltip": "-1 自动；编辑用 -1；延长填最终总时长。"}),
            "ratio": (list(RATIOS), {"tooltip": "首尾帧自动继承首帧比例；编辑、延长请选择 adaptive。"}),
            "resolution": (list(RESOLUTIONS), {"tooltip": "1080p、2k、4k 为 Comfly 服务端放大档，可能额外计费。"}),
            "generate_audio": ("BOOLEAN", {"default": True}),
            "watermark": ("BOOLEAN", {"default": False}),
            "seed": ("INT", {"default": -1, "min": -1, "max": 2147483647, "tooltip": "-1 不发送 seed；固定值透传，不保证结果一致。"}),
        }
        optional = {
            "apikey": ("STRING", {"default": "", "tooltip": "填写 Comfly API Key；留空使用环境变量或插件配置。分享工作流前清空此项。"}),
            "first_frame": ("IMAGE",),
            "last_frame": ("IMAGE",),
        }
        for _, prefix, type_name, count in MEDIA:
            optional.update({f"{prefix}{i}": (type_name,) for i in range(1, count + 1)})
        return {"required": required, "optional": optional}

    def generate_video(self, prompt, duration, ratio, resolution, generate_audio=True, watermark=False,
                       seed=-1, first_frame=None, last_frame=None, apikey="", mode=None, **slots):
        # Ignore the obsolete mode field from older API-format workflows.
        route, refs = plan_inputs(prompt, duration, ratio, resolution, seed, first_frame, last_frame, slots)
        if route == "Frames":
            ratio = "adaptive"
        return self._submit(prompt, duration, ratio, resolution, generate_audio, watermark,
                            seed, apikey, refs)

    def _submit(self, prompt, duration, ratio, resolution, generate_audio, watermark, seed, apikey,
                refs):
        key = (apikey.strip() or os.environ.get("COMFLY_API_KEY", "").strip()
               or str(get_config().get("api_key") or "").strip())
        if not key:
            raise RuntimeError("请填写节点 apikey，或设置 COMFLY_API_KEY / 插件 Comflyapi.json 的 api_key。")
        headers = {"Authorization": f"Bearer {key}"}
        totals = dict(video=0, audio=0)
        prepared = []
        for kind, role, label, value in refs:
            check_interrupt()
            prepared.append((kind, role, label, prepare_local(kind, label, value, totals)))
        progress = ProgressBar(100)
        content = [{"type": "text", "text": prompt.strip()}] if prompt.strip() else []
        with requests.Session() as session:
            for idx, (kind, role, label, value) in enumerate(prepared, 1):
                check_interrupt()
                try:
                    url = upload(session, headers, value, label)
                except requests.RequestException as exc:
                    raise RuntimeError(f"Comfly 上传 {label} 失败（{type(exc).__name__}）。") from None
                typ = f"{kind}_url"
                content.append({"type": typ, typ: {"url": url}, "role": role})
                progress.update_absolute(int(30 * idx / len(prepared)))
            payload = dict(model=MODEL, content=content, duration=duration, ratio=ratio, resolution=resolution,
                           generate_audio=generate_audio, watermark=watermark)
            if seed != -1:
                payload["seed"] = seed
            check_interrupt()
            try:
                result = json_response(session.post(TASKS, headers=headers, json=payload,
                                                    timeout=(15, 120), allow_redirects=False), "创建任务")
            except requests.RequestException as exc:
                raise RuntimeError(f"Comfly 创建任务连接异常（{type(exc).__name__}）；可能已提交，未自动重试。") from None
            task_id = result.get("id") or result.get("task_id")
            if not isinstance(task_id, str) or not task_id.strip():
                raise RuntimeError(f"Comfly 创建任务未返回任务 ID：{error_detail(result)}")
            print(f"[Comfly Seedance 2.5] task: {task_id}")
            progress.update_absolute(40)
            video_url = wait_for_result(session, headers, task_id)
        progress.update_absolute(90)
        video = download(video_url, task_id)
        progress.update_absolute(100)
        return video, task_id, video_url
