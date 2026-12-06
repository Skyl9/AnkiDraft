# Spécification — Repli TTS local dans la langue demandée

Ticket source : `Audio - Portée du repli Edge TTS` — « Poursuivre un lot audio avec une voix locale de la langue demandée » (`#audio` `#tts`, priorité P1).

## Problématique (Problem Statement)

Les lots audio peuvent utiliser Edge TTS comme moteur principal, mais sa synthèse dépend du réseau. Le service possède déjà Piper et les voix système comme moteurs locaux de repli. Aujourd’hui, lors d’un échec Edge, il transmet toutefois au moteur suivant le même identifiant de voix Edge. Il ne dispose pas non plus de la langue cible nécessaire pour choisir une voix locale compatible. Le lot peut ainsi échouer ou produire une voix dans une autre langue, alors que le traitement des notes est déjà conçu pour continuer après un échec individuel.

## Solution proposée

Faire circuler une langue cible explicite jusqu’au service TTS. Si le moteur demandé échoue, celui-ci choisit une voix locale installée et compatible avec cette langue, en respectant l’ordre existant Piper puis moteur système. Il ne réutilise pas l’identifiant d’une voix Edge pour le moteur local. Les voix incompatibles sont écartées. Si aucun moteur local ne fournit de voix compatible, la synthèse de la note échoue clairement; le traitement du lot continue et rapporte cette note en échec selon le comportement actuel.

La langue reste optionnelle pour préserver les appels existants. Lorsqu’elle est omise, le comportement historique de sélection des moteurs reste applicable.

## User Stories (Extensives)

1. En tant qu’utilisateur qui lance un lot audio pour une langue donnée, je veux qu’un échec Edge TTS déclenche une voix locale de cette langue, afin de poursuivre la génération sans produire une prononciation dans une langue inadéquate.
2. En tant qu’utilisateur d’un lot de notes, je veux que l’échec d’une voix locale pour une note n’interrompe pas les notes suivantes, afin de récupérer tous les audios qui peuvent encore être générés.
3. En tant qu’utilisateur dont la machine n’a aucune voix locale compatible, je veux voir cette note signalée comme un échec explicite, afin de repérer ce qui doit être installé ou retraité.
4. En tant qu’appelant existant du service TTS, je veux pouvoir omettre la langue cible, afin de conserver la compatibilité des usages qui ne la fournissent pas.

## Décisions d’Implémentation

### Modules et contrats touchés

- `src/ankidraft/services/cards/tts_service.py`
  - Ajouter un paramètre `target_lang` optionnel à `TTSService.synthesize`.
  - Conserver le contrat historique `(balise, chemin)` de `synthesize`; ajouter une API détaillée sœur retournant également le moteur et la voix réellement utilisés, puis faire déléguer l’ancienne méthode à cette API.
  - Lors d’un repli depuis le moteur sélectionné, demander les voix locales avec `get_voices(target_lang=...)` et sélectionner une voix correspondante pour le moteur essayé.
  - Ne pas passer l’identifiant de voix Edge à Piper ou au moteur système. Si la voix préférée configurée est déjà une voix locale compatible, elle peut être conservée; sinon sélectionner de façon déterministe une voix locale compatible parmi celles disponibles.
  - Conserver l’ordre de repli local existant (Piper, puis système) après le moteur demandé. Les voix incompatibles, moteurs indisponibles et erreurs de synthèse restent des causes de passage au candidat suivant.
  - Si la langue est fournie et qu’aucun candidat ne peut la servir, lever une erreur explicite de compatibilité linguistique plutôt que synthétiser avec une voix d’une autre langue.
  - Construire la clé de cache avec le moteur et l’identifiant de la voix réellement utilisés pour que des voix différentes ne partagent pas un audio mis en cache à tort.

- `src/ankidraft/services/ai/orchestrator.py`
  - Lire `target_lang` dans la configuration de l’étape `AUDIO_TTS` et le transmettre à `TTSService.synthesize` pour chaque carte.
  - Garder le traitement indépendant des cartes : l’échec d’une synthèse est journalisé pour la carte concernée et ne stoppe pas les suivantes.
  - Produire dans l’état du pipeline un bilan par carte avec son index, son statut et, en cas de succès, le moteur et la voix retenus; signaler les cartes sans audio.

- `src/ankidraft/services/ai/mcp_server.py` et `src/ankidraft/services/ai/mcp_tool_registry.py`
  - Ajouter un argument optionnel `target_lang` à l’outil de génération audio par lot et le transmettre au service pour chaque note.
  - Enrichir le résultat par note avec le moteur, la voix et l’indication de repli utilisés; exposer explicitement les identifiants des notes sans audio dans le bilan global.
  - Maintenir la compatibilité des clés existantes et l’état global `success` ou `partial`.

- `src/ankidraft/ui/views/consultant_view/widgets/mcp_tool_catalog_widget.py`
  - Actualiser la description fonctionnelle de l’outil de génération audio par lot pour documenter la langue cible et le bilan de repli enrichi.

- Aucun changement de schéma de base de données ni de migration n’est requis. Les balises audio restent stockées dans les champs de notes existants; le cache continue de dépendre du moteur, de la voix, des paramètres vocaux et du texte nettoyé.

### Contrat de langue

- `target_lang` accepte les formes déjà prises en charge par `match_tts_lang` (par exemple `ja`, `ja-JP` ou `ja_JP`).
- La compatibilité est déterminée par les métadonnées retournées par chaque fournisseur local; une voix dont la langue n’est pas connue n’est pas considérée compatible quand `target_lang` est fourni.
- Pour Piper, seuls les modèles ONNX installés et compatibles sont candidats. Le choix parmi plusieurs modèles compatibles doit être stable (tri par identifiant de voix).
- Pour le moteur système, seuls les résultats filtrés pour la langue cible sont candidats. Il ne faut pas utiliser sa voix française par défaut comme repli universel.
- Les paramètres `rate` et `pitch` continuent d’être transmis comme aujourd’hui; le fournisseur local peut les ignorer si son contrat ne les prend pas en charge.

### Lot et erreurs

- La synthèse reste effectuée note par note, avec injection de la balise `[sound:...]` seulement après succès.
- Une erreur de sélection ou de synthèse locale ne modifie pas le champ audio de la note en échec et ne bloque pas la suite du lot.
- Le rapport MCP reste partiel dès qu’au moins une note échoue; il identifie ces notes et donne, pour chaque succès, le moteur et la voix effectivement utilisés.
- L’étape DAG `AUDIO_TTS` expose dans l’état du pipeline un bilan par carte, y compris les cartes restées sans audio, et continue de signaler la progression.

## Décisions de Test

- Tests unitaires déterministes de `TTSService.synthesize` avec fournisseurs factices : Edge réussi; Edge en échec puis Piper de langue compatible; Piper incompatible puis voix système compatible; absence de toute voix compatible; fournisseur local qui échoue puis candidat local suivant.
- Vérifier que l’identifiant de voix Edge n’est pas transmis au fournisseur local, que la voix locale retenue est compatible avec `target_lang`, et que la clé de cache correspond au moteur et à la voix effectivement employés.
- Tests de l’étape `AUDIO_TTS` vérifiant la transmission de `target_lang` et la poursuite vers la carte suivante après un échec.
- Tests MCP du lot vérifiant la transmission de `target_lang`, le rapport `partial`, les identifiants des notes sans audio, les métadonnées moteur/voix des succès et le traitement des notes suivantes.
- Vérifier que la méthode historique `synthesize` conserve son retour `(balise, chemin)`.
- Les tests ne contactent aucun service distant et ne dépendent d’aucun binaire ou modèle vocal réel; les fournisseurs et moteurs système sont mockés.

## Hors Périmètre (Out of Scope)

- Installer ou télécharger automatiquement une voix locale manquante.
- Modifier l’interface des paramètres TTS ou ajouter un sélecteur de voix locale.
- Déduire la langue cible du texte, du nom de champ ou du modèle de note; l’appelant qui veut une garantie linguistique fournit explicitement `target_lang`.
- Changer la qualité, le format audio, le routage matériel ou les paramètres de cache globaux.
- Reprendre un lot interrompu après fermeture de l’application; le périmètre couvre la poursuite du lot courant lorsqu’une note échoue.

## Revue contradictoire de spécification

| Point critiqué | Risque / Inconvénient | Correction retenue | Statut |
|---|---|---|---|
| Les voix locales installées peuvent ne pas couvrir la langue demandée. | Un repli silencieux vers une autre langue répondrait au besoin de disponibilité mais dégraderait l’apprentissage. | En présence de `target_lang`, refuser les voix incompatibles et signaler l’échec de la note; le lot continue. | Compromis explicite |
| L’API actuelle ne porte pas la langue cible jusqu’au service TTS. | L’inférer du contenu ou du nom de champ serait fragile et ambigu. | Ajouter un paramètre/configuration optionnel et documenter que la garantie linguistique nécessite sa fourniture. | Accepté |
| Plusieurs voix compatibles peuvent être installées. | Le premier fichier trouvé par le système de fichiers n’est pas un choix stable. | Trier les identifiants avant sélection; réutiliser une voix configurée uniquement si elle est locale et compatible. | Accepté |
| Les rapports actuels ne donnent pas la voix réelle du repli, et l’étape DAG n’a pas de bilan structuré. | L’utilisateur ne peut pas savoir pourquoi certaines cartes n’ont pas d’audio ni quelle voix a été générée. | Ajouter une API détaillée non cassante et des bilans par note/carte dans MCP et `AUDIO_TTS`. | Accepté |

Verdict : **Accepter avec réserves**. La sélection fiable dépend de métadonnées de langue disponibles et exactes dans chaque fournisseur. Les fournisseurs doivent filtrer strictement les voix inconnues dès qu’une langue cible est demandée. L’identifiant de carte du bilan `AUDIO_TTS` est son index dans `generated_cards`, car ces cartes ne possèdent pas encore nécessairement d’identifiant de note en base.
