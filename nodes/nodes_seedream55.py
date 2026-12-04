"""Comfly adapter for seedream-v5.5 (single output, up to ten references)."""
import base64
import io
import os
from urllib.parse import urlsplit

import numpy as np
import requests
import torch
from PIL import Image, ImageOps

from .. import comfly_config
from .nodes_seedream5 import _encode_references, _http_error, _safe_message


MODEL = "seedream-v5.5"
ENDPOINT = "https://ai.comfly.org/v1/images/generations"
REFERENCE_PORTS = tuple(f"image{i}" for i in range(1, 11))
# Native 5.5 presets from ComfyUI's BytePlus schema (ratios are nominal).
RATIOS = ("1:1", "3:4", "4:3", "16:9", "9:16", "2:3", "3:2", "21:9")
PRESETS = {
    "1K": ("1024x1024", "880x1184", "1184x880", "1360x768", "768x1360", "832x1248", "1248x832", "1568x672"),
    "1.5K": ("1536x1536", "1328x1776", "1776x1328", "2048x1152", "1152x2048", "1248x1888", "1888x1248", "2352x1008"),
    "2K": ("2048x2048", "1776x2368", "2368x1776", "2736x1536", "1536x2736", "1680x2512", "2512x1680", "3136x1344"),
}
BACKGROUNDS = ["auto", "transparent", "opaque"]
OUTPUT_FORMATS = ["png", "jpeg"]
RESPONSE_FORMATS = ["b64_json", "url"]


def resolve_size(resolution, ratio, width, height):
    if resolution not in PRESETS:
        raise ValueError("分辨率只支持 1K、1.5K 或 2K。")
    if ratio == "auto":
        return resolution
    if ratio == "custom":
        if not (240 <= width <= 8594 and 240 <= height <= 8594
                and 921_600 <= width * height <= 4_624_220
                and width <= 16 * height and height <= 16 * width):
            raise ValueError("自定义宽高须各在 240–8594 px、总像素 921600–4624220、宽高比 1:16–16:1。")
        return f"{width}x{height}"
    if ratio not in RATIOS:
        raise ValueError("请选择节点提供的画幅比例。")
    return PRESETS[resolution][RATIOS.index(ratio)]


def decode_image(item, timeout_seconds, background, api_key):
    try:
        if item.get("b64_json"):
            encoded = item["b64_json"]
            if encoded.startswith("data:"):
                encoded = encoded.partition(",")[2]
            content = base64.b64decode(encoded, validate=True)
        else:
            url = item.get("url", "")
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("no valid HTTPS image URL")
            # A CDN image URL must never receive the Comfly bearer token.
            downloaded = requests.get(url, timeout=(15, timeout_seconds))
            downloaded.raise_for_status()
            content = downloaded.content
        with Image.open(io.BytesIO(content)) as image:
            image = ImageOps.exif_transpose(image)
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            if background == "transparent" and not has_alpha:
                raise ValueError("透明模式的返回图片不含 Alpha 通道。")
            pixels = np.array(image.convert("RGBA" if has_alpha else "RGB"), dtype=np.float32) / 255.0
    except (ValueError, TypeError, OSError, requests.RequestException) as exc:
        raise RuntimeError("Comfly 返回图像无法读取：" + _safe_message(exc, api_key)) from None
    exported = torch.from_numpy(pixels).unsqueeze(0)
    rgb = exported[..., :3].contiguous()
    mask = (1.0 - exported[..., 3]) if has_alpha else torch.zeros_like(rgb[..., 0])
    return rgb, exported, mask


class Comfly_Seedream_55:
    CATEGORY = "Comfly/Doubao"
    DESCRIPTION = "Comfly Seedream 5.5：支持 0–10 张参考图，每次请求生成一张图。保留透明度请将 image_for_save 直接连接 Save Image。运行会调用付费 API。"
    FUNCTION = "generate"
    RETURN_TYPES = ("IMAGE", "IMAGE", "MASK")
    RETURN_NAMES = ("image", "image_for_save", "mask")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
                "resolution": (list(PRESETS), {"default": "1K", "tooltip": "原生分辨率档位；custom 时以宽高为准。"}),
                "aspect_ratio": (["auto", *RATIOS, "custom"], {"default": "1:1", "tooltip": "auto 只传分辨率档位；预设按官方像素表；custom 使用下方宽高。"}),
                "background": (BACKGROUNDS, {"default": "auto", "tooltip": "transparent 仅支持 PNG；保存请使用 image_for_save 输出。"}),
                "output_format": (OUTPUT_FORMATS, {"default": "png", "tooltip": "Comfly 回传原图的编码；ComfyUI 自带 Save Image 一律保存为 PNG。"}),
                "custom_width": ("INT", {"default": 1024, "min": 240, "max": 8594}),
                "custom_height": ("INT", {"default": 1024, "min": 240, "max": 8594}),
                "watermark": ("BOOLEAN", {"default": False}),
                "response_format": (RESPONSE_FORMATS, {"default": "b64_json"}),
                "request_nonce": ("INT", {"default": 0, "min": 0, "max": 2147483647, "control_after_generate": True, "tooltip": "本地缓存编号，不是模型种子。相同参数需要重新出图时加 1；保持 fixed 避免意外重复扣费。"}),
            },
            "optional": {
                **{name: ("IMAGE", {"tooltip": "可不接；按端口编号顺序上传，批次合计最多 10 张。"}) for name in REFERENCE_PORTS},
                "apikey": ("STRING", {"default": "", "tooltip": "留空读取 COMFLY_API_KEY 或现有 Comfly 配置。不要在要分享的工作流中填写密钥。"}),
            },
        }

    def generate(self, prompt, resolution, aspect_ratio, background, output_format,
                 custom_width, custom_height, watermark, response_format, request_nonce,
                 apikey="", **images):
        if not prompt.strip():
            raise ValueError("请填写提示词。")
        if background not in BACKGROUNDS or output_format not in OUTPUT_FORMATS or response_format not in RESPONSE_FORMATS:
            raise ValueError("请选择有效的背景、图像编码及响应格式。")
        if background == "transparent" and output_format != "png":
            raise ValueError("transparent 背景需要将 output_format 设置为 png。")
        size = resolve_size(resolution, aspect_ratio, custom_width, custom_height)
        references = [images[name] for name in REFERENCE_PORTS if images.get(name) is not None]
        if any(ref.ndim != 4 or ref.shape[-1] not in (3, 4) for ref in references):
            raise ValueError("参考图须为 RGB/RGBA IMAGE 张量。")
        if sum(ref.shape[0] for ref in references) > len(REFERENCE_PORTS):
            raise ValueError("最多 10 张参考图，每个批次中的图片均计入张数。")
        api_key = (apikey.strip() or os.getenv("COMFLY_API_KEY", "").strip()
                   or (comfly_config.get_config().get("api_key") or "").strip())
        if not api_key:
            raise RuntimeError("缺少 Comfly API Key：请用现有 Comfly 配置、COMFLY_API_KEY 或节点 apikey 输入。")
        payload = {"model": MODEL, "prompt": prompt.strip(), "size": size,
                   "background": background, "output_format": output_format,
                   "response_format": response_format, "watermark": watermark}
        if references:
            payload["image"] = _encode_references(references)
        timeout = 600
        try:
            response = requests.post(ENDPOINT, headers={"Authorization": f"Bearer {api_key}"},
                                     json=payload, timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise RuntimeError("Comfly 请求失败或超时，可能已计费；请先查消费记录，再决定是否重跑。 "
                               + _safe_message(exc, api_key)) from None
        if response.status_code != 200:
            _http_error(response, api_key)
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("Comfly 返回的不是 JSON。") from None
        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError("Comfly API 错误：" + _safe_message(result["error"], api_key))
        items = result.get("data") if isinstance(result, dict) else None
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise RuntimeError("Comfly 未按预期返回一张图片。请查看 Comfly 请求记录。")
        if items[0].get("error"):
            raise RuntimeError("Comfly 生成失败：" + _safe_message(items[0]["error"], api_key))
        return decode_image(items[0], timeout, background, api_key)
