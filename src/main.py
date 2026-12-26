from script_generator import generate_script as generate_script_ai, generate_story
from config import OLLAMA_URL, OLLAMA_MODEL
import asyncio
import json
import re
import subprocess
import urllib.parse
import urllib.request
import urllib.error
import html
import os
import time
import hashlib
from pathlib import Path

import edge_tts

from content_analyzer import analyze_content
from scene_planner import plan_scenes, plan_story_scenes
from visual_matcher import match_scenes
from media_downloader import download_matched_scenes
from comfyui_client import (
    is_available as comfyui_is_available,
    generate_scene_image,
)
from audio_director import build_audio_plan
from video_editor import render_video as render_scene_video


# ==========================================
# CONFIGURATION
# ==========================================

OUTPUT = Path("output")
OUTPUT.mkdir(exist_ok=True)

VISUAL_DIR = OUTPUT / "visuals"
VISUAL_DIR.mkdir(exist_ok=True)

VOICE = "fr-FR-DeniseNeural"


VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30


# ==========================================
# STYLES DE CREATION
# ==========================================

STYLE_CONFIG = {
    "cinematic": {
        "label": "Cinematic Storytelling",
        "description": "narration immersive, emotion, mystere et suspense progressif",
        "subtitle_color": "&H00FFFFFF",
        "highlight_color": "&H0000D7FF",
        "font_size": 58,
        "group_size": 5,
        "transition": "fadeblack",
        "transition_duration": 0.65,
        "motion": "slow"
    },
    "dynamic": {
        "label": "Dynamic Edit",
        "description": "energie, confrontation, surprise, phrases courtes et rythme nerveux",
        "subtitle_color": "&H00FFFFFF",
        "highlight_color": "&H0000FFFF",
        "font_size": 68,
        "group_size": 3,
        "transition": "smoothleft",
        "transition_duration": 0.24,
        "motion": "fast"
    },
    "explainer": {
        "label": "Explainer",
        "description": "explication claire, pedagogique, concrete et visuellement lisible",
        "subtitle_color": "&H00FFFFFF",
        "highlight_color": "&H0000FF99",
        "font_size": 60,
        "group_size": 4,
        "transition": "fade",
        "transition_duration": 0.4,
        "motion": "medium"
    }
}


def detect_style(topic):
    """Choisit un style probable a partir du sujet."""
    text = topic.lower()
    dynamic_words = (
        "anime", "animé", "goku", "vegeta", "combat", "fight", "versus",
        "vs", "football", "basket", "sport", "jeu", "gaming", "match",
        "battle", "dragon ball", "naruto", "one piece", "action"
    )
    explainer_words = (
        "comment", "pourquoi", "science", "technologie", "intelligence artificielle",
        "ia", "informatique", "histoire de", "definition", "définition",
        "fonctionnement", "apprendre", "expliquer", "tutoriel", "conseil"
    )
    if any(word in text for word in dynamic_words):
        return "dynamic"
    if any(word in text for word in explainer_words):
        return "explainer"
    return "cinematic"


def choose_style():
    print("\nQuel style de montage veux-tu ?")
    print("  1. Automatique (AutoVideoAI choisit selon le sujet)")
    print("  2. Cinematic Storytelling")
    print("  3. Dynamic Edit")
    print("  4. Explainer")
    choice = input("Ton choix [1] : ").strip().lower()
    return {"1": "auto", "2": "cinematic", "3": "dynamic", "4": "explainer",
            "": "auto", "auto": "auto", "cinematic": "cinematic",
            "dynamic": "dynamic", "explainer": "explainer"}.get(choice, "auto")


# ==========================================
# GENERATION DU SCRIPT AVEC OLLAMA
# ==========================================


def generate_script(topic, duration, style):
    print("\n[1/5] Generation du script avec Qwen...")

    try:
        script = generate_script_ai(
            topic=topic,
            duration=duration,
            style=style,
            ollama_url=OLLAMA_URL,
            model=OLLAMA_MODEL,
        )


        return script

    except Exception as error:
        print(f"\nErreur pendant la generation du script : {error}")
        raise



# ==========================================
# DECOUPAGE DU SCRIPT
# ==========================================


def split_script(script):

    sentences = re.split(r"(?<=[.!?])\s+", script.strip())

    return [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
    ]


# ==========================================
# GENERATION VOCALE + HORAIRES DES MOTS
# ==========================================

async def generate_voice(script):

    print("\n[2/5] Generation de la voix feminine...")

    audio_path = OUTPUT / "voice.mp3"
    word_timings = []

    communicate = edge_tts.Communicate(
        text=script,
        voice=VOICE,
        rate="-8%",
        volume="+0%",
        pitch="-1Hz",
        boundary="WordBoundary"
    )

    # Edge TTS transmet l'audio et les evenements WordBoundary.
    with open(audio_path, "wb") as audio_file:

        async for chunk in communicate.stream():

            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])

            elif chunk["type"] == "WordBoundary":
                word_timings.append({
                    "text": chunk["text"],
                    "start": chunk["offset"] / 10_000_000,
                    "duration": chunk["duration"] / 10_000_000
                })

    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError("Le fichier audio n'a pas ete genere.")

    if not word_timings:
        raise RuntimeError(
            "Edge TTS n'a fourni aucun horaire de prononciation. "
            "Verifie la version du paquet edge-tts."
        )

    print(f"Voix feminine generee : {audio_path}")
    print(f"Mots synchronises : {len(word_timings)}")

    return audio_path, word_timings



async def generate_story_voice(story, scenes):
    """Génère les voix et conserve la synchronisation avec les scènes."""
    import json
    import asyncio
    from pathlib import Path

    profiles = {
        profile.get("name"): profile
        for profile in story.get("character_profiles", [])
    }

    dialogue_entries = []

    for index, scene in enumerate(scenes, 1):
        scene_id = str(scene.get("scene_id", index))
        scene_duration = float(scene.get("duration_seconds", 0) or 0)
        dialogue = scene.get("dialogue") or []
        scene_lines = []

        for item in dialogue:
            if not isinstance(item, dict):
                continue

            character = str(item.get("character", "Narrateur"))
            line = str(item.get("line", "")).strip()

            if not line:
                continue

            profile = profiles.get(character, {})
            voice_config = profile.get("voice", "ff_siwis")

            if isinstance(voice_config, dict):
                voice = voice_config.get("voice", "ff_siwis")
                speed = float(voice_config.get("speed", 0.95))
            else:
                voice = str(voice_config or "ff_siwis")
                speed = 0.95

            dialogue_entries.append({
                "scene_id": scene_id,
                "scene_duration_seconds": scene_duration,
                "character": character,
                "line": line,
                "voice": voice,
                "speed": speed,
                "pause_after": 0.25,
            })
            scene_lines.append(line)

        scene["narration"] = " ".join(scene_lines)

        if not dialogue:
            dialogue_entries.append({
                "scene_id": scene_id,
                "scene_duration_seconds": scene_duration,
                "character": "",
                "line": "",
                "voice": "ff_siwis",
                "speed": 0.95,
                "pause_after": 0,
                "is_silence": True,
            })

    # Si toute l'histoire est sans dialogue, utiliser le résumé comme narration.
    if not any(entry.get("line") for entry in dialogue_entries):
        summary = str(story.get("story_summary", "")).strip()
        if summary:
            first_scene = scenes[0] if scenes else {}
            first_id = str(first_scene.get("scene_id", 1))
            first_duration = float(first_scene.get("duration_seconds", 0) or 0)

            dialogue_entries = [{
                "scene_id": first_id,
                "scene_duration_seconds": first_duration,
                "character": "Narrateur",
                "line": summary,
                "voice": "ff_siwis",
                "speed": 0.95,
                "pause_after": 0,
            }]
            if first_scene:
                first_scene["narration"] = summary

    output_dir = Path("output")
    output_dir.mkdir(parents=True, exist_ok=True)

    dialogue_file = output_dir / "dialogue_for_kokoro.json"
    audio_file = output_dir / "voice.wav"

    dialogue_file.write_text(
        json.dumps(dialogue_entries, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    worker = Path(".venv-kokoro312/bin/python")
    worker_script = Path("src/kokoro_worker.py")

    process = await asyncio.create_subprocess_exec(
        str(worker),
        str(worker_script),
        "--dialogue-file",
        str(dialogue_file),
        "--output",
        str(audio_file),
    )

    return_code = await process.wait()
    if return_code != 0:
        raise RuntimeError(
            f"Le moteur Kokoro a échoué avec le code {return_code}."
        )

    timings_file = output_dir / "voice_timings.json"
    if not timings_file.exists():
        timings_file = output_dir / "voice_timings.json"

    word_timings = json.loads(timings_file.read_text(encoding="utf-8"))

    # Transmettre les vrais intervalles audio de Kokoro au montage vidéo.
    scene_timings_file = output_dir / "voice_scene_timings.json"
    if scene_timings_file.exists():
        scene_timings = json.loads(
            scene_timings_file.read_text(encoding="utf-8")
        )
        timing_by_id = {
            str(item["scene_id"]): item
            for item in scene_timings
        }

        for index, scene in enumerate(scenes, 1):
            scene_id = str(scene.get("scene_id", index))
            timing = timing_by_id.get(scene_id)

            if timing:
                scene["scene_start"] = float(timing["start"])
                scene["scene_end"] = float(timing["end"])

    return str(audio_file), word_timings

def get_audio_duration(audio_path):

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_path)
        ],
        capture_output=True,
        text=True,
        check=True
    )

    return float(result.stdout.strip())


# ==========================================
# RECHERCHE ET TELECHARGEMENT DES VISUELS
# ==========================================


def normalize_topic(topic):
    """Corrige quelques variantes frequentes avant la recherche visuelle."""
    text = re.sub(r"\s+", " ", topic.strip())
    replacements = {
        r"\bvegta\b": "Vegeta",
        r"\bvegita\b": "Vegeta",
        r"\bvegeta\b": "Vegeta",
        r"\bgoku\b": "Goku",
        r"\bdragonball\b": "Dragon Ball",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def build_visual_search_queries(topic):
    """Construit plusieurs recherches larges au lieu d'une seule phrase stricte."""
    normalized = normalize_topic(topic)
    queries = [normalized]
    lowered = normalized.lower()

    if any(term in lowered for term in ("goku", "vegeta", "dragon ball", "dbz")):
        queries.extend([
            "Goku Dragon Ball",
            "Vegeta Dragon Ball",
            "Son Goku",
            "Dragon Ball Z",
        ])
    else:
        # Une recherche courte sur les mots importants peut trouver des fichiers
        # meme si la phrase complete n'existe pas dans les titres Commons.
        words = [w for w in re.findall(r"[\wÀ-ÿ-]+", normalized) if len(w) > 2]
        if len(words) > 1:
            queries.extend(words[:4])

    result = []
    seen = set()
    for query in queries:
        key = query.casefold()
        if key not in seen:
            seen.add(key)
            result.append(query)
    return result


def search_commons_files(query, limit=20):
    """Recherche Commons avec nouvelles tentatives et requêtes de secours."""
    import time

    def request_search(search_query):
        params = {
            "action": "query",
            "list": "search",
            "srsearch": search_query,
            "srnamespace": 6,
            "srlimit": limit,
            "srwhat": "text",
            "format": "json",
            "formatversion": 2,
        }

        url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "AutoVideoAI/3.0 (educational video project; contact: local)",
                "Accept": "application/json",
            },
        )

        with urllib.request.urlopen(request, timeout=25) as response:
            data = json.loads(response.read().decode("utf-8"))

        if data.get("error"):
            raise RuntimeError(data["error"].get("info", "Erreur API Commons"))

        return data.get("query", {}).get("search", [])

    query = str(query or "").strip()
    if not query:
        return []

    words = query.split()
    fallback_queries = [query]

    if len(words) > 1:
        fallback_queries.extend(words[:3])

    seen_queries = set()
    unique_queries = []
    for item in fallback_queries:
        key = item.casefold()
        if key not in seen_queries:
            seen_queries.add(key)
            unique_queries.append(item)

    for search_query in unique_queries:
        for attempt in range(3):
            try:
                results = request_search(search_query)
                if results:
                    return results
                break
            except Exception as exc:
                if attempt < 2:
                    time.sleep(attempt + 1)
                else:
                    print(
                        f"[Commons] Recherche indisponible "
                        f"pour '{search_query}' : {exc}"
                    )

    return []


def build_scene_visual_queries(topic, script=None, max_queries=8):
    """Construit des requetes visuelles concretes et coherentes avec chaque scene.

    Le modele local transforme les phrases francaises en requetes courtes en anglais,
    car les banques de medias repondent generalement mieux aux termes anglais.
    Chaque requete decrit un plan visible, pas une phrase abstraite du script.
    """
    normalized_topic = normalize_topic(topic)
    sentences = split_script(script) if script else [normalized_topic]
    sentences = sentences[:max_queries]

    # On demande au modele local de garder le meme univers visuel d'une scene a l'autre.
    prompt = f"""
Tu es directeur artistique et documentaliste video.
Sujet general : {normalized_topic}
Phrases du script :
{json.dumps(sentences, ensure_ascii=False)}

Transforme chaque phrase en une requete de recherche d'image EN ANGLAIS.
Contraintes strictes :
- Retourne exactement un tableau JSON de {len(sentences)} chaines, dans le meme ordre.
- Chaque requete contient 3 a 7 mots concrets, faciles a rechercher sur Pixabay.
- Decris ce que la camera pourrait montrer : objet, lieu, action, cadrage.
- Conserve le sujet et les objets importants du script.
- Ne transforme pas une emotion ou une idee abstraite en personne generique.
- N'ajoute aucun personnage, evenement ou objet absent du contexte.
- Garde un univers visuel coherent entre toutes les scenes.
- Pas de phrase complete, pas de numero, pas de commentaire, pas de Markdown.
"""

    try:
        payload = {
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.15, "top_p": 0.8},
        }
        request = urllib.request.Request(
            OLLAMA_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
        raw = result.get("response", "").strip()
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = parsed.get("queries", [])
        if isinstance(parsed, list) and len(parsed) == len(sentences):
            queries = [
                re.sub(r"\s+", " ", str(q)).strip(" \"'.,")
                + " cinematic photorealistic documentary"
                for q in parsed
            ]
            if all(3 <= len(q.split()) <= 16 for q in queries):
                print("Requetes visuelles preparees par Qwen (anglais, plans concrets).")
                return queries
    except Exception as error:
        print(f"Generation des requetes visuelles indisponible : {type(error).__name__}.")

    # Secours deterministe si Ollama ne repond pas ou renvoie un format invalide.
    topic_terms = {
        "espace": "outer space",
        "l espace": "outer space",
        "la joie": "joyful human moments",
        "intelligence artificielle": "artificial intelligence technology",
        "ocean": "ocean underwater",
        "océan": "ocean underwater",
    }
    topic_key = normalized_topic.casefold().replace("'", " ")
    context = topic_terms.get(topic_key, normalized_topic)
    stop_words = {
        "avec", "dans", "pour", "mais", "alors", "cette", "celui", "celle",
        "leurs", "leur", "elle", "elles", "ils", "est", "sont", "sera",
        "etre", "avoir", "plus", "moins", "comme", "pendant", "quand",
        "tout", "tous", "toute", "toutes", "entre", "contre", "vers", "sans",
        "sur", "sous", "qui", "que", "quoi", "dont", "des", "les", "une",
        "un", "du", "de", "la", "le", "et", "ou", "au", "aux", "ce", "ces",
        "son", "sa", "ses", "se", "en", "dans", "notre", "leur",
    }
    fallback = []
    for sentence in sentences:
        words = [w for w in re.findall(r"[\wÀ-ÿ'-]+", sentence, flags=re.UNICODE)
                 if len(w) > 3 and w.casefold() not in stop_words]
        # On garde peu de mots pour eviter les requetes francaises longues et floues.
        keywords = " ".join(words[:4])
        fallback.append(f"{context} {keywords} cinematic documentary".strip())
    return fallback or [f"{context} cinematic documentary"]


def search_openverse_images(query, page_size=20):
    """Recherche des images sous licences ouvertes via l'API Openverse."""
    params = {
        "q": query,
        "page_size": page_size,
        "license_type": "commercial",
        "mature": "false",
    }
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoVideoAI/3.0 (local educational video project)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload.get("results", [])


# ==========================================
# CONFIGURATION PIXABAY + CACHE API
# ==========================================

PIXABAY_CACHE_DIR = OUTPUT / "api_cache"
PIXABAY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
PIXABAY_CACHE_TTL = 24 * 60 * 60  # 24 heures, conformement aux recommandations API.


def load_local_env():
    """Charge les variables de .env sans dependance supplementaire."""
    env_path = Path(".env")
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip().strip('"').strip("'")
            if name and value:
                os.environ.setdefault(name, value)
    except OSError:
        # La recherche peut continuer avec Openverse et Commons.
        pass


load_local_env()


def _pixabay_request(endpoint, params, cache_label):
    """Interroge Pixabay et met en cache la reponse JSON pendant 24 heures."""
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return None

    cache_payload = {key: value for key, value in params.items() if value is not None}
    cache_payload["endpoint"] = endpoint
    cache_key = hashlib.sha256(
        json.dumps(cache_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    cache_file = PIXABAY_CACHE_DIR / f"pixabay_{cache_label}_{cache_key}.json"

    if cache_file.is_file():
        try:
            if time.time() - cache_file.stat().st_mtime < PIXABAY_CACHE_TTL:
                return json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass

    request_params = dict(params)
    request_params["key"] = api_key
    url = endpoint + "?" + urllib.parse.urlencode(request_params)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoVideoAI/4.0 (personal video creation project)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8"))
        cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return payload
    except urllib.error.HTTPError as error:
        # Ne jamais afficher l'URL complete : elle contient la cle API.
        raise RuntimeError(f"Pixabay a repondu avec le code HTTP {error.code}.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Connexion Pixabay impossible ({type(error).__name__}).") from None


def search_pixabay_images(query, per_page=20):
    """Recherche des photos Pixabay, en privilegiant le format vertical."""
    params = {
        "q": query[:100],
        "image_type": "photo",
        "orientation": "vertical",
        "safesearch": "true",
        "per_page": min(max(3, per_page), 20),
        "order": "relevance",
    }
    payload = _pixabay_request("https://pixabay.com/api/", params, "images")
    if not payload:
        return []

    normalized = []
    for result in payload.get("hits", []):
        tags = [tag.strip() for tag in str(result.get("tags", "")).split(",") if tag.strip()]
        normalized.append({
            "id": result.get("id"),
            "url": result.get("largeImageURL") or result.get("webformatURL"),
            "thumbnail": result.get("previewURL"),
            "title": ", ".join(tags[:5]) or "Photo Pixabay",
            "creator": result.get("user", "Contributeur Pixabay"),
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license-summary/",
            "foreign_landing_url": result.get("pageURL", "https://pixabay.com/"),
            "width": result.get("imageWidth", 0),
            "height": result.get("imageHeight", 0),
            "tags": [{"name": tag} for tag in tags],
            "mature": False,
        })
    return normalized


def search_pixabay_videos(query, per_page=20):
    """Recherche des clips Pixabay et retourne leurs metadonnees."""
    params = {
        "q": query[:100],
        "safesearch": "true",
        "per_page": min(max(3, per_page), 20),
        "order": "relevance",
    }
    payload = _pixabay_request("https://pixabay.com/api/videos/", params, "videos")
    return payload.get("hits", []) if payload else []



def search_pexels_videos(query, per_page=20):
    """Recherche des vidéos Pexels. Fonction inactive sans clé API."""
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        return []

    params = {
        "query": str(query)[:100],
        "orientation": "portrait",
        "per_page": min(max(1, per_page), 80),
        "locale": "fr-FR",
    }

    cache_key = hashlib.sha256(
        json.dumps(params, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    cache_file = PIXABAY_CACHE_DIR / f"pexels_videos_{cache_key}.json"

    if cache_file.is_file():
        try:
            if time.time() - cache_file.stat().st_mtime < PIXABAY_CACHE_TTL:
                payload = json.loads(cache_file.read_text(encoding="utf-8"))
            else:
                payload = None
        except (OSError, json.JSONDecodeError):
            payload = None
    else:
        payload = None

    if payload is None:
        url = (
            "https://api.pexels.com/v1/videos/search?"
            + urllib.parse.urlencode(params)
        )
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": api_key,
                "Accept": "application/json",
                "User-Agent": "AutoVideoAI/4.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                payload = json.loads(response.read().decode("utf-8"))
            cache_file.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                f"Pexels a répondu avec le code HTTP {error.code}."
            ) from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            raise RuntimeError("Connexion Pexels impossible.") from None

    normalized = []

    for video in payload.get("videos", []):
        if not isinstance(video, dict):
            continue

        files = video.get("video_files", [])
        if not isinstance(files, list):
            continue

        mp4_files = [
            item for item in files
            if isinstance(item, dict)
            and str(item.get("link", "")).startswith("https://")
            and item.get("file_type") == "video/mp4"
        ]

        if not mp4_files:
            continue

        # HD en priorité, puis meilleure résolution disponible.
        mp4_files.sort(
            key=lambda item: (
                item.get("quality") == "hd",
                int(item.get("width") or 0) * int(item.get("height") or 0),
            ),
            reverse=True,
        )
        selected = mp4_files[0]
        user = video.get("user") or {}

        normalized.append({
            "id": video.get("id"),
            "url": selected["link"],
            "thumbnail": video.get("image", ""),
            "title": f"Vidéo Pexels {video.get('id', '')}",
            "creator": user.get("name", "Contributeur Pexels"),
            "source": "Pexels",
            "license": "Pexels License",
            "license_url": "https://www.pexels.com/license/",
            "foreign_landing_url": video.get("url", "https://www.pexels.com/"),
            "width": selected.get("width", video.get("width", 0)),
            "height": selected.get("height", video.get("height", 0)),
            "duration": video.get("duration"),
            "media_type": "video",
        })

    return normalized


def search_internet_archive_videos(query, per_page=8):
    """Recherche des vidéos Internet Archive avec licence explicitement compatible."""
    import re

    terms = re.sub(r"[^a-zA-Z0-9 _-]", " ", str(query)).strip()
    if not terms:
        return []

    cache_dir = PIXABAY_CACHE_DIR / "internet_archive"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(terms.lower().encode("utf-8")).hexdigest()
    cache_file = cache_dir / f"{cache_key}.json"

    if cache_file.is_file():
        try:
            if time.time() - cache_file.stat().st_mtime < PIXABAY_CACHE_TTL:
                return json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass

    params = {
        "q": f"mediatype:movies AND ({terms})",
        "fl[]": ["identifier", "title"],
        "rows": min(max(int(per_page), 1), 8),
        "page": 1,
        "output": "json",
    }
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(
        params, doseq=True
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "AutoVideoAI/3.0"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        payload = json.loads(response.read().decode("utf-8"))

    documents = payload.get("response", {}).get("docs", [])
    candidates = []

    for document in documents[:8]:
        identifier = str(document.get("identifier") or "").strip()
        if not identifier:
            continue

        metadata_url = (
            "https://archive.org/metadata/"
            + urllib.parse.quote(identifier, safe="")
        )
        request = urllib.request.Request(
            metadata_url, headers={"User-Agent": "AutoVideoAI/3.0"}
        )

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                item = json.loads(response.read().decode("utf-8"))
        except Exception:
            continue

        metadata = item.get("metadata", {})
        license_url = str(metadata.get("licenseurl") or "").strip()
        rights = str(metadata.get("rights") or "").strip()
        license_lower = license_url.lower()
        rights_lower = rights.lower()

        if any(term in license_lower for term in ("/by-nc", "/by-nd", "/by-nc-nd", "/by-nc-sa")):
            continue

        allowed = (
            "creativecommons.org/licenses/by/" in license_lower
            or "creativecommons.org/licenses/by-sa/" in license_lower
            or "creativecommons.org/publicdomain/zero/" in license_lower
            or "creativecommons.org/publicdomain/mark/" in license_lower
            or "public domain" in rights_lower
        )
        if not allowed:
            continue

        video_files = []
        for file_info in item.get("files", []):
            filename = str(file_info.get("name") or "")
            extension = Path(filename).suffix.lower()
            if extension not in {".mp4", ".webm", ".ogv"}:
                continue
            if file_info.get("private") == "true":
                continue
            try:
                size = int(file_info.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            if size and size > 500 * 1024 * 1024:
                continue
            video_files.append((0 if extension == ".mp4" else 1, size or 10**18, filename))

        if not video_files:
            continue

        video_files.sort()
        filename = video_files[0][2]
        direct_url = (
            "https://archive.org/download/"
            + urllib.parse.quote(identifier, safe="")
            + "/"
            + urllib.parse.quote(filename, safe="/")
        )

        candidates.append({
            "url": direct_url,
            "media_type": "video",
            "source": "Internet Archive",
            "title": html.unescape(str(metadata.get("title") or document.get("title") or filename)),
            "creator": html.unescape(str(metadata.get("creator") or "Auteur non indiqué")),
            "license": rights or license_url,
            "license_url": license_url,
            "foreign_landing_url": f"https://archive.org/details/{identifier}",
        })

    cache_file.write_text(
        json.dumps(candidates, ensure_ascii=False),
        encoding="utf-8",
    )
    return candidates


def _visual_candidate_score(item, query):
    """Classe les resultats selon la resolution, le cadrage et la pertinence textuelle."""
    width = int(item.get("width") or 0)
    height = int(item.get("height") or 0)
    short_edge = min(width, height) if width and height else 0
    long_edge = max(width, height) if width and height else 0

    score = 0.0
    if short_edge >= 1200:
        score += 45
    elif short_edge >= 900:
        score += 35
    elif short_edge >= 700:
        score += 22
    elif short_edge >= 500:
        score += 10
    else:
        score -= 25

    if width and height:
        ratio = width / height
        if 0.48 <= ratio <= 0.85:
            score += 18  # portrait, pratique pour les Reels/Shorts
        elif 0.85 < ratio <= 1.15:
            score += 12  # carre, recadrage facile
        elif 1.15 < ratio <= 2.0:
            score += 7
        else:
            score -= 3

    searchable = " ".join([
        str(item.get("title") or ""),
        str(item.get("creator") or ""),
        " ".join(tag.get("name", "") for tag in item.get("tags", []) if isinstance(tag, dict)),
    ]).casefold()
    query_terms = [w.casefold() for w in re.findall(r"[\wÀ-ÿ'-]+", query) if len(w) > 2]
    if query_terms:
        matches = sum(1 for term in set(query_terms) if term in searchable)
        score += min(30, matches * 6)

    if item.get("mature") is True:
        score -= 100
    if not item.get("url"):
        score -= 100
    return score


def _download_image_candidate(item, destination, index, source_name):
    """Telecharge et valide un candidat image. Retourne chemin et credit."""
    image_url = item.get("url") or item.get("thumbnail")
    if not image_url:
        return None, None

    request = urllib.request.Request(
        image_url,
        headers={"User-Agent": "AutoVideoAI/3.0 (local video creator)"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        image_data = response.read(18 * 1024 * 1024 + 1)

    if len(image_data) < 12_000 or len(image_data) > 18 * 1024 * 1024:
        return None, None

    if image_data.startswith(b"\xff\xd8\xff"):
        extension = ".jpg"
    elif image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = ".png"
    elif image_data[:4] == b"RIFF" and image_data[8:12] == b"WEBP":
        extension = ".webp"
    else:
        return None, None

    image_path = destination / f"scene_{index:02d}{extension}"
    image_path.write_bytes(image_data)

    title = html.unescape(str(item.get("title") or "Image sans titre"))
    creator = html.unescape(str(item.get("creator") or "Auteur non indique"))
    license_name = str(item.get("license") or "Licence a verifier").upper()
    license_url = str(item.get("license_url") or "")
    source_page = str(item.get("foreign_landing_url") or item.get("detail_url") or "")
    credit = (
        f"Fichier : {title}\n"
        f"Auteur : {creator}\n"
        f"Licence : {license_name} {item.get('license_version') or ''}\n"
        f"Licence URL : {license_url}\n"
        f"Source : {source_page}\n"
        f"Fournisseur : {source_name}\n"
        "----------------------------------\n"
    )
    return image_path, credit


def _commons_license_allowed(name):
    """Autorise uniquement les licences Commons compatibles avec un usage commercial."""
    value = str(name or "").upper()
    tokens = value.replace("-", " ").replace("_", " ").split()

    if not tokens:
        return False

    if "NC" in tokens or "ND" in tokens:
        return False

    if "PUBLIC DOMAIN" in value:
        return True

    if "CC0" in tokens:
        return True

    return len(tokens) >= 2 and tokens[0] == "CC" and tokens[1] == "BY"


def _commons_video_candidates(query, limit=18):
    """Recherche des vidéos Commons avec leurs métadonnées de licence."""
    results = search_commons_files(query, limit=limit)
    page_ids = [
        str(item["pageid"])
        for item in results
        if item.get("pageid")
    ]

    if not page_ids:
        return []

    params = {
        "action": "query",
        "pageids": "|".join(page_ids[:50]),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
        "format": "json",
        "formatversion": 2,
    }

    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoVideoAI/3.0 (local educational video project)"
        },
    )

    with urllib.request.urlopen(request, timeout=35) as response:
        payload = json.loads(response.read().decode("utf-8"))

    pages = payload.get("query", {}).get("pages", [])

    if isinstance(pages, dict):
        pages = list(pages.values())

    candidates = []

    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        media_url = info.get("url")

        if not media_url:
            continue

        extension = Path(
            urllib.parse.urlparse(media_url).path
        ).suffix.lower()

        if extension not in {".webm", ".ogv", ".mp4"}:
            continue

        metadata = info.get("extmetadata", {})

        license_name = html.unescape(
            metadata.get("LicenseShortName", {}).get("value", "")
        )

        if not _commons_license_allowed(license_name):
            continue

        title = page.get("title", "Vidéo Commons")

        candidates.append({
            "url": media_url,
            "media_type": "video",
            "source": "Wikimedia Commons",
            "title": title,
            "creator": html.unescape(
                metadata.get("Artist", {}).get(
                    "value", "Auteur non indiqué"
                )
            ),
            "license": license_name,
            "license_url": html.unescape(
                metadata.get("LicenseUrl", {}).get("value", "")
            ),
            "foreign_landing_url": (
                "https://commons.wikimedia.org/wiki/"
                + urllib.parse.quote(title.replace(" ", "_"))
            ),
            "width": info.get("width", 0),
            "height": info.get("height", 0),
        })

    return candidates


def _commons_fallback_candidates(query, limit=18):
    """Retourne des candidats Commons avec leurs metadonnees de licence."""
    results = search_commons_files(query, limit=limit)
    page_ids = [str(item["pageid"]) for item in results if item.get("pageid")]
    if not page_ids:
        return []

    params = {
        "action": "query",
        "pageids": "|".join(page_ids[:50]),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
        "iiurlwidth": 1800,
        "format": "json",
        "formatversion": 2,
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AutoVideoAI/3.0 (local educational video project)"},
    )
    with urllib.request.urlopen(request, timeout=35) as response:
        payload = json.loads(response.read().decode("utf-8"))
    pages = payload.get("query", {}).get("pages", [])
    if isinstance(pages, dict):
        pages = list(pages.values())

    candidates = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        extension = Path(urllib.parse.urlparse(url).path).suffix.lower()
        if extension not in {".jpg", ".jpeg", ".png", ".webp"}:
            continue
        metadata = info.get("extmetadata", {})
        license_name = html.unescape(
            metadata.get("LicenseShortName", {}).get("value", "")
        )

        if not _commons_license_allowed(license_name):
            continue

        title = page.get("title", "Image Commons")

        candidates.append({
            "url": url,
            "media_type": "image",
            "source": "Wikimedia Commons",
            "title": title,
            "creator": html.unescape(metadata.get("Artist", {}).get("value", "Auteur non indique")),
            "license": license_name,
            "license_url": html.unescape(metadata.get("LicenseUrl", {}).get("value", "")),
            "foreign_landing_url": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
            "width": info.get("width", 0),
            "height": info.get("height", 0),
        })
    return candidates


def download_visuals(topic, max_images=8, script=None):
    print("\n[3/5] Recherche d'images haute qualite (Pixabay, Openverse, Commons)...")

    VISUAL_DIR.mkdir(parents=True, exist_ok=True)
    for old_file in VISUAL_DIR.iterdir():
        if old_file.is_file():
            old_file.unlink()

    queries = build_scene_visual_queries(topic, script, max_queries=max_images)
    print(f"{len(queries)} plan(s) visuel(s) prepare(s) a partir du script.")
    print("Objectif : une image principale par scene pour conserver la coherence du recit.")
    pixabay_enabled = bool(os.environ.get("PIXABAY_API_KEY", "").strip())
    if pixabay_enabled:
        print("Pixabay : cle detectee, recherche activee (reponses mises en cache 24 h).")
    else:
        print("Pixabay : aucune cle configuree, utilisation des sources gratuites de secours.")

    image_paths = []
    credits = []
    manifest = []
    seen_assets = set()

    for scene_number, query in enumerate(queries, start=1):
        if len(image_paths) >= max_images:
            break
        print(f"\nScene {scene_number} : {query}")
        downloaded_for_scene = 0

        # 1. Pixabay en priorite : photos telechargees localement, jamais hotlinkees.
        if pixabay_enabled:
            try:
                candidates = search_pixabay_images(query, per_page=20)
                ranked = sorted(
                    candidates,
                    key=lambda item: _visual_candidate_score(item, query),
                    reverse=True,
                )
                print(f"Pixabay : {len(candidates)} resultat(s)")
                for item in ranked:
                    if len(image_paths) >= max_images or downloaded_for_scene >= 1:
                        break
                    asset_id = f"pixabay:{item.get('id') or item.get('url')}"
                    if asset_id in seen_assets:
                        continue
                    width = int(item.get("width") or 0)
                    height = int(item.get("height") or 0)
                    if width and height and min(width, height) < 500:
                        continue
                    try:
                        image_path, credit = _download_image_candidate(
                            item, VISUAL_DIR, len(image_paths) + 1, "Pixabay"
                        )
                        if image_path:
                            image_paths.append(image_path)
                            credits.append(credit)
                            seen_assets.add(asset_id)
                            downloaded_for_scene += 1
                            manifest.append({
                                "scene": scene_number,
                                "query": query,
                                "file": image_path.name,
                                "title": item.get("title"),
                                "width": width,
                                "height": height,
                                "score": round(_visual_candidate_score(item, query), 2),
                                "source": "Pixabay",
                                "source_page": item.get("foreign_landing_url"),
                            })
                            print(f"Image Pixabay retenue : {image_path.name} ({width}x{height})")
                    except Exception as error:
                        print(f"Candidat Pixabay ignore : {error}")
            except Exception as error:
                print(f"Recherche Pixabay impossible pour cette scene : {error}")

        # 2. Openverse complete les scenes que Pixabay n'a pas suffisamment remplies.
        if downloaded_for_scene < 1 and len(image_paths) < max_images:
            try:
                candidates = search_openverse_images(query, page_size=20)
                print(f"Openverse : {len(candidates)} resultat(s)")
                ranked = sorted(
                    candidates,
                    key=lambda item: _visual_candidate_score(item, query),
                    reverse=True,
                )
                for item in ranked:
                    if len(image_paths) >= max_images or downloaded_for_scene >= 1:
                        break
                    asset_id = str(item.get("id") or item.get("url") or "")
                    if not asset_id or asset_id in seen_assets or item.get("mature") is True:
                        continue
                    width = int(item.get("width") or 0)
                    height = int(item.get("height") or 0)
                    if width and height and min(width, height) < 500:
                        continue
                    try:
                        image_path, credit = _download_image_candidate(
                            item, VISUAL_DIR, len(image_paths) + 1, "Openverse"
                        )
                        if image_path:
                            image_paths.append(image_path)
                            credits.append(credit)
                            seen_assets.add(asset_id)
                            downloaded_for_scene += 1
                            manifest.append({
                                "scene": scene_number,
                                "query": query,
                                "file": image_path.name,
                                "title": item.get("title"),
                                "width": width,
                                "height": height,
                                "score": round(_visual_candidate_score(item, query), 2),
                                "source": "Openverse",
                            })
                            print(f"Image Openverse retenue : {image_path.name} ({width}x{height})")
                    except Exception as error:
                        print(f"Candidat Openverse ignore : {error}")
            except Exception as error:
                print(f"Openverse indisponible pour cette scene : {error}")

        # 3. Dernier recours : Wikimedia Commons.
        if downloaded_for_scene == 0 and len(image_paths) < max_images:
            try:
                commons_ranked = sorted(
                    _commons_fallback_candidates(query),
                    key=lambda item: _visual_candidate_score(item, query),
                    reverse=True,
                )
                for item in commons_ranked:
                    if len(image_paths) >= max_images:
                        break
                    asset_id = str(item.get("foreign_landing_url") or item.get("url"))
                    if asset_id in seen_assets:
                        continue
                    width = int(item.get("width") or 0)
                    height = int(item.get("height") or 0)
                    if width and height and min(width, height) < 500:
                        continue
                    try:
                        image_path, credit = _download_image_candidate(
                            item, VISUAL_DIR, len(image_paths) + 1, "Wikimedia Commons"
                        )
                        if image_path:
                            image_paths.append(image_path)
                            credits.append(credit)
                            seen_assets.add(asset_id)
                            manifest.append({
                                "scene": scene_number,
                                "query": query,
                                "file": image_path.name,
                                "title": item.get("title"),
                                "width": width,
                                "height": height,
                                "score": round(_visual_candidate_score(item, query), 2),
                                "source": "Wikimedia Commons",
                            })
                            print(f"Image Commons retenue : {image_path.name} ({width}x{height})")
                            break
                    except Exception as error:
                        print(f"Candidat Commons ignore : {error}")
            except Exception as error:
                print(f"Recherche Commons impossible pour cette scene : {error}")

    if credits:
        (OUTPUT / "credits.txt").write_text(
            "Source des medias : Pixabay, Openverse et Wikimedia Commons.\n"
            "Pixabay : https://pixabay.com/ | Licence : https://pixabay.com/service/license-summary/\n\n"
            + "\n".join(credits),
            encoding="utf-8",
        )
    else:
        (OUTPUT / "credits.txt").write_text("Aucun media telecharge.\n", encoding="utf-8")
    (OUTPUT / "visual_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if not image_paths:
        print("Aucune image exploitable trouvee sur les sources disponibles.")
    else:
        print(f"\nTotal : {len(image_paths)} image(s) telechargee(s).")
        print("Details des scenes : output/visual_manifest.json")
        print("Credits et licences : output/credits.txt")
    return image_paths


# ==========================================
# RECHERCHE ET TELECHARGEMENT DES VIDEOS
# ==========================================


def download_videos(topic, max_videos=4, script=None):
    print("\nRecherche de vrais clips video (Pixabay puis Wikimedia Commons)...")

    video_dir = OUTPUT / "videos"
    video_dir.mkdir(exist_ok=True)
    for old_file in video_dir.iterdir():
        if old_file.is_file():
            old_file.unlink()

    video_paths = []
    credits = []
    max_size = 80 * 1024 * 1024
    pixabay_enabled = bool(os.environ.get("PIXABAY_API_KEY", "").strip())

    # 1. Pixabay : les resultats proposent plusieurs resolutions MP4.
    if pixabay_enabled:
        seen_ids = set()
        video_queries = build_scene_visual_queries(topic, script, max_queries=8)[:6]
        for query in video_queries:
            if len(video_paths) >= max_videos:
                break
            try:
                results = search_pixabay_videos(query, per_page=20)
                print(f"Pixabay videos, '{query}' : {len(results)} resultat(s)")
                # Les clips verticaux sont preferes, puis les clips avec une bonne resolution.
                def video_score(item):
                    videos = item.get("videos", {})
                    selected = videos.get("large") or videos.get("medium") or videos.get("small") or {}
                    width = int(selected.get("width") or 0)
                    height = int(selected.get("height") or 0)
                    score = min(width, height) / 100
                    if width and height and height > width:
                        score += 30
                    tags = str(item.get("tags", "")).casefold()
                    for word in re.findall(r"[\wÀ-ÿ]+", query.casefold()):
                        if len(word) > 2 and word in tags:
                            score += 5
                    return score

                for item in sorted(results, key=video_score, reverse=True):
                    if len(video_paths) >= max_videos:
                        break
                    asset_id = str(item.get("id") or "")
                    if not asset_id or asset_id in seen_ids:
                        continue
                    seen_ids.add(asset_id)
                    variants = item.get("videos", {})
                    variant = None
                    for quality in ("large", "medium", "small", "tiny"):
                        candidate = variants.get(quality) or {}
                        if candidate.get("url") and int(candidate.get("size") or 0) <= max_size:
                            variant = candidate
                            break
                    if not variant:
                        continue
                    video_url = variant["url"]
                    request = urllib.request.Request(
                        video_url,
                        headers={"User-Agent": "AutoVideoAI/4.0 (personal video creation project)"},
                    )
                    try:
                        with urllib.request.urlopen(request, timeout=90) as response:
                            content_length = response.headers.get("Content-Length")
                            if content_length and int(content_length) > max_size:
                                continue
                            video_data = response.read(max_size + 1)
                        if len(video_data) < 50_000 or len(video_data) > max_size:
                            continue
                        video_path = video_dir / f"pixabay_video_{len(video_paths) + 1}.mp4"
                        video_path.write_bytes(video_data)
                        check = subprocess.run(
                            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                            capture_output=True, text=True, timeout=20,
                        )
                        if check.returncode != 0 or not check.stdout.strip():
                            video_path.unlink(missing_ok=True)
                            continue
                        video_paths.append(video_path)
                        creator = html.escape(str(item.get("user", "Contributeur Pixabay")))
                        source_page = str(item.get("pageURL", "https://pixabay.com/"))
                        credits.append(
                            f"Video Pixabay : {source_page}\n"
                            f"Auteur : {creator}\n"
                            "Licence : Pixabay Content License\n"
                            "Licence URL : https://pixabay.com/service/license-summary/\n"
                            "----------------------------------\n"
                        )
                        print(f"Clip Pixabay telecharge : {video_path.name}")
                    except Exception as error:
                        print(f"Clip Pixabay ignore : {type(error).__name__}")
            except Exception as error:
                print(f"Recherche de clips Pixabay impossible : {error}")

    # 2. Wikimedia Commons reste disponible en secours.
    if len(video_paths) < max_videos:
        search_results = []
        seen_titles = set()
        for query in build_visual_search_queries(topic):
            try:
                for item in search_commons_files(query, limit=30):
                    title = item.get("title", "")
                    if title and title.casefold() not in seen_titles:
                        seen_titles.add(title.casefold())
                        search_results.append(item)
            except Exception as error:
                print(f"Recherche video Commons impossible : {type(error).__name__}")

        page_ids = [str(item["pageid"]) for item in search_results if item.get("pageid")]
        if page_ids:
            params = {
                "action": "query", "pageids": "|".join(page_ids[:50]),
                "prop": "imageinfo", "iiprop": "url|extmetadata",
                "format": "json", "formatversion": 2,
            }
            url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
            request = urllib.request.Request(
                url, headers={"User-Agent": "AutoVideoAI/4.0 (personal video creator)"}
            )
            allowed_extensions = {".webm", ".ogv", ".ogg", ".mpg", ".mpeg"}
            try:
                with urllib.request.urlopen(request, timeout=40) as response:
                    data = json.loads(response.read().decode("utf-8"))
                pages = data.get("query", {}).get("pages", [])
                if isinstance(pages, dict):
                    pages = list(pages.values())
                for page in pages:
                    if len(video_paths) >= max_videos:
                        break
                    image_info = page.get("imageinfo", [{}])[0]
                    video_url = image_info.get("url")
                    if not video_url:
                        continue
                    extension = Path(urllib.parse.urlparse(video_url).path).suffix.lower()
                    if extension not in allowed_extensions:
                        continue
                    try:
                        video_request = urllib.request.Request(
                            video_url, headers={"User-Agent": "AutoVideoAI/4.0"}
                        )
                        with urllib.request.urlopen(video_request, timeout=90) as response:
                            content_length = response.headers.get("Content-Length")
                            if content_length and int(content_length) > max_size:
                                continue
                            video_data = response.read(max_size + 1)
                        if len(video_data) > max_size:
                            continue
                        video_path = video_dir / f"commons_video_{len(video_paths) + 1}{extension}"
                        video_path.write_bytes(video_data)
                        check = subprocess.run(
                            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                            capture_output=True, text=True, timeout=20,
                        )
                        if check.returncode != 0 or not check.stdout.strip():
                            video_path.unlink(missing_ok=True)
                            continue
                        video_paths.append(video_path)
                        metadata = image_info.get("extmetadata", {})
                        artist = html.unescape(metadata.get("Artist", {}).get("value", "Auteur non indique"))
                        license_name = html.unescape(metadata.get("LicenseShortName", {}).get("value", "Licence non precisee"))
                        source_page = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(
                            page.get("title", "").replace(" ", "_")
                        )
                        credits.append(
                            f"Video : {page.get('title')}\nAuteur : {artist}\n"
                            f"Licence : {license_name}\nSource : {source_page}\n"
                            "----------------------------------\n"
                        )
                        print(f"Video Commons telechargee : {video_path.name}")
                    except Exception as error:
                        print(f"Video Commons ignoree : {type(error).__name__}")
            except Exception as error:
                print(f"Erreur recherche video Commons : {type(error).__name__}")

    if credits:
        (OUTPUT / "video_credits.txt").write_text(
            "Pixabay : https://pixabay.com/ | Licence : https://pixabay.com/service/license-summary/\n\n"
            + "\n".join(credits), encoding="utf-8"
        )
    if not video_paths:
        print("Aucune video exploitable trouvee.")
    else:
        print(f"Total : {len(video_paths)} clip(s) telecharge(s).")
    return video_paths


# ==========================================
# FORMATAGE DU TEMPS ASS
# ==========================================


def format_ass_time(seconds):

    total_cs = max(0, round(seconds * 100))

    hours = total_cs // 360000
    minutes = (total_cs % 360000) // 6000
    seconds_part = (total_cs % 6000) // 100
    centiseconds = total_cs % 100

    return (
        f"{hours}:{minutes:02}:"
        f"{seconds_part:02}.{centiseconds:02}"
    )


# ==========================================
# GENERATION DES SOUS-TITRES ANIMES
# ==========================================


def generate_subtitles(word_timings, duration, style):
    """Génère les sous-titres ASS sans mélanger scènes et personnages."""
    import re

    style_info = STYLE_CONFIG[style]
    font_size = style_info["font_size"]
    subtitle_color = style_info["subtitle_color"]
    highlight_color = style_info["highlight_color"]
    group_size = max(1, int(style_info["group_size"]))

    output_path = OUTPUT / "subtitles.ass"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    def ass_escape(value):
        value = str(value)
        value = value.replace("\\", r"\\")
        value = value.replace("{", r"\{").replace("}", r"\}")
        return value.replace("\n", " ")

    valid_words = []
    for item in word_timings or []:
        try:
            word_start = float(item.get("start", 0))
            word_duration = float(item.get("duration", 0))
        except (TypeError, ValueError):
            continue

        word = str(item.get("text", "")).strip()
        if not word or word_duration <= 0:
            continue

        valid_words.append({
            **item,
            "text": word,
            "start": max(0.0, word_start),
            "duration": word_duration,
            "scene_id": str(item.get("scene_id", "")),
            "character": str(item.get("character", "Narrateur")),
        })

    valid_words.sort(key=lambda item: item["start"])

    header = f"""[Script Info]
Title: AutoVideoAI Subtitles
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,{font_size},{subtitle_color},{highlight_color},&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    dialogue_lines = []

    # Un groupe ne peut contenir que des mots de la même scène
    # et du même personnage.
    groups = []
    current_group = []

    for word in valid_words:
        if current_group:
            previous = current_group[-1]
            same_scene = word["scene_id"] == previous["scene_id"]
            same_character = word["character"] == previous["character"]

            if not same_scene or not same_character or len(current_group) >= group_size:
                groups.append(current_group)
                current_group = []

        current_group.append(word)

    if current_group:
        groups.append(current_group)

    for group in groups:
        first = group[0]
        last = group[-1]

        start_time = first["start"]
        end_time = last["start"] + last["duration"]
        end_time = min(float(duration), end_time)

        if end_time <= start_time:
            continue

        animated_text = []
        for word in group:
            centiseconds = max(1, round(word["duration"] * 100))
            animated_text.append(
                r"{\kf" + str(centiseconds) + "}" + ass_escape(word["text"])
            )

        character = re.sub(
            r"[^A-Za-z0-9 _-]",
            "",
            first["character"]
        )[:30] or "Narrateur"

        dialogue_lines.append(
            f"Dialogue: 0,{format_ass_time(start_time)},"
            f"{format_ass_time(end_time)},Default,{character},"
            f"0,0,0,,{' '.join(animated_text)}"
        )

    output_path.write_text(
        header + "\n".join(dialogue_lines) + "\n",
        encoding="utf-8",
    )

    print(
        f"[SUBTITLES] {len(dialogue_lines)} groupes générés "
        f"pour {len(valid_words)} mots."
    )

    return str(output_path)

def generate_video(
    audio_path,
    subtitle_path,
    image_paths,
    video_paths=None,
    style="cinematic"
):

    style_info = STYLE_CONFIG[style]
    print(f"\n[5/5] Generation de la video - {style_info['label']}...")

    video_path = OUTPUT / "video.mp4"
    duration = get_audio_duration(audio_path)
    video_paths = video_paths or []

    scenes = []
    max_scenes = max(len(video_paths), len(image_paths))

    for index in range(max_scenes):
        if index < len(video_paths):
            scenes.append(("video", video_paths[index]))

        if index < len(image_paths):
            scenes.append(("image", image_paths[index]))

    subtitle_filter_path = (
        str(subtitle_path.resolve())
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
    )
    subtitle_filter = f"subtitles='{subtitle_filter_path}'"

    # Ne pas fabriquer silencieusement une video avec un simple fond uni.
    # Si la recherche ne fournit aucun media, demander de corriger la recherche.
    if not scenes:
        raise RuntimeError(
            "Aucun visuel n'a ete telecharge. La video n'a pas ete assemblee "
            "pour eviter un rendu avec un simple fond uni. Verifie la connexion "
            "Internet ou relance avec un sujet plus precis."
        )

    transition_duration = min(
        style_info["transition_duration"],
        duration / (len(scenes) * 3)
    )
    scene_duration = (
        duration + transition_duration * (len(scenes) - 1)
    ) / len(scenes)
    step = scene_duration - transition_duration

    command = ["ffmpeg", "-y"]

    for scene_type, scene_path in scenes:
        if scene_type == "video":
            command.extend([
                "-stream_loop", "-1",
                "-i", str(scene_path)
            ])
        else:
            command.extend([
                "-loop", "1",
                "-framerate", str(VIDEO_FPS),
                "-i", str(scene_path)
            ])

    audio_index = len(scenes)
    command.extend(["-i", str(audio_path)])

    filters = []

    for index, (scene_type, scene_path) in enumerate(scenes):

        if scene_type == "image":
            if style_info["motion"] == "fast":
                zoom_expression = (
                    "z='min(1.0+0.00075*on,1.18)':"
                    "x='iw/2-(iw/zoom/2)+12*sin(on/18)':"
                    "y='ih/2-(ih/zoom/2)+8*cos(on/16)':"
                )
            elif style_info["motion"] == "slow":
                zoom_expression = (
                    "z='min(1.0+0.00018*on,1.08)':"
                    "x='iw/2-(iw/zoom/2)':"
                    "y='ih/2-(ih/zoom/2)':"
                )
            else:
                zoom_expression = (
                    "z='min(1.0+0.00035*on,1.12)':"
                    "x='iw/2-(iw/zoom/2)+5*sin(on/35)':"
                    "y='ih/2-(ih/zoom/2)+4*cos(on/30)':"
                )

            scene_filter = (
                f"[{index}:v]"
                "scale=1200:2134:force_original_aspect_ratio=increase,"
                "crop=1200:2134,"
                "zoompan="
                + zoom_expression
                + "d=1:"
                + f"s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:"
                + f"fps={VIDEO_FPS},"
                + f"trim=duration={scene_duration:.4f},"
                + "setpts=PTS-STARTPTS,"
                + "setsar=1,"
                + "format=yuv420p,"
                + f"fps={VIDEO_FPS},"
                + f"settb=AVTB[scene{index}]"
            )
        else:
            if style_info["motion"] == "fast":
                crop_motion = (
                    "x='(iw-ow)/2+18*sin(t*1.8)':"
                    "y='(ih-oh)/2+12*cos(t*1.5)',"
                )
            elif style_info["motion"] == "slow":
                crop_motion = (
                    "x='(iw-ow)/2+4*sin(t*0.25)':"
                    "y='(ih-oh)/2+3*cos(t*0.2)',"
                )
            else:
                crop_motion = (
                    "x='(iw-ow)/2+8*sin(t*0.5)':"
                    "y='(ih-oh)/2+5*cos(t*0.4)',"
                )

            scene_filter = (
                f"[{index}:v]"
                "scale=1200:2134:force_original_aspect_ratio=increase,"
                "crop=1080:1920:"
                + crop_motion
                + f"fps={VIDEO_FPS},"
                + f"trim=duration={scene_duration:.4f},"
                + "setpts=PTS-STARTPTS,"
                + "setsar=1,"
                + "format=yuv420p,"
                + f"fps={VIDEO_FPS},"
                + f"settb=AVTB[scene{index}]"
            )
        filters.append(scene_filter)

    if len(scenes) == 1:
        current_label = "scene0"
    else:
        current_label = "scene0"

        for index in range(1, len(scenes)):
            output_label = f"transition{index}"
            offset = step * index

            transition_name = style_info["transition"]
            if style == "dynamic" and index % 2 == 0:
                transition_name = "fadewhite"

            filters.append(
                f"[{current_label}][scene{index}]"
                "xfade="
                f"transition={transition_name}:"
                f"duration={transition_duration:.4f}:"
                f"offset={offset:.4f}"
                f"[{output_label}]"
            )

            current_label = output_label

    filters.append(
        f"[{current_label}]"
        f"{subtitle_filter},"
        "format=yuv420p"
        "[final]"
    )

    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[final]",
        "-map", f"{audio_index}:a:0",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-r", str(VIDEO_FPS),
        "-c:a", "aac",
        "-b:a", "192k",
        "-t", f"{duration:.3f}",
        "-movflags", "+faststart",
        str(video_path)
    ])

    print(f"Scenes video : {len(video_paths)}")
    print(f"Scenes images : {len(image_paths)}")
    print(f"Total scenes : {len(scenes)}")
    print("Animation : zoom progressif et mouvements doux")
    print("Transitions : fondus enchaines")
    print("Sous-titres : synchronisation mot par mot")

    subprocess.run(command, check=True)

    print(f"\nVideo animee disponible : {video_path}")

    return video_path


# ==========================================
# PROGRAMME PRINCIPAL
# ==========================================

def parse_duration(value):
    """Convertit une durée en secondes."""
    import re

    value = value.strip().lower()

    match = re.fullmatch(r"(\d+)\s*:\s*(\d{1,2})", value)
    if match:
        minutes, seconds = map(int, match.groups())
        if seconds >= 60:
            raise ValueError("Format invalide. Exemple : 5:00")
        return minutes * 60 + seconds

    match = re.fullmatch(r"(\d+)\s*(min|mins|minute|minutes)", value)
    if match:
        return int(match.group(1)) * 60

    match = re.fullmatch(r"(\d+)\s*(sec|secs|seconde|secondes|s)?", value)
    if match:
        return int(match.group(1))

    raise ValueError("Durée invalide. Exemples : 300, 300 sec, 5 min ou 5:00")


async def main():
    print("========================================")
    print("             AutoVideoAI")
    print("========================================")

    print("\nDécris ton sujet ou colle ton brief.")
    print("Les lignes vides sont conservées.")
    print("Quand tu as terminé, écris FIN sur une ligne seule.")

    topic_lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break

        if line.strip().upper() == "FIN":
            break

        topic_lines.append(line)

    topic = "\n".join(topic_lines).strip()
    if not topic:
        print("Erreur : le sujet est obligatoire.")
        return

    requested_style = choose_style()
    style = detect_style(topic) if requested_style == "auto" else requested_style
    print(f"\nStyle selectionne : {STYLE_CONFIG[style]['label']}")

    try:
        duration_text = input(
            "Duree souhaitee (ex: 45 sec, 5 min ou 5:00) : "
        ).strip().lower()

        duration = parse_duration(duration_text)

        if duration < 10 or duration > 1800:
            print("Choisis une duree entre 10 secondes et 30 minutes.")
            return

        # 1. Génération du scénario structuré
        print("\\n[1/7] Generation du scenario structure avec Qwen...")
        story = generate_story(
            topic=topic,
            duration=duration,
            style=style,
            ollama_url=OLLAMA_URL,
            model=OLLAMA_MODEL,
        )

        print("\\n========== SCENARIO GENERE ==========\\n")
        print("Titre :", story.get("title", "Sans titre"))
        print("Résumé :", story.get("story_summary", ""))

        print("\\nPersonnages :")
        for profile in story.get("character_profiles", []):
            if isinstance(profile, dict):
                print(" -", profile.get("name", "Personnage"))

        print("\\nScènes et dialogues :")
        for scene in story.get("scenes", []):
            print(
                f"\\nScene {scene.get('scene_id', '?')} "
                f"({scene.get('duration_seconds', '?')}s)"
            )
            print("Action :", scene.get("action", ""))

            for line in scene.get("dialogue", []):
                if isinstance(line, dict):
                    print(
                        f"  {line.get('character', 'Personnage')} : "
                        f"{line.get('line', '')}"
                    )

        approval = input(
            "\\nValider ce scenario pour generer la video ? (o/n) : "
        ).strip().lower()

        if approval != "o":
            print("Generation annulee.")
            return

        # 2. Analyse du contenu
        print("\\n[2/7] Analyse du contenu...")
        analysis_text = str(story.get("story_summary", ""))

        for scene in story.get("scenes", []):
            analysis_text += " " + str(scene.get("action", ""))

            for line in scene.get("dialogue", []):
                if isinstance(line, dict):
                    analysis_text += " " + str(line.get("line", ""))

        analysis = analyze_content(topic, analysis_text)
        print(json.dumps(analysis, ensure_ascii=False, indent=2))

        # 3. Storyboard structuré
        print("\\n[3/7] Planification des scenes...")
        scenes = plan_story_scenes(story)

        if not scenes:
            raise RuntimeError("Le planificateur n'a retourne aucune scene.")

        print(f"{len(scenes)} scene(s) planifiee(s).")

        for scene in scenes:
            print(
                f"  Scene {scene.get('scene_id', '?')} : "
                f"{scene.get('visual_query') or scene.get('visual_goal') or 'requete visuelle absente'}"
            )

        # 4. Recherche et correspondance des medias
        print("\n[4/7] Recherche et selection des medias...")
        load_local_env()

        def _merge_search_results(groups):
            """Fusionne les résultats sans perdre les URL des vidéos Pixabay."""
            merged = []
            seen = set()

            for group in groups:
                for item in group:
                    if not isinstance(item, dict):
                        continue

                    url = item.get("url") or item.get("largeImageURL")

                    if not url and isinstance(item.get("videos"), dict):
                        variants = item["videos"]

                        for quality in ("large", "medium", "small", "tiny"):
                            variant = variants.get(quality)

                            if isinstance(variant, dict) and variant.get("url"):
                                url = variant["url"]
                                break

                    if not url or url in seen:
                        continue

                    seen.add(url)
                    merged.append(item)

            return merged

        def image_searcher(query):
            groups = []

            if os.environ.get("PIXABAY_API_KEY", "").strip():
                try:
                    results = search_pixabay_images(query, per_page=20)

                    for item in results:
                        item.setdefault("source", "Pixabay")

                    groups.append(results)

                except Exception as error:
                    print(
                        f"Pixabay images indisponible : "
                        f"{type(error).__name__}"
                    )

            try:
                results = search_openverse_images(query, page_size=20)

                for item in results:
                    item.setdefault("source", "Openverse")

                groups.append(results)

            except Exception as error:
                print(
                    f"Openverse indisponible : "
                    f"{type(error).__name__}"
                )

            try:
                groups.append(
                    _commons_fallback_candidates(query, limit=20)
                )

            except Exception as error:
                print(
                    f"Commons images indisponible : "
                    f"{type(error).__name__}"
                )

            return _merge_search_results(groups)

        def video_searcher(query):
            groups = []

            if os.environ.get("PIXABAY_API_KEY", "").strip():
                try:
                    results = search_pixabay_videos(query, per_page=20)

                    for item in results:
                        item.setdefault("source", "Pixabay")
                        item.setdefault(
                            "license", "Pixabay Content License"
                        )
                        item.setdefault(
                            "license_url",
                            "https://pixabay.com/service/license-summary/",
                        )
                        item.setdefault(
                            "foreign_landing_url",
                            item.get("pageURL", ""),
                        )
                        item.setdefault("creator", item.get("user", ""))

                    groups.append(results)

                except Exception as error:
                    print(
                        f"Pixabay videos indisponible : "
                        f"{type(error).__name__}"
                    )

            if os.environ.get("PEXELS_API_KEY", "").strip():
                try:
                    results = search_pexels_videos(query, per_page=20)
                    groups.append(results)
                except Exception as error:
                    print(
                        f"Pexels videos indisponible : "
                        f"{type(error).__name__}"
                    )

            try:
                groups.append(search_internet_archive_videos(query, per_page=8))
            except Exception as error:
                print(
                    f"Internet Archive videos indisponible : "
                    f"{type(error).__name__}"
                )

            try:
                groups.append(
                    _commons_video_candidates(query, limit=20)
                )

            except Exception as error:
                print(
                    f"Commons videos indisponible : "
                    f"{type(error).__name__}"
                )

            return _merge_search_results(groups)

        # 4. Generation visuelle avec ComfyUI (CPU).
        # La recherche Internet reste disponible comme solution de secours.
        print("\n[4/7] Generation des images avec ComfyUI...")

        comfyui_ready = comfyui_is_available()
        generated_count = 0

        if comfyui_ready:
            comfyui_dir = OUTPUT / "comfyui_scenes"
            comfyui_dir.mkdir(parents=True, exist_ok=True)

            for index, scene in enumerate(scenes, start=1):
                scene_id = scene.get("scene_id", index)
                prompt = str(
                    scene.get("visual_prompt")
                    or scene.get("visual_query")
                    or scene.get("action")
                    or ""
                ).strip()

                if not prompt:
                    print(
                        f"[COMFYUI] Scène {scene_id} ignorée : "
                        "prompt visuel vide."
                    )
                    continue

                try:
                    output_image = comfyui_dir / f"scene_{index:03d}.png"

                    generated_path = generate_scene_image(
                        prompt=prompt,
                        output_path=output_image,
                        width=512,
                        height=512,
                        steps=10,
                        cfg=7.0,
                        timeout=1800,
                    )

                    generated_file = Path(generated_path).resolve()

                    if not generated_file.is_file():
                        raise FileNotFoundError(
                            f"Image générée introuvable : {generated_file}"
                        )

                    scene["selected_media"] = {
                        "path": str(generated_file),
                        "local_path": str(generated_file),
                        "media_type": "image",
                        "source": "ComfyUI",
                        "title": f"Image générée - scène {scene_id}",
                    }
                    scene["media_path"] = str(generated_file)
                    scene["match_status"] = "generated"

                    generated_count += 1
                    print(
                        f"[COMFYUI] Scène {scene_id} prête : "
                        f"{generated_file.name}"
                    )

                except Exception as error:
                    print(
                        f"[COMFYUI] Échec scène {scene_id} : "
                        f"{type(error).__name__}: {error}"
                    )
                    print(
                        f"[COMFYUI] La scène {scene_id} passera "
                        "par la recherche Internet."
                    )

        else:
            print(
                "[COMFYUI] Serveur indisponible. "
                "Utilisation de la recherche Internet."
            )

        # 5. Recherche Internet uniquement pour les scènes non générées.
        fallback_scenes = [
            scene for scene in scenes
            if not scene.get("selected_media")
        ]

        downloaded_paths = []

        if fallback_scenes:
            print(
                f"\n[5/7] Recherche de secours pour "
                f"{len(fallback_scenes)} scène(s)..."
            )

            matched_fallback = match_scenes(
                fallback_scenes,
                video_searcher=video_searcher,
                image_searcher=image_searcher,
                alternatives_per_scene=3,
            )

            if matched_fallback is None:
                matched_fallback = fallback_scenes

            # Réintégrer les résultats dans le storyboard principal.
            fallback_by_id = {
                str(item.get("scene_id")): item
                for item in matched_fallback
            }

            for scene in scenes:
                matched = fallback_by_id.get(str(scene.get("scene_id")))
                if matched is not None:
                    scene.update(matched)

            unmatched = [
                str(scene.get("scene_id", "?"))
                for scene in fallback_scenes
                if not scene.get("selected_media")
            ]

            if unmatched:
                raise RuntimeError(
                    "Aucun media exploitable pour les scenes : "
                    + ", ".join(unmatched)
                )

            downloaded_paths = download_matched_scenes(
                fallback_scenes
            )

            # Récupérer les chemins locaux après téléchargement.
            for scene in scenes:
                matched = fallback_by_id.get(str(scene.get("scene_id")))
                if matched is not None:
                    scene.update(matched)

        # Vérification finale : chaque scène doit avoir un fichier local.
        media_paths = []

        for scene in scenes:
            selected = scene.get("selected_media")
            media_path = (
                selected.get("path")
                if isinstance(selected, dict)
                else selected
            )

            if not media_path or not Path(media_path).is_file():
                raise RuntimeError(
                    f"Fichier visuel manquant pour la scène "
                    f"{scene.get('scene_id', '?')}."
                )

            media_paths.append(Path(media_path))

        print(
            f"[VISUELS] {generated_count} image(s) ComfyUI, "
            f"{len(downloaded_paths)} média(s) téléchargé(s)."
        )

        # 6. Direction audio, voix et sous-titres
        print("\n[6/7] Preparation audio...")
        audio_plan = build_audio_plan(analysis, scenes, voice=VOICE)
        print("Direction audio :")
        print(json.dumps(audio_plan.get("summary", {}), ensure_ascii=False, indent=2))

        # La piste vocale est generee pour disposer d'une duree fiable et des timings.
        # Le video_editor peut ensuite la couper selon la direction audio.
        audio_path, word_timings = await generate_story_voice(story, scenes)
        actual_duration = get_audio_duration(audio_path)

        subtitle_enabled = analysis.get("subtitle_mode", "keep") != "remove"
        subtitle_path = None
        if subtitle_enabled:
            subtitle_path = generate_subtitles(word_timings, actual_duration, style)

        # 7. Montage scene par scene
        print("\n[7/7] Montage final...")
        editor_style = style if style in {"cinematic", "dynamic", "explainer"} else "cinematic"
        video_path = render_scene_video(
            scenes=scenes,
            narration_path=audio_path,
            audio_plan=audio_plan,
            word_timings=word_timings,
            subtitle_path=subtitle_path,
            style=editor_style,
            output_path=OUTPUT / "video.mp4",
        )

        print("\n========================================")
        print("       AutoVideoAI : TERMINE !")
        print("========================================")
        print(f"Sujet : {topic}")
        print(f"Style : {STYLE_CONFIG[style]['label']}")
        print(f"Scenes : {len(scenes)}")
        print(f"Medias telecharges : {len(media_paths)}")
        print(f"Duree audio : {actual_duration:.2f} secondes")
        print(f"Video : {video_path}")
        print(f"Voix : {audio_path}")
        print("Credits : output/scene_credits.txt")

        try:
            subprocess.Popen(
                ["xdg-open", str(Path(video_path).resolve())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            print("Ouverture de la video dans le lecteur par defaut...")
        except Exception as error:
            print(f"Ouverture automatique impossible : {error}")
            print(f"Ouvre manuellement : {video_path}")

    except ValueError as error:
        import traceback
        from pathlib import Path
        print(f"\nErreur de valeur : {error}", flush=True)
        traceback.print_exc()
        Path("output").mkdir(parents=True, exist_ok=True)
        Path("output/last_run_error.log").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
    except Exception as error:
        import traceback
        from pathlib import Path
        print(f"\nUne erreur est survenue : {error}", flush=True)
        traceback.print_exc()
        Path("output").mkdir(parents=True, exist_ok=True)
        Path("output/last_run_error.log").write_text(
            traceback.format_exc(), encoding="utf-8"
        )


if __name__ == "__main__":
    asyncio.run(main())
