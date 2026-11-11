# NJUEduAgent

NJUEduAgent 是一个面向大学化学史与化学哲学课程的 AI 教学系统。首个试点场景为南京大学通识课《化学史和化学哲学》。

项目目前处于设计与原型验证阶段，尚不适合用于正式教学或处理真实学生数据。

## 项目目标

我们希望智能体不仅给出知识结论，还能引导学生回到科学发现的历史情境，依据当时的材料和证据进行推理、探索与反思。

项目遵循以下原则：

- **教师是第一责任人**：学生端智能体使用的课程内容和能力均由教师审核发布。
- **史实可信、引用可溯**：重要陈述应关联可靠来源，学习评价应关联学生原话。
- **个性化学习节奏**：根据学生状态提供分级脚手架，但不绕过课程目标。
- **形成性评价**：评价用于学生反思和教师调整教学，不作为分数。
- **扩展而非 fork**：优先通过适配器、中间件、Skill 和 Tool 扩展成熟 Agent Harness。

## 系统设想

系统包含两个相互配合的 Harness：

- **备课 Harness**：帮助教师准备、审核、版本化并发布课程包。
- **学习 Harness**：加载已发布课程包，引导学生完成一个学习单元。

两端共用模型网关、RAG、Memory、工具运行时和审计日志。经过审核和版本锁定的课程包，是备课端交付给学习端的内容契约。

整体系统计划包括：

- 学生 Web：对话、引用展开、可视化画布和反思报告；
- 教师 Web：课程准备、实时看板、报告和教师悄悄话；
- 基于 FastAPI 的服务层和实时事件通道；
- 使用 Postgres/pgvector 保存课程、会话、检索数据和学习画像；
- OpenAI 兼容的模型网关，按角色路由不同模型；
- 带证据的 RAG、史实核查和浏览器可视化沙箱。

## 当前里程碑

第一阶段只实现一个可验证的最小闭环：

1. 验证 Deep Agents 对 OpenAI 兼容模型的支持；
2. 加载一个经过人工审核的课程单元；
3. 引导一名学生依据材料完成一个教学锚点；
4. 将一条教师悄悄话注入下一次模型调用；
5. 持久化并恢复教学状态和会话事件。

完整教师端、自动备课、自由可视化生成和完整评价体系暂不作为该里程碑的前置条件。

## 仓库结构

```text
NJUEduAgent/
|-- .agents/plugins/                 # 本地插件 marketplace
|-- .github/                         # CI、PR 模板和协作规则
|-- deepagents/                      # Deep Agents 上游源码快照
|-- plugins/
|   `-- chem-history-rutherford/     # 卢瑟福核式原子模型插件
|-- src/njueagent/                   # 配置、模型网关和插件发现公共代码
|-- harness.py                       # 中央多插件 Harness
|-- start.cmd                        # Windows CMD 推荐入口
|-- start.ps1                        # PowerShell 入口
|-- requirements.txt                 # 原型运行依赖
`-- README.md
```

`deepagents/` 是基础代码和参考实现；NJUEduAgent 自有代码位于 `src/`、`plugins/`
和根目录入口中，通过 Tool、Skill 和适配器扩展 Deep Agents，不修改上游核心。

## 开始开发

克隆仓库并创建功能分支：

```bash
git clone git@github.com:13isnow/NJUEduAgent.git
cd NJUEduAgent
git switch -c feat/short-description
```

Deep Agents SDK 支持 Python 3.11 至 3.14；当前 Windows 原型使用 Python 3.14
完成验证。创建本地环境并安装依赖：

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 配置 GPT API

在仓库根目录复制示例配置并填写个人开发密钥：

```bash
cp .env.example .env
```

Windows PowerShell 使用：

```powershell
Copy-Item .env.example .env
```

配置项：

| 变量 | 说明 |
|---|---|
| `OPENAI_API_KEY` | OpenAI 或兼容网关密钥 |
| `OPENAI_BASE_URL` | OpenAI 兼容 API 根地址，通常以 `/v1` 结尾 |
| `base_model` | Harness 基础模型，当前验证值为 `gpt-5.6-sol` |

`.env` 已被 Git 忽略，禁止提交真实密钥。

运行只读连通性测试：

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -m unittest tests.test_openai_api -v
```

该测试调用 `/v1/models` 验证认证和 GPT 模型可见性，不发起生成请求。未配置 `OPENAI_API_KEY` 时测试会跳过，公共 CI 不需要保存个人密钥。

提交 PR 前运行当前基础检查：

```bash
git diff --check
python -m compileall -q harness.py src plugins/chem-history-rutherford
```

完整提交流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 运行入口

中央入口读取仓库根目录的 `.env`，并从 `.agents/plugins/marketplace.json`
自动发现 SDK 插件。

### Windows CMD（推荐）

```bat
cd /d C:\path\to\NJUEduAgent
start.cmd
```

`start.cmd` 不受 PowerShell 执行策略影响，也可以在资源管理器中双击运行。

### PowerShell

```powershell
cd C:\path\to\NJUEduAgent
.\start.ps1
```

若执行策略阻止 `.ps1`：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

### 自然语言调用插件

启动后输入：

```text
展示一个可以旋转和选择电子的卢瑟福核式模型
```

模型会自动调用 `show_rutherford_model`，终端输出本地查看器地址：

```text
[模型地址] http://127.0.0.1:<动态端口>/?electron_count=8
```

保持 Harness 终端运行并在浏览器打开该地址。查看器支持旋转、缩放、平移和选择
原子核或电子。

### 单次请求与模型覆盖

CMD 单次请求：

```bat
start.cmd "展示卢瑟福核式模型"
```

PowerShell 单次请求并临时覆盖模型：

```powershell
.\start.ps1 -Prompt "展示卢瑟福核式模型" -Model "gpt-5.6-sol"
```

模型配置优先级为：命令行 `-Model`、`.env` 的 `base_model`、网关 `/models`
自动发现。

交互命令：`/new` 新建会话，`/quit` 退出 Harness。

## 添加插件

新增插件时不修改 `harness.py`。在 marketplace 中登记插件目录，并在插件的
`plugin.json` 中声明 SDK 入口：

```json
{
  "extensions": {
    "com.njueduagent.harness": {
      "pythonEntrypoint": "./sdk_plugin.py"
    }
  }
}
```

入口文件实现 `load_plugin(plugin_root)`，返回
`njueagent.plugins.PluginContribution`，其中包含工具、系统提示片段和关闭回调。

## 路线图

- **P0 选型与原型**：验证 Harness、模型兼容性、首个课程单元、教师指令和并发能力。
- **P1 学习端核心**：导师 Agent、课程 Skill、RAG 与引用、史实核查、学生对话界面和模型网关。
- **P2 展示模块**：可视化 Skill、浏览器沙箱、化学组件库和操作事件回传。
- **P3 评价与教师端**：证据化评价、学习画像、反思报告、教师看板和干预流程。
- **P4 备课端**：课程设计 Agent、课程审核发布和教学资产复用。
- **P5 内测与试点**：内部测试、隐私与治理补全，以及受控课程试点。

## 数据与安全

禁止提交 API Key、账号凭据、私有课程资料和可识别的学生数据。进入真实教学试点前，必须单独评审身份认证、访问控制、知情同意、数据留存、审计和模型供应商的数据处理方式。

## 许可证

`deepagents/` 下的代码保留上游 MIT 许可证，详见 [`deepagents/LICENSE`](deepagents/LICENSE)。NJUEduAgent 新增代码的许可证尚未确定。
