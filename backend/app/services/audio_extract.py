import subprocess


def extract_audio_wav(input_path: str) -> str:
    """Pulls a plain WAV audio track out of a recording (which may be video+audio, as the
    candidate's webm is). gpt-audio's input format is stricter than Whisper's — it doesn't
    reliably accept webm — so this guarantees a format it actually supports.

    Applies ffmpeg's ``loudnorm`` (EBU R128 loudness normalization) so a quiet / far-from-mic
    recording is brought up to a consistent, audible level before transcription. Quiet audio is the
    main reason the full-recording transcript came back as silence that Whisper hallucinated over;
    normalizing here (plus the capture-time autoGainControl on the frontend) gives the model real
    speech to read. Measured on a quiet (-45 dB) clip, loudnorm lifts it to ~-23 dB — a usable ASR
    level — where ``dynaudnorm`` with default settings left it unchanged."""
    output_path = input_path.rsplit(".", 1)[0] + "_audio.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-i", input_path, "-vn", "-af", "loudnorm", "-ar", "16000", "-ac", "1", output_path],
        check=True,
        capture_output=True,
    )
    return output_path
