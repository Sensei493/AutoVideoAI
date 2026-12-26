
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


def _build_timeline(scenes, word_timings, total_duration):
    """Construit une timeline contenant les données complètes de chaque scène."""
    if not scenes:
        raise ValueError("Aucune scène à monter.")
    if total_duration <= 0:
        raise ValueError("La durée totale doit être positive.")

    def make_entry(scene, start, end):
        entry = dict(scene)
        entry.update({
            "scene": scene,
            "start": float(start),
            "end": float(end),
            "duration": float(end) - float(start),
        })
        return entry

    has_real_timings = all(
        scene.get("scene_start") is not None
        and scene.get("scene_end") is not None
        for scene in scenes
    )

    if has_real_timings:
        timeline = []

        for scene in scenes:
            start = max(0.0, float(scene["scene_start"]))
            end = min(float(total_duration), float(scene["scene_end"]))

            if end <= start:
                raise ValueError(
                    f"Timing invalide pour la scène {scene.get('scene_id', '?')}."
                )

            timeline.append(make_entry(scene, start, end))

        for previous, current in zip(timeline, timeline[1:]):
            if current["start"] < previous["end"] - 0.05:
                raise ValueError("Chevauchement entre deux scènes.")

        return timeline

    valid_timings = []

    for item in (word_timings or []):
        try:
            start = float(item.get("start", 0))
            duration = float(item.get("duration", 0))
        except (TypeError, ValueError):
            continue

        if item.get("text") and duration > 0:
            valid_timings.append({
                **item,
                "start": start,
                "duration": duration,
            })

    word_counts = [
        len(str(scene.get("narration", "")).split())
        for scene in scenes
    ]

    if (
        valid_timings
        and all(count > 0 for count in word_counts)
        and sum(word_counts) == len(valid_timings)
    ):
        timeline = []
        cursor = 0

        for scene, count in zip(scenes, word_counts):
            scene_words = valid_timings[cursor:cursor + count]
            cursor += count

            start = scene_words[0]["start"]
            end = scene_words[-1]["start"] + scene_words[-1]["duration"]

            timeline.append(make_entry(scene, start, end))

        if timeline:
            return timeline

    weights = []

    for scene, word_count in zip(scenes, word_counts):
        weight = float(scene.get("duration_seconds", 0) or 0)
        weights.append(weight if weight > 0 else max(1, word_count))

    total_weight = sum(weights) or len(scenes)
    timeline = []
    cursor = 0.0

    for index, (scene, weight) in enumerate(zip(scenes, weights)):
        start = cursor

        if index == len(scenes) - 1:
            end = float(total_duration)
        else:
            end = start + float(total_duration) * weight / total_weight

        timeline.append(make_entry(scene, start, end))
        cursor = end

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



def _visual_filter(
    index: int,
    media_type: str,
    duration: float,
    motion: str,
    scene: dict | None = None,
) -> str:
    """Prépare une scène verticale avec un mouvement adapté à sa caméra."""

    scene = scene or {}

    camera = str(scene.get("camera", "")).lower()
    action = str(scene.get("action", "")).lower()
    description = f"{camera} {action}"

    if media_type == "image":
        if motion == "fast":
            speed = 0.00055
            maximum_zoom = 1.16
        elif motion == "slow":
            speed = 0.00025
            maximum_zoom = 1.08
        else:
            speed = 0.00038
            maximum_zoom = 1.12

        zoom_out_terms = (
            "wide shot", "plan large", "plan d'ensemble",
            "plan general", "plan général", "pull back",
            "dolly out", "zoom out", "recul",
        )

        zoom_in_terms = (
            "close-up", "close up", "gros plan",
            "push in", "dolly in", "zoom in",
            "rapprochement", "avance vers",
        )

        left_terms = (
            "pan left", "travelling left", "vers la gauche",
            "panoramique gauche", "gauche",
        )

        right_terms = (
            "pan right", "travelling right", "vers la droite",
            "panoramique droite", "droite",
        )

        up_terms = (
            "tilt up", "vers le haut", "panoramique vertical haut",
        )

        down_terms = (
            "tilt down", "vers le bas", "panoramique vertical bas",
        )

        if any(term in description for term in zoom_out_terms):
            zoom = (
                f"max(1.0,{maximum_zoom:.3f}-"
                f"{speed:.6f}*on)"
            )
        else:
            zoom = f"min(1+{speed:.6f}*on,{maximum_zoom:.3f})"

        frame_count = max(1.0, duration * VIDEO_FPS)
        progress = f"min(on/{frame_count:.2f},1)"

        horizontal = "(iw-iw/zoom)/2"
        vertical = "(ih-ih/zoom)/2"

        if any(term in description for term in left_terms):
            horizontal = (
                f"(iw-iw/zoom)*(1-{progress})"
            )
        elif any(term in description for term in right_terms):
            horizontal = (
                f"(iw-iw/zoom)*{progress}"
            )

        if any(term in description for term in up_terms):
            vertical = (
                f"(ih-ih/zoom)*{progress}"
            )
        elif any(term in description for term in down_terms):
            vertical = (
                f"(ih-ih/zoom)*(1-{progress})"
            )

        return (
            f"[{index}:v]"
            "scale=1200:2134:force_original_aspect_ratio=increase,"
            "crop=1200:2134,"
            f"zoompan=z='{zoom}':"
            f"x='{horizontal}':"
            f"y='{vertical}':"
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
                scene=scene,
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
