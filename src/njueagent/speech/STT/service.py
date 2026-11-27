import re

class STTService:

    def __init__(self):
        from funasr import AutoModel

        self.model = AutoModel(
            model="iic/SenseVoiceSmall",
            vad_model="fsmn-vad",
            device="cpu",
        )

    def transcribe(self, audio_path) -> str:
        result = self.model.generate(
            input=audio_path,
            language="zh",
            use_itn=True,
        )
        if not result:
            return ""
        text = result[0].get("text") or ""
        return re.sub(r"<\|[^|]*\|>", "", text).strip()
        

    