"""Téléchargement et validation des médias sélectionnés pour chaque scène."""

from __future__ import annotations

import json
import re
import urllib.request
import urllib.parse
from pathlib import Path


MAX_IMAGE_SIZE = 18 * 1024 * 1024
MAX_VIDEO_SIZE = 80 * 1024 * 1024

USER_AGENT = "AutoVideoAI/3.0 (local video creator)"

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v", ".ogv"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _safe_name(value: object) -> str:
    name = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(value))
    return name.strip("_") or "scene"


def _detect_extension(data: bytes, media_type: str, url: str, content_type: str) -> str | None:
    """Détecte le vrai format du fichier, sans faire confiance à l'URL seule."""

    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"

    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"

    if data[:4] == b"\x1aE\xdf\xa3":
        return ".webm"

    if data[:4] == b"OggS" and media_type == "video":
        return ".ogv"

    # MP4 et MOV utilisent une boîte ftyp dans leur en-tête.
    if len(data) >= 12 and data[4:8] == b"ftyp":
        suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
        return suffix if suffix in {".mp4", ".mov", ".m4v"} else ".mp4"

    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    content_type = content_type.lower().split(";")[0].strip()

    if media_type == "video":
        if suffix in VIDEO_EXTENSIONS:
            return suffix
        if content_type == "video/webm":
            return ".webm"
        if content_type in {"video/mp4", "application/mp4"}:
            return ".mp4"
    else:
        if suffix in IMAGE_EXTENSIONS:
            return suffix
        if content_type == "image/jpeg":
            return ".jpg"
        if content_type == "image/png":
            return ".png"
        if content_type == "image/webp":
            return ".webp"

    return None


def _download_candidate(candidate: dict, destination: Path, scene_id: object) -> Path:
    url = str(candidate.get("url") or "").strip()
    media_type = str(candidate.get("media_type") or "image").lower()

    if not url.startswith(("https://", "http://")):
        raise ValueError("URL du média invalide.")

    if media_type not in {"image", "video"}:
        raise ValueError(f"Type de média non pris en charge : {media_type}")

    max_size = MAX_VIDEO_SIZE if media_type == "video" else MAX_IMAGE_SIZE

    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT},
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        content_type = response.headers.get("Content-Type", "")
        data = response.read(max_size + 1)

    if not data:
        raise ValueError("Fichier téléchargé vide.")

    if len(data) > max_size:
        raise ValueError(
            f"Fichier trop volumineux (limite : {max_size // (1024 * 1024)} Mo)."
        )

    extension = _detect_extension(data, media_type, url, content_type)

    if extension is None:
        raise ValueError(
            f"Format de fichier non reconnu (Content-Type : {content_type or 'inconnu'})."
        )

    if media_type == "video" and extension not in VIDEO_EXTENSIONS:
        raise ValueError("Le résultat annoncé comme vidéo n'est pas une vidéo reconnue.")

    if media_type == "image" and extension not in IMAGE_EXTENSIONS:
        raise ValueError("Le résultat annoncé comme image n'est pas une image reconnue.")

    filename = f"scene_{_safe_name(scene_id)}{extension}"
    path = destination / filename
    path.write_bytes(data)

    return path


def download_matched_scenes(scenes: list[dict], output_dir: str | Path = "output/matched_media") -> list[Path]:
    """
    Télécharge le média retenu pour chaque scène.
    En cas d'échec, essaie les alternatives classées par visual_matcher.
    Ajoute le chemin local dans selected_media['path'].
    """

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)

    downloaded_paths = []
    manifest = []
    credits = []

    for scene in scenes:
        scene_id = scene.get("scene_id", len(downloaded_paths) + 1)
        selected = scene.get("selected_media")
        alternatives = scene.get("media_alternatives") or []

        candidates = []
        if isinstance(selected, dict):
            candidates.append(selected)

        candidates.extend(
            item for item in alternatives
            if isinstance(item, dict)
        )

        # Évite de télécharger deux fois la même URL pour une scène.
        unique_candidates = []
        seen_urls = set()

        for candidate in candidates:
            url = str(candidate.get("url") or "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique_candidates.append(candidate)

        downloaded = None
        chosen_candidate = None
        errors = []

        for index, candidate in enumerate(unique_candidates, start=1):
            try:
                downloaded = _download_candidate(
                    candidate,
                    destination,
                    scene_id,
                )
                chosen_candidate = candidate
                if index > 1:
                    print(
                        f"[DOWNLOAD] Scène {scene_id} : "
                        f"alternative {index} utilisée."
                    )
                break
            except Exception as error:
                errors.append(str(error))
                print(
                    f"[DOWNLOAD] Scène {scene_id}, candidat {index} ignoré : "
                    f"{error}"
                )

        if downloaded is None:
            details = "; ".join(errors[-3:]) or "aucun candidat disponible"
            raise RuntimeError(
                f"Impossible de télécharger un média pour la scène "
                f"{scene_id}. Détails : {details}"
            )

        # Le video_editor sait lire ce chemin dans selected_media.
        chosen_candidate["path"] = str(downloaded)
        scene["selected_media"] = chosen_candidate
        scene["media_path"] = str(downloaded)
        scene["match_status"] = "downloaded"

        downloaded_paths.append(downloaded)

        manifest.append({
            "scene_id": scene_id,
            "file": str(downloaded),
            "media_type": chosen_candidate.get("media_type"),
            "source": chosen_candidate.get("source"),
            "title": chosen_candidate.get("title"),
            "score": chosen_candidate.get("score"),
            "url": chosen_candidate.get("url"),
            "creator": chosen_candidate.get("creator"),
            "license": chosen_candidate.get("license"),
            "license_url": chosen_candidate.get("license_url"),
            "source_page": chosen_candidate.get("foreign_landing_url"),
        })

        credits.append(
            f"Scène : {scene_id}\n"
            f"Titre : {chosen_candidate.get('title') or 'Non indiqué'}\n"
            f"Auteur : {chosen_candidate.get('creator') or 'Non indiqué'}\n"
            f"Source : {chosen_candidate.get('source') or 'Non indiquée'}\n"
            f"Licence : {chosen_candidate.get('license') or 'À vérifier'}\n"
            f"Lien licence : {chosen_candidate.get('license_url') or 'Non indiqué'}\n"
            f"Page source : {chosen_candidate.get('foreign_landing_url') or 'Non indiquée'}\n"
            f"URL média : {chosen_candidate.get('url') or ''}\n"
            f"Fichier : {downloaded}\n"
            "----------------------------------------"
        )

        print(
            f"[DOWNLOAD] Scène {scene_id} : {downloaded.name} "
            f"({chosen_candidate.get('media_type')}, "
            f"score {chosen_candidate.get('score', '?')})"
        )

    (destination / "media_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    (destination / "credits.txt").write_text(
        "\n\n".join(credits),
        encoding="utf-8",
    )

    return downloaded_paths
