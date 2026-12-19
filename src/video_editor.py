
"""Moteur de montage video d'AutoVideoAI.

Ce module ne recherche et ne telecharge aucun media.
Il recoit les medias deja selectionnes par visual_matcher.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any


VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30

OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

STYLE_CONFIG = {
    "cinematic": {
        "transition": "fade",
        "transition_duration": 0.65,
        "motion": "slow",
    },
    "dynamic": {
        "transition": "smoothleft",
        "transition_duration": 0.24,
        "motion": "fast",
    },
    "explainer": {
        "transition": "fade",
        "transition_duration": 0.4,
        "motion": "medium",
    },
}


def _run(command: list[str]) -> None:
    """Execute FFmpeg et affiche une erreur exploitable."""
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Le rendu FFmpeg a echoue.\n"
            + result.stderr[-5000:]
        )


def _audio_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


def _normalize_word(value: str) -> str:
    return re.sub(
        r"[^\wÀ-ÿ'-]",
        "",
        str(value).casefold(),
        flags=re.UNICODE,
    )


def _scene_words(scene: dict) -> list[str]:
    return [
        word for word in re.findall(
            r"[\wÀ-ÿ'-]+",
            str(scene.get("narration", "")),
            flags=re.UNICODE,
        )
        if word
    ]


def _build_timeline(
    scenes: list[dict],
    word_timings: list[dict] | None,
    total_duration: float,
) -> list[dict]:
    """Associe chaque scene a une portion de la narration."""

    if not scenes:
        raise ValueError("Le plan de scenes est vide.")

    timeline = []
    valid_timings = [
        item for item in (word_timings or [])
        if item.get("text")
        and float(item.get("duration", 0)) > 0
    ]

    if valid_timings:
        cursor = 0

        for index, scene in enumerate(scenes):
            words = _scene_words(scene)
            count = len(words)

            if index == len(scenes) - 1:
                selected = valid_timings[cursor:]
            else:
                selected = valid_timings[cursor:cursor + count]

            if not selected:
                break

            start = float(selected[0]["start"])
            end = (
                float(selected[-1]["start"])
                + float(selected[-1]["duration"])
            )

            timeline.append({
                **scene,
                "start": max(0.0, start),
                "end": min(total_duration, end),
                "duration": max(0.1, min(total_duration, end) - start),
            })

            cursor += len(selected)

        # Si certaines scenes n'ont pas ete associees aux mots,
        # on repart sur une repartition proportionnelle.
        if len(timeline) == len(scenes):
            return timeline

    # Secours : repartition selon le nombre de mots par scene.
    weights = [max(1, len(_scene_words(scene))) for scene in scenes]
    total_weight = sum(weights)

    cursor = 0.0

    for scene, weight in zip(scenes, weights):
        duration = total_duration * weight / total_weight

        timeline.append({
            **scene,
            "start": cursor,
            "end": cursor + duration,
            "duration": duration,
        })

        cursor += duration

    timeline[-1]["end"] = total_duration
    timeline[-1]["duration"] = total_duration - timeline[-1]["start"]

    return timeline


def _selected_media(scene: dict) -> Path:
    """Recupere le chemin du media choisi par visual_matcher."""

    media = scene.get("selected_media")

    if isinstance(media, dict):
        candidates = [
            media.get("path"),
            media.get("local_path"),
            media.get("file"),
        ]
    elif isinstance(media, str):
        candidates = [media]
    else:
        candidates = []

    # Compatibilite avec des scenes contenant directement un chemin.
    candidates.extend([
        scene.get("media_path"),
        scene.get("local_path"),
        scene.get("image_path"),
        scene.get("video_path"),
    ])

    for candidate in candidates:
        if candidate:
            path = Path(candidate)
            if path.is_file():
                return path

    raise FileNotFoundError(
        f"Aucun fichier media local valide pour la scene "
        f"{scene.get('scene_id', '?')}."
    )


def _is_video(path: Path) -> bool:
    return path.suffix.lower() in {
        ".mp4", ".mov", ".mkv", ".webm",
        ".avi", ".m4v", ".ogv", ".mpeg",
    }


def _escape_subtitle_path(path: Path) -> str:
    return (
        str(path.resolve())
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace(",", "\\,")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _visual_filter(index: int, media_type: str, duration: float,
                   motion: str) -> str:
    """Prepare une scene au format vertical."""

    if media_type == "image":
        if motion == "fast":
            zoom = "min(1+0.00075*on,1.18)"
        elif motion == "slow":
            zoom = "min(1+0.00018*on,1.08)"
        else:
            zoom = "min(1+0.00035*on,1.12)"

        return (
            f"[{index}:v]"
            "scale=1200:2134:force_original_aspect_ratio=increase,"
            "crop=1200:2134,"
            f"zoompan=z='{zoom}':"
            "x='iw/2-(iw/zoom/2)':"
            "y='ih/2-(ih/zoom/2)':"
            "d=1:"
            f"s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:"
            f"fps={VIDEO_FPS},"
            f"trim=duration={duration:.4f},"
            "setpts=PTS-STARTPTS,"
            "setsar=1,format=yuv420p,"
            f"settb=AVTB[scene{index}]"
        )

    if motion == "fast":
        x = "(iw-ow)/2+14*sin(t*1.5)"
        y = "(ih-oh)/2+9*cos(t*1.3)"
    elif motion == "slow":
        x = "(iw-ow)/2+3*sin(t*0.25)"
        y = "(ih-oh)/2+2*cos(t*0.2)"
    else:
        x = "(iw-ow)/2+7*sin(t*0.5)"
        y = "(ih-oh)/2+4*cos(t*0.4)"

    return (
        f"[{index}:v]"
        "scale=1200:2134:force_original_aspect_ratio=increase,"
        f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT}:"
        f"x='{x}':y='{y}',"
        f"fps={VIDEO_FPS},"
        f"trim=duration={duration:.4f},"
        "setpts=PTS-STARTPTS,"
        "setsar=1,format=yuv420p,"
        f"settb=AVTB[scene{index}]"
    )


def _narration_volume_expression(
    timeline: list[dict],
    audio_plan: dict,
) -> str:
    """Construit une expression de volume selon les scenes."""

    expressions = []

    global_mode = (
        audio_plan.get("voice", {}).get("enabled", True)
    )

    if not global_mode:
        return "0"

    for scene in timeline:
        narration = scene.get("narration_mode", "keep")

        if isinstance(scene.get("narration"), dict):
            narration = scene["narration"].get("mode", narration)

        if narration == "remove":
            expressions.append(
                f"between(t,{scene['start']:.4f},{scene['end']:.4f})"
            )

    if not expressions:
        return "1"

    condition = "+".join(expressions)
    return f"if(gt({condition},0),0,1)"


def render_video(
    scenes: list[dict],
    narration_path: str | Path,
    audio_plan: dict,
    word_timings: list[dict] | None = None,
    subtitle_path: str | Path | None = None,
    music_path: str | Path | None = None,
    sound_effects: dict | None = None,
    output_path: str | Path | None = None,
    style: str = "cinematic",
) -> Path:
    """Assemble la video finale a partir du plan de scenes.

    sound_effects :
        {
            "scene_1": "output/sounds/impact.mp3",
            "scene_3": "output/sounds/whoosh.mp3"
        }
    """

    if style not in STYLE_CONFIG:
        style = "cinematic"

    narration_path = Path(narration_path)

    if not narration_path.is_file():
        raise FileNotFoundError(
            f"Fichier de narration introuvable : {narration_path}"
        )

    if not scenes:
        raise ValueError("Impossible de monter une video sans scene.")

    output_path = Path(
        output_path or OUTPUT_DIR / "video.mp4"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_duration = _audio_duration(narration_path)

    timeline = _build_timeline(
        scenes,
        word_timings,
        total_duration,
    )

    # Verification des medias avant de lancer FFmpeg.
    media_paths = [_selected_media(scene) for scene in timeline]
    media_types = [
        "video" if _is_video(path) else "image"
        for path in media_paths
    ]

    config = STYLE_CONFIG[style]
    transition = config["transition"]
    transition_duration = config["transition_duration"]
    motion = config["motion"]

    if len(timeline) > 1:
        transition_duration = min(
            transition_duration,
            min(item["duration"] for item in timeline) * 0.25,
        )
    else:
        transition_duration = 0.0

    command = ["ffmpeg", "-y"]

    # Inputs visuels.
    for path, media_type, scene in zip(
        media_paths, media_types, timeline
    ):
        if media_type == "image":
            command.extend([
                "-loop", "1",
                "-framerate", str(VIDEO_FPS),
                "-t", f"{scene['duration']:.4f}",
                "-i", str(path),
            ])
        else:
            command.extend([
                "-stream_loop", "-1",
                "-i", str(path),
            ])

    narration_index = len(media_paths)
    command.extend(["-i", str(narration_path)])

    music_index = None
    if music_path:
        music_file = Path(music_path)
        if music_file.is_file():
            music_index = narration_index + 1
            command.extend([
                "-stream_loop", "-1",
                "-i", str(music_file),
            ])

    # Inputs des effets sonores.
    effect_inputs = []

    for scene in timeline:
        scene_id = str(scene.get("scene_id", ""))
        effect_path = (sound_effects or {}).get(scene_id)

        if effect_path and Path(effect_path).is_file():
            input_index = narration_index + 1
            if music_index is not None:
                input_index += 1
            input_index += len(effect_inputs)

            command.extend(["-i", str(effect_path)])
            effect_inputs.append({
                "index": input_index,
                "scene": scene,
                "path": Path(effect_path),
            })

    filters = []

    # Preparation des scenes visuelles.
    for index, (path, media_type, scene) in enumerate(
        zip(media_paths, media_types, timeline)
    ):
        filters.append(
            _visual_filter(
                index,
                media_type,
                scene["duration"],
                motion,
            )
        )

    # Assemblage avec transitions.
    current_label = "scene0"
    accumulated_duration = timeline[0]["duration"]

    for index in range(1, len(timeline)):
        output_label = f"transition{index}"

        offset = accumulated_duration - transition_duration

        filters.append(
            f"[{current_label}][scene{index}]"
            "xfade="
            f"transition={transition}:"
            f"duration={transition_duration:.4f}:"
            f"offset={offset:.4f}"
            f"[{output_label}]"
        )

        current_label = output_label
        accumulated_duration += (
            timeline[index]["duration"] - transition_duration
        )

    # Sous-titres facultatifs.
    subtitle_enabled = any(
        scene.get("subtitles", True) is not False
        for scene in timeline
    )

    if subtitle_path and subtitle_enabled:
        subtitle_file = Path(subtitle_path)

        if subtitle_file.is_file():
            subtitle_filter = _escape_subtitle_path(subtitle_file)
            filters.append(
                f"[{current_label}]"
                f"subtitles='{subtitle_filter}',"
                "format=yuv420p[finalvideo]"
            )
        else:
            filters.append(
                f"[{current_label}]format=yuv420p[finalvideo]"
            )
    else:
        filters.append(
            f"[{current_label}]format=yuv420p[finalvideo]"
        )

    # Mixage de la narration, de la musique et des effets.
    narration_volume = _narration_volume_expression(
        timeline,
        audio_plan,
    )

    filters.append(
        f"[{narration_index}:a]"
        f"volume='{narration_volume}',"
        "aresample=44100,"
        "aformat=sample_fmts=fltp:"
        "sample_rates=44100:"
        "channel_layouts=stereo[narration]"
    )

    audio_labels = ["[narration]"]

    if music_index is not None:
        music_volume = float(
            audio_plan.get("music", {}).get("base_volume", 0.14)
        )
        music_volume = max(0.0, min(0.5, music_volume))

        filters.append(
            f"[{music_index}:a]"
            "aresample=44100,"
            f"volume={music_volume:.3f},"
            f"atrim=duration={total_duration:.4f},"
            "asetpts=PTS-STARTPTS[music]"
        )
        audio_labels.append("[music]")

    for effect_number, effect in enumerate(effect_inputs):
        scene = effect["scene"]
        delay_ms = max(0, round(scene["start"] * 1000))
        label = f"effect{effect_number}"

        filters.append(
            f"[{effect['index']}:a]"
            "aresample=44100,"
            "aformat=sample_fmts=fltp:"
            "sample_rates=44100:"
            "channel_layouts=stereo,"
            f"volume=0.65,"
            f"adelay={delay_ms}|{delay_ms},"
            f"atrim=duration={total_duration:.4f}"
            f"[{label}]"
        )
        audio_labels.append(f"[{label}]")

    filters.append(
        "".join(audio_labels)
        + f"amix=inputs={len(audio_labels)}:"
        "duration=first:normalize=0,"
        "alimiter=limit=0.95[audiofinal]"
    )

    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[finalvideo]",
        "-map", "[audiofinal]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-r", str(VIDEO_FPS),
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", f"{total_duration:.3f}",
        "-movflags", "+faststart",
        str(output_path),
    ])

    print("\n========== MONTAGE VIDEO ==========")
    print(f"Scenes : {len(timeline)}")
    print(f"Videos : {media_types.count('video')}")
    print(f"Images : {media_types.count('image')}")
    print(f"Duree : {total_duration:.2f} secondes")
    print(f"Style : {style}")
    print(f"Musique : {'oui' if music_index is not None else 'non'}")
    print(f"Effets sonores : {len(effect_inputs)}")
    print(f"Sous-titres : {'oui' if subtitle_path else 'non'}")

    _run(command)

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("Le fichier video final n'a pas ete cree.")

    print(f"\nVideo finale : {output_path}")
    return output_path
