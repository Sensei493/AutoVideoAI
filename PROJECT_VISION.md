# AutoVideoAI — Vision et feuille de route

## Objectif
Créer un studio local de production de films d’animation, pilotable à terme depuis Telegram. Le code existant reste la base : cette vision décrit la cible, pas des fonctionnalités déjà livrées.

## Priorités de contenu
1. Combats animés : mouvements, poses, pouvoirs, effets, continuité des personnages.
2. Sketchs humoristiques : dialogues, expressions, rythme et personnages récurrents.
3. Parodies animées : histoires drôles inspirées de faits réels ou inventées ; distinguer fiction et faits, respecter les droits et éviter les fausses affirmations trompeuses.
4. Films et mini-séries d’animation : scénario, scènes, décors, voix, montage et continuité.

Style dominant : anime. Les documentaires ne sont plus une priorité. La programmation assistée par IA est hors périmètre du studio.

## Expérience visée
Une commande Telegram décrit le sujet, le style et la durée. Le bot prépare un scénario, des dialogues, des personnages et un découpage ; il génère des images de référence et des plans animés, ajoute voix, synchronisation labiale et effets, monte la vidéo et la renvoie. Prévoir validation, suivi, erreurs et reprise avant l’envoi final. Le bot n’est pas encore intégré.

## Architecture cible
- Ollama : scénario, dialogues, découpage, prompts et contrôle de cohérence.
- ComfyUI : génération d’images et de courts plans animés via des workflows versionnés.
- Références de personnages : fiches, images, vêtements, couleurs et accessoires ; IP-Adapter et contrôle de pose selon compatibilité.
- AnimateDiff : première piste pour les courts plans ; ControlNet pour guider les poses. La continuité et les combats complexes demandent des essais et parfois une intervention manuelle.
- Voix : Edge TTS existant à vérifier dans le pipeline ; Kokoro en option locale après validation du français et des voix.
- Rhubarb : données de formes de bouche ; nécessite des visuels et une intégration pour animer réellement les lèvres.
- RIFE : interpolation ; Real-ESRGAN : amélioration de résolution ; FFmpeg : montage et export.
- Telegram : interface de commande et de livraison, avec contrôle des utilisateurs autorisés.
- Médias libres : conserver les sources et licences si utilisés ; privilégier la génération originale pour les personnages.

## Matériel et modèles
PC actuel : Dell Precision 3510, Quadro M2200 4 Go, environ 14 Go de RAM. Objectif : prototype léger, plans courts, faible résolution de travail et traitement séquentiel. La compatibilité PyTorch/CUDA et la vitesse doivent être testées avant installation massive.

| Fonction | Point de départ envisagé |
|---|---|
| Texte | Qwen 2.5 3B déjà utilisé ; Qwen 3.5 4B à tester comme principal |
| Images | Anything V5 (SD 1.5), DreamShaper 8 en alternative |
| Images haute qualité | Animagine XL 4.0 facultatif, lourd sur ce PC |
| Animation | AnimateDiff compatible SD 1.5 |
| Références | IP-Adapter SD 1.5 et encodeur CLIP compatible |
| Poses | ControlNet OpenPose SD 1.5 |

Les outils locaux ne garantissent pas la qualité de Nano Banana ou Higgsfield. Wan et les gros modèles vidéo sont reportés. Éviter les API payantes ; les options cloud restent facultatives. Vérifier les licences des modèles pour l’usage prévu.

## Migration vers un PC plus puissant
- Cloner le dépôt, recréer les environnements et télécharger les modèles séparément.
- Conserver hors Git les secrets, poids lourds, rendus et caches ; sauvegarder séparément les projets, références et workflows.
- Centraliser les modèles et chemins dans une configuration ; prévoir des adaptateurs par famille et des profils low/medium/high.
- Changer de modèle ne doit pas modifier le bot ; un changement de famille peut nécessiter un nouveau workflow et des tests.

## État actuel et prochaines étapes
Le projet existant comporte des modules de script, analyse, planification, recherche de médias, audio et montage. Ollama/Qwen 2.5 3B est utilisé. Ne pas considérer ComfyUI, les modèles visuels, Telegram ou les autres outils comme installés ou intégrés sans vérification locale.

1. Vérifier l’état Git, l’espace disque et les outils réellement installés.
2. Valider une génération complète du pipeline actuel et sauvegarder un état fonctionnel.
3. Tester ComfyUI et un seul modèle SD 1.5 compatible avec le GPU.
4. Générer une fiche de personnage et deux scènes cohérentes.
5. Tester un court plan animé, puis voix, bouche et montage.
6. Ajouter le pilotage Telegram et la gestion des erreurs.
7. Tester un sketch, une parodie et un combat court avant un film long.

## Règles de travail
- Modifications ciblées, sauvegarde avant modification, tests et vérification du diff.
- Ne pas casser le pipeline existant ; séparer les environnements Python.
- Ne pas committer de clés, de tokens, de poids ou de rendus lourds.
- Documenter dans PROJECT_STATE.md l’état réel, les bugs, les tests et la prochaine action.
- Mettre à jour ce document si la vision ou les priorités changent.
