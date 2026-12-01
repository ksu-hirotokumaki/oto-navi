"""Generate two original button sounds for the local OtoNavi demo."""

import argparse
import io
import math
import struct
import wave
from pathlib import Path


SAMPLE_RATE = 44_100
DURATION_SECONDS = 0.65
BUTTON_SECONDS = 0.12
REFLECTIONS = (
    (35, 0.34), (49, 0.27), (63, -0.24), (84, 0.23),
    (109, 0.19), (137, -0.16), (164, 0.15), (187, 0.13),
    (213, -0.12), (241, 0.11), (274, 0.10), (301, -0.08),
    (327, 0.07), (356, 0.06), (381, -0.045), (419, 0.035),
)


def button_samples():
    samples = []
    for frame in range(round(BUTTON_SECONDS * SAMPLE_RATE)):
        time = frame / SAMPLE_RATE
        fade = min(1, time / 0.002, (BUTTON_SECONDS - time) / 0.012)
        envelope = fade * math.exp(-time / 0.023)
        tone = 0.32 * math.sin(math.tau * 760 * time) + 0.16 * math.sin(
            math.tau * 1480 * time
        )
        samples.append(tone * envelope)
    return samples


def demo_samples():
    button = button_samples()
    frame_count = round(DURATION_SECONDS * SAMPLE_RATE)
    dry = button + [0.0] * (frame_count - len(button))
    reflected = dry.copy()
    for delay_ms, gain in REFLECTIONS:
        start = round(delay_ms * SAMPLE_RATE / 1000)
        for frame, sample in enumerate(button, start):
            reflected[frame] += gain * sample
    return {"S05.wav": dry, "S06.wav": reflected}


def wave_bytes(samples):
    pcm = struct.pack(f"<{len(samples)}h", *(round(sample * 32767) for sample in samples))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(pcm)
    return buffer.getvalue()


def main():
    default_output = Path(__file__).resolve().parents[1] / "backend" / "demo-audio"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=default_output)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    for filename, samples in demo_samples().items():
        path = output / filename
        data = wave_bytes(samples)
        if path.is_symlink() or (path.exists() and path.read_bytes() != data):
            parser.exit(1, f"Existing file differs; choose another output directory: {path}\n")
        if not path.exists():
            with path.open("xb") as audio:
                audio.write(data)
        print(path)


if __name__ == "__main__":
    main()
