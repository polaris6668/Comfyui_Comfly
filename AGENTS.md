# AGENTS.md — 团队协作与维护规范

本仓库（`Comfyui_Comfly`）由团队多人共同维护，所有在本仓库内工作的 AI Agent 必须严格遵守以下规则。

---

## 1. Git 协作红线（必须严格遵守）

1. **严禁破坏性 Git 操作**
   - 禁止执行 `git push --force`、`git push -f`、`git reset --hard`、`git clean -fd` 等会覆盖或销毁历史/他人改动的操作。
   - 禁止修改或重写已推送到远程 `main` 的历史提交（禁止对已推送提交使用 `amend` / `rebase` 后强推）。

2. **严禁泄露 API Key 与本地配置**
   - **绝对禁止提交**任何包含真实凭证的文件或硬编码密钥，包括但不限于：
     - `Comflyapi.json`、`proxy_config.json`、`config.json`、`.env`、`.env.*`、`*.key`
     - 真实 Comfly API Key、火山引擎 Key、OpenAI / Gemini Key、代理密码或 Token
   - **特别注意**：提交 `workflow/*.json` 示例工作流前，必须检查并清空节点里残留的 `apikey` / `api_key` 字段。
   - 不要提交本地备份和临时文件（如 `*的副本*`、`*_副本*`、`*.bak`、`__pycache__/`）。

3. **先拉后改，先拉后推**
   - 每次开始修改前，先执行 `git pull` 拉取最新代码，并向用户简报近期更新（如有）。
   - 遇到合并冲突时，**先对比并告知用户双方各改了什么**，等待用户决定保留方案后再合并，严禁擅自丢弃任一方代码。

4. **提交前必检 & 谨慎推送**
   - `git commit` 前必须先查看 `git status` 和 `git diff --cached`，逐项确认无敏感信息、无无关文件、无临时副本。
   - 不要使用盲目的 `git add -A` / `git add .`（改为显式 `git add <具体文件>`）。
   - 小改动确认无误后可推送 `main`；较大重构或不确定是否影响同事工作流时，建议新建分支推送并提 Pull Request 审阅后再合入 `main`。

---

## 2. 仓库核心文件索引

| 文件 / 目录 | 说明 |
| --- | --- |
| `__init__.py` | ComfyUI 插件入口与节点注册 |
| `comfly_config.py` | Comfly Base URL 与 `Comflyapi.json` 配置读写 |
| `utils.py` | 公共图像处理、编码与请求辅助函数 |
| `nodes/nodes_doubao.py` | 豆包 / Seedance / Seedream 相关节点 |
| `nodes/nodes_google.py` | Google / Gemini / Nano Banana 相关节点 |
| `nodes/nodes_openai.py` | OpenAI / GPT-Image / Sora 相关节点 |
| `nodes/nodes_kling.py` | 可灵（Kling）相关节点 |
| `nodes/nodes_vidu.py` | Vidu 相关节点 |
| `nodes/nodes_flux.py` | Flux 相关节点 |
| `nodes/nodes_midjourney.py` | Midjourney 相关节点 |
| `nodes/nodes_qwen.py` | 通义千问（Qwen）相关节点 |
| `nodes/nodes_suno.py` | Suno 音频相关节点 |
| `nodes/nodes_MiniMax.py` | MiniMax 相关节点 |
| `workflow/` | 示例 ComfyUI 工作流（严禁含真实 Key） |

---

## 3. 修改后基本自检

- 修改 `.py` 后，运行语法检查：`python3 -m py_compile <修改的.py文件>`
- 调整节点输入参数（`INPUT_TYPES`）或模型列表时，尽量保持与现有 ComfyUI 工作流 JSON 兼容（避免随意破坏已有必填参数顺序）。
