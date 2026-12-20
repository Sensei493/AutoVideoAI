# AutoVideoAI — État et plan de production

## Objectif
Studio local de films d'animation principalement anime, sketchs et parodies humoristiques (faits réels ou fiction), avec personnages récurrents, dialogues, images et animation. Viser une qualité visuelle inspirée des outils modernes, sans promettre une équivalence à Higgsfield ou Nano Banana. Documentaires et assistant de programmation hors périmètre pour le moment. Pas d'API payante obligatoire.

## Machine
Dell Precision 3510, i7-7920HQ (4 cœurs/8 threads), 14 GiB RAM utilisable, Quadro M2200 4 GiB VRAM, pilote 580.178.04. Dernier relevé : 48 Go libres sur / ; l'utilisateur prévoit de libérer de l'espace. Les performances restent à mesurer. Ne pas faire tourner tous les modèles simultanément.

## Projet existant
~/Documents/AutoVideoAI ; Python .venv, Ollama qwen2.5:3b, FFmpeg, Edge TTS. Pipeline : script_generator.py -> content_analyzer.py -> scene_planner.py -> visual_matcher.py -> media_downloader.py -> audio_director.py -> voix, sous-titres -> video_editor.py. main.py orchestre. Sources médias existantes : Pixabay, Wikimedia Commons, Internet Archive, Pexels optionnel. Conserver licences et attributions. MIN_MATCH_SCORE = 40.0 à préserver.
Dernier problème connu : timeout Qwen dans scene_planner.py, fallback générique 'nature wildlife documentary' ; recherche hors sujet et erreurs 429 Commons. Inspecter avant correction. État exact du dépôt et du précédent PROJECT_STATE.md à vérifier localement.

## Sélection proposée — pas encore installée ni testée
Tailles des fichiers seuls, hors dépendances, caches et mémoire vive. Vérifier licences et variantes avant téléchargement.
- Qwen 3.5 9B via Ollama : 6,6–7,6 Go selon variante ; scénario, dialogues, storyboard et prompts. Ne génère pas d'images. https://ollama.com/library/qwen3.5
- Anything V5 pruned : 2,13 Go ; images anime SD 1.5. https://huggingface.co/Yntec/AnythingV5
- DreamShaper 8 pruned : 2,13 Go ; cartoon et styles variés SD 1.5. https://huggingface.co/Lykon/DreamShaper/blob/main/DreamShaper_8_pruned.safetensors
- Animagine XL 4.0 : 6,94 Go ; anime SDXL, option expérimentale plus lourde, pas nécessaire au départ. https://huggingface.co/cagliostrolab/animagine-xl-4.0
- AnimateDiff v1-5-2 : adaptateur de mouvement ~1,82 Go en plus du modèle SD 1.5 ; animation courte, pas une garantie de mouvement cohérent. https://huggingface.co/guoyww/animatediff-motion-adapter-v1-5-2
- IP-Adapter : références de personnages ; choisir version compatible SD 1.5 ou SDXL, poids à vérifier. Ne garantit pas l'identité.
- Wan 2.1 T2V 1.3B : expérimental, besoin officiel annoncé 8,19 Go VRAM dans certaines conditions ; ne pas retenir pour le premier essai sur 4 Go. https://blog.comfy.org/p/wan21-video-model-native-support
- Kokoro 82M : voix locales ; ONNX ~325 Mo en FP32, ~92 Mo en int8, plus voix et dépendances. Vérifier disponibilité et qualité des voix françaises. https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX
- Rhubarb Lip Sync : synchronisation labiale simplifiée, pas de génération de visage ; poids du programme et dépendances à vérifier. https://github.com/DanielSWolf/rhubarb-lip-sync
- Real-ESRGAN anime 6B : amélioration de résolution, optionnel ; poids à vérifier. https://github.com/xinntao/Real-ESRGAN
- RIFE : interpolation d'images, optionnel ; version et poids à vérifier.
- ComfyUI : interface/API de génération, pas un modèle ; dépendances et caches en plus. https://github.com/comfyanonymous/ComfyUI
- FFmpeg : montage et export ; déjà utilisé dans le projet, pas un modèle IA.

## Architecture prévue
Qwen écrit scénario, fiches personnages, dialogues et plans ; décharger Ollama. ComfyUI génère références et images ; AnimateDiff anime de courtes séquences ; moteur vocal génère dialogues ; synchronisation labiale si possible ; FFmpeg assemble, ajoute son, transitions et sous-titres. Interpolation et upscale facultatifs. Exécuter séquentiellement, décharger modèles ou arrêter processus entre étapes, mesurer RAM/VRAM et garder les fichiers intermédiaires. Éviter de charger simultanément les gros modèles. 4 Go VRAM : petits formats, offload si nécessaire, lenteur et échecs possibles. Pas de promesse de qualité équivalente aux services commerciaux. Vérifier les licences, y compris usage commercial et droits des voix et médias.

## Prochaines étapes
1. Vérifier espace libre et état git ; sauvegarder avant modifications.
2. Installer et tester Qwen 3.5 9B seul ; garder qwen2.5:3b.
3. Installer ComfyUI dans un environnement séparé, vérifier compatibilité CUDA/PyTorch avec M2200.
4. Tester Anything V5 puis DreamShaper 8, un seul à la fois.
5. Tester AnimateDiff à faible résolution et peu d'images ; mesurer mémoire et temps.
6. Ajouter voix, synchronisation, puis montage FFmpeg.
7. Intégrer progressivement à AutoVideoAI, avec gestion séquentielle et reprise sur erreur.
8. Envisager SDXL, upscale et interpolation seulement après validation.
Ne pas télécharger tous les modèles d'un coup. Ne pas modifier le code sans lire et sauvegarder les fichiers. Pas de commit/push sans demande.
