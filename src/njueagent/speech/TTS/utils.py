import json


def play_pcm(pcm: bytes, sample_rate: int) -> None:
    from io import BytesIO
    import wave
    import winsound

    with BytesIO() as buffer:
        with wave.open(buffer, "wb") as output:
            output.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
            output.writeframes(pcm)
        winsound.PlaySound(buffer.getvalue(), winsound.SND_MEMORY)


def load_json(file_path) -> dict[str, str]:
    speakers = {}
    if file_path.exists():
        with file_path.open(encoding="utf-8") as file:
            for line in file:
                speakers.update(json.loads(line))
    return speakers


def save_json_one_line(file_path, content: dict[str, str]) -> None:
    with file_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(content, ensure_ascii=False) + "\n")
