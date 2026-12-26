"""
AutoVideoAI - Script Generator
Génération de narration française calibrée sur la durée.
Utilise uniquement Python et Ollama local.
"""

from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request

from config import OLLAMA_URL, OLLAMA_MODEL

DEFAULT_OLLAMA_URL = OLLAMA_URL
DEFAULT_MODEL = OLLAMA_MODEL


def count_words(text: str) -> int:
    """Compte les mots de narration."""
    return len(re.findall(r"\b[\wÀ-ÖØ-öø-ÿ'-]+\b", text, flags=re.UNICODE))


def _clean_narration(text: str) -> str:
    """Nettoie la réponse de Qwen."""
    text = re.sub(
        r"<think>.*?</think>",
        " ",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = text.replace("```", " ")

    cleaned_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if not line:
            continue

        if re.match(
            r"^(?:partie\s*\d+|sc[eè]ne\s*\d+|"
            r"(?:\d+[.)]\s*)?(?:accroche|introduction|contexte|"
            r"mont[ée]e|d[ée]veloppement|climax|payoff|conclusion)\s*:?)$",
            line,
            flags=re.IGNORECASE,
        ):
            continue

        line = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s*", "", line)
        line = re.sub(
            r"^(?:Narration|Voix off|Script)\s*:\s*",
            "",
            line,
            flags=re.I,
        )

        cleaned_lines.append(line)

    text = " ".join(cleaned_lines)
    text = re.sub(r"\s+", " ", text)

    return text.strip(" \t\n\"'`")


def _call_ollama(
    prompt: str,
    ollama_url: str,
    model: str,
    num_predict: int,
    timeout: int = 180,
    json_mode: bool = False,
) -> str:
    """Appelle le modèle Ollama local."""

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0.68,
            "top_p": 0.9,
            "repeat_penalty": 1.12,
            "num_predict": num_predict,
        },
    }

    if json_mode:
        payload["format"] = "json"
        payload["options"]["temperature"] = 0.3

    request = urllib.request.Request(
        ollama_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))

    except urllib.error.URLError as exc:
        raise RuntimeError(
            "Impossible de joindre Ollama. Vérifie qu'Ollama est démarré "
            "et que le modèle est disponible."
        ) from exc

    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(
            "Ollama a renvoyé une réponse illisible."
        ) from exc

    answer = result.get("response", "")

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Ollama n'a généré aucun texte.")

    return answer.strip()


def _segment_objectives(segment_count: int) -> list[str]:
    """Définit la progression narrative."""

    if segment_count == 2:
        return [
            "Accroche immédiate, présentation du sujet et mise en place du contexte.",
            "Développement, moment fort et conclusion mémorable.",
        ]

    if segment_count == 3:
        return [
            "Accroche immédiate et présentation du sujet.",
            "Développement avec des détails concrets et une montée progressive.",
            "Moment fort, conséquence et conclusion.",
        ]

    objectives = [
        "Accroche immédiate qui donne envie de regarder.",
        "Présentation du sujet, des personnages ou du lieu.",
        "Début de l'action et premier élément surprenant.",
        "Montée de la tension avec des détails concrets.",
        "Accélération de l'action.",
        "Moment le plus intense de l'histoire.",
        "Conséquences et résolution.",
        "Conclusion marquante.",
    ]

    return [
        objectives[min(i, len(objectives) - 1)]
        for i in range(segment_count)
    ]


def _style_instruction(style: str) -> str:
    styles = {
        "cinematic": (
            "Narration cinématique, immersive et émotionnelle. "
            "Utilise des images mentales fortes et un rythme maîtrisé."
        ),
        "cinematic storytelling": (
            "Narration cinématique, immersive et émotionnelle. "
            "Utilise des images mentales fortes et un rythme maîtrisé."
        ),
        "dynamic": (
            "Narration dynamique, phrases rythmées, énergie et tension. "
            "Évite les répétitions."
        ),
        "dynamic edit": (
            "Narration dynamique, phrases rythmées, énergie et tension. "
            "Évite les répétitions."
        ),
        "explainer": (
            "Narration explicative, claire et accessible. "
            "Progression logique et exemples concrets."
        ),
    }

    return styles.get(
        style.lower().strip(),
        f"Respecte ce style : {style}. Reste naturel.",
    )


def _generate_segment(
    topic: str,
    objective: str,
    target: int,
    index: int,
    total: int,
    previous_context: str,
    style_instruction: str,
    ollama_url: str,
    model: str,
    max_attempts: int,
) -> str:

    minimum = max(12, math.floor(target * 0.85))
    maximum = math.ceil(target * 1.15)

    best_candidate = ""
    best_distance = float("inf")

    for attempt in range(1, max_attempts + 1):

        correction = ""

        if best_candidate:
            current = count_words(best_candidate)

            if current < minimum:
                correction = (
                    f"La réponse précédente était trop courte : {current} mots. "
                    f"Développe avec des informations utiles."
                )
            else:
                correction = (
                    f"La réponse précédente était trop longue : {current} mots. "
                    f"Rends-la plus concise."
                )

        prompt = f"""
Tu es un scénariste professionnel de vidéos courtes en français.

SUJET : {topic}

STYLE :
{style_instruction}

PARTIE : {index}/{total}

OBJECTIF NARRATIF :
{objective}

LONGUEUR IMPÉRATIVE :
Écris entre {minimum} et {maximum} mots.
La cible idéale est {target} mots.

CONTINUITÉ :
{previous_context or "C'est le début de la vidéo."}

CORRECTION :
{correction or "Aucune correction précédente."}

RÈGLES :
- Écris uniquement la narration à prononcer.
- Aucun titre, numéro, liste ou commentaire.
- Utilise un français naturel et grammaticalement correct.
- Chaque phrase doit apporter une information ou faire avancer le récit.
- Évite les répétitions et les formulations artificielles.
- N'invente pas de faits précis présentés comme vérifiés.
- N'invente pas d'armes, d'objets ou de détails inutiles.
- Pour une fiction, respecte les éléments connus du sujet.
- Pour un scénario hypothétique, ne le présente pas comme un fait réel.
- Ne termine pas brutalement la partie.
- Respecte réellement le nombre de mots demandé.

Rédige maintenant cette partie.
""".strip()

        print(
            f"  Partie {index}/{total}, tentative "
            f"{attempt}/{max_attempts}..."
        )

        raw = _call_ollama(
            prompt,
            ollama_url,
            model,
            num_predict=max(220, target * 7),
        )

        candidate = _clean_narration(raw)
        words = count_words(candidate)

        print(f"    {words} mots générés (objectif : {target}).")

        distance = abs(target - words)

        if candidate and distance < best_distance:
            best_candidate = candidate
            best_distance = distance

        if minimum <= words <= maximum:
            return candidate

    if not best_candidate:
        raise RuntimeError(
            f"Impossible de générer la partie {index}."
        )

    print(
        f"  Meilleure tentative conservée pour la partie {index} : "
        f"{count_words(best_candidate)} mots."
    )

    return best_candidate


def _repair_final_script(
    topic: str,
    script: str,
    target_words: int,
    min_words: int,
    max_words: int,
    style_instruction: str,
    ollama_url: str,
    model: str,
    attempts: int,
) -> str:
    """Corrige la longueur du script complet sans remplissage artificiel."""

    best_script = script
    best_distance = abs(target_words - count_words(script))

    for attempt in range(1, attempts + 1):

        current_count = count_words(best_script)

        if min_words <= current_count <= max_words:
            return best_script

        if current_count < min_words:
            instruction = (
                f"Le texte contient {current_count} mots. "
                f"Développe légèrement les actions déjà présentes "
                f"pour atteindre au moins {min_words} mots, "
                f"sans ajouter de nouveaux événements."
            )
        else:
            instruction = (
                f"Le texte contient {current_count} mots. "
                f"Réduis-le impérativement à environ {target_words} mots "
                f"sans dépasser {max_words} mots. "
                f"Supprime les détails secondaires et les répétitions. "
                f"Conserve les actions indispensables et leur ordre."
            )

        prompt = f"""
Tu es un scénariste professionnel francophone.

SUJET : {topic}
STYLE : {style_instruction}

Voici une narration à corriger :
{best_script}

OBJECTIF :
Produis une narration d'environ {target_words} mots.

LIMITE STRICTE :
- Minimum : {min_words} mots.
- Maximum : {max_words} mots.
- Ne dépasse jamais le maximum.
- Compte les mots avant de répondre.
- Retourne uniquement la narration, sans commentaire.

CORRECTION :
{instruction}

CONSIGNES :
- Conserve le sujet et le sens du texte.
- Conserve la progression narrative.
- Ne crée pas de nouveaux faits non justifiés.
- Ne répète pas artificiellement les mêmes idées.
- Utilise un français naturel, fluide et oral.
- N'ajoute aucun titre, numéro ou commentaire.
- Retourne uniquement la narration complète.
""".strip()

        print(
            f"  Correction finale {attempt}/{attempts} "
            f"(actuellement {current_count} mots)..."
        )

        raw = _call_ollama(
            prompt,
            ollama_url,
            model,
            num_predict=max(300, target_words * 7),
        )

        candidate = _clean_narration(raw)
        words = count_words(candidate)

        print(f"    Nouvelle version : {words} mots.")

        if not candidate:
            continue

        distance = abs(target_words - words)

        if distance < best_distance:
            best_script = candidate
            best_distance = distance

        if min_words <= words <= max_words:
            return candidate

    return best_script



def _generate_story_outline(
    topic: str,
    duration: int,
    style_instruction: str,
    ollama_url: str,
    model: str,
    beat_count: int,
) -> list[str]:
    """Construit un plan narratif concret et exploitable."""

    best_beats = []

    for attempt in range(1, 4):

        correction = ""

        if best_beats:
            correction = (
                f"Le plan précédent contenait seulement "
                f"{len(best_beats)} événements. "
                f"Voici ce plan : {json.dumps(best_beats, ensure_ascii=False)}. "
                f"Complète et améliore-le pour obtenir exactement "
                f"{beat_count} événements distincts."
            )

        prompt = f"""
Tu es un scénariste de vidéos courtes.

SUJET : {topic}
DURÉE : {duration} secondes
STYLE : {style_instruction}

Construis exactement {beat_count} événements narratifs.

RÈGLES :
- Chaque événement doit être spécifique au sujet.
- Chaque événement doit apporter une information nouvelle.
- Respecte l'ordre logique ou chronologique.
- Pour un récit, prévois un début, une progression et une résolution.
- Pour un sujet explicatif, utilise une progression pédagogique.
- Ne répète pas la même action sous différentes formulations.
- Chaque événement doit pouvoir être illustré par une image ou une vidéo.
- N'invente pas de faits précis.
- Respecte le sujet original.
- L'action principale du sujet doit apparaître explicitement.
- Pour un récit, prévois une résolution logique.
- Utilise un environnement cohérent.
- Décris des actions visibles plutôt que des pensées abstraites.
- Évite les changements arbitraires de personnages et de décor.
- Conserve le même environnement entre les événements.
- Conserve les mêmes personnages et leurs caractéristiques.
- Établis implicitement une fiche de continuité : identité, apparence, vêtements,
  capacités, objets possédés, blessures, position et état de chaque personnage.
- Un personnage blessé conserve sa blessure jusqu'à ce qu'une guérison soit montrée.
- Un personnage mort ou éliminé ne réapparaît jamais sans explication narrative explicite.
- Un objet ne change pas de propriétaire et un personnage ne change pas de lieu
  sans transition ou action qui l'explique.
- Chaque événement doit respecter les conséquences des événements précédents.
- L'action principale demandée doit être clairement présente.
- Ne remplace pas une action par une simple observation.
- Évite les détails abstraits impossibles à illustrer.
- Chaque événement doit décrire une action visible.
- Ne change pas arbitrairement de lieu.

{correction}

Retourne uniquement un objet JSON avec une clé "beats".
La valeur de "beats" doit être une liste de {beat_count} chaînes.
Chaque chaîne décrit un événement concret.
""".strip()

        print(f"[STORY] Tentative {attempt}/3...")

        raw = _call_ollama(
            prompt,
            ollama_url,
            model,
            num_predict=900,
            json_mode=True,
        )

        try:
            data = json.loads(raw)

            if isinstance(data, dict):
                beats = data.get("beats", [])
            else:
                beats = data

            if not isinstance(beats, list):
                continue

            cleaned = []

            for item in beats:
                if not isinstance(item, str):
                    continue

                item = re.sub(r"\s+", " ", item).strip()

                if not item:
                    continue

                if item.casefold() in {
                    beat.casefold() for beat in cleaned
                }:
                    continue

                cleaned.append(item)

            if len(cleaned) > len(best_beats):
                best_beats = cleaned

            if len(cleaned) >= beat_count:
                return cleaned[:beat_count]

        except (json.JSONDecodeError, TypeError):
            continue

    if best_beats:
        print(
            f"[STORY] Plan partiel conservé : "
            f"{len(best_beats)}/{beat_count}."
        )
        return best_beats

    raise ValueError("Aucun événement narratif exploitable.")


def _has_repeated_sentences(script: str) -> bool:
    """Détecte les phrases presque identiques."""

    sentences = [
        sentence.strip().casefold()
        for sentence in re.split(r"(?<=[.!?])\s+", script)
        if sentence.strip()
    ]

    ignored = {
        "dans", "avec", "pour", "mais", "alors", "comme",
        "elle", "elles", "leur", "leurs", "dans", "sous",
        "est", "sont", "une", "des", "les", "qui", "que",
        "son", "ses", "sur", "aux", "par", "plus",
    }

    token_sets = []

    for sentence in sentences:
        words = {
            word for word in re.findall(r"\w+", sentence)
            if len(word) >= 3 and word not in ignored
        }

        if len(words) >= 4:
            token_sets.append(words)

    for index, first in enumerate(token_sets):
        for second in token_sets[index + 1:]:
            intersection = len(first & second)
            union = len(first | second)

            if union and intersection / union >= 0.68:
                return True

    return False



def _check_narration(
    topic: str,
    script: str,
    min_words: int,
    max_words: int,
) -> list[str]:
    """Contrôles locaux simples, sans appel à un modèle."""

    issues = []
    words = count_words(script)
    text = script.casefold()
    subject = topic.casefold()

    # 1. Longueur
    if words < min_words:
        issues.append(
            f"Texte trop court : {words} mots, minimum {min_words}."
        )

    if words > max_words:
        issues.append(
            f"Texte trop long : {words} mots, maximum {max_words}."
        )

    # 2. Répétitions
    if _has_repeated_sentences(script):
        issues.append("Des phrases se répètent.")

    # 3. Formulations problématiques déjà observées
    awkward = [
        "rapidité effrayée",
        "poursuit la trace",
        "dans son espace de chasse",
        "leurs courses de plus en plus",
        "ses yeux étincelants de rage",
    ]

    for expression in awkward:
        if expression in text:
            issues.append(
                f"Reformule cette expression maladroite : "
                f"« {expression} »."
            )

    # 4. Contrôle spécifique aux sujets de poursuite
    chase_pattern = r"\b(poursui\w*|pourchass\w*|chass\w*)"

    if re.search(chase_pattern, subject):
        if not re.search(chase_pattern, text):
            issues.append(
                "L'action principale est absente : "
                "décris explicitement la poursuite."
            )

        if "poursuit la trace" in text:
            issues.append(
                "Décris une poursuite directe, pas seulement "
                "le suivi d'une trace."
            )

    return issues


def _generate_complete_narration(
    topic: str,
    duration: int,
    beats: list[str],
    target_words: int,
    min_words: int,
    max_words: int,
    style_instruction: str,
    ollama_url: str,
    model: str,
    attempts: int = 4,
) -> str:
    """Génère et contrôle la narration avant validation."""

    beat_text = "\n".join(
        f"{index + 1}. {beat}"
        for index, beat in enumerate(beats)
    )

    best_candidate = ""
    best_score = float("inf")
    previous_issues = []

    for attempt in range(1, attempts + 1):

        correction = "Aucune correction précédente."

        if best_candidate:
            correction = "\n".join(
                f"- {issue}" for issue in previous_issues
            )

            if not correction:
                correction = "Améliore la fluidité du texte."

        prompt = f"""
Tu écris une narration française pour une vidéo courte.

SUJET : {topic}
DURÉE : {duration} secondes
STYLE : {style_instruction}

PLAN NARRATIF :
{beat_text}

LONGUEUR :
Entre {min_words} et {max_words} mots.
Objectif : {target_words} mots.

RÈGLES :
- Utilise un français naturel et grammaticalement correct.
- Privilégie le présent de narration.
- Décris clairement l'action principale du sujet.
- Conserve exactement les mêmes personnages, leur apparence et leurs capacités.
- Maintiens la continuité de leurs positions, vêtements, blessures et objets.
- Respecte les conséquences : ne fais pas réapparaître un personnage mort,
  éliminé ou absent sans explication.
- Ne change pas arbitrairement de lieu ou de moment ; ajoute une transition si nécessaire.
- Utilise des actions concrètes et visibles.
- Évite les formulations artificielles.
- Termine par une conséquence logique.
- Retourne uniquement la narration.

PROBLÈMES À CORRIGER :
{correction}

VERSION PRÉCÉDENTE :
{best_candidate or "Aucune."}

Écris la narration complète.
""".strip()

        print(
            f"  Narration complète, tentative "
            f"{attempt}/{attempts}..."
        )

        raw = _call_ollama(
            prompt,
            ollama_url,
            model,
            num_predict=max(350, target_words * 8),
        )

        candidate = _clean_narration(raw)

        if not candidate:
            continue

        words = count_words(candidate)

        issues = _check_narration(
            topic,
            candidate,
            min_words,
            max_words,
        )

        print(f"    {words} mots")

        if issues:
            print("    [QUALITÉ] Problèmes détectés :")

            for issue in issues:
                print(f"      - {issue}")

        else:
            print("    [QUALITÉ] Contrôles locaux OK.")
            return candidate

        score = abs(target_words - words)
        score += len(issues) * target_words

        if score < best_score:
            best_candidate = candidate
            best_score = score
            previous_issues = issues

    if not best_candidate:
        raise RuntimeError("Impossible de générer la narration.")

    length_only = (
        bool(previous_issues)
        and all(
            issue.startswith(("Texte trop long :", "Texte trop court :"))
            for issue in previous_issues
        )
    )

    if length_only:
        print(
            "[QUALITÉ] Brouillon transmis au correcteur final "
            "pour ajustement de longueur."
        )
        return best_candidate

    details = "\n".join(
        f"- {issue}" for issue in previous_issues
    )

    raise RuntimeError(
        "[QUALITÉ] Aucune narration n'a satisfait les contrôles "
        f"après {attempts} tentatives.\n{details}"
    )


def generate_script(
    topic: str,
    duration: int,
    style: str = "cinematic",
    ollama_url: str = DEFAULT_OLLAMA_URL,
    model: str = DEFAULT_MODEL,
    min_ratio: float = 0.85,
    max_attempts: int = 5,
) -> str:
    """
    Génère une narration chronologique à partir d'un plan narratif.
    Vérifie la longueur et les répétitions avant validation.
    """

    topic = (topic or "").strip()

    if not topic:
        raise ValueError("Le sujet ne peut pas être vide.")

    if duration <= 0:
        raise ValueError("La durée doit être supérieure à zéro.")

    target_words = max(25, round(duration * 2.0))

    min_words = math.floor(target_words * min_ratio)
    max_words = math.ceil(target_words * 1.15)

    # Respecte le nombre de scènes explicitement demandé.
    scene_match = re.search(
        r"\b(\d{1,2})\s+(?:sc[eè]nes?|s[eé]quences?)\b",
        topic.casefold(),
    )

    if scene_match:
        beat_count = max(3, min(12, int(scene_match.group(1))))
    else:
        beat_count = max(3, min(6, math.ceil(duration / 8)))

    style_instruction = _style_instruction(style)

    print(
        f"Objectif : {target_words} mots "
        f"(plage : {min_words}-{max_words})."
    )

    # 1. Construction du plan narratif.
    print("\n[STORY] Construction du plan narratif...")

    try:
        beats = _generate_story_outline(
            topic=topic,
            duration=duration,
            style_instruction=style_instruction,
            ollama_url=ollama_url,
            model=model,
            beat_count=beat_count,
        )

    except Exception as error:
        print(
            f"[STORY] Planification indisponible : "
            f"{type(error).__name__}: {error}"
        )

        print("[STORY] Utilisation d'un plan de secours.")

        beats = [
            f"Pour le sujet « {topic} », {objective}"
            for objective in _segment_objectives(beat_count)
        ]

    for index, beat in enumerate(beats, start=1):
        print(f"  Événement {index} : {beat}")

    # 2. Rédaction complète à partir du plan.
    print("\n[SCRIPT] Rédaction de la narration...")

    script = _generate_complete_narration(
        topic=topic,
        duration=duration,
        beats=beats,
        target_words=target_words,
        min_words=min_words,
        max_words=max_words,
        style_instruction=style_instruction,
        ollama_url=ollama_url,
        model=model,
        attempts=max(1, min(max_attempts, 5)),
    )

    # 3. Correction de longueur si nécessaire.
    initial_count = count_words(script)

    if not min_words <= initial_count <= max_words:
        print(
            "\n[SCRIPT] Longueur hors limites : "
            "correction finale..."
        )

        script = _repair_final_script(
            topic=topic,
            script=script,
            target_words=target_words,
            min_words=min_words,
            max_words=max_words,
            style_instruction=style_instruction,
            ollama_url=ollama_url,
            model=model,
            attempts=4,
        )

    script = re.sub(r"\s+", " ", script).strip()
    final_count = count_words(script)

    print(
        f"\nScript final : {final_count} mots "
        f"(objectif : {target_words}, "
        f"plage : {min_words}-{max_words})."
    )

    if not min_words <= final_count <= max_words:
        raise RuntimeError(
            f"Script refusé : {final_count} mots générés "
            f"(plage autorisée : {min_words}-{max_words})."
        )

    if _has_repeated_sentences(script):
        print(
            "[SCRIPT] Attention : certaines phrases restent "
            "potentiellement répétitives."
        )
    else:
        print("[SCRIPT] Contrôle des répétitions : OK.")


    final_issues = _check_narration(
        topic,
        script,
        min_words,
        max_words,
    )

    if final_issues:
        details = "\n".join(
            f"- {issue}" for issue in final_issues
        )

        raise RuntimeError(
            "[SCRIPT] Narration finale refusée :\n" + details
        )

    return script


# ==========================================================
# NOUVEAU MOTEUR : GENERATION DE SCENARIOS STRUCTURES
# ==========================================================

def generate_story(
    topic: str,
    duration: int,
    style: str = "cinematic",
    ollama_url: str = DEFAULT_OLLAMA_URL,
    model: str = DEFAULT_MODEL,
) -> dict:
    """
    Génère une histoire structurée, indépendante de la narration.
    Les dialogues, actions, personnages et indications techniques
    restent séparés pour faciliter l'animation et le montage.
    """

    topic = (topic or "").strip()

    if not topic:
        raise ValueError("Le sujet ne peut pas être vide.")

    if duration <= 0:
        raise ValueError("La durée doit être supérieure à zéro.")

    # Respecte un nombre de scènes explicitement demandé.
    scene_match = re.search(
        r"\b(\d{1,2})\s+(?:sc[eè]nes?|s[eé]quences?)\b",
        topic.casefold(),
    )

    if scene_match:
        scene_count = max(2, min(60, int(scene_match.group(1))))
    else:
        scene_count = max(3, min(60, math.ceil(duration / 10)))

    style_instruction = _style_instruction(style)

    print(
        f"\n[STORY ENGINE] Génération de {scene_count} scènes "
        f"pour {duration} secondes..."
    )

    prompt = f"""
Tu es un scénariste, réalisateur et directeur d'animation professionnel.

MISSION :
Créer un scénario complet et cohérent destiné à être transformé
en vidéo animée.

SUJET ET CONSIGNES DE L'UTILISATEUR :
{topic}

DUREE TOTALE :
{duration} secondes.

NOMBRE EXACT DE SCENES :
{scene_count}.

STYLE :
{style_instruction}

REGLES FONDAMENTALES :

1. Raconte une véritable histoire avec un début, une progression,
   des événements, des conséquences et une conclusion adaptée.
2. Ne cherche jamais à atteindre un nombre de mots.
3. Chaque scène doit décrire une action concrète et réalisable.
4. Les dialogues doivent être séparés des descriptions visuelles.
5. Ne transforme jamais une description d'action en dialogue.
6. Chaque personnage conserve son apparence, ses vêtements,
   ses capacités et ses caractéristiques.
7. Les blessures, objets, positions et événements importants
   persistent d'une scène à l'autre jusqu'à un changement expliqué.
8. Un personnage éliminé ne peut pas réapparaître sans explication.
9. Les actions doivent respecter les conséquences des scènes précédentes.
10. Les dialogues doivent être naturels, distincts et adaptés
    à la personnalité des personnages.
11. La durée des scènes doit correspondre à leur complexité.
12. La somme des durées doit correspondre à la durée totale.
13. N'ajoute pas de personnages importants sans nécessité narrative.
14. Ne remplace pas une action demandée par une action différente.
15. Respecte toutes les consignes spécifiques de l'utilisateur.

FORMAT JSON OBLIGATOIRE :

{{
  "title": "Titre de l'histoire",
  "genre": "Genre",
  "visual_style": "Description du style visuel général",
  "story_summary": "Résumé de l'histoire",
  "character_profiles": [
    {{
      "name": "Nom du personnage",
      "appearance": "Apparence physique détaillée",
      "clothing": "Vêtements précis",
      "personality": "Personnalité",
      "abilities": "Capacités ou compétences",
      "voice": "Caractéristiques de la voix"
    }}
  ],
  "scenes": [
    {{
      "scene_id": 1,
      "duration_seconds": 8,
      "location": "Lieu précis",
      "characters": ["Nom du personnage"],
      "action": "Description détaillée de ce qui se passe visuellement",
      "dialogue": [
        {{
          "character": "Nom du personnage",
          "line": "Texte réellement prononcé",
          "delivery": "Intention et émotion de la voix"
        }}
      ],
      "camera": "Cadrage, mouvement et angle de caméra",
      "sound": {{
        "ambience": "Ambiance sonore",
        "effects": ["Effet sonore"],
        "music": "Indication musicale"
      }},
      "continuity": "État des personnages, objets et événements à conserver"
    }}
  ]
}}

CONTRAINTES DE SORTIE :

- Retourne exactement {scene_count} scènes.
- Respecte l'ordre chronologique.
- Utilise des durées positives.
- Les dialogues doivent être des listes d'objets.
- Si personne ne parle, retourne une liste dialogue vide.
- Si aucun effet sonore n'est nécessaire, retourne une liste vide.
- Les descriptions d'action ne doivent jamais être prononcées.
- N'ajoute aucun commentaire en dehors du JSON.
"""

    raw = _call_ollama(
        prompt=prompt,
        ollama_url=ollama_url,
        model=model,
        num_predict=min(8000, max(4000, scene_count * 650)),
        timeout=600,
        json_mode=True,
    )

    try:
        story = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")

        if start < 0 or end <= start:
            raise RuntimeError(
                "Le moteur n'a pas retourné un scénario JSON valide."
            )

        story = json.loads(raw[start:end + 1])

    if not isinstance(story, dict):
        raise ValueError("Le scénario retourné n'est pas un objet JSON.")

    scenes = story.get("scenes")

    if not isinstance(scenes, list):
        raise ValueError("Le scénario ne contient pas de liste de scènes.")

    if len(scenes) != scene_count:
        raise ValueError(
            f"Nombre de scènes incorrect : {len(scenes)} "
            f"au lieu de {scene_count}."
        )

    profiles = story.get("character_profiles", [])

    if not isinstance(profiles, list):
        profiles = []

    normalized_scenes = []

    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ValueError(f"La scène {index} est invalide.")

        action = str(scene.get("action", "")).strip()
        location = str(scene.get("location", "")).strip()

        if not action or not location:
            raise ValueError(
                f"La scène {index} doit avoir une action et un lieu."
            )

        characters = scene.get("characters", [])
        dialogue = scene.get("dialogue", [])
        sound = scene.get("sound", {})

        if not isinstance(characters, list):
            characters = []

        if not isinstance(dialogue, list):
            dialogue = []

        if not isinstance(sound, dict):
            sound = {}

        clean_dialogue = []

        for line in dialogue:
            if not isinstance(line, dict):
                continue

            character = str(line.get("character", "")).strip()
            spoken_text = str(line.get("line", "")).strip()

            if character and spoken_text:
                clean_dialogue.append({
                    "character": character,
                    "line": spoken_text,
                    "delivery": str(
                        line.get("delivery", "Natural")
                    ).strip(),
                })

        effects = sound.get("effects", [])

        if not isinstance(effects, list):
            effects = []

        try:
            scene_duration = float(
                scene.get("duration_seconds", 0)
            )
        except (TypeError, ValueError):
            scene_duration = 0

        if scene_duration <= 0:
            scene_duration = duration / scene_count

        normalized_scenes.append({
            "scene_id": index,
            "duration_seconds": scene_duration,
            "location": location,
            "characters": [
                str(name).strip()
                for name in characters
                if str(name).strip()
            ],
            "action": action,
            "dialogue": clean_dialogue,
            "camera": str(scene.get("camera", "")).strip(),
            "sound": {
                "ambience": str(sound.get("ambience", "")).strip(),
                "effects": [
                    str(effect).strip()
                    for effect in effects
                    if str(effect).strip()
                ],
                "music": str(sound.get("music", "")).strip(),
            },
            "continuity": str(
                scene.get("continuity", "")
            ).strip(),
        })

    # Ajuste les durées proportionnellement pour obtenir
    # exactement la durée demandée.
    total_scene_duration = sum(
        scene["duration_seconds"]
        for scene in normalized_scenes
    )

    if total_scene_duration <= 0:
        raise ValueError("Durée totale des scènes invalide.")

    for scene in normalized_scenes:
        scene["duration_seconds"] = round(
            scene["duration_seconds"] * duration / total_scene_duration,
            2,
        )

    # Corrige le léger écart éventuel dû aux arrondis.
    difference = round(
        duration - sum(
            scene["duration_seconds"]
            for scene in normalized_scenes
        ),
        2,
    )

    normalized_scenes[-1]["duration_seconds"] = round(
        normalized_scenes[-1]["duration_seconds"] + difference,
        2,
    )

    story["character_profiles"] = profiles
    story["scenes"] = normalized_scenes
    story["duration_seconds"] = duration

    print(
        f"[STORY ENGINE] Scénario validé : "
        f"{len(normalized_scenes)} scènes."
    )

    print(
        f"[STORY ENGINE] Personnages : {len(profiles)}."
    )

    print(
        "[STORY ENGINE] Durée totale : "
        f"{sum(s['duration_seconds'] for s in normalized_scenes):.2f}s"
    )

    return story
