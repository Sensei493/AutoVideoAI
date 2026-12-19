"""Analyse le type de contenu et les intentions de réalisation d'AutoVideoAI."""
from __future__ import annotations

import json
import re
import urllib.request
import urllib.error
from typing import Any

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5:3b"

VALID_TYPES = {"story", "joke", "fight", "explainer", "documentary", "other"}
VALID_MODES = {"keep", "reduce", "optional", "remove"}

CHASE_TERMS = (
    "poursuit", "poursuis", "poursuivre", "poursuite",
    "chasse", "chasser", "pourchasse", "traque",
    "fuit", "fuir", "enfuit", "echappe", "echapper",
    "chase", "chasing", "pursuit", "pursuing",
)

REAL_FIGHT_TERMS = (
    "combat", "combats", "se bat", "bataille",
    "affrontement", "affronte", "duel", "bagarre",
    "fight", "fighting", "battle", "brawl",
)

ANIMAL_TERMS = (
    "lion", "lionne", "gazelle", "elephant",
    "tigre", "leopard", "guepard", "zebre",
    "girafe", "hyene", "antilope", "buffalo",
    "animal", "animaux", "wildlife",
)


def _is_chase_without_fight(topic: str, script: str) -> bool:
    text = f"{topic} {script}".casefold()
    return (
        any(term in text for term in CHASE_TERMS)
        and not any(term in text for term in REAL_FIGHT_TERMS)
    )


def _is_animal_content(topic: str, script: str) -> bool:
    text = f"{topic} {script}".casefold()
    return any(term in text for term in ANIMAL_TERMS)



def _ollama_json(prompt: str, timeout: int = 120) -> dict[str, Any]:
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "top_p": 0.8},
    }
    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))
    parsed = json.loads(result.get("response", "{}"))
    if not isinstance(parsed, dict):
        raise ValueError("La réponse JSON d'Ollama doit être un objet.")
    return parsed


def _fallback_analysis(topic: str, script: str) -> dict[str, Any]:
    text = f"{topic} {script}".casefold()
    is_chase = _is_chase_without_fight(topic, script)
    fight_terms = ("combat", "fight", "bataille", "affronte", "attaque", "frappe", "goku", "vegeta", "naruto", "duel", "battle")
    joke_terms = ("blague", "humour", "drôle", "drole", "rigole", "comique", "chute", "punchline")
    explainer_terms = ("comment", "pourquoi", "explication", "explique", "fonctionnement", "définition", "definition", "tutoriel")
    if is_chase:
        content_type = "documentary" if _is_animal_content(topic, script) else "story"
    elif any(term in text for term in fight_terms):
        content_type = "fight"
    elif any(term in text for term in joke_terms):
        content_type = "joke"
    elif any(term in text for term in explainer_terms):
        content_type = "explainer"
    else:
        content_type = "story"

    return {
        "content_type": content_type,
        "narration_mode": "keep",
        "subtitle_mode": "optional" if content_type == "fight" else "keep",
        "music_mood": "tense" if is_chase else "epic" if content_type == "fight" else "playful" if content_type == "joke" else "cinematic",
        "sound_effects": content_type == "fight" or is_chase,
        "visual_style": "anime action sequence" if any(x in text for x in ("goku", "vegeta", "naruto", "anime", "animé")) else "photorealistic cinematic footage",
        "reason": "Analyse de secours par mots-clés ; l'analyse Qwen n'était pas disponible.",
    }


def analyze_content(topic: str, script: str) -> dict[str, Any]:
    """Retourne une direction artistique/audio structurée, avec valeurs sûres."""
    prompt = f"""
Tu es réalisateur et monteur spécialisé dans les vidéos verticales courtes.
Analyse le sujet et le script. Choisis une stratégie de montage adaptée au contenu réel.

SUJET : {topic}
SCRIPT : {script}

Règles importantes :
- Une vidéo de combat ne signifie pas forcément supprimer toute narration.
- Garde la narration pour les explications, l'introduction, les transitions utiles et la conclusion.
- Pendant une action visuelle autonome, la narration peut être réduite ou absente pour laisser entendre les impacts.
- Les blagues doivent préserver le timing de la chute et de la punchline.
- Ne demande jamais de supprimer les sous-titres si la compréhension dépend de la narration.
- Les choix globaux sont des préférences ; les décisions définitives se prennent scène par scène.

Retourne uniquement un objet JSON avec exactement ces champs :
{{
  "content_type": "story|joke|fight|explainer|documentary|other",
  "narration_mode": "keep|reduce|optional|remove",
  "subtitle_mode": "keep|optional|remove",
  "music_mood": "cinematic|playful|epic|tense|calm|none",
  "sound_effects": true,
  "visual_style": "description courte en anglais pour guider les recherches visuelles",
  "reason": "courte justification en français"
}}
"""
    try:
        data = _ollama_json(prompt)
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError, KeyError):
        return _fallback_analysis(topic, script)

    fallback = _fallback_analysis(topic, script)
    content_type = str(data.get("content_type", fallback["content_type"])).lower()
    narration = str(data.get("narration_mode", "keep")).lower()
    subtitles = str(data.get("subtitle_mode", "keep")).lower()
    mood = str(data.get("music_mood", fallback["music_mood"])).lower()
    if content_type not in VALID_TYPES:
        content_type = fallback["content_type"]
    if _is_chase_without_fight(topic, script):
        content_type = (
            "documentary"
            if _is_animal_content(topic, script)
            else "story"
        )
    if narration not in VALID_MODES:
        narration = "keep"
    if subtitles not in VALID_MODES:
        subtitles = "keep"
    if mood not in {"cinematic", "playful", "epic", "tense", "calm", "none"}:
        mood = fallback["music_mood"]

    # Priorité aux règles audio liées à la nature réelle de l'action.
    text_for_audio = f"{topic} {script}".casefold()
    if _is_chase_without_fight(topic, script):
        mood = "tense"
    elif any(term in text_for_audio for term in REAL_FIGHT_TERMS):
        mood = "epic"

    return {
        "content_type": content_type,
        "narration_mode": narration,
        "subtitle_mode": subtitles,
        "music_mood": mood,
        "sound_effects": bool(data.get("sound_effects", fallback["sound_effects"])),
        "visual_style": str(data.get("visual_style", fallback["visual_style"])).strip()[:180],
        "reason": str(data.get("reason", "Analyse automatique du contenu.")).strip()[:300],
    }
