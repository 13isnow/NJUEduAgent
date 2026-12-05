import asyncio

from memory_adapter import MEMORY_SOURCE, ReloadingMemoryMiddleware, build_memory_backend


def test_backend_routes_memories_to_the_student_directory(tmp_path):
    backend = build_memory_backend(tmp_path)
    assert backend.write(MEMORY_SOURCE, "# Profile\nName: A\n").error is None
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8").startswith("# Profile")
    assert "Name: A" in backend.read(MEMORY_SOURCE).file_data["content"]


def test_missing_memory_file_is_empty_not_an_error(tmp_path):
    backend = build_memory_backend(tmp_path)
    middleware = ReloadingMemoryMiddleware(backend=backend, sources=[MEMORY_SOURCE])
    update = middleware.before_agent({"messages": []}, None, None)
    assert update["memory_contents"] == {}


def test_same_thread_reload_sees_the_new_file(tmp_path):
    backend = build_memory_backend(tmp_path)
    middleware = ReloadingMemoryMiddleware(backend=backend, sources=[MEMORY_SOURCE])
    backend.write(MEMORY_SOURCE, "# Profile\nName: A\n")
    first = middleware.before_agent({"messages": []}, None, None)
    assert "Name: A" in first["memory_contents"][MEMORY_SOURCE]

    backend.write(MEMORY_SOURCE, "# Profile\nName: B\n")
    second = middleware.before_agent(
        {"messages": [], "memory_contents": first["memory_contents"]}, None, None
    )
    assert "Name: B" in second["memory_contents"][MEMORY_SOURCE]


def test_students_are_isolated(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    backend_a = build_memory_backend(root_a)
    backend_b = build_memory_backend(root_b)
    backend_a.write(MEMORY_SOURCE, "# Profile\nName: A\n")
    backend_b.write(MEMORY_SOURCE, "# Profile\nName: B\n")

    middleware_a = ReloadingMemoryMiddleware(backend=backend_a, sources=[MEMORY_SOURCE])
    middleware_b = ReloadingMemoryMiddleware(backend=backend_b, sources=[MEMORY_SOURCE])
    text_a = middleware_a.before_agent({"messages": []}, None, None)["memory_contents"][MEMORY_SOURCE]
    text_b = middleware_b.before_agent({"messages": []}, None, None)["memory_contents"][MEMORY_SOURCE]
    assert "Name: A" in text_a and "Name: B" not in text_a
    assert "Name: B" in text_b and "Name: A" not in text_b


def test_async_reload_works(tmp_path):
    backend = build_memory_backend(tmp_path)
    middleware = ReloadingMemoryMiddleware(backend=backend, sources=[MEMORY_SOURCE])
    backend.write(MEMORY_SOURCE, "# Profile\nName: Async\n")
    update = asyncio.run(middleware.abefore_agent({"messages": []}, None, None))
    assert "Name: Async" in update["memory_contents"][MEMORY_SOURCE]
