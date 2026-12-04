# Comfly Seedream 5.0 / V5 Pro 接入说明

## 节点信息

插件在 `nodes/nodes_seedream5.py` 中定义此节点，并在 `__init__.py` 中注册。原 Seedream 3/4 节点和工作流仍可使用。

节点显示名：**Comfly Seedream 5.0 / V5 Pro**
节点类型：`Comfly_Seedream_5`
菜单分类：`Comfly / Doubao`

一个节点下拉切换两个准确模型 ID：
- `seedream-v5-pro`
- `doubao-seedream-5-0-260128`

## 如何使用

1. 重启 ComfyUI，再刷新浏览器。仅刷新网页不会加载新增 Python 节点。
2. 双击画布搜索 `Comfly Seedream 5.0`，或者拖入 `workflow/seedream5-pro-example.json` / `workflow/seedream5-doubao-example.json`。两个示例分别预选上述两个模型，不包含密钥。
3. 填写 prompt，初次建议保留 `aspect_ratio=1:1`、`resolution=2K`、`response_format=b64_json`。
4. 如果原 Comfly 配置已保存可用密钥，apikey 留空即可。也可以将 `Comfly API Settings` 的 apikey 输出连接到新节点的 apikey 输入（右键输入控件转为输入，如需要）。不要把实际 key 写入要分享的工作流。支持环境变量 COMFLY_API_KEY；读取优先级：节点输入 > 环境变量 > 原 Comfly 配置。
5. base_url 留空使用当前 Comfly 配置；默认 API 服务为 https://ai.comfly.org。不要填模型详情网页地址。
6. image 输出接 `Save Image` 或 `Preview Image`。点击运行会发出付费 API 请求，不需要下载模型权重。
7. 文生图：image1~image10 全不连接。参考图编辑：连接 Load Image 到一个或多个 image 输入。支持 IMAGE 批次；适配器保守限制总参考图最多 10 张。没有蒙版输入，局部修改请用提示词描述。

## 两模型的差异

共同 POST `/v1/images/generations`，并使用 `Authorization: Bearer ...`。实现没有复用旧 4.0 的全部参数，而是区分请求字段：

| 参数 | seedream-v5-pro | doubao-seedream-5-0-260128 |
| --- | --- | --- |
| model / prompt / size / response_format | 发送 | 发送 |
| image | 有参考图时发送字符串数组 | 有参考图时发送字符串数组 |
| output_format | png 或 jpg | 不发送 |
| seed | 不发送，即使界面填了数值 | >=0 时发送；-1 不发送 |
| watermark | 不发送 | 按开关发送 |
| stream / n / guidance_scale | 不发送 | 不发送 |

`seedream-v5-pro` 以 Comfly 自己的模型 ID 和接口字段为准，不擅自替换成火山直连的 pro ID。Comfly pro 文档给出 1K/2K 与 1024~2048 的尺寸说明。新版画幅预设按原生 pro 总像素范围生成非方形尺寸，不再把宽高每边都限制在 1024~2048；此处是基于原生模型规格的适配推断，具体 Comfly 渠道是否接受仍需真实请求验证。旧 API 调用显式传 size 时保留原校验。不要将火山直连 pro 的其他档位直接视为 Comfly 已支持。

火山当前官方文档把 `doubao-seedream-5-0-260128` 列为 Seedream 5.0 lite（不是 pro），支持 2K/3K/4K；明确尺寸的总像素范围为 3,686,400~16,777,216，宽高比 1:16~16:1。节点对 lite 按此校验，避免把旧 4.0 默认 1K 带入 5.0。Comfly 对 lite 的目录仍链接部分旧通用文档，因此最终渠道兼容性仍需真实请求验证。

## 画幅与分辨率下拉框（新版）

- aspect_ratio：1:1、3:2、2:3、4:3、3:4、5:4、4:5、16:9、9:16、2:1、1:2、21:9、9:21。
- resolution：1K、2K、4K；默认 2K。
- 节点自动把两项转换为 API 的宽x高，不向接口发送比例字符串。K 档位按像素面积计算，不是强制最长边为 1024/2048/4096。保持精确比例，宽高均为 8 的倍数；因此部分比例实际像素略低于方形档位目标。
- 例如 1:1 + 2K = 2048x2048；16:9 + 2K = 2688x1512；9:16 + 2K = 1512x2688。
- Pro 仅开放原生 1K/2K，选择 4K 会在请求前报错；豆包仅开放 2K/4K，选择 1K 会在请求前报错。不暗中改档、不用本地放大伪装原生 4K。
- 重启 ComfyUI 并刷新网页后，旧画布节点请删除后重新添加，或重新导入更新后的示例，避免旧 size 文本框的控件值错位。仅后端 API 的显式 size 参数保留兼容，不承诺旧界面 JSON 自动迁移。

## 十个参考图输入

节点现有 image1~image10 共十个可选 IMAGE 输入，按数字顺序打包发送，允许跳过任意接口。所有接口的批次图片合计最多十张；超过会在付费请求前报错。原有五个接口的名称及调用方式保留。更新后重启 ComfyUI 并刷新；如旧节点未出现新接口，重新添加节点或导入更新后的示例。新增三个测试覆盖十接口注册与顺序、仅连接第十接口、批次超额拦截；未调用收费接口。

## 连续出图与缓存

`request_nonce` 是本地缓存控制，不会发送给 API，也不是模型 seed。想让相同提示词每次重新出图：将其 control_after_generate 设置为 increment 或 randomize。想复用缓存：保持 fixed，其他输入也不变。默认示例为 fixed，防止意外重复扣费。

## 使用限制

- 渠道是否支持所选模型和尺寸取决于账号权限与当前服务配置。
- 不提供自动重试：请求超时后，服务端可能已经扣费。请先查 Comfly 请求/消费记录。
- 错误会使节点明确报错，而不是用空白图片冒充成功。

## 常见问题

- 找不到节点：确保完全重启 ComfyUI，再看终端是否有导入错误；不是只刷新页面。
- 401：密钥不正确或过期。403/无可用渠道：检查令牌分组及该模型权限。
- 400 size：先用 1:1 + 2K（2048x2048）；注意 lite 不能直接用旧节点的 1K。
- URL 图片下载失败：保留默认 b64_json，避免额外 CDN 下载环节。
- 超时：先检查消费记录，不要连续点击重试。
- 更新插件后请重启 ComfyUI 并刷新浏览器。旧工作流的兼容性见上文。

## 来源

- 用户提供的 Comfly pro 页面：https://ai.comfly.org/zh/models/detail?key=seedream-v5-pro
- 用户提供的 Comfly lite 页面：https://ai.comfly.org/zh/models/detail?key=doubao-seedream-5-0-260128
- 页面实际公开模型目录及 OpenAPI 数据：https://ai.comfly.org/api/models/price?version=
- Comfly pro 接口文档（公开目录内嵌 schema 已读取）：https://gpt-best.apifox.cn/api-485030908
- 火山官方图片生成教程及型号/尺寸表：https://docs.volcengine.com/docs/ark/seedream-4-0-5-0?lang=zh
