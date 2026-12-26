"""Construit un storyboard et des requêtes visuelles pour chaque scène."""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
import urllib.error
from typing import Any

from config import OLLAMA_URL, OLLAMA_MODEL


STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this",
    "dans", "avec", "pour", "une", "des", "les", "qui",
    "est", "sont", "sur", "son", "ses", "leur", "leurs",
    "alors", "mais", "puis", "comme", "tout", "tous",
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
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "think": False,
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
    """Construit une requête visuelle de secours sans imposer un univers précis."""

    text = _normalize(sentence)
    topic_text = _normalize(topic)

    # Les noms propres du sujet sont conservés pour éviter de changer
    # arbitrairement les personnages d'une scène à l'autre.
    topic_tokens = [
        token for token in topic.strip().split()
        if len(_normalize(token)) > 2
        and _normalize(token) not in {
            "dans", "avec", "pour", "entre", "contre", "histoire",
            "scene", "anime", "video", "court", "courte", "sur",
            "une", "des", "les", "the", "and", "fight", "combat",
        }
    ]
    topic_subject = " ".join(topic_tokens[:4])

    anime_terms = (
        "anime", "manga", "naruto", "sasuke", "goku", "vegeta",
        "luffy", "ichigo", "tanjiro", "zenitsu", "deku", "gojo",
    )
    is_anime = any(term in topic_text for term in anime_terms)

    action_map = (
        (("combat", "combatt", "affront", "bagarre", "duel", "fight"), "fighting"),
        (("attaque", "attaqu", "frappe", "frapper", "punch"), "attacking"),
        (("poursuit", "poursuiv", "chasse", "chass", "traque"), "chasing"),
        (("court", "courir", "courant", "fuit", "fuir", "sprint"), "running"),
        (("saute", "sauter", "bondit", "bondir", "saut"), "jumping"),
        (("marche", "marcher", "avance", "avancer"), "walking"),
        (("parle", "parler", "dialogue", "discute"), "talking"),
        (("regarde", "observer", "observe", "fixe"), "looking"),
        (("pleure", "pleurer"), "crying"),
        (("sourit", "sourire", "rit", "rire"), "smiling"),
        (("explose", "explosion", "detruit", "detruire"), "explosion"),
        (("vole", "voler", "plane", "planer"), "flying"),
        (("derape", "deraper", "glisse", "derapage"), "drifting"),
        (("conduit", "conduire", "roule", "rouler"), "driving"),
        (("tombe", "tomber", "chute"), "falling"),
        (("entre", "entrer", "penetre"), "entering"),
        (("sort", "sortir", "quitte"), "leaving"),
        (("traverse", "traverser"), "crossing"),
        (("grimpe", "grimper", "escalade"), "climbing"),
        (("se cache", "cache", "cacher"), "hiding"),
    )

    action = None
    for terms, english_action in action_map:
        if any(term in text for term in terms):
            action = english_action
            break

    if is_anime:
        base = topic_subject or "anime characters"
        suffix = action or "dramatic scene"
        return f"{base} anime {suffix}"[:100]

    # Requêtes génériques pour les scènes courantes. On n'invente pas
    # d'espèce, de décor ou de personnage absent du sujet.
    subject_map = (
        (("voiture", "automobile", "vehicule", "moto"), "car"),
        (("homme", "garcon", "personnage", "heros"), "man"),
        (("femme", "fille", "heroine"), "woman"),
        (("robot", "androide"), "robot"),
        (("avion", "aeronef"), "airplane"),
        (("ville", "immeuble", "batiment"), "city"),
        (("ordinateur", "pc", "laptop"), "computer"),
        (("chien", "chiot"), "dog"),
        (("chat", "chaton"), "cat"),
    )
    subject = None
    for terms, english_subject in subject_map:
        if any(term in text or term in topic_text for term in terms):
            subject = english_subject
            break

    if not subject and subject_context:
        subject = subject_context

    if not subject:
        subject = topic_subject or "main subject"

    action = action or "cinematic scene"
    return f"{subject} {action}"[:100]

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


def plan_story_scenes(story: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Transforme un scénario structuré en storyboard exploitable
    par les futurs modules de génération visuelle et d'animation.

    Contrairement à plan_scenes(), cette fonction ne découpe
    pas une narration en phrases.
    """

    if not isinstance(story, dict):
        raise TypeError("Le scénario doit être un dictionnaire.")

    source_scenes = story.get("scenes")
    if not isinstance(source_scenes, list) or not source_scenes:
        raise ValueError("Le scénario ne contient aucune scène.")

    visual_style = str(story.get("visual_style", "")).strip()
    profiles = story.get("character_profiles", [])

    if not isinstance(profiles, list):
        profiles = []

    profile_by_name = {}
    for profile in profiles:
        if isinstance(profile, dict):
            name = str(profile.get("name", "")).strip()
            if name:
                profile_by_name[name.casefold()] = profile

    def clean(value: Any, limit: int = 1200) -> str:
        if value is None:
            return ""
        return str(value).strip()[:limit]

    storyboard = []

    for index, scene in enumerate(source_scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"La scène {index} est invalide.")

        action = clean(scene.get("action"))
        location = clean(scene.get("location"))
        if not action or not location:
            raise ValueError(
                f"La scène {index} doit contenir une action et un lieu."
            )

        characters = scene.get("characters", [])
        if not isinstance(characters, list):
            characters = []

        character_details = []
        character_names = []

        for character in characters:
            name = clean(character, 100)
            if not name:
                continue

            character_names.append(name)
            profile = profile_by_name.get(name.casefold(), {})

            details = [
                f"Name: {name}",
                f"Appearance: {clean(profile.get('appearance'))}",
                f"Clothing: {clean(profile.get('clothing'))}",
                f"Abilities: {clean(profile.get('abilities'))}",
            ]

            character_details.append(
                "; ".join(part for part in details if not part.endswith(": "))
            )

        dialogue = scene.get("dialogue", [])
        if not isinstance(dialogue, list):
            dialogue = []

        clean_dialogue = []
        for line in dialogue:
            if not isinstance(line, dict):
                continue

            speaker = clean(line.get("character"), 100)
            spoken_text = clean(line.get("line"), 500)

            if speaker and spoken_text:
                clean_dialogue.append({
                    "character": speaker,
                    "line": spoken_text,
                    "delivery": clean(line.get("delivery"), 200),
                })

        camera = clean(scene.get("camera"))
        continuity = clean(scene.get("continuity"))
        sound = scene.get("sound", {})

        if not isinstance(sound, dict):
            sound = {}

        effects = sound.get("effects", [])
        if not isinstance(effects, list):
            effects = []

        ambience = clean(sound.get("ambience"), 300)
        music = clean(sound.get("music"), 300)

        # La requête décrit le sujet et l'action, sans dialogue.
        visual_subject = ", ".join(character_names)
        visual_query_parts = [
            visual_subject,
            location,
            action,
        ]
        visual_query = " ".join(
            part for part in visual_query_parts if part
        )
        visual_query = re.sub(r"\s+", " ", visual_query).strip()[:300]

        # Prompt visuel détaillé destiné à la génération d'images.
        prompt_parts = [
            f"Visual style: {visual_style}" if visual_style else "",
            f"Location: {location}",
            f"Characters: {' | '.join(character_details)}"
            if character_details else "",
            f"Visible action: {action}",
            f"Camera: {camera}" if camera else "",
            f"Continuity requirements: {continuity}" if continuity else "",
            "Preserve the exact identity, appearance and clothing "
            "of every recurring character.",
            "Show only the described visual action. "
            "Do not turn dialogue into visual instructions.",
        ]

        visual_prompt = "\n".join(
            part for part in prompt_parts if part
        )

        try:
            duration_seconds = float(scene.get("duration_seconds", 0))
        except (TypeError, ValueError):
            duration_seconds = 0

        if duration_seconds <= 0:
            raise ValueError(
                f"Durée invalide pour la scène {index}."
            )

        storyboard.append({
            "scene_id": index,
            "duration_seconds": duration_seconds,
            "location": location,
            "characters": character_names,
            "character_details": character_details,
            "action": action,
            "dialogue": clean_dialogue,
            "camera": camera,
            "sound": {
                "ambience": ambience,
                "effects": [
                    clean(effect, 120)
                    for effect in effects[:8]
                    if clean(effect, 120)
                ],
                "music": music,
            },
            "continuity": continuity,
            "visual_style": visual_style,
            "visual_query": visual_query,
            "visual_prompt": visual_prompt,
            "visual_goal": (
                f"Show {action} at {location} "
                "while preserving character continuity."
            ),
            "media_preference": "video",
        })

    print(
        f"[STORYBOARD] {len(storyboard)} scènes structurées préparées."
    )

    return storyboard
