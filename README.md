# Comfyui_Comfly（团队修改版）

基于 [ainewsto/Comfyui_Comfly](https://github.com/ainewsto/Comfyui_Comfly) 的修改分支。原项目采用 Apache License 2.0，本仓库保留原 LICENSE，并在原版基础上做了如下修改（原版完整说明见上游仓库或本仓库 git 历史）。

## 本次更新

本次新增 **Comfly Nano Banana 3（Gemini）** 生成 / 编辑节点、配套的**图层预览 / 保存**节点，以及[通用工作流](workflow/Comfly-Nano-Banana-3-通用工作流.json)。

- 新增节点 `ComflyNanoBanana3Edit`（模型 `gemini-nano-banana-3`）：单节点覆盖文生图 / 图生图，最多接入 14 张参考图，画幅比例扩到 15 档（1:1、3:2、2:3、3:4、4:3、4:5、5:4、9:16、16:9、21:9、1:4、4:1、1:8、8:1、auto），输出尺寸可选 1K / 2K / 4K / 8K。
- 新增两个参数：`background`（opaque / transparent）与 `output_mode`（image / layers）。透明模式解码时保留 alpha 通道（RGBA）；分层模式把多张结果整体返回，可直接接图层节点。
- 新增节点 `ComflyLayerGallery`（Comfly 图层预览 / 保存）：批量把结果保存为 PNG，节点内显示缩略图，点击缩略图可放大查看。
- 稳定性修复：任务轮询增加 600 秒总时限，状态查询改为 `(10, 30)` 连接 / 读取超时，接口卡住时不再无限等待。
- 结果解析加固：不再只认 `data.data` 一种结构，改为在多种返回结构里递归查找图片记录（base64 / url / `data:image/...` 内嵌图）；失败时错误信息带上任务 ID 与响应关键字段名，便于排查。
- 批量出图时按最大画幅补齐画布、对齐通道后再合并，避免多张结果尺寸不一致直接拼接报错。
- 示例工作流与节点参数中不含 API Key、任务 ID、生成结果 URL 或本地路径。

> ⚠️ `background` / `output_mode` 是按 Google 官方 Nano Banana 3 的透明与图层能力新增的**实验性参数**；Comfly 代理接口目前公开文档只说明 `/v1/images/generations` 与 `/v1/images/edits` 异步任务，未说明这两个字段与图层返回结构，是否透传尚未核实。不生效时节点仍按默认整图返回。

Nano Banana 3 服务由 Comfly 账号权限和 API 可用性控制。运行工作流前请配置 Comfly API Key；加载节点改动后需重启 ComfyUI。

## 与原版的差异

### 1. 新增节点：Comfly_gpt_image_25_official
用于 gpt-image-2.5 系列模型（`gpt-image-2.5-flare` / `gpt-image-2.5-sunburst` 及其 `-2k` / `-4k` 变体）。
- 参数与 `Comfly_gpt_image_2_official` 对齐：13 种画幅比例、1k/2k/4k 分辨率档位、5 路参考图、mask、异步任务轮询，可作为该节点的直接替换
- quality 档位新增 `xhigh`、`max`
- background 档位新增 `transparent`（透明背景，需搭配 png/webp 输出格式）

### 2. 修复：透明背景输出丢失 alpha 通道
原版在解码 API 返回图片时将 RGBA 强制转为 RGB，导致 `background=transparent` 生成的透明 PNG 变成不透明图片。现新增 `pil2tensor_preserve_alpha`，出图解码保留 alpha 通道（覆盖同步 / 异步两条解码路径）。

### 3. 团队同步脚本
新增 `拉取更新.bat` / `推送更新.bat`，双击即完成与仓库的同步，团队成员保持同一版本。

### 4. 新增节点：ComflyNanoBanana3Edit（Comfly Nano Banana 3）
基于 `Comfly_nano_banana2_edit` 派生的专用节点，模型列表固定为 `gemini-nano-banana-3`。
- 输入：prompt、mode（text2img / img2img）、model、aspect_ratio（15 档）、image_size（1K / 2K / 4K / 8K）、background、output_mode、image1–image14、apikey、response_format、seed、webhook
- 输出：`image`、`response`、`image_url`、`layers`
- 透明输出走 `pil2tensor_preserve_alpha` 保留 alpha；打开分层模式时，所有结果会作为同一批 IMAGE 返回，接 `ComflyLayerGallery` 即可预览与落盘

### 5. 新增节点：ComflyLayerGallery（Comfly 图层预览 / 保存）
- 把一批 IMAGE 按 `filename_prefix`（默认 `Comfly/Layers`）保存到 ComfyUI 输出目录，并在节点内以缩略图网格展示
- 点击缩略图打开遮罩大图，`Esc` 或点击遮罩关闭
- 前端逻辑在 `web/nano_banana_gallery.js`，随 `WEB_DIRECTORY` 自动加载

## 兼容性与安装

- 原有节点名全部保持不变，基于原版搭建的工作流可直接使用。
- 本插件是原版的**替代品**，请勿与原版同时安装（两者节点注册名相同，会互相覆盖）。
- 安装：
  ```
  git clone https://github.com/polaris6668/Comfyui_Comfly.git
  ```
- 已安装的用户：更新前双击 `拉取更新.bat`；修改后双击 `推送更新.bat`（需协作者权限）。

## 协议

Apache License 2.0（同原项目），详见 [LICENSE](LICENSE)。
