import numpy as np
import json
from typing import Dict

def play_audio(wavs: np.ndarray)->None:
    from io import BytesIO
    import wave
    import winsound
    chunks = [np.ravel(w) for w in wavs if w is not None and np.size(w)]
    if not chunks:
        return
    samples = np.concatenate(chunks)
    pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    with BytesIO() as buffer:
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(24000)
            output.writeframes(pcm)
        winsound.PlaySound(buffer.getvalue(), winsound.SND_MEMORY)

def load_json(file_path) -> dict[str, str]:
    speakers = {}
    with file_path.open("r", encoding="utf-8") as file:
        for line in file:
            speakers.update(json.loads(line))
    return speakers


def save_json_one_line(file_path, content:Dict) -> str:
    with file_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(content, ensure_ascii=False) + "\n")