"""Construit un storyboard et des requêtes visuelles pour chaque scène."""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
import urllib.error
from typing import Any


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5:3b"


STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this",
    "dans", "avec", "pour", "une", "des", "les", "qui",
    "est", "sont", "sur", "son", "ses", "leur", "leurs",
    "alors", "mais", "puis", "comme", "tout", "tous",
    "lion", "gazelle", "savane",
}


def split_script(script: str) -> list[str]:
    return [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+", script.strip())
        if part.strip()
    ]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9 ]+", " ", text)


def _has_visual_motion(sentence: str) -> bool:
    """Détecte les mouvements nécessitant des images animées."""

    text = _normalize(sentence)

    motion_terms = (
        "court", "courir", "course", "sprint", "sprintant",
        "fuit", "fuir", "echappe", "enfuit",
        "poursuit", "poursuite", "chasse", "chasser",
        "suit", "suivre", "suivant",
        "bondit", "bondir", "saute", "sauter",
        "charge", "elance", "accelere", "accelerer",
        "ecarte", "s eloigne", "repart", "retourne",
        "se retourne", "se deplace", "avance",
        "rapidement", "vitesse fulgurante",
        "fonce", "rattrape", "se precipite",
    )

    return any(term in text for term in motion_terms)

def _request_plan(prompt: str, timeout: int = 150) -> Any:
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.15,
            "top_p": 0.8,
            "num_predict": 1600,
        },
    }

    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.loads(response.read().decode("utf-8"))

    content = result.get("response", "")

    if isinstance(content, (dict, list)):
        return content

    if not isinstance(content, str) or not content.strip():
        raise ValueError("Réponse vide de Qwen.")

    parsed = json.loads(content)

    if isinstance(parsed, dict) and "scenes" in parsed:
        return parsed["scenes"]

    return parsed




def _infer_visual_query(
    topic: str,
    sentence: str,
    subject_context: str | None = None,
) -> str:
    """Construit une requête visuelle anglaise à partir de la narration."""

    text = _normalize(sentence)
    topic_text = _normalize(topic)

    # Scènes romantiques et objets décrits dans la narration.
    if "carte postale" in text or "lettres manuscrites" in text:
        return "handwritten postcard attached sealed envelope"

    if "enveloppe" in text and any(word in text for word in (
        "depose", "pose", "place", "cachetee",
    )):
        return "woman placing sealed envelope cherry tree"

    if any(word in text for word in (
        "silhouette feminine", "femme", "feminine",
    )) and any(word in text for word in (
        "bois", "oree", "gravier", "pas", "marche",
    )):
        return "woman walking gravel path forest edge"

    if any(word in text for word in (
        "jardin", "branches", "arbres", "fleurs",
    )) and any(word in topic_text for word in (
        "saint valentin", "valentin", "cadeau",
    )):
        return "romantic garden flowering trees"

    if "camera" in text and any(word in text for word in (
        "rapproche", "detail", "details",
    )):
        return "close up handwritten postcard envelope"

    if any(word in text for word in (
        "soleil levant", "lever du soleil", "aube",
        "aurore", "jour se leve"
    )):
        return "African savanna sunrise landscape"

    if any(word in text for word in (
        "coucher du soleil", "soleil couchant"
    )):
        return "African savanna sunset landscape"

    lion_pos = text.find("lion")
    gazelle_pos = text.find("gazelle")

    if lion_pos >= 0 and (gazelle_pos < 0 or lion_pos < gazelle_pos):
        subject = "lion"
    elif gazelle_pos >= 0:
        subject = "gazelle"
    else:
        subject = subject_context

    if not subject:
        if "lion" in topic_text:
            subject = "lion"
        elif "gazelle" in topic_text:
            subject = "gazelle"

    if subject == "gazelle":
        if any(word in text for word in (
            "court", "courir", "fuit", "fuir", "echappe",
            "enfuit", "bondit", "bondir", "sprint",
            "repart", "accelere", "accelerer",
            "rapidement", "deplace", "ecarte",
        )):
            return "gazelle running African grassland"

        if any(word in text for word in (
            "retourne", "regarde", "observe", "detecte",
            "surveille", "alerte"
        )):
            return "alert gazelle looking back African savanna"

        if any(word in text for word in ("broute", "mange")):
            return "gazelle grazing African savanna"

        return "gazelle standing African savanna"

    if subject == "lion":
        if any(word in text for word in (
            "saute", "sauter", "bondit", "bondir",
            "elance", "s elance", "charge"
        )):
            return "African lion pouncing tall grass savanna"

        if any(word in text for word in (
            "poursuite", "poursuit", "poursuivre",
            "poursuivant", "chasse", "chasser",
            "pourchasse", "suit", "suivre",
            "course", "court", "courir", "sprint",
            "direction", "fonce", "rattrape",
        )):
            return "African lion chasing gazelle running savanna"

        if any(word in text for word in (
            "guette", "observe", "epie", "traque", "rampe"
        )):
            return "lion stalking gazelle tall grass"

        if any(word in text for word in (
            "marche", "avance", "approche"
        )):
            return "African lion walking savanna"

        if any(word in text for word in (
            "dort", "endormi", "repose"
        )):
            return "African lion resting under tree"

        return "African lion close up wildlife"

    return "nature wildlife documentary"

def _query_action_family(query: str) -> str | None:
    """Identifie l'action principale d'une requête anglaise."""

    text = _normalize(query)

    groups = {
        "chase": (
            "chase", "chasing", "pursuit", "pursuing",
        ),
        "pounce": (
            "pounce", "pouncing", "leap", "leaping",
            "jump", "jumping",
        ),
        "run": (
            "run", "running", "sprint", "sprinting",
            "flee", "fleeing",
        ),
        "stalk": ("stalk", "stalking"),
        "walk": ("walk", "walking"),
        "rest": ("rest", "resting", "sleep", "sleeping"),
        "graze": ("graze", "grazing"),
    }

    for family, terms in groups.items():
        if any(term in text for term in terms):
            return family

    return None

def _fallback_plan(
    topic: str,
    script: str,
    analysis: dict[str, Any],
) -> list[dict[str, Any]]:

    scenes = []
    content_type = analysis.get("content_type", "story")
    is_fight = content_type == "fight"

    topic_text = _normalize(topic)

    current_subject = (
        "lion" if "lion" in topic_text
        else "gazelle" if "gazelle" in topic_text
        else None
    )

    for index, sentence in enumerate(split_script(script)):
        lower = _normalize(sentence)
        action = _has_visual_motion(sentence)

        lion_pos = lower.find("lion")
        gazelle_pos = lower.find("gazelle")

        if lion_pos >= 0 and (
            gazelle_pos < 0 or lion_pos < gazelle_pos
        ):
            current_subject = "lion"
        elif gazelle_pos >= 0:
            current_subject = "gazelle"

        query = _infer_visual_query(
            topic,
            sentence,
            current_subject,
        )

        scenes.append({
            "scene_id": index + 1,
            "narration": sentence,
            "visual_query": query,
            "media_preference": "video" if action else "either",
            "narration_mode": "keep",
            "subtitles": analysis.get("subtitle_mode") != "remove",
            "sound_effects": (
                ["whoosh", "movement sound"]
                if action and is_fight else []
            ),
            "music": analysis.get("music_mood", "normal"),
            "visual_goal": "Show the main subject and action clearly",
        })

    return scenes

def _clean_query(
    topic: str,
    sentence: str,
    generated_query: str,
    fallback_query: str | None = None,
) -> str:
    """Nettoie et vérifie la cohérence de la requête visuelle."""

    fallback = fallback_query or _infer_visual_query(topic, sentence)

    query = generated_query.strip().strip(chr(34) + chr(39))
    query = re.sub(
        r"\b(cinematic scene|cinematic|footage|video|image)\b",
        "",
        query,
        flags=re.IGNORECASE,
    )
    query = re.sub(r"\s+", " ", query).strip(" ,.-")

    words = query.split()

    if not 2 <= len(words) <= 9 or len(query) > 100:
        return fallback

    normalized_query = _normalize(query)
    normalized_fallback = _normalize(fallback)

    # Une requête française ne doit pas être envoyée telle quelle
    # aux moteurs de recherche de médias.
    french_markers = {
        "jardin", "romantique", "branches", "arbres",
        "feminine", "silhouette", "apparait", "oree",
        "depose", "enveloppe", "soigneusement", "cachetee",
        "carte", "postale", "leger", "lettres", "manuscrites",
        "rapproche", "capturant", "chaque", "detail",
        "fleurs", "gravier",
    }

    if set(normalized_query.split()) & french_markers:
        return fallback
    normalized_sentence = _normalize(sentence)

    # Éviter d’inventer un couple absent de la narration.
    couple_terms = ("couple", "duo", "two people", "two persons", "lovers")
    if (
        any(term in normalized_query for term in couple_terms)
        and not any(term in normalized_sentence for term in (
            "couple", "duo", "deux personnes", "deux amoureux"
        ))
    ):
        return fallback

    # Les animaux attendus ne doivent pas disparaître.
    for animal in ("lion", "gazelle"):
        if animal in normalized_fallback and animal not in normalized_query:
            return fallback

    # Une requête dynamique doit conserver son action principale.
    expected_action = _query_action_family(fallback)
    actual_action = _query_action_family(query)

    if expected_action and actual_action != expected_action:
        return fallback

    return query or fallback

def plan_scenes(
    topic: str,
    script: str,
    analysis: dict[str, Any],
) -> list[dict[str, Any]]:
    """Crée une liste de scènes validée."""

    sentences = split_script(script)

    if not sentences:
        return []

    # Toujours disposer d'un storyboard de secours.
    fallback_plan = _fallback_plan(topic, script, analysis)

    prompt = f"""
Tu es un réalisateur professionnel qui crée des storyboards
pour tous les genres de vidéos.

SUJET : {topic}
ANALYSE : {json.dumps(analysis, ensure_ascii=False)}
NARRATION : {json.dumps(sentences, ensure_ascii=False)}

MISSION :
Crée exactement {len(sentences)} scènes, dans le même ordre
que les phrases de la narration.

POUR CHAQUE PHRASE :

1. Identifie le sujet réellement visible : personne, animal,
   véhicule, objet, lieu ou groupe.
2. Identifie son action précise ou la situation décrite.
3. Génère une requête de recherche visuelle en anglais.
4. Utilise entre 3 et 7 mots concrets.
5. Décris ce que la caméra doit montrer, pas une idée abstraite.
6. Respecte les relations entre les sujets et les objets.
7. Conserve la cohérence des personnages et des lieux.
8. Ne transforme pas une action en une autre.
9. N'invente aucune action absente de la narration.
10. Pour les mouvements, privilégie video.
    Pour les paysages et portraits statiques, privilégie image.
11. Adapte les termes de recherche au domaine :
    animaux, automobile, sport, technologie, histoire,
    science, fiction, documentaire ou actualité.
12. Évite les requêtes trop générales ou les répétitions.

EXEMPLES :

Lion poursuivant une gazelle :
lion chasing gazelle savanna

Voiture dérapant dans un virage :
racing car drifting sharp corner

Homme utilisant un ordinateur :
man working laptop computer

Avion décollant :
passenger airplane taking off runway

Scientifique observant une expérience :
scientist observing laboratory experiment

FORMAT JSON :

Retourne un objet contenant une propriété "scenes".
Cette propriété contient exactement {len(sentences)} objets.

Chaque objet contient :
- scene_id : numéro de la scène.
- visual_query : requête visuelle en anglais.
- media_preference : video, image ou either.
- narration_mode : keep, optional ou remove.
- subtitles : true ou false.
- sound_effects : liste d'effets sonores.
- music : normal, low ou none.
- visual_goal : courte description en anglais.

Réponds uniquement avec du JSON valide.
Respecte le nombre de scènes demandé.
N'ajoute aucune explication hors du JSON.
Ne retourne jamais une liste vide si la narration contient des phrases.
"""

    try:
        raw = _request_plan(prompt)

        if isinstance(raw, dict):
            raw = raw.get("scenes", [])

        if not isinstance(raw, list):
            raise ValueError("Format du storyboard incorrect.")

        if len(raw) != len(sentences):
            print(
                f"[STORYBOARD] Qwen : {len(raw)} scenes pour "
                f"{len(sentences)} phrases. Correction locale."
            )

            # Les scènes manquantes seront complétées localement.
            fallback = _fallback_plan(topic, script, analysis)

            raw = [
                raw[i] if i < len(raw) and isinstance(raw[i], dict)
                else fallback[i]
                for i in range(len(sentences))
            ]

        valid = []

        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ValueError("Scène JSON invalide.")

            media = str(
                item.get("media_preference", "either")
            ).lower()

            narration_mode = str(
                item.get("narration_mode", "keep")
            ).lower()

            music = str(item.get("music", "normal")).lower()

            if media not in {"video", "image", "either"}:
                media = "either"

            # Une action dynamique doit être illustrée par une vidéo.
            if _has_visual_motion(sentences[index]):
                media = "video"

            if narration_mode not in {"keep", "optional", "remove"}:
                narration_mode = "keep"

            if music not in {"normal", "low", "none"}:
                music = "normal"

            effects = item.get("sound_effects", [])

            if not isinstance(effects, list):
                effects = []

            fallback_scene = fallback_plan[index]

            query = _clean_query(
                topic,
                sentences[index],
                str(item.get("visual_query", "")),
                fallback_query=str(fallback_scene.get("visual_query", "")),
            )

            valid.append({
                "scene_id": index + 1,
                "narration": sentences[index],
                "visual_query": query,
                "media_preference": media,
                "narration_mode": narration_mode,
                "subtitles": bool(item.get("subtitles", True)),
                "sound_effects": [
                    str(effect).strip()[:80]
                    for effect in effects[:4]
                    if str(effect).strip()
                ],
                "music": music,
                "visual_goal": str(
                    fallback_scene.get(
                        "visual_goal",
                        "Show the main subject and action clearly",
                    )
                ).strip()[:180],
            })

        return valid

    except (
        urllib.error.URLError,
        TimeoutError,
        ValueError,
        json.JSONDecodeError,
        TypeError,
    ) as error:

        print(
    f"[STORYBOARD] Erreur Qwen : "
    f"{type(error).__name__}: {error}"
)

        return fallback_plan
