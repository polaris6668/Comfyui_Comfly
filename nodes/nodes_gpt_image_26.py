"""Comfly GPT Image 2.6: reuse the installed 2.5 node's image helpers."""
import json
import time
from urllib.parse import quote

import requests
import torch
import comfy.model_management
import comfy.utils

from .nodes_openai import Comfly_gpt_image_25_official
from ..comfly_config import get_config, baseurl


class _TransientComflyError(RuntimeError):
    """Only GET requests may be retried without duplicate generation charges."""


class Comfly_gpt_image_26_official(Comfly_gpt_image_25_official):
    # Resolution is authoritative: two families x three tiers = six API models.
    _MODEL_CHOICES = ["gpt-image-2.6-flare", "gpt-image-2.6-sunburst"]
    _RESOLUTION_CHOICES = ["1K", "2K", "4K"]
    _MODEL_SUFFIX = {"1K": "", "2K": "-2k", "4K": "-4k"}
    DESCRIPTION = (
        "GPT Image 2.6: Flare/Sunburst × 1K/2K/4K 自动选择六个 API 型号。"
        "size 可设为 auto 由 API 决定尺寸，固定比例则沿用 2.5 节点的像素尺寸表。"
        "无参考图调用 generations，有参考图调用 edits。"
    )

    def __init__(self):
        # Do not persist a key entered in the widget or print it to logs.
        self.api_key = ""
        self.timeout = 900

    @classmethod
    def INPUT_TYPES(cls):
        types = super().INPUT_TYPES()
        types["required"] = {
            "prompt": ("STRING", {"multiline": True}),
            "model": (cls._MODEL_CHOICES, {
                "default": cls._MODEL_CHOICES[0],
                "tooltip": "选择系列；1K 使用基础型号，2K/4K 自动添加 -2k/-4k 后缀。",
            }),
            "size": (["auto", *cls._ASPECT_RATIO_CHOICES], {
                "default": "1:1", "tooltip": "auto：由 API 决定尺寸；固定比例：转换成像素尺寸。",
            }),
            "resolution": (cls._RESOLUTION_CHOICES, {
                "default": "1K",
                "tooltip": "沿用现有 2.5 尺寸表。4K 16:9=3840×2160，1:1=2880×2880，不是4096×4096。",
            }),
        }
        types["optional"]["quality"] = (
            ["auto", "high", "medium", "low"], {"default": "auto"}
        )
        types["optional"]["api_key"] = ("STRING", {
            "default": "", "tooltip": "留空复用 Comfly API Settings。填写的 Key 可能保存在工作流中，分享前清空。",
        })
        types["optional"]["max_retries"] = ("INT", {
            "default": 3, "min": 1, "max": 10,
            "tooltip": "仅重试图片下载；付费生成 POST 不自动重试，防止重复扣费。",
        })
        types["optional"]["seed"] = ("INT", {
            "default": 0, "min": 0, "max": 0xffffffffffffffff,
            "tooltip": "仅用于改变 ComfyUI 缓存键，不发送给 API，不保证图片可复现。",
        })
        return types

    @classmethod
    def resolve_model(cls, model, resolution):
        tier = resolution.upper()
        if model not in cls._MODEL_CHOICES or tier not in cls._MODEL_SUFFIX:
            raise ValueError("不支持的模型系列或分辨率")
        return model + cls._MODEL_SUFFIX[tier]

    @classmethod
    def _get_size_from_params(cls, aspect_ratio, resolution):
        if aspect_ratio == "auto":
            return "auto", None
        return super()._get_size_from_params(aspect_ratio, resolution.lower())

    @classmethod
    def _validate_gpt_image2_size(cls, size_str):
        valid, error = super()._validate_gpt_image2_size(size_str)
        if not valid:
            return valid, error
        w, h = cls._parse_size_wh(size_str)
        if w is not None and (w % 16 or h % 16):
            return False, "两个边长都必须为 16 像素的倍数"
        return True, None

    @staticmethod
    def _check_interrupt():
        comfy.model_management.throw_exception_if_processing_interrupted()

    def _request_json(self, method, url, **kwargs):
        self._check_interrupt()
        # No generation retries: a timeout does not mean the server did not charge.
        try:
            response = requests.request(
                method, url, headers=self._auth_headers_bearer(),
                timeout=self.timeout if method == "POST" else min(self.timeout, 60),
                allow_redirects=False, **kwargs,
            )
        except requests.exceptions.RequestException:
            if method == "GET":
                raise _TransientComflyError("任务查询暂时失败") from None
            raise RuntimeError(
                "Comfly 网络请求失败或超时。若是提交请求，服务端可能已经受理；"
                "请先检查平台任务/账单，不要立即重复运行。"
            ) from None
        if not 200 <= response.status_code < 300:
            if method == "GET" and response.status_code in (408, 429, 500, 502, 503, 504):
                raise _TransientComflyError(f"任务查询 HTTP {response.status_code}")
            messages = {
                400: "参数或型号不兼容，请检查比例、分辨率及当前分组支持情况",
                401: "API Key 无效或已过期",
                403: "令牌或分组没有该型号权限",
                429: "请求限流或配额不足",
            }
            raise RuntimeError(
                f"Comfly HTTP {response.status_code}: "
                + messages.get(response.status_code, "服务端请求失败，请检查平台任务记录")
            )
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError("Comfly 返回了非 JSON 响应") from None
        if not isinstance(result, dict):
            raise RuntimeError("Comfly 响应不是 JSON 对象")
        if result.get("error") or result.get("code") in ("error", "failure"):
            raise RuntimeError("Comfly 返回业务错误，请检查平台任务记录及当前模型分组")
        return result

    @staticmethod
    def _task_id(result):
        task_id = result.get("task_id")
        data = result.get("data")
        if not task_id and isinstance(data, str):
            task_id = data
        elif not task_id and isinstance(data, dict):
            task_id = data.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            raise RuntimeError("异步提交未返回有效 task_id")
        return task_id.strip()

    @staticmethod
    def _image_result(result):
        """Unwrap direct Images API or documented nested task response."""
        current = result
        for _ in range(4):
            if not isinstance(current, dict):
                break
            if isinstance(current.get("data"), list):
                return current
            current = current.get("data")
        raise RuntimeError("响应中没有 Images API 的 data[] 图片列表")

    def _wait_task(self, task_id, max_poll_attempts, poll_interval, pbar):
        url = baseurl.rstrip("/") + "/v1/images/tasks/" + quote(task_id, safe="")
        for attempt in range(max_poll_attempts):
            # Short local sleeps let ComfyUI cancellation interrupt polling.
            deadline = time.monotonic() + poll_interval
            while time.monotonic() < deadline:
                self._check_interrupt()
                time.sleep(min(0.25, max(0, deadline - time.monotonic())))
            try:
                result = self._request_json("GET", url)
            except _TransientComflyError:
                continue
            except RuntimeError as error:
                raise RuntimeError(f"任务 {task_id}: {error}") from None
            inner = result.get("data")
            if not isinstance(inner, dict):
                inner = result
            status = str(inner.get("status", "")).upper()
            if status in ("FAILURE", "FAILED", "ERROR", "CANCELLED", "CANCELED"):
                raise RuntimeError(f"Comfly 任务 {task_id} 失败，请在平台查看失败原因")
            if status in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
                return self._image_result(result)
            pbar.update_absolute(min(90, 20 + int(70 * (attempt + 1) / max_poll_attempts)))
        raise RuntimeError(
            f"任务 {task_id} 轮询超时，服务端可能仍在生成。请先在平台确认结果，不要重复提交。"
        )

    def _decode_b64_url_one(self, b64_json, image_url, max_retries, initial_timeout):
        if b64_json:
            return super()._decode_b64_url_one(b64_json, "", max_retries, initial_timeout)
        if not image_url:
            return None
        for attempt in range(max_retries):
            self._check_interrupt()
            try:
                image_response = requests.get(
                    image_url, timeout=min(initial_timeout, 120)
                )  # Never attach the Comfly API key to a download URL.
                status = image_response.status_code
                if status in (408, 429, 500, 502, 503, 504):
                    if attempt + 1 == max_retries:
                        return None
                elif not 200 <= status < 300:
                    return None
                else:
                    import base64
                    encoded = base64.b64encode(image_response.content).decode("ascii")
                    return super()._decode_b64_url_one(encoded, "", 1, initial_timeout)
            except requests.exceptions.RequestException:
                if attempt + 1 == max_retries:
                    return None
            deadline = time.monotonic() + min(2 ** attempt, 10)
            while time.monotonic() < deadline:
                self._check_interrupt()
                time.sleep(min(0.25, max(0, deadline - time.monotonic())))
        return None

    def generate(
        self, prompt, model="gpt-image-2.6-flare", size="1:1", resolution="1K",
        image1=None, image2=None, image3=None, image4=None, image5=None, mask=None,
        api_key="", n=1, quality="auto", background="auto", output_format="png",
        output_compression=100, moderation="auto", async_mode=True, webhook="",
        max_poll_attempts=300, poll_interval=5, max_retries=3, initial_timeout=900, seed=0,
    ):
        if not prompt.strip():
            raise ValueError("请填写生图提示词")
        self.model = self.resolve_model(model, resolution)
        pixel_size, error = self._get_size_from_params(size, resolution)
        if error:
            raise ValueError(error)
        valid, error = self._validate_gpt_image2_size(pixel_size)
        if not valid:
            raise ValueError(error)
        images = [img for img in (image1, image2, image3, image4, image5) if img is not None]
        if mask is not None and not images:
            raise ValueError("使用遮罩必须连接参考图")
        if background == "transparent" and output_format == "jpeg":
            raise ValueError("JPEG 不支持透明背景，请使用 PNG 或 WebP")
        self.api_key = api_key.strip() or str(get_config().get("api_key", "")).strip()
        if not self.api_key:
            raise ValueError("请先设置 Comfly API Key，或在节点 api_key 中填写")
        self.timeout = initial_timeout
        pbar = comfy.utils.ProgressBar(100)
        pbar.update_absolute(5)
        endpoint = "edits" if images else "generations"
        url = baseurl.rstrip("/") + "/v1/images/" + endpoint
        params = {"async": "true"} if async_mode else {}
        if async_mode and webhook.strip():
            params["webhook"] = webhook.strip()
        if images:
            data, files = self._build_official_edits_multipart(
                prompt, image1, image2, image3, image4, image5, mask,
                n, quality, pixel_size, background, output_format,
                output_compression if output_format in ("jpeg", "webp") else 100, moderation,
            )
            try:
                result = self._request_json("POST", url, params=params, data=data, files=files)
            finally:
                for _, file_tuple in files:
                    file_tuple[1].close()
        else:
            payload = {"model": self.model, "prompt": prompt, "size": pixel_size,
                       "n": n, "quality": quality, "moderation": moderation}
            if background != "auto":
                payload["background"] = background
            if output_format != "png":
                payload["output_format"] = output_format
            if output_compression != 100 and output_format in ("jpeg", "webp"):
                payload["output_compression"] = output_compression
            result = self._request_json("POST", url, params=params, json=payload)
        pbar.update_absolute(20)
        task_id = ""
        # Some channels return images immediately despite async=true.
        try:
            image_result = self._image_result(result)
        except RuntimeError:
            task_id = self._task_id(result)
            image_result = self._wait_task(task_id, max_poll_attempts, poll_interval, pbar)
        tensors = []
        urls = []
        for item in image_result.get("data", []):
            self._check_interrupt()
            if not isinstance(item, dict):
                raise RuntimeError("图片 data[] 含有无效条目")
            tensor = self._decode_b64_url_one(
                item.get("b64_json", "") or "", item.get("url", "") or "",
                max_retries, initial_timeout,
            )
            if tensor is None:
                raise RuntimeError("图片下载或解码失败；任务可能已扣费，请先查看平台结果")
            tensors.append(tensor)
            if item.get("url"):
                urls.append(item["url"])
        if not tensors:
            raise RuntimeError("API 返回了空图片列表，未输出占位白图")
        if any(t.shape[1:] != tensors[0].shape[1:] for t in tensors):
            raise RuntimeError("返回图片的尺寸/通道不一致，无法合并 IMAGE batch；可将 n 设为 1")
        output = torch.cat(tensors, dim=0)
        pbar.update_absolute(100)
        info = {
            "model": self.model, "aspect_ratio": size, "resolution": resolution.upper(),
            "requested_size": pixel_size, "actual_size": f"{output.shape[2]}x{output.shape[1]}",
            "endpoint": "/v1/images/" + endpoint, "task_id": task_id,
            "images_returned": len(tensors), "usage": image_result.get("usage", {}),
            "note": "沿用 2.5 尺寸表；1K/2K/4K 为档位，输出像素以 actual_size 为准。seed 仅控制本地缓存。",
        }
        return output, "\n".join(urls), json.dumps(info, ensure_ascii=False, indent=2)
