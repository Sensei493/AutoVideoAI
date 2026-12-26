import argparse
import json
import os
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline


SAMPLE_RATE = 24000
LANG_CODE = "f"

# Voix par défaut. Chaque personnage peut avoir sa propre voix.
DEFAULT_VOICE = "ff_siwis"
DEFAULT_SPEED = 0.95

PIPELINE = None


def get_pipeline():
    global PIPELINE

    if PIPELINE is None:
        print("[KOKORO] Initialisation du moteur français...")
        PIPELINE = KPipeline(
            lang_code=LANG_CODE,
            repo_id="hexgrad/Kokoro-82M",
            device="cpu",
        )

    return PIPELINE


def generate_segment(text, voice, speed):
    """Génère une réplique avec la voix d'un personnage."""

    text = str(text).strip()

    if not text:
        return np.array([], dtype=np.float32)

    pipeline = get_pipeline()
    audio_parts = []

    for result in pipeline(
        text,
        voice=voice,
        speed=speed,
    ):
        if result.audio is None:
            continue

        audio = result.audio

        if hasattr(audio, "detach"):
            audio = audio.detach().cpu().numpy()

        audio_parts.append(np.asarray(audio, dtype=np.float32))

    if not audio_parts:
        raise RuntimeError(
            f"Kokoro n'a généré aucun audio pour : {text[:80]}"
        )

    return np.concatenate(audio_parts)


def normalize_dialogue(dialogue):
    """Normalise les dialogues tout en conservant les marqueurs de scènes silencieuses."""
    if isinstance(dialogue, str):
        dialogue = [{"line": dialogue}]

    normalized = []
    for item in dialogue or []:
        if not isinstance(item, dict):
            continue

        line = str(item.get("line", "")).strip()
        is_silence = bool(item.get("is_silence", False))

        if not line and not is_silence:
            continue

        normalized.append({
            "scene_id": str(item.get("scene_id", "")),
            "scene_duration_seconds": float(item.get("scene_duration_seconds", 0) or 0),
            "character": str(item.get("character", "Narrateur")),
            "line": line,
            "voice": item.get("voice") or DEFAULT_VOICE,
            "speed": float(item.get("speed", DEFAULT_SPEED) or DEFAULT_SPEED),
            "pause_after": float(item.get("pause_after", 0.25) or 0),
            "is_silence": is_silence,
        })

    return normalized


def generate_dialogue(dialogue, output_path):
    """Génère les dialogues Kokoro en respectant la durée et l'ordre des scènes."""
    from collections import defaultdict

    entries = normalize_dialogue(dialogue)
    if not entries:
        raise ValueError("Aucun dialogue valide à générer.")

    pipeline = get_pipeline()
    audio_parts = []
    word_timings = []
    cursor = 0.0

    scenes = []
    for entry in entries:
        scene_id = entry["scene_id"]
        if not scenes or scenes[-1]["scene_id"] != scene_id:
            scenes.append({
                "scene_id": scene_id,
                "target_duration": entry["scene_duration_seconds"],
                "entries": [],
            })
        scenes[-1]["entries"].append(entry)

    token_pattern = re.compile(r"\\w+(?:['’\\-]\\w+)*[.,!?;:…]*", re.UNICODE)

    for scene_index, scene in enumerate(scenes, 1):
        scene_start = cursor
        speech_duration = 0.0

        print(f"[KOKORO] Scène {scene_index}/{len(scenes)} - {scene['scene_id']}")

        for entry in scene["entries"]:
            if entry["is_silence"] or not entry["line"]:
                continue

            text = entry["line"]
            voice = entry["voice"]
            speed = entry["speed"]
            character = entry["character"]

            print(f"[KOKORO] Dialogue - {character} - {voice}")

            chunks = []
            for _, _, audio in pipeline(text, voice=voice, speed=speed):
                if audio is not None and len(audio):
                    chunks.append(np.asarray(audio, dtype=np.float32))

            if not chunks:
                continue

            segment = np.concatenate(chunks)
            segment_duration = len(segment) / SAMPLE_RATE
            audio_parts.append(segment)

            tokens = token_pattern.findall(text)
            if tokens:
                total_chars = sum(len(token) for token in tokens) or 1
                local_cursor = cursor
                for token in tokens:
                    word_duration = segment_duration * len(token) / total_chars
                    word_timings.append({
                        "text": token,
                        "character": character,
                        "scene_id": scene["scene_id"],
                        "start": round(local_cursor, 4),
                        "duration": round(word_duration, 4),
                    })
                    local_cursor += word_duration

            cursor += segment_duration
            speech_duration += segment_duration

            pause = entry["pause_after"]
            if pause > 0:
                silence = np.zeros(int(SAMPLE_RATE * pause), dtype=np.float32)
                audio_parts.append(silence)
                cursor += len(silence) / SAMPLE_RATE
                speech_duration += len(silence) / SAMPLE_RATE

        target_duration = scene["target_duration"]
        remaining = target_duration - speech_duration

        if remaining > 0:
            silence = np.zeros(int(SAMPLE_RATE * remaining), dtype=np.float32)
            if len(silence):
                audio_parts.append(silence)
                cursor += len(silence) / SAMPLE_RATE

        scene["start"] = round(scene_start, 4)
        scene["end"] = round(cursor, 4)

    if not audio_parts:
        raise ValueError("Aucun audio n'a pu être généré.")

    audio = np.concatenate(audio_parts)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), audio, SAMPLE_RATE)

    timings_path = output_path.with_name(output_path.stem + "_timings.json")
    timings_path.write_text(
        json.dumps(word_timings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    scene_timings_path = output_path.with_name(output_path.stem + "_scene_timings.json")
    scene_timings_path.write_text(
        json.dumps(
            [{"scene_id": scene["scene_id"], "start": scene["start"], "end": scene["end"]} for scene in scenes],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"[KOKORO] Audio : {output_path}")
    print(f"[KOKORO] Timings : {timings_path}")
    print(f"[KOKORO] Durée : {len(audio) / SAMPLE_RATE:.2f}s")
    return word_timings

def generate_dialogue(dialogue, output_path):
    """
    Génère une piste audio unique à partir de plusieurs personnages.

    Format dialogue :
    [
        {
            "character": "Goku",
            "line": "Je ne vais pas abandonner.",
            "voice": "ff_siwis",
            "speed": 0.95
        }
    ]
    """

    dialogue = normalize_dialogue(dialogue)

    if not dialogue:
        raise ValueError("Aucune réplique à générer.")

    audio_parts = []
    word_timings = []
    current_time = 0.0

    for index, item in enumerate(dialogue, start=1):
        character = item["character"]
        text = item["line"]
        voice = item["voice"]
        speed = item["speed"]

        print(
            f"[KOKORO] {index}/{len(dialogue)} "
            f"{character} - {voice}"
        )

        audio = generate_segment(text, voice, speed)

        duration = len(audio) / SAMPLE_RATE

        # Estimation des timings à partir des mots.
        words = re.findall(r"\S+", text)

        if words:
            total_weight = sum(len(word) for word in words)
            local_time = current_time

            for word in words:
                word_duration = (
                    duration * len(word) / total_weight
                )

                word_timings.append({
                    "text": word,
                    "character": character,
                    "start": round(local_time, 4),
                    "duration": round(word_duration, 4),
                })

                local_time += word_duration

        audio_parts.append(audio)
        current_time += duration

        pause = max(0.0, item.get("pause_after", 0.25))

        if index < len(dialogue):
            silence = np.zeros(
                int(SAMPLE_RATE * pause),
                dtype=np.float32,
            )
            audio_parts.append(silence)
            current_time += pause

    final_audio = np.concatenate(audio_parts)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    sf.write(output_path, final_audio, SAMPLE_RATE)

    timings_path = output_path.with_name(
        output_path.stem + "_timings.json"
    )

    with open(timings_path, "w", encoding="utf-8") as file:
        json.dump(
            word_timings,
            file,
            ensure_ascii=False,
            indent=2,
        )

    actual_duration = len(final_audio) / SAMPLE_RATE

    print(f"[KOKORO] Audio : {output_path}")
    print(f"[KOKORO] Timings : {timings_path}")
    print(f"[KOKORO] Durée : {actual_duration:.2f}s")

    return output_path, word_timings


def generate_voice(text, output_path, voice=DEFAULT_VOICE, speed=DEFAULT_SPEED):
    """Compatibilité avec l'ancien appel mono-voix."""

    return generate_dialogue(
        [{
            "character": "Narrateur",
            "line": text,
            "voice": voice,
            "speed": speed,
            "pause_after": 0,
        }],
        output_path,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--text-file")
    parser.add_argument("--dialogue-file")
    parser.add_argument("--output", required=True)
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED)

    args = parser.parse_args()

    if args.dialogue_file:
        with open(args.dialogue_file, "r", encoding="utf-8") as file:
            dialogue = json.load(file)

        generate_dialogue(dialogue, args.output)

    elif args.text_file:
        with open(args.text_file, "r", encoding="utf-8") as file:
            text = file.read().strip()

        if not text:
            raise ValueError("Le texte est vide.")

        generate_voice(
            text,
            args.output,
            args.voice,
            args.speed,
        )

    else:
        parser.error("Fournis --text-file ou --dialogue-file.")
