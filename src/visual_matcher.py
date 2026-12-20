
"""Sélectionne les médias les plus pertinents pour chaque scène."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable


STOP_WORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "at",
    "to", "with", "from", "for", "by", "is", "are", "was",
    "were", "this", "that", "their", "his", "her",
    "le", "la", "les", "un", "une", "des", "du", "de",
    "dans", "sur", "avec", "pour", "qui", "que", "et",
    "est", "sont", "son", "sa", "ses", "au", "aux",
    "scene", "cinematic", "footage", "video", "image",
}

VIDEO_KEYS = ("large", "medium", "small", "tiny")

MIN_MATCH_SCORE = 40.0
IMAGE_URL_KEYS = (
    "largeImageURL",
    "webformatURL",
    "previewURL",
    "thumbnail",
    "thumburl",
    "url",
)

TEXT_KEYS = (
    "title", "tags", "description", "name",
    "visual_query", "visual_goal", "alt",
    "caption", "user", "creator",
)


def normalize_text(value: Any) -> str:
    """Normalise le texte pour comparer les mots."""
    if value is None:
        return ""

    text = str(value).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )
    text = re.sub(r"[^a-z0-9 ]+", " ", text)

    return re.sub(r"\s+", " ", text).strip()


def extract_keywords(text: str) -> set[str]:
    """Extrait les mots utiles d'une recherche visuelle."""
    normalized = normalize_text(text)

    return {
        word
        for word in normalized.split()
        if len(word) >= 3 and word not in STOP_WORDS
    }


def _get_video_variant(candidate: dict) -> dict:
    """Choisit une variante de qualité dans un résultat Pixabay."""
    videos = candidate.get("videos")

    if not isinstance(videos, dict):
        return {}

    for key in VIDEO_KEYS:
        variant = videos.get(key)

        if isinstance(variant, dict) and variant.get("url"):
            return variant

    return {}


def get_candidate_url(candidate: dict) -> str:
    """Récupère l'URL exploitable d'un résultat média."""
    variant = _get_video_variant(candidate)

    if variant:
        return str(variant.get("url", ""))

    for key in IMAGE_URL_KEYS:
        value = candidate.get(key)

        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value

    return ""


def detect_media_type(candidate: dict) -> str:
    """Détermine si un résultat est une vidéo ou une image."""
    explicit = str(
        candidate.get("media_type", candidate.get("type", ""))
    ).lower()

    if explicit in {"video", "film"}:
        return "video"

    if explicit in {"image", "photo"}:
        return "image"

    if isinstance(candidate.get("videos"), dict):
        return "video"

    mime = str(
        candidate.get("mime", candidate.get("mime_type", ""))
    ).lower()

    if mime.startswith("video/"):
        return "video"

    if mime.startswith("image/"):
        return "image"

    if candidate.get("duration") is not None:
        return "video"

    return "image"


def candidate_text(candidate: dict) -> str:
    """Utilise uniquement les métadonnées descriptives du média."""

    parts = []

    for key in (
        "title", "tags", "description",
        "name", "alt", "caption",
    ):
        value = candidate.get(key)

        if isinstance(value, str):
            parts.append(value)

        elif isinstance(value, list):
            parts.extend(
                str(item) for item in value
                if isinstance(item, str)
            )

    return " ".join(parts)


def _candidate_dimensions(candidate: dict) -> tuple[int, int]:
    """Récupère les dimensions, y compris pour les vidéos Pixabay."""
    variant = _get_video_variant(candidate)

    width = candidate.get("width", candidate.get("imageWidth", 0))
    height = candidate.get("height", candidate.get("imageHeight", 0))

    if variant:
        width = variant.get("width", width)
        height = variant.get("height", height)

    try:
        return int(width or 0), int(height or 0)
    except (TypeError, ValueError):
        return 0, 0


# Mots de contexte : insuffisants pour identifier le sujet.
CONTEXT_WORDS = {
    "african", "africa", "savanna", "savannah",
    "wildlife", "nature", "animal", "animals",
    "grassland", "grass", "landscape", "wild",
    "close", "up", "portrait", "background",
    "natural", "outdoor", "beautiful",
    "wildlife", "footage", "documentary",
}

# Les sujets animaux sont contrôlés séparément.
ANIMAL_GROUPS = {
    "lion": {"lion", "lions", "lioness", "lionesses"},
    "gazelle": {"gazelle", "gazelles"},
    "elephant": {"elephant", "elephants"},
    "tiger": {"tiger", "tigers"},
    "leopard": {"leopard", "leopards"},
    "cheetah": {"cheetah", "cheetahs"},
    "zebra": {"zebra", "zebras"},
    "buffalo": {"buffalo", "buffaloes"},
    "giraffe": {"giraffe", "giraffes"},
    "kudu": {"kudu", "kudus"},
    "meerkat": {"meerkat", "meerkats"},
    "hyena": {"hyena", "hyenas"},
    "antelope": {"antelope", "antelopes"},
    "horse": {"horse", "horses"},
    "dog": {"dog", "dogs"},
    "cat": {"cat", "cats"},
    "bird": {"bird", "birds"},
    "fish": {"fish", "fishes"},
}


# Les véhicules sont contrôlés séparément des actions.
VEHICLE_GROUPS = {
    "car": {
        "car", "cars", "racecar", "racecars",
        "automobile", "automobiles",
        "vehicle", "vehicles",
        "voiture", "voitures",
        "vehicule", "vehicules",
    },
    "motorcycle": {
        "motorcycle", "motorcycles", "motorbike",
        "motorbikes", "bike", "bikes", "moto",
        "motos", "motocyclette",
    },
    "truck": {
        "truck", "trucks", "lorry", "lorries",
        "camion", "camions",
    },
    "bus": {"bus", "buses", "autobus"},
    "airplane": {
        "airplane", "airplanes", "aircraft",
        "plane", "planes", "avion", "avions",
    },
    "helicopter": {
        "helicopter", "helicopters",
        "helicoptere", "helicopteres",
    },
}


def _vehicle_subjects(words: set[str]) -> set[str]:
    return {
        name
        for name, variants in VEHICLE_GROUPS.items()
        if words & variants
    }


ACTION_GROUPS = {
    "chase": {
        "chase", "chasing", "pursuit", "pursuing",
        "poursuit", "poursuivre", "pourchasse", "chasse",
    },
    "run": {
        "run", "running", "sprinting", "sprint",
        "court", "courir", "fuit", "fuir",
    },
    "stalk": {"stalk", "stalking", "sneaking"},
    "pounce": {
        "pounce", "pouncing", "leap", "leaping",
        "bondit", "bondir", "saute",
    },
    "walk": {"walk", "walking", "marche", "marcher"},
    "rest": {"rest", "resting", "lying", "sleeping"},
    "graze": {"graze", "grazing", "broute"},
    "fight": {"fight", "fighting", "combat"},
    "drift": {
        "drift", "drifting", "skid", "skidding",
        "slide", "sliding", "derape", "derapant",
        "glisse", "glisser", "glissant", "glissent",
    },
    "corner": {
        "corner", "cornering", "turn", "turning",
        "virage", "tournant", "tourne", "tourner",
    },
    "accelerate": {
        "accelerate", "accelerating", "acceleration",
        "accelerer", "accelere", "accelere",
    },
    "brake": {
        "brake", "braking", "brakes",
        "freine", "freiner", "freinage",
    },
    "drive": {
        "drive", "driving", "conduit", "conduire",
    },
    "rain": {
        "rain", "raining", "rainy", "rainfall",
        "pluie", "pluvieux", "averse",
    },
    "takeoff": {
        "takeoff", "airborne", "decolle", "decoller",
    },
}

# Regroupe les différentes écritures d'un même concept.
SEMANTIC_ALIASES = {
    "car": {
        "car", "cars", "racecar", "racecars",
        "automobile", "automobiles", "vehicle",
        "vehicles", "voiture", "voitures",
        "vehicule", "vehicules",
    },
    "driver": {
        "driver", "drivers", "pilot", "pilote",
    },
    "drift": {
        "drift", "drifting", "skid", "skidding",
        "slide", "sliding", "derape", "derapant",
        "glisse", "glisser", "glissant", "glissent",
    },
    "corner": {
        "corner", "cornering", "turn", "turning",
        "virage", "tournant", "tourne", "tourner",
    },
    "accelerate": {
        "accelerate", "accelerating", "acceleration",
        "accelerer", "accelere",
    },
    "brake": {
        "brake", "braking", "freine", "freiner",
        "freinage",
    },
    "rain": {
        "rain", "raining", "rainy", "rainfall",
        "pluie", "pluvieux", "averse",
    },
    "road": {
        "road", "track", "racetrack", "circuit",
        "route", "piste", "circuit",
    },
    "speed": {
        "speed", "fast", "rapid", "rapidly",
        "highspeed", "vitesse", "rapide",
        "rapidement",
    },
    "tire": {
        "tire", "tires", "tyre", "tyres",
        "pneu", "pneus",
    },
    "obstacle": {
        "obstacle", "obstacles", "barrier",
        "barriers", "barriere", "obstacle",
    },
}


def _semantic_keywords(text: str) -> set[str]:
    """Convertit les synonymes connus en concepts communs."""
    words = extract_keywords(text)
    normalized = set(words)

    # Expressions anglaises composées.
    normalized_text = normalize_text(text)

    if re.search(r"\btaking off\b|\btake off\b|\btakes off\b", normalized_text):
        normalized.add("takeoff")

    for canonical, variants in SEMANTIC_ALIASES.items():
        if words & variants:
            normalized.add(canonical)

    return normalized



def _animal_subjects(words: set[str]) -> set[str]:
    return {
        name
        for name, variants in ANIMAL_GROUPS.items()
        if words & variants
    }


def _action_types(words: set[str]) -> set[str]:
    return {
        name
        for name, variants in ACTION_GROUPS.items()
        if words & variants
    }


def score_candidate(
    scene: dict,
    candidate: dict,
    used_urls: set[str] | None = None,
) -> float:
    """Évalue la pertinence sémantique d'un média."""

    query = str(scene.get("visual_query", ""))
    goal = str(scene.get("visual_goal", ""))
    narration = str(scene.get("narration", ""))

    qw = _semantic_keywords(query)
    gw = _semantic_keywords(goal)
    nw = _semantic_keywords(narration)
    cw = _semantic_keywords(candidate_text(candidate))

    if not qw:
        qw = gw

    if not qw or not cw:
        return 0.0

    # 1. Vérification des sujets animaux.
    wanted_animals = _animal_subjects(qw)
    found_animals = _animal_subjects(cw)

    if wanted_animals and not wanted_animals.issubset(found_animals):
        return 0.0

    # 2. Vérification des sujets automobiles et autres véhicules.
    wanted_vehicles = _vehicle_subjects(qw)
    found_vehicles = _vehicle_subjects(cw)

    if wanted_vehicles and not wanted_vehicles.issubset(found_vehicles):
        return 0.0

    # 3. Priorité à l’action de la requête visuelle.
    query_actions = _action_types(qw)
    wanted_actions = query_actions or _action_types(nw)
    found_actions = _action_types(cw)

    if wanted_actions and not (wanted_actions & found_actions):
        return 0.0

    # 4. Mesure de la correspondance textuelle.
    specific = qw - CONTEXT_WORDS

    if not specific:
        specific = qw

    specific_match = len(specific & cw) / len(specific)
    query_match = len(qw & cw) / len(qw)
    goal_match = len(gw & cw) / len(gw) if gw else 0.0

    # Les termes de la narration renforcent la correspondance.
    narration_specific = nw - CONTEXT_WORDS
    narration_match = (
        len(narration_specific & cw) / len(narration_specific)
        if narration_specific else 0.0
    )

    action_match = (
        1.0 if wanted_actions & found_actions else 0.0
    )

    # 5. Un média doit au minimum correspondre au sujet.
    # La présence de l'action recherchée peut compenser
    # une requête Qwen imprécise.
    if specific_match < 0.25 and not action_match:
        return 0.0

    if specific_match < 0.25 and narration_match < 0.20:
        return 0.0

    score = (
        specific_match * 35
        + query_match * 15
        + goal_match * 5
        + narration_match * 15
        + action_match * 20
    )

    if wanted_animals and wanted_animals.issubset(found_animals):
        score += 10

    media_type = detect_media_type(candidate)
    preference = str(
        scene.get("media_preference", "either")
    ).lower()

    if preference == media_type:
        score += 5

    width, height = _candidate_dimensions(candidate)

    if width > 0 and height > 0:
        if height / width >= 1.2:
            score += 3

        if min(width, height) < 400:
            score -= 8

    url = get_candidate_url(candidate)

    if used_urls and url in used_urls:
        score -= 35

    return round(max(0.0, min(100.0, score)), 2)


def prepare_candidate(
    candidate: dict,
    scene: dict,
    used_urls: set[str] | None = None,
) -> dict | None:
    """Transforme un résultat fournisseur en média standardisé."""
    if not isinstance(candidate, dict):
        return None

    url = get_candidate_url(candidate)

    if not url:
        return None

    width, height = _candidate_dimensions(candidate)
    media_type = detect_media_type(candidate)

    return {
        "url": url,
        "media_type": media_type,
        "title": str(candidate.get("title", candidate.get("tags", ""))),
        "description": str(candidate.get("description", "")),
        "source": str(
            candidate.get("source", candidate.get("provider", "unknown"))
        ),
        "creator": str(
            candidate.get("creator", candidate.get("user", ""))
        ),
        "license": str(
            candidate.get("license", candidate.get("license_name", ""))
        ),
        "license_url": str(candidate.get("license_url", "")),
        "foreign_landing_url": str(
            candidate.get("foreign_landing_url", candidate.get("pageURL", ""))
        ),
        "width": width,
        "height": height,
        "duration": candidate.get("duration"),
        "score": score_candidate(scene, candidate, used_urls),
    }


def _search(
    searcher: Callable | None,
    query: str,
) -> list[dict]:
    """Exécute un moteur de recherche sans interrompre le montage."""
    if searcher is None:
        return []

    try:
        results = searcher(query)

        if isinstance(results, dict):
            results = results.get("hits", results.get("results", []))

        if not isinstance(results, list):
            return []

        return [
            item for item in results
            if isinstance(item, dict)
        ]

    except Exception as error:
        print(
            f"[VISUAL] Recherche indisponible : "
            f"{type(error).__name__}"
        )
        return []


def match_scenes(
    scenes: list[dict],
    video_searcher: Callable | None = None,
    image_searcher: Callable | None = None,
    alternatives_per_scene: int = 3,
) -> list[dict]:
    """
    Associe les meilleurs médias à chaque scène.

    Les fonctions de recherche sont fournies par main.py.
    Chaque fonction reçoit une requête texte et retourne
    une liste de résultats fournisseurs.
    """
    matched_scenes = []
    used_urls: set[str] = set()

    for scene in scenes:
        query = str(scene.get("visual_query", "")).strip()
        goal = str(scene.get("visual_goal", "")).strip()

        if not query:
            query = goal

        if not query:
            query = str(scene.get("narration", "")).strip()

        preference = str(
            scene.get("media_preference", "either")
        ).lower()

        print(
            f"\n[VISUAL] Scène {scene.get('scene_id', '?')} : {query}"
        )

        video_results = []
        image_results = []

        if preference in {"video", "either"}:
            video_results = _search(video_searcher, query)

        if preference in {"image", "either"}:
            image_results = _search(image_searcher, query)

        if preference == "video" and not video_results:
            image_results = _search(image_searcher, query)

        if preference == "image" and not image_results:
            video_results = _search(video_searcher, query)

        candidates = []

        for raw in video_results + image_results:
            prepared = prepare_candidate(raw, scene, used_urls)

            if prepared:
                candidates.append(prepared)

        # Recherche de secours avec une requête reformulée.
        if not any(c["score"] >= MIN_MATCH_SCORE for c in candidates):

            print("[VISUAL] Recherche de secours...")

            fallback_query = query
            normalized_query = query.lower()

            if "family" in normalized_query and "sunny" in normalized_query:
                fallback_query = "family outdoors summer sunshine"

            if fallback_query != query:
                print(f"[VISUAL] Nouvelle requête : {fallback_query}")

                for searcher in (image_searcher, video_searcher):
                    extra = _search(searcher, fallback_query)

                    for raw in extra:
                        prepared = prepare_candidate(raw, scene, used_urls)

                        if prepared:
                            candidates.append(prepared)

        # Élimination des doublons d'URL.
        unique = {}

        for candidate in candidates:
            url = candidate["url"]

            if (
                url not in unique
                or candidate["score"] > unique[url]["score"]
            ):
                unique[url] = candidate

        ranked = sorted(
            unique.values(),
            key=lambda item: item["score"],
            reverse=True,
        )

        # On ne conserve que les correspondances suffisamment pertinentes.
        qualified = [
            candidate
            for candidate in ranked
            if candidate["score"] >= MIN_MATCH_SCORE
        ]

        print("[VISUAL] Meilleurs candidats :")

        for candidate in ranked[:5]:
            print(
                f"  - {candidate.get('title') or 'Sans titre'}"
                f" | {candidate['media_type']}"
                f" | Score : {candidate['score']}/100"
            )

        selected = qualified[0] if qualified else None

        if selected:
            used_urls.add(selected["url"])

            print(
                f"[VISUAL] Sélection : {selected['media_type']} "
                f"| Score : {selected['score']}/100"
            )
        else:
            best_score = ranked[0]["score"] if ranked else 0

            print(
                f"[VISUAL] Aucun média suffisamment pertinent. "
                f"Meilleur score : {best_score}/100"
            )

        result = dict(scene)
        result["selected_media"] = selected
        result["media_alternatives"] = qualified[
            1:1 + alternatives_per_scene
        ]
        result["match_status"] = (
            "matched" if selected else "not_found"
        )

        matched_scenes.append(result)

    return matched_scenes
