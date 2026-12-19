
import asyncio
import json
import re
import subprocess
import urllib.parse
import urllib.request
import urllib.error
import html
from pathlib import Path

import edge_tts


# ==========================================
# CONFIGURATION
# ==========================================

OUTPUT = Path("output")
OUTPUT.mkdir(exist_ok=True)

VISUAL_DIR = OUTPUT / "visuals"
VISUAL_DIR.mkdir(exist_ok=True)

VOICE = "fr-FR-DeniseNeural"

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5:3b"

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30


# ==========================================
# GENERATION DU SCRIPT AVEC OLLAMA
# ==========================================

def generate_script(topic, duration):

    print("\n[1/5] Generation du script avec Qwen...")

    target_words = int(duration * 2.2)

    prompt = f"""
Tu es un scénariste professionnel spécialisé dans les vidéos
courtes TikTok, YouTube Shorts et Instagram Reels.

SUJET : {topic}

DUREE : {duration} secondes.
LONGUEUR CIBLE : environ {target_words} mots.

STRUCTURE :

1. ACCROCHE :
Une phrase captivante dès le début.

2. DEVELOPPEMENT :
Présente trois idées importantes avec des explications
simples, concrètes et progressives.

3. MOMENT FORT :
Ajoute une réflexion intéressante ou une comparaison.

4. CONCLUSION :
Termine avec une idée mémorable.

5. APPEL A L'ACTION :
Invite naturellement le spectateur à commenter ou s'abonner.

REGLES :

- Français naturel et conversationnel.
- Phrases courtes adaptées à une voix off.
- Ton captivant, mais pas artificiel.
- Évite les répétitions.
- N'invente aucune statistique, étude ou événement.
- Ne présente pas une hypothèse comme un fait.
- N'ajoute aucun titre ni indication de scène.
- Retourne uniquement le texte à prononcer.
"""

    payload = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.7,
            "top_p": 0.9
        }
    }

    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=240
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        script = result.get("response", "").strip()

        if not script:
            raise RuntimeError(
                "Ollama a retourne un script vide."
            )

        word_count = len(script.split())

        print(f"\nNombre de mots : {word_count}")
        print(f"Nombre de mots cible : {target_words}")

        return script

    except urllib.error.URLError as error:

        raise RuntimeError(
            f"Impossible de contacter Ollama : {error}"
        ) from error


# ==========================================
# DECOUPAGE DU SCRIPT
# ==========================================

def split_script(script):

    sentences = re.split(
        r"(?<=[.!?])\s+",
        script.strip()
    )

    return [
        sentence.strip()
        for sentence in sentences
        if sentence.strip()
    ]


# ==========================================
# GENERATION VOCALE
# ==========================================

async def generate_voice(script):

    print("\n[2/5] Generation de la voix feminine...")

    audio_path = OUTPUT / "voice.mp3"

    communicate = edge_tts.Communicate(
        text=script,
        voice=VOICE,
        rate="-8%",
        volume="+0%",
        pitch="-1Hz"
    )

    await communicate.save(str(audio_path))

    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError(
            "Le fichier audio n'a pas ete genere."
        )

    print(f"Voix feminine generee : {audio_path}")

    return audio_path


# ==========================================
# DUREE AUDIO
# ==========================================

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

def download_visuals(topic, max_images=6):

    print("\n[3/5] Recherche des images sur Wikimedia Commons...")

    image_paths = []
    credits = []

    # Nettoyage des anciennes images
    for old_file in VISUAL_DIR.iterdir():

        if old_file.is_file():
            old_file.unlink()

    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": topic,
        "gsrnamespace": 6,
        "gsrlimit": max_images,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1080,
        "format": "json"
    }

    url = (
        "https://commons.wikimedia.org/w/api.php?"
        + urllib.parse.urlencode(params)
    )

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoVideoAI/1.0"
        }
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=40
        ) as response:

            data = json.loads(
                response.read().decode("utf-8")
            )

        pages = data.get(
            "query", {}
        ).get("pages", {})

        for page in pages.values():

            if len(image_paths) >= max_images:
                break

            image_info = page.get(
                "imageinfo", [{}]
            )[0]

            image_url = (
                image_info.get("thumburl")
                or image_info.get("url")
            )

            if not image_url:
                continue

            extension = Path(
                urllib.parse.urlparse(image_url).path
            ).suffix.lower()

            if extension not in [
                ".jpg", ".jpeg", ".png", ".webp"
            ]:
                continue

            image_request = urllib.request.Request(
                image_url,
                headers={
                    "User-Agent": "AutoVideoAI/1.0"
                }
            )

            with urllib.request.urlopen(
                image_request,
                timeout=40
            ) as response:

                image_data = response.read()

            image_path = VISUAL_DIR / (
                f"scene_{len(image_paths) + 1}{extension}"
            )

            with open(image_path, "wb") as file:
                file.write(image_data)

            image_paths.append(image_path)

            metadata = image_info.get(
                "extmetadata", {}
            )

            artist = html.unescape(
                metadata.get(
                    "Artist", {}
                ).get(
                    "value", "Auteur non indique"
                )
            )

            license_name = html.unescape(
                metadata.get(
                    "LicenseShortName", {}
                ).get(
                    "value", "Licence non precisee"
                )
            )

            source_page = (
                "https://commons.wikimedia.org/wiki/"
                + urllib.parse.quote(
                    page.get("title", "").replace(" ", "_")
                )
            )

            credits.append(
                f"Fichier : {page.get('title')}\n"
                f"Auteur : {artist}\n"
                f"Licence : {license_name}\n"
                f"Source : {source_page}\n"
                "----------------------------------\n"
            )

            print(
                f"Image telechargee : {image_path.name}"
            )

        if credits:

            with open(
                OUTPUT / "credits.txt",
                "w",
                encoding="utf-8"
            ) as file:

                file.write("\n".join(credits))

        if not image_paths:

            print(
                "Aucune image trouvee. "
                "Le fond de secours sera utilise."
            )

    except Exception as error:

        print(
            f"Erreur pendant la recherche des images : {error}"
        )

    return image_paths


# ==========================================
# FORMATAGE DU TEMPS
# ==========================================

def format_time(seconds):

    milliseconds = int(seconds * 1000)

    hours = milliseconds // 3600000
    minutes = (milliseconds % 3600000) // 60000
    secs = (milliseconds % 60000) // 1000
    ms = milliseconds % 1000

    return (
        f"{hours:02}:{minutes:02}:"
        f"{secs:02},{ms:03}"
    )


# ==========================================
# GENERATION DES SOUS-TITRES
# ==========================================

def generate_subtitles(sentences, duration):

    print("\n[4/5] Generation des sous-titres...")

    subtitle_path = OUTPUT / "subtitles.srt"

    total_words = sum(
        len(sentence.split())
        for sentence in sentences
    )

    if total_words == 0:
        raise ValueError(
            "Aucun mot disponible pour les sous-titres."
        )

    current_time = 0.0

    with open(
        subtitle_path,
        "w",
        encoding="utf-8"
    ) as file:

        for i, sentence in enumerate(sentences):

            sentence_words = len(sentence.split())

            segment_duration = (
                duration * sentence_words / total_words
            )

            start = current_time
            end = min(
                current_time + segment_duration,
                duration
            )

            file.write(f"{i + 1}\n")

            file.write(
                f"{format_time(start)} --> "
                f"{format_time(end)}\n"
            )

            file.write(f"{sentence}\n\n")

            current_time = end

    return subtitle_path


# ==========================================
# GENERATION VIDEO AVEC VISUELS
# ==========================================

def generate_video(
    audio_path,
    subtitle_path,
    image_paths
):

    print("\n[5/5] Generation de la video...")

    video_path = OUTPUT / "video.mp4"

    duration = get_audio_duration(audio_path)

    subtitle_filter = (
        f"subtitles={subtitle_path}:"
        "force_style='FontSize=22,"
        "Alignment=2,MarginV=100,"
        "Outline=2'"
    )

    if image_paths:

        concat_path = OUTPUT / "visuals.txt"

        segment_duration = (
            duration / len(image_paths)
        )

        with open(
            concat_path,
            "w",
            encoding="utf-8"
        ) as file:

            for image_path in image_paths:

                safe_path = str(
                    image_path.resolve()
                ).replace("'", "'\\''")

                file.write(
                    f"file '{safe_path}'\n"
                )

                file.write(
                    f"duration {segment_duration:.3f}\n"
                )

            last_image = str(
                image_paths[-1].resolve()
            ).replace("'", "'\\''")

            file.write(
                f"file '{last_image}'\n"
            )

        video_input = [
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_path)
        ]

        video_filter = (
            "scale=1080:1920:"
            "force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            + subtitle_filter
        )

    else:

        video_input = [
            "-f", "lavfi",
            "-i",
            "color=c=0x101828:s=1080x1920:r=30"
        ]

        video_filter = subtitle_filter

    command = [
        "ffmpeg",
        "-y",
        *video_input,
        "-i", str(audio_path),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-vf", video_filter,
        "-c:v", "libx264",
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-r", str(VIDEO_FPS),
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        str(video_path)
    ]

    subprocess.run(
        command,
        check=True
    )

    print(
        f"\nVideo disponible : {video_path}"
    )

    return video_path


# ==========================================
# PROGRAMME PRINCIPAL
# ==========================================

async def main():

    print("========================================")
    print("             AutoVideoAI")
    print("========================================")

    topic = input(
        "\nQuel sujet veux-tu traiter ? "
    ).strip()

    if not topic:

        print(
            "Erreur : le sujet est obligatoire."
        )

        return

    try:

        duration = int(
            input(
                "Duree souhaitee en secondes (ex: 45) : "
            )
        )

        if duration < 10 or duration > 180:

            print(
                "Choisis une duree entre 10 et 180 secondes."
            )

            return

        # 1. Generation du script
        script = generate_script(
            topic,
            duration
        )

        print(
            "\n========== SCRIPT GENERE ==========\n"
        )

        print(script)

        print(
            "\n===================================\n"
        )

        approval = input(
            "Valider ce script pour generer la video ? (o/n) : "
        ).strip().lower()

        if approval != "o":

            print(
                "Generation annulee."
            )

            return

        sentences = split_script(script)

        if not sentences:

            print(
                "Aucune phrase exploitable."
            )

            return

        # 2. Generation de la voix
        audio_path = await generate_voice(
            script
        )

        actual_duration = get_audio_duration(
            audio_path
        )

        # 3. Recherche des images
        image_paths = download_visuals(
            topic,
            max_images=6
        )

        # 4. Generation des sous-titres
        subtitle_path = generate_subtitles(
            sentences,
            actual_duration
        )

        # 5. Assemblage final
        video_path = generate_video(
            audio_path,
            subtitle_path,
            image_paths
        )

        print("\n========================================")
        print("       AutoVideoAI : TERMINE !")
        print("========================================")
        print(f"Video : {video_path}")
        print(f"Images : {len(image_paths)}")
        print(f"Audio : {audio_path}")

        if image_paths:
            print("Credits : output/credits.txt")

    except ValueError as error:

        print(
            f"\nErreur de valeur : {error}"
        )

    except Exception as error:

        print(
            f"\nUne erreur est survenue : {error}"
        )


# ==========================================
# POINT D'ENTREE
# ==========================================

if __name__ == "__main__":
    asyncio.run(main())
