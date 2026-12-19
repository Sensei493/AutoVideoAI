"""Construit un plan de montage scène par scène à partir du script."""
from __future__ import annotations

import json
import re
import urllib.request
import urllib.error
from typing import Any

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5:3b"


def split_script(script: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", script.strip()) if part.strip()]


def _request_plan(prompt: str, timeout: int = 150) -> Any:
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.12, "top_p": 0.8},
    }
    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))
    return json.loads(result.get("response", "[]"))


def _fallback_plan(topic: str, script: str, analysis: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = []
    content_type = analysis.get("content_type", "story")
    is_fight = content_type == "fight"
    is_joke = content_type == "joke"
    sentences = split_script(script)
    for index, sentence in enumerate(sentences):
        lower = sentence.casefold()
        action_words = ("frappe", "coup", "attaque", "esquive", "explose", "tombe", "combat", "affronte", "saute", "charge")
        action = is_fight and any(word in lower for word in action_words)
        scenes.append({
            "scene_id": index + 1,
            "narration": sentence,
            "visual_query": f"{topic} {sentence[:90]} cinematic scene",
            "media_preference": "video" if action else "either",
            "narration_mode": "optional" if action else "keep",
            "subtitles": not (action and analysis.get("subtitle_mode") == "remove"),
            "sound_effects": ["punch impact", "whoosh", "body movement"] if action else [],
            "music": "low" if action else analysis.get("music_mood", "cinematic"),
            "visual_goal": "show the described action clearly" if action else "illustrate this sentence literally and coherently",
        })
    return scenes


def plan_scenes(topic: str, script: str, analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Crée une liste de scènes validée. Repli déterministe si Qwen échoue."""
    sentences = split_script(script)
    if not sentences:
        return []

    prompt = f"""
Tu es un réalisateur qui prépare le storyboard et le montage d'une vidéo verticale.
Tu dois créer exactement {len(sentences)} scènes, une par phrase, dans le même ordre.

SUJET : {topic}
ANALYSE : {json.dumps(analysis, ensure_ascii=False)}
PHRASES : {json.dumps(sentences, ensure_ascii=False)}

Pour chaque phrase, décide ce que le spectateur doit voir et entendre.
- La recherche visuelle doit représenter précisément le sujet, les personnages et l'action ; évite les images génériques.
- Garde les mêmes personnages, vêtements, lieux et univers visuel quand le script parle de la même séquence.
- "video" est préférable pour une action, un combat ou un mouvement ; "image" pour un portrait, un décor ou une révélation fixe ; sinon "either".
- La narration doit être "keep", "optional" ou "remove". Ne retire pas la narration d'une phrase indispensable à la compréhension.
- Les sous-titres sont un booléen. Ils peuvent être désactivés pendant une action sans narration.
- Les bruitages doivent être des descriptions courtes en anglais, par exemple "punch impact", "sword clash", "whoosh", "crowd reaction". Ne mets aucun bruitage si la scène n'en a pas besoin.
- La musique vaut "normal", "low" ou "none".
- N'invente pas un événement absent de la phrase.

Retourne uniquement un tableau JSON contenant exactement {len(sentences)} objets avec ces champs :
{{"scene_id": 1, "narration": "phrase exacte", "visual_query": "3 à 8 mots anglais concrets", "media_preference": "video|image|either", "narration_mode": "keep|optional|remove", "subtitles": true, "sound_effects": ["sound description"], "music": "normal|low|none", "visual_goal": "courte description en anglais"}}
"""
    try:
        raw = _request_plan(prompt)
        if isinstance(raw, dict):
            raw = raw.get("scenes", [])
        if not isinstance(raw, list) or len(raw) != len(sentences):
            raise ValueError("Nombre de scènes incorrect.")

        valid = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ValueError("Scène JSON invalide.")
            media = str(item.get("media_preference", "either")).lower()
            narration_mode = str(item.get("narration_mode", "keep")).lower()
            music = str(item.get("music", "normal")).lower()
            if media not in {"video", "image", "either"}:
                media = "either"
            if narration_mode not in {"keep", "optional", "remove"}:
                narration_mode = "keep"
            if music not in {"normal", "low", "none"}:
                music = "normal"
            effects = item.get("sound_effects", [])
            if not isinstance(effects, list):
                effects = []
            valid.append({
                "scene_id": index + 1,
                "narration": sentences[index],
                "visual_query": str(item.get("visual_query", f"{topic} cinematic scene")).strip()[:180],
                "media_preference": media,
                "narration_mode": narration_mode,
                "subtitles": bool(item.get("subtitles", True)),
                "sound_effects": [str(x).strip()[:80] for x in effects[:4] if str(x).strip()],
                "music": music,
                "visual_goal": str(item.get("visual_goal", "show the sentence accurately")).strip()[:180],
            })
        return valid
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, TypeError):
        return _fallback_plan(topic, script, analysis)
