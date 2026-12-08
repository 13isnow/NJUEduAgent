"""Live speech smoke test. The model echoes transcribed text instead of calling the agent."""

import asyncio
import logging

from . import InteractiveChat, InteractiveChatCfg, SoundDeviceAudio


class _Echo:
    async def reply(self, text: str) -> str:
        return text


async def main(cfg: InteractiveChatCfg) -> None:
    chat = InteractiveChat.from_config(_Echo(), cfg)
    with SoundDeviceAudio(cfg.audio_io_cfg) as audio:
        print("Microphone on (echo test). Wear headphones; Ctrl+C to exit.", flush=True)
        await chat.run(audio, spk_name=cfg.tts_cfg.spk_name)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        asyncio.run(main(InteractiveChatCfg.from_cli()))
    except KeyboardInterrupt:
        pass
