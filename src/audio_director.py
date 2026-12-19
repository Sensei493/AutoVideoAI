
"""Prépare la direction audio d'AutoVideoAI."""
from __future__ import annotations

from typing import Any


DEFAULT_VOICE = "fr-FR-DeniseNeural"

VALID_NARRATION_MODES = {"keep", "reduce", "optional", "remove"}

MUSIC_PROFILES = {
    "cinematic": {
        "search_query": "cinematic ambient background music",
        "volume": 0.16,
    },
    "playful": {
        "search_query": "playful comedy background music",
        "volume": 0.13,
    },
    "epic": {
        "search_query": "epic orchestral action background music",
        "volume": 0.17,
    },
    "tense": {
        "search_query": "dark suspense tension background music",
        "volume": 0.14,
    },
    "calm": {
        "search_query": "calm emotional ambient piano music",
        "volume": 0.13,
    },
    "none": {
        "search_query": "",
        "volume": 0.0,
    },
}

SOUND_EFFECT_PROFILES = {
    "punch": "realistic punch impact sound effect",
    "impact": "cinematic heavy impact sound effect",
    "whoosh": "fast movement whoosh sound effect",
    "kick": "martial arts kick impact sound effect",
    "sword": "sword clash metallic impact sound effect",
    "explosion": "cinematic explosion sound effect",
    "footsteps": "realistic footsteps sound effect",
    "crowd": "crowd reaction sound effect",
    "comic": "short cartoon comedy sound effect",
    "reaction": "funny surprised reaction sound effect",
    "transition": "soft cinematic transition whoosh",
    "notification": "subtle notification sound effect",
    "cinematic_impact": "deep cinematic trailer impact sound effect",
}


def _valid_mode(value: Any, default: str = "keep") -> str:
    mode = str(value or default).lower().strip()
    return mode if mode in VALID_NARRATION_MODES else default


def _get_music_profile(mood: str) -> dict:
    mood = str(mood or "cinematic").lower().strip()
    return MUSIC_PROFILES.get(mood, MUSIC_PROFILES["cinematic"]).copy()


def _effect_query(effect: str) -> str:
    """Convertit une intention de bruitage en requête de recherche."""
    normalized = str(effect).lower().strip()

    if normalized in SOUND_EFFECT_PROFILES:
        return SOUND_EFFECT_PROFILES[normalized]

    # Les descriptions produites par scene_planner sont
    # déjà généralement en anglais.
    return f"{normalized} sound effect"


def _scene_narration(scene: dict, global_mode: str) -> dict:
    mode = _valid_mode(
        scene.get("narration_mode"),
        global_mode,
    )

    enabled = mode != "remove"

    volume = {
        "keep": 1.0,
        "reduce": 0.72,
        "optional": 1.0,
        "remove": 0.0,
    }[mode]

    return {
        "enabled": enabled,
        "mode": mode,
        "volume": volume,
        "text": str(scene.get("narration", "")).strip(),
    }


def _scene_effects(scene: dict, global_effects: bool) -> list[dict]:
    raw_effects = scene.get("sound_effects", [])

    if not isinstance(raw_effects, list):
        raw_effects = []

    effects = []

    for effect in raw_effects[:5]:
        description = str(effect).strip()

        if not description:
            continue

        effects.append({
            "description": description,
            "search_query": _effect_query(description),
            "volume": 0.65,
        })

    # Ne crée pas artificiellement de bruitages si
    # le storyboard n'en a pas demandé.
    if not global_effects and not effects:
        return []

    return effects


def build_audio_plan(
    analysis: dict[str, Any],
    scenes: list[dict],
    voice: str = DEFAULT_VOICE,
) -> dict[str, Any]:
    """
    Prépare le plan audio complet.

    Cette fonction ne télécharge aucun fichier et ne lance
    aucun rendu. Elle fournit les instructions à l'éditeur.
    """

    print("\n[AUDIO] Préparation de la direction sonore...")

    global_mode = _valid_mode(
        analysis.get("narration_mode", "keep")
    )

    mood = str(
        analysis.get("music_mood", "cinematic")
    ).lower().strip()

    music_profile = _get_music_profile(mood)

    global_effects = bool(
        analysis.get("sound_effects", False)
    )

    scene_plans = []

    for scene in scenes:
        narration = _scene_narration(scene, global_mode)
        effects = _scene_effects(scene, global_effects)

        scene_music_mode = str(
            scene.get("music", "normal")
        ).lower().strip()

        if scene_music_mode == "none":
            music_volume = 0.0
        elif scene_music_mode == "low":
            music_volume = music_profile["volume"] * 0.45
        else:
            music_volume = music_profile["volume"]

        scene_plans.append({
            "scene_id": scene.get("scene_id"),
            "narration": narration,
            "music": {
                "mood": mood,
                "volume": music_volume,
                "enabled": music_volume > 0,
            },
            "sound_effects": effects,
            "subtitles": bool(scene.get("subtitles", True)),
        })

    narration_count = sum(
        1 for item in scene_plans
        if item["narration"]["enabled"]
    )

    effect_count = sum(
        len(item["sound_effects"])
        for item in scene_plans
    )

    plan = {
        "voice": {
            "provider": "edge-tts",
            "voice_id": voice,
            "rate": "-8%",
            "pitch": "-1Hz",
            "volume": "+0%",
            "enabled": narration_count > 0,
        },
        "music": {
            "mood": mood,
            "search_query": music_profile["search_query"],
            "base_volume": music_profile["volume"],
            "enabled": music_profile["volume"] > 0,
        },
        "mixing": {
            "narration_volume": 1.0,
            "music_volume": music_profile["volume"],
            "sound_effects_volume": 0.65,
            "duck_music_during_narration": True,
            "avoid_audio_clipping": True,
        },
        "scenes": scene_plans,
        "summary": {
            "total_scenes": len(scene_plans),
            "narrated_scenes": narration_count,
            "sound_effects_count": effect_count,
            "music_mood": mood,
        },
    }

    print(f"[AUDIO] Voix : {voice}")
    print(f"[AUDIO] Ambiance : {mood}")
    print(
        f"[AUDIO] Scènes narrées : "
        f"{narration_count}/{len(scene_plans)}"
    )
    print(f"[AUDIO] Bruitages prévus : {effect_count}")

    return plan
