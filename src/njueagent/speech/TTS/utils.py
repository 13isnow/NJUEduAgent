import numpy as np
import json
from typing import Dict

def play_audio(wavs: np.ndarray)->None:
    import sounddevice as sd
    chunks = [np.ravel(w) for w in wavs if w is not None and np.size(w)]
    if not chunks:
        return
    samples = np.concatenate(chunks)
    sd.play(samples, samplerate=24000)
    sd.wait()

def load_json(file_path) -> dict[str, str]:
    speakers = {}
    if not file_path.exists():
        return speakers
    with file_path.open("r", encoding="utf-8") as file:
        for line in file:
            speakers.update(json.loads(line))
    return speakers


def save_json_one_line(file_path, content:Dict) -> str:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(content, ensure_ascii=False) + "\n")
