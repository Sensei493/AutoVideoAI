"""Client local de communication avec le serveur ComfyUI."""

import json
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

COMFYUI_URL = "http://127.0.0.1:8188"
CLIENT_ID = str(uuid.uuid4())


def _request(endpoint, data=None):
    url = f"{COMFYUI_URL}{endpoint}"
    headers = {}

    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    else:
        body = None

    request = Request(url, data=body, headers=headers)

    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def is_available():
    try:
        _request("/system_stats")
        return True
    except (URLError, HTTPError, TimeoutError, OSError):
        return False


def queue_prompt(workflow):
    """Envoie un workflow ComfyUI et retourne son identifiant."""
    if not isinstance(workflow, dict):
        raise TypeError("Le workflow doit être un dictionnaire JSON.")

    result = _request(
        "/prompt",
        {
            "prompt": workflow,
            "client_id": CLIENT_ID,
        },
    )

    if "prompt_id" not in result:
        raise RuntimeError(f"ComfyUI n'a pas accepté le workflow : {result}")

    return result["prompt_id"]


def wait_for_completion(prompt_id, timeout=600, poll_interval=2):
    """Attend la fin du traitement ComfyUI."""
    start = time.time()

    while time.time() - start < timeout:
        history = _request(f"/history/{prompt_id}")

        if prompt_id in history:
            result = history[prompt_id]

            status = result.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(
                    f"Erreur ComfyUI : {status.get('messages', status)}"
                )

            if status.get("completed"):
                return result

        time.sleep(poll_interval)

    raise TimeoutError(f"ComfyUI n'a pas terminé dans les {timeout}s.")


def get_image(filename, subfolder="", folder_type="output"):
    """Télécharge une image produite par ComfyUI."""
    from urllib.parse import urlencode

    params = urlencode({
        "filename": filename,
        "subfolder": subfolder,
        "type": folder_type,
    })

    request = Request(f"{COMFYUI_URL}/view?{params}")

    with urlopen(request, timeout=60) as response:
        return response.read()


def save_output_image(image_info, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    image_data = get_image(
        image_info["filename"],
        image_info.get("subfolder", ""),
        image_info.get("type", "output"),
    )

    destination.write_bytes(image_data)
    return destination


def generate(workflow, timeout=600):
    """Envoie un workflow et attend sa génération."""
    prompt_id = queue_prompt(workflow)
    return wait_for_completion(prompt_id, timeout=timeout)


if __name__ == "__main__":
    if is_available():
        print("[COMFYUI] Serveur connecté :", COMFYUI_URL)
    else:
        print("[COMFYUI] Serveur indisponible :", COMFYUI_URL)
        print("[COMFYUI] Lance ComfyUI avant de continuer.")


def build_anime_workflow(
    prompt,
    negative_prompt="low quality, blurry, distorted face, bad anatomy, extra fingers",
    width=512,
    height=512,
    steps=20,
    cfg=7.0,
    seed=None,
):
    """Construit un workflow API ComfyUI pour générer une image anime."""
    import random

    if seed is None:
        seed = random.randint(1, 2**32 - 1)

    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {
                "ckpt_name": "Anything-v5.0-PRT.safetensors"
            }
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "text": prompt,
                "clip": ["1", 1]
            }
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "text": negative_prompt,
                "clip": ["1", 1]
            }
        },
        "4": {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": width,
                "height": height,
                "batch_size": 1
            }
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0]
            }
        },
        "6": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["5", 0],
                "vae": ["1", 2]
            }
        },
        "7": {
            "class_type": "SaveImage",
            "inputs": {
                "filename_prefix": "AutoVideoAI/scene",
                "images": ["6", 0]
            }
        }
    }


def generate_scene_image(
    prompt,
    output_path,
    negative_prompt=None,
    width=512,
    height=512,
    steps=20,
    cfg=7.0,
    seed=None,
    timeout=600,
):
    """Génère une image de scène et la copie dans le dossier demandé."""
    workflow = build_anime_workflow(
        prompt=prompt,
        negative_prompt=negative_prompt or (
            "low quality, blurry, distorted face, bad anatomy, "
            "extra fingers, duplicate characters, text, watermark"
        ),
        width=width,
        height=height,
        steps=steps,
        cfg=cfg,
        seed=seed,
    )

    print("[COMFYUI] Envoi du workflow...")
    result = generate(workflow, timeout=timeout)

    for node_output in result.get("outputs", {}).values():
        for image_info in node_output.get("images", []):
            saved_path = save_output_image(image_info, output_path)
            print(f"[COMFYUI] Image récupérée : {saved_path}")
            return str(saved_path)

    raise RuntimeError(
        "ComfyUI a terminé, mais aucune image n'a été retournée."
    )
