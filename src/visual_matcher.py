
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

VIDEO_KEYS = (
    "large", "medium", "small", "tiny",
)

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

    mime = str(candidate.get("mime", candidate.get("mime_type", ""))).lower()

    if mime.startswith("video/"):
        return "video"

    if mime.startswith("image/"):
        return "image"

    if candidate.get("duration") is not None:
        return "video"

    return "image"


def candidate_text(candidate: dict) -> str:
    """Rassemble les informations textuelles d'un média."""
    parts = []

    for key in TEXT_KEYS:
        value = candidate.get(key)

        if isinstance(value, (str, int, float)):
            parts.append(str(value))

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


def score_candidate(
    scene: dict,
    candidate: dict,
    used_urls: set[str] | None = None,
) -> float:
    """Évalue la pertinence d'un média pour une scène. Score sur 100."""
    query = str(scene.get("visual_query", ""))
    goal = str(scene.get("visual_goal", ""))

    query_words = extract_keywords(query)
    goal_words = extract_keywords(goal)

    candidate_words = extract_keywords(candidate_text(candidate))

    if not query_words:
        query_words = goal_words

    if not query_words:
        return 0.0

    # La recherche visuelle est prioritaire sur le texte général.
    query_match = len(query_words & candidate_words) / len(query_words)

    goal_match = (
        len(goal_words & candidate_words) / len(goal_words)
        if goal_words else 0.0
    )

    score = (query_match * 75) + (goal_match * 15)

    # Bonus pour les expressions exactes.
    candidate_normalized = normalize_text(candidate_text(candidate))
    query_normalized = normalize_text(query)

    if query_normalized and query_normalized in candidate_normalized:
        score += 10

    media_type = detect_media_type(candidate)
    preference = str(
        scene.get("media_preference", "either")
    ).lower()

    if preference == media_type:
        score += 8
    elif preference in {"video", "image"}:
        score -= 8

    # Favorise les médias adaptés au format vertical.
    width, height = _candidate_dimensions(candidate)

    if width > 0 and height > 0:
        ratio = height / width

        if ratio >= 1.35:
            score += 5
        elif ratio < 0.75:
            score -= 3

        if min(width, height) < 400:
            score -= 8

    # Évite de réutiliser le même média partout.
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

    variant = _get_video_variant(candidate)
    width, height = _candidate_dimensions(candidate)

    media_type = detect_media_type(candidate)

    return {
        "url": url,
        "media_type": media_type,
        "title": str(candidate.get("title", candidate.get("tags", ""))),
        "description": str(
            candidate.get("description", "")
        ),
        "source": str(
            candidate.get("source", candidate.get("provider", "unknown"))
        ),
        "creator": str(
            candidate.get("creator", candidate.get("user", ""))
        ),
        "license": str(
            candidate.get("license", candidate.get("license_name", ""))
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

        return [item for item in results if isinstance(item, dict)]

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

        # Recherche prioritaire selon le storyboard.
        if preference in {"video", "either"}:
            video_results = _search(video_searcher, query)

        if preference in {"image", "either"}:
            image_results = _search(image_searcher, query)

        # Si le média préféré est absent, on tente l'autre type.
        if preference == "video" and not video_results:
            image_results = _search(image_searcher, query)

        if preference == "image" and not image_results:
            video_results = _search(video_searcher, query)

        candidates = []

        for raw in video_results + image_results:
            prepared = prepare_candidate(raw, scene, used_urls)

            if prepared:
                candidates.append(prepared)

        # Élimine les doublons d'URL.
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

        selected = ranked[0] if ranked else None

        if selected:
            used_urls.add(selected["url"])

            print(
                f"[VISUAL] Sélection : {selected['media_type']} "
                f"| Score : {selected['score']}/100"
            )
        else:
            print("[VISUAL] Aucun média pertinent trouvé.")

        result = dict(scene)
        result["selected_media"] = selected
        result["media_alternatives"] = ranked[
            1:1 + alternatives_per_scene
        ]
        result["match_status"] = (
            "matched" if selected else "not_found"
        )

        matched_scenes.append(result)

    return matched_scenes
