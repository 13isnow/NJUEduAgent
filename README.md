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
|-- .github/          # 项目级 CI、PR 模板和协作规则
|-- deepagents/       # Deep Agents 上游源码快照
|-- README.md         # 项目介绍
`-- CONTRIBUTING.md   # 开发与代码审查流程
```

后续 NJUEduAgent 自有代码将在仓库根目录下按 `src/`、`tests/`、`docs/` 等目录组织。`deepagents/` 是基础代码和参考实现，项目功能通常应在其外部通过扩展实现。

## 开始开发

克隆仓库并创建功能分支：

```bash
git clone git@github.com:13isnow/NJUEduAgent.git
cd NJUEduAgent
git switch -c feat/short-description
```

项目级依赖和启动命令将在第一个原型包落地时补充。Deep Agents SDK 要求 Python 3.11 或更高版本，其自身开发说明位于 `deepagents/`。

### 配置 GPT API

在仓库根目录复制示例配置并填写个人开发密钥：

```bash
cp .env.example .env
```

Windows PowerShell 可使用 `Copy-Item .env.example .env`。默认连接 OpenAI 官方 API；使用兼容网关时，可在 `.env` 中修改 `OPENAI_BASE_URL`。`.env` 已被 Git 忽略，禁止提交真实密钥。

运行只读连通性测试：

```bash
python -m unittest tests.test_openai_api -v
```

该测试调用 `/v1/models` 验证认证和 GPT 模型可见性，不发起生成请求。未配置 `OPENAI_API_KEY` 时测试会跳过，公共 CI 不需要保存个人密钥。

提交 PR 前运行当前基础检查：

```bash
git diff --check
python -m compileall -q deepagents/libs/deepagents/deepagents
```

完整提交流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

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
