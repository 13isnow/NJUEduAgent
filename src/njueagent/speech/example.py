from TTS import TTSService

import argparse



def main():
    parser = argparse.ArgumentParser(description="TTS Service")
    parser.add_argument("--backend", type=str, default="backend_edgetts", help="TTS backend to use")
    parser.add_argument("--text", type=str, required=True, help="Text to synthesize")
    parser.add_argument("--output_file", type=str, default="output.mp3", help="Output file path")
    args = parser.parse_args()

    tts_service = TTSService(parser, backend=args.backend)
    output_file = tts_service.synthesize(text=args.text, output_file=args.output_file, stream=False)
    print(f"Audio saved to: {output_file}")

if __name__ == "__main__":
    main()
