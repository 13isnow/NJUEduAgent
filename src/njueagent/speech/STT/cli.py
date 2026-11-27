"""Shared CLI rendering; only a completed transcript becomes a model prompt."""

import sys

from .protocol import ASRError


def recognize(service, audio_file=None):
    terminal = sys.stdout.isatty()

    def partial(text):
        if terminal:
            print('\r\033[2K[识别中] ' + text, end='', flush=True)
        else:
            print('[识别中] ' + text, flush=True)

    def stopped():
        print('\n录音结束，正在确认最终文字。', flush=True)

    try:
        print('正在连接语音识别服务……', flush=True)
        if audio_file:
            text = service.transcribe(audio_file, on_partial=partial)
        else:
            text = service.listen(
                on_partial=partial,
                on_ready=lambda: print(f'请说话，按 Enter 结束；Ctrl+C 取消，最长 {service.max_seconds:g} 秒。', flush=True),
                on_stopped=stopped,
            )
        print()
        if not text:
            print('未识别到有效语音，请重新输入 /speak，或直接输入文字。')
            return None
        print('你（语音）> ' + text)
        if 'final_wait_seconds' in service.metrics:
            print(f"[语音识别] 停止上传后 {service.metrics['final_wait_seconds']:.2f} 秒确认文字。")
        return text
    except KeyboardInterrupt:
        print('\n[已取消录音] 本轮语音未提交给模型。')
    except ASRError as error:
        print(f'\n[语音识别失败] {error}')
    return None
