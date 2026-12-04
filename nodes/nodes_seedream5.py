"""Comfly Seedream 5 adapter. No automatic retries of billable POSTs."""
import base64
import io
import json
import os
import re
from urllib.parse import urlsplit

import numpy as np
import requests
import torch
from PIL import Image, ImageOps

import comfy.utils
from .. import comfly_config


MODELS = (
    "seedream-v5-pro",
    "doubao-seedream-5-0-260128",
)


def _safe_message(text, api_key):
    text = str(text)
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    text = re.sub(r"data:image/[^;\s]+;base64,[A-Za-z0-9+/=]+", "[IMAGE DATA]", text)
    return text[:1500]


def _http_error(response, api_key):
    hints = {
        400: "Check model parameters, size and reference images.",
        401: "Check your Comfly API key.",
        402: "Check account credit.",
        403: "Check token group and model permission.",
        404: "Check base_url and model availability.",
        429: "Rate or quota limit reached; retry manually later.",
    }
    try:
        detail = response.json()
    except ValueError:
        detail = response.text
    raise RuntimeError(
        f"Comfly HTTP {response.status_code}: "
        f"{_safe_message(detail, api_key)} "
        f"{hints.get(response.status_code, '')}"
    )


def _encode_references(images):
    encoded = []
    for batch in images:
        if batch is None:
            continue
        if batch.ndim != 4 or batch.shape[-1] not in (1, 3, 4):
            raise ValueError("Reference images must be ComfyUI IMAGE tensors [B,H,W,C].")
        for tensor in batch:
            array = (tensor.detach().cpu().clamp(0, 1).numpy() * 255).round().astype(np.uint8)
            if array.shape[-1] == 1:
                array = array[:, :, 0]
            image = Image.fromarray(array)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            encoded.append("data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"))
    return encoded


def _decode_image(content):
    with Image.open(io.BytesIO(content)) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        array = np.array(image, dtype=np.float32) / 255.0
    return torch.from_numpy(array).unsqueeze(0)


def _validate_size(model, size):
    size = size.strip()
    if size in ("1K", "2K", "3K", "4K"):
        if model == MODELS[0] and size not in ("1K", "2K"):
            raise ValueError("Comfly documents seedream-v5-pro for 1K/2K only.")
        if model == MODELS[1] and size not in ("2K", "3K", "4K"):
            raise ValueError("doubao-seedream-5-0-260128 supports 2K/3K/4K, not 1K.")
        return size
    match = re.fullmatch(r"([1-9][0-9]{2,4})[xX]([1-9][0-9]{2,4})", size)
    if not match:
        raise ValueError("size must be a documented resolution token or WIDTHxHEIGHT, e.g. 2048x2048.")
    width, height = map(int, match.groups())
    if model == MODELS[0] and not (1024 <= width <= 2048 and 1024 <= height <= 2048):
        raise ValueError("Comfly's pro documentation specifies dimensions in 1024..2048.")
    if model == MODELS[1] and not (3686400 <= width * height <= 16777216 and 1 / 16 <= width / height <= 16):
        raise ValueError("Seedream 5.0 lite requires 3,686,400..16,777,216 pixels and aspect ratio 1/16..16.")
    return f"{width}x{height}"


ASPECT_RATIOS = ['1:1', '3:2', '2:3', '4:3', '3:4', '5:4', '4:5', '16:9', '9:16', '2:1', '1:2', '21:9', '9:21']
RESOLUTIONS = ['1K', '2K', '4K']


def _resolve_size(model, aspect_ratio, resolution):
    from math import gcd, isqrt
    if model not in MODELS:
        raise ValueError('Unknown Comfly model.')
    if aspect_ratio not in ASPECT_RATIOS or resolution not in RESOLUTIONS:
        raise ValueError('Please select a listed aspect ratio and resolution.')
    if model == MODELS[0] and resolution == '4K':
        raise ValueError('seedream-v5-pro 不支持原生 4K，请选择 1K 或 2K；如需 4K，请切换 doubao-seedream-5-0-260128。')
    if model == MODELS[1] and resolution == '1K':
        raise ValueError('doubao-seedream-5-0-260128 不支持原生 1K，请选择 2K 或 4K；如需 1K，请切换 seedream-v5-pro。')
    a, b = map(int, aspect_ratio.split(':'))
    divisor = gcd(a, b)
    a, b = a // divisor, b // divisor
    # Pixel-area tiers, NOT longest-edge tiers. Preserve exact ratios and
    # align both dimensions to 8 while staying below the tier pixel budget.
    pixels = {'1K': 1024 ** 2, '2K': 2048 ** 2, '4K': 4096 ** 2}[resolution]
    scale = isqrt(pixels // (a * b)) // 8 * 8
    width, height = a * scale, b * scale
    if model == MODELS[1]:
        return _validate_size(model, f'{width}x{height}')
    # Old per-axis 1024..2048 restriction blocked valid landscape/portrait
    # canvases. For presets, use native pro pixel-area bounds instead.
    # Comfly is a relay; acceptance by this specific channel needs a live test.
    if not (921600 <= width * height <= 4624220):
        raise ValueError('Calculated pro dimensions are outside native pixel limits.')
    return f'{width}x{height}'


class Comfly_Seedream_5:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
                "model": (list(MODELS), {"default": MODELS[0]}),
                "aspect_ratio": (ASPECT_RATIOS, {"default": "1:1", "tooltip": "画面比例；自动转换为 API 宽x高，保持精确比例。"}),
                "resolution": (RESOLUTIONS, {"default": "2K", "tooltip": "原生生图档位（按像素面积）；Pro 支持 1K/2K，豆包支持 2K/4K。不支持的组合会在请求前报错，不会偷偷缩放。"}),
                "response_format": (["b64_json", "url"], {"default": "b64_json"}),
            },
            "optional": {
                "apikey": ("STRING", {"default": "", "tooltip": "Blank: existing Comfly config or COMFLY_API_KEY. Explicit keys may be saved in workflow files; do not share them."}),
                "base_url": ("STRING", {"default": "", "tooltip": "Blank: current Comfly API Settings. Otherwise API origin, e.g. https://ai.comfly.org (not a model webpage)."}),
                "output_format": (["png", "jpg"], {"default": "png", "tooltip": "Sent only for seedream-v5-pro."}),
                "image1": ("IMAGE",),
                "image2": ("IMAGE",),
                "image3": ("IMAGE",),
                "image4": ("IMAGE",),
                "image5": ("IMAGE",),
                "image6": ("IMAGE",),
                "image7": ("IMAGE",),
                "image8": ("IMAGE",),
                "image9": ("IMAGE",),
                "image10": ("IMAGE",),
                "seed": ("INT", {"default": -1, "min": -1, "max": 2147483647, "control_after_generate": False, "tooltip": "Doubao only. -1 omits the API seed. Pro ignores this field."}),
                "watermark": ("BOOLEAN", {"default": False, "tooltip": "Doubao only; omitted for pro."}),
                "timeout_seconds": ("INT", {"default": 900, "min": 30, "max": 1800}),
                "request_nonce": ("INT", {"default": 0, "min": 0, "max": 2147483647, "control_after_generate": True, "tooltip": "Local cache control, NOT sent to API and NOT a model seed. Increment/randomize for a new paid generation. Fixed reuses ComfyUI cache when other inputs are unchanged."}),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "response", "image_url")
    FUNCTION = "generate_image"
    CATEGORY = "Comfly/Doubao"
    DESCRIPTION = "Comfly Seedream 5: text-to-image or reference-image editing. Paid API request; no local model weights required."

    def generate_image(self, prompt, model, size=None, response_format="b64_json",
                       apikey="", base_url="", output_format="png", image1=None, image2=None,
                       image3=None, image4=None, image5=None, seed=-1, watermark=False,
                       timeout_seconds=900, request_nonce=0, aspect_ratio="1:1", resolution="2K",
                       image6=None, image7=None, image8=None, image9=None, image10=None):
        if model not in MODELS:
            raise ValueError("Select one of the two documented Comfly model IDs.")
        if not prompt.strip():
            raise ValueError("Prompt must not be empty.")
        if response_format not in ("url", "b64_json") or output_format not in ("png", "jpg"):
            raise ValueError("Invalid response_format or output_format.")
        final_size = (_validate_size(model, size) if size is not None
                      else _resolve_size(model, aspect_ratio, resolution))
        api_key = (apikey.strip() or os.environ.get("COMFLY_API_KEY", "").strip()
                   or str(comfly_config.get_config().get("api_key", "")).strip())
        if not api_key:
            raise RuntimeError("Comfly API key is missing. Connect Comfly API Settings, use existing config, or set COMFLY_API_KEY.")
        origin = (base_url.strip() or comfly_config.baseurl).rstrip("/")
        parts = urlsplit(origin)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("Use an HTTPS API base URL without credentials, query or fragment.")
        if parts.path.rstrip("/") not in ("", "/v1"):
            raise ValueError("Use the API origin, not a model detail webpage or endpoint.")
        endpoint = origin + ("/images/generations" if parts.path.rstrip("/") == "/v1" else "/v1/images/generations")
        references = _encode_references((image1, image2, image3, image4, image5,
                                         image6, image7, image8, image9, image10))
        if len(references) > 10:
            raise ValueError("This adapter allows at most 10 reference images (including IMAGE batch items).")
        payload = {"model": model, "prompt": prompt, "size": final_size, "response_format": response_format}
        if references:
            payload["image"] = references
        if model == MODELS[0]:
            payload["output_format"] = output_format
        else:
            payload["watermark"] = bool(watermark)
            if int(seed) >= 0:
                payload["seed"] = int(seed)
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        progress = comfy.utils.ProgressBar(100)
        progress.update_absolute(5)
        try:
            # Never retry the billable POST automatically: a timeout may still incur a charge.
            # Requests/urllib3 retains the connect socket timeout while sending
            # the request body. A fixed 30 here also cut reference uploads off
            # at 30 seconds despite a 900-second read timeout. Use the selected
            # socket timeout for both upload/connect and response reads.
            response = requests.post(endpoint, headers=headers, json=payload,
                                     timeout=int(timeout_seconds), allow_redirects=False)
        except requests.RequestException as exc:
            raise RuntimeError("Comfly request failed or timed out. It may already be billed; check the Comfly task/usage history before rerunning. " + _safe_message(exc, api_key)) from None
        if response.status_code != 200:
            _http_error(response, api_key)
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("Comfly returned non-JSON data; synchronous image JSON is required.") from None
        if not isinstance(result, dict):
            raise RuntimeError("Comfly returned an unexpected response structure.")
        if result.get("error"):
            raise RuntimeError("Comfly API error: " + _safe_message(result["error"], api_key))
        items = result.get("data")
        if not isinstance(items, list) or not items:
            raise RuntimeError("Comfly returned no images. " + _safe_message(result, api_key))
        images, urls, metadata = [], [], []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise RuntimeError("Invalid image item in Comfly response.")
            url = item.get("url")
            encoded = item.get("b64_json")
            try:
                if encoded:
                    encoded = encoded.split(",", 1)[1] if encoded.startswith("data:") else encoded
                    content = base64.b64decode(encoded, validate=True)
                elif url:
                    url_parts = urlsplit(url)
                    if url_parts.scheme != "https" or not url_parts.hostname or url_parts.username or url_parts.password:
                        raise ValueError("API image URL must be HTTPS without embedded credentials.")
                    # Do not forward the API Authorization header to image/CDN hosts.
                    downloaded = requests.get(url, timeout=(30, int(timeout_seconds)))
                    downloaded.raise_for_status()
                    content = downloaded.content
                else:
                    raise ValueError("Image item contains neither b64_json nor url.")
                images.append(_decode_image(content))
            except (requests.RequestException, ValueError, OSError) as exc:
                raise RuntimeError("Generation returned, but image decoding/download failed. Do not rerun blindly (possible duplicate charge). " + _safe_message(exc, api_key)) from None
            if url:
                urls.append(url)
            metadata.append({key: value for key, value in item.items() if key != "b64_json"})
            progress.update_absolute(10 + int(85 * (index + 1) / len(items)))
        if any(tuple(t.shape[1:]) != tuple(images[0].shape[1:]) for t in images):
            raise RuntimeError("API returned mixed image sizes; cannot form an IMAGE batch without resizing. This adapter requests a single image.")
        info = {"model": model, "size": final_size, "image_count": len(images), "data": metadata}
        for key in ("created", "usage", "request_id"):
            if key in result:
                info[key] = result[key]
        progress.update_absolute(100)
        return torch.cat(images, dim=0), json.dumps(info, ensure_ascii=False), "\n".join(urls)
