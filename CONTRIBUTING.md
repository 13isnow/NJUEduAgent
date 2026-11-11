# 参与 NJUEduAgent 开发

本仓库面向一个小型跨学科团队。提交应当目标明确、便于审查，并对应具体的教学或工程问题。

## 开始任务前

1. 先搜索现有 Issue，避免重复工作。
2. 超过简单修正的工作，应先创建或认领 Issue。
3. 在 Issue 中写明目标、验收标准、负责人和依赖。
4. 开发前识别需要教师或内容负责人决定的问题。

每个任务只设一名主负责人。修改跨模块契约前，应先与受影响模块的负责人确认。

## 分支

从最新 `main` 创建短期分支：

```bash
git switch main
git pull --ff-only
git switch -c feat/course-package-validator
```

使用以下前缀：

- `feat/`：新功能；
- `fix/`：问题修复；
- `docs/`：文档；
- `test/`：测试；
- `refactor/`：不改变行为的重构；
- `chore/`：日常维护；
- `ci/`：自动化和工作流。

不要直接向 `main` 提交。分支合并后及时删除。

## Commit

提交信息采用 Conventional Commit 风格：

```text
feat(course): validate published course references
fix(session): preserve event order after reconnect
docs(repo): explain the first prototype milestone
test(memory): cover duplicate evaluation writes
```

一次提交只处理一个连贯问题，不要把无关的格式化、依赖升级和功能开发混在一起。

## 代码放置原则

- NJUEduAgent 自有能力优先放在 `deepagents/` 之外。
- 将 `deepagents/` 视为上游基础和参考快照。
- 修改 `deepagents/` 时，必须在 Issue 和 PR 中说明必要性。
- 不要把 `deepagents/.github/` 中的大型上游工作流复制到根目录。
- 当前仓库的自动化统一放在根目录 `.github/` 下。

## 本地检查

根据改动范围运行检查。当前仓库基础检查为：

```bash
git diff --check
python -m compileall -q deepagents/libs/deepagents/deepagents
```

根目录出现 `src/` 或 `tests/` 后，还应运行：

```bash
python -m compileall -q src tests
```

每个新增包都应记录安装、格式检查、测试和启动命令。测试应可重复执行；除明确标记的集成测试外，不应依赖真实模型凭据。

## 提交 Pull Request

推送分支并向 `main` 创建 PR：

```bash
git push -u origin feat/course-package-validator
```

PR 应满足：

- 一次只解决一个主要问题；
- 说明教学或用户需求，而不只是罗列代码改动；
- 适用时通过 `Closes #123` 关联 Issue；
- 列出验证命令、测试场景和结果；
- 说明契约、数据、安全、隐私、模型成本和迁移影响；
- 界面改动附截图；
- 已知必要工作未完成时保持 Draft 状态。

审查通过后使用 **Squash and merge**，最终提交标题同样遵循 Conventional Commit 风格。

## 代码审查

非简单改动至少由另一名成员审查。审查重点包括：

- 是否满足 Issue 的验收标准；
- 史实、引用和评价证据是否可追溯；
- 学生与教师的数据访问边界；
- 是否暴露密钥或可识别数据；
- Tool 权限、超时、重试和失败回退；
- 测试是否与改动风险匹配；
- 是否兼容课程、会话、事件和评价等共享契约；
- 对 Deep Agents 的修改能否改为适配器或扩展。

涉及教学行为的变更，还应由相应内容负责人使用代表性课程样例或对话进行检查。

## 敏感数据与密钥

禁止提交：

- API Key、Token、密码和私钥；
- 真实学生姓名、学号、对话和画像；
- 未经授权的私有课程资料；
- 生产数据库导出或模型服务日志。

本地开发使用不入库的 `.env` 文件，CI 使用 GitHub Actions Secrets。测试和示例必须使用脱敏数据。

## Issue 与项目管理

Issue 应尽量小，并包含明确验收标准。建议使用以下标签：

- `type:feature`、`type:bug`、`type:docs`；
- `area:harness`、`area:course`、`area:retrieval`、`area:frontend`、`area:evaluation`、`area:infra`；
- `priority:high`、`priority:medium`、`priority:low`；
- `status:blocked`。

任务被教学或架构决策阻塞时，应记录决策负责人和解除条件，不要由单个开发者默默确定永久契约。
