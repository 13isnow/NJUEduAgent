# Deep Agents 学生 Memory 扩展

宿主通过 `StudentMemory` 登记学习事件，课后整合证据，在下次创建学习助教时加载指定学生的记录。宿主负责提供学生身份、课次、聊天模型和持久化数据目录。

## 接入宿主

使用仓库的 Python 环境及 Deep Agents 依赖，将 `experiments/tas_memory_speech` 加入宿主的模块搜索路径。从仓库根目录运行 PowerShell 时可用以下配置。

```powershell
$env:PYTHONPATH = @('experiments/tas_memory_speech', 'src', 'deepagents/libs/deepagents', $env:PYTHONPATH) -join [IO.Path]::PathSeparator
```

下面的 `host_model`、`host_backend`、`host_middleware` 和 `host_checkpointer` 由已有 Agent 提供。`data_root` 指向宿主为学习记录分配的持久化目录。

```python
from deepagents import create_deep_agent
from learning_memory import Event, StudentMemory

memory = StudentMemory(data_root, model=host_model)
student_id = "student-a"
lesson = {"lesson_id": "atomic-models", "version": "v1"}

# 收到学生的最终发言或练习评分时登记。
memory.record(student_id, Event.final_turn(
    "class-1", "turn-1", "这里我还分不清。", source="text_final", lesson=lesson,
))
memory.record(student_id, Event.graded_exercise(
    "class-2", "submission-24", lesson=lesson, question_id="q1",
    question="谁提出了核式原子模型？", answer="卢瑟福", correct=True, support="hint",
))

# 课后处理该学生待整合的事件。
memory.consolidate(student_id)

# 学习助教沿用宿主既有的后端和中间件。
binding = memory.for_student(student_id, host_backend)
agent = create_deep_agent(
    model=host_model,
    backend=binding.backend,
    middleware=[*host_middleware, binding.middleware],
    checkpointer=host_checkpointer,
)
```

## 接口约定

- `record(student_id, event)` 只做本地登记，写盘成功后返回事件编号。发言使用 `asr_final` 或 `text_final`，同一次发言重传须沿用会话和轮次编号。练习使用学生范围内唯一的提交编号，每次实际作答分配新编号。帮助条件不明时使用 `unknown`，确认独立完成才用 `none`。
- `consolidate(student_id)` 课后使用宿主模型从发言中提取证据，练习直接沿用已有评分。成功处理的事件保存检查点，失败后可再次调用。
- `for_student(student_id, base_backend)` 将该学生的教学记录挂载到 Agent 的 `/memories/AGENTS.md`。宿主应按学生、角色和会话分配独立的 `thread_id`。数字人在自己的线程中保留本轮对话，学生在其中的最终发言可通过 `record()` 登记。

## 维护检查

在上述环境中，从仓库根目录运行 `python -m pytest experiments/tas_memory_speech/tests/test_memory_adapter.py -q`，检查学生目录隔离及同一线程读取更新后记录的行为。
