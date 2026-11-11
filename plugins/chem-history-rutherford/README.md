# 卢瑟福核式模型 Deep Agents 插件

该插件提供 `show_rutherford_model` 工具。Deep Agents 可以根据中文自然语言自动调用工具，生成一个本地查看器 URL；Web 宿主也可以使用工具结果中的 `viewer.url` 作为沙箱 iframe 地址。

查看器支持旋转、缩放、平移和选择原子核/电子。轨迹线是空间观察辅助线，不表示玻尔式量子化轨道；电子数和尺度均为教学示意。

## Deep Agents SDK

中央 harness 位于仓库根目录，会从本地 marketplace 自动发现所有声明了 `com.njueduagent.harness` 入口的插件。它读取仓库根目录 `.env` 中的 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 和 `base_model`：

```powershell
cd NJUEduAgent
.\start.ps1
```

然后输入：

```text
展示一个可以旋转和选择电子的卢瑟福核式模型
```

也可以直接执行一次请求；进程会保持运行，使查看器 URL 持续可访问：

```powershell
.\start.ps1 -Prompt "展示卢瑟福核式模型"
```

模型优先读取命令行 `-Model`，其次读取 `deepagents/.env` 的 `base_model`，未配置时再从网关 `/models` 自动选择。

### 通用 SDK 接入

将本目录加入 `PYTHONPATH`，并把工具传入 `create_deep_agent`：

```python
from pathlib import Path
from deepagents import create_deep_agent
from rutherford_plugin import ViewerServer, create_rutherford_tool

server = ViewerServer(Path("plugins/chem-history-rutherford/web"))
agent = create_deep_agent(
    model=model,
    tools=[create_rutherford_tool(server)],
    system_prompt="需要展示卢瑟福模型时调用 show_rutherford_model。",
)
```

当前仓库的完整运行入口为根目录的 `harness.py`。

## dcode 插件

仓库根目录已包含本地 marketplace 清单。先添加 marketplace 并安装插件：

```powershell
dcode plugin marketplace add <NJUEduAgent 仓库目录>
dcode plugin install chem-history-rutherford@chem-history-local
```

该目录包含标准 `plugin.json`、Skill 和实验性 Python package extension。启动前设置：

```powershell
$env:DEEPAGENTS_CODE_EXPERIMENTAL = "1"
```

安装或更新插件后重启 `dcode`，然后输入类似：

```text
给我展示一个可以旋转和选择电子的卢瑟福核式原子模型。
```

## 工具返回协议

工具返回 JSON，主要字段如下：

- `artifact_type`: 固定为 `chem_history_model`
- `model`: 历史模型的结构化数据
- `viewer.url`: 本地查看器地址
- `viewer.embed`: `iframe`
- `viewer.sandbox`: `allow-scripts`

选择粒子时，iframe 向宿主发送：

```json
{"type":"chem-history:selection","modelId":"rutherford-nuclear-atom-1911","particle":{}}
```
