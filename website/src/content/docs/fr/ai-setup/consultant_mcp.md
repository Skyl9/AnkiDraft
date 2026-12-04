---
title: Serveur MCP, Agents Externes et Workspaces
description: Connectez Claude, Cursor ou Antigravity au serveur MCP local d'AnkiDraft, synchronisez votre workspace ~/ankiforge_agentique et validez via Garde-Fou.
---

AnkiDraft intègre un **serveur MCP (Model Context Protocol)** local (`127.0.0.1:8765`, avec repli automatique sur un port libre si occupé) qui vous permet de piloter votre collection directement depuis **Claude Desktop**, **Claude Code**, **Cursor**, **Windsurf** ou **Antigravity (`agy`)**, sans aucune clé API supplémentaire.

Pour donner à votre assistant le contexte de votre profil actif et le catalogue des outils disponibles, AnkiDraft gère également un **espace de travail agentique** dédié (`~/ankiforge_agentique` par défaut).

## 1. Les 5 onglets de Serveur MCP & Agents (<kbd>Alt+5</kbd>)

La vue **Serveur MCP & Agents** (<kbd>Alt+5</kbd>) centralise toute la connexion et le contrôle :

1. **Supervision & Configuration** : démarrer, arrêter, redémarrer ou tester (**Ping**) le serveur local (transports HTTP Streamable et SSE), renouveler le jeton **Bearer 256 bits** (**Renouveler le jeton**) et copier la configuration JSON/CLI prête à l'emploi pour **Claude**, **Antigravity (agy)**, **Cursor** ou **cURL**.
2. **Garde-Fou & Validation** : sas humain obligatoire en deux phases (*Two-Phase Commit*). Chaque proposition individuelle ou lot multi-étapes (**Staged Bundle** verrouillé jusqu'à finalisation `commit_staged_bundle`) attend votre validation explicite (**Appliquer**, **Rejeter la proposition**, **Tout rejeter**).
3. **Catalogue d'Outils** : inventaire interactif et filtrable par domaine des outils MCP exposés par le serveur local (consultation, cartes, paquets, tags, types de notes, albums, pipelines, agents, documents et audit de workspace).
4. **Activité** : journal en temps réel des appels d'outils exécutés par votre assistant externe et de leur statut.
5. **Guides & Workspaces** : gestion de votre workspace agentique local (`~/ankiforge_agentique` par défaut) avec matrice de conformité, inspecteur diff, **Vérifier le drift**, **Resynchroniser** et **Amorcer le workspace**.

## 2. L'espace de travail agentique (`~/ankiforge_agentique`)

Le workspace fournit des instructions à l’assistant. La collection active appartient au profil sélectionné dans AnkiDraft et contient les paquets, les notes, les cartes, les types de notes et les documents associés. Un même workspace peut documenter plusieurs profils.

- Lire `AGENT.md` pour les instructions communes et `.agents/active-profile.md` pour le dernier profil déclaré dans le workspace. Les fichiers `AGENTS.md`, `CLAUDE.md` et `GEMINI.md` sont des points d’entrée propres aux clients.
- Consulter `.agents/profiles/<profil>/profile-context.md` pour les conventions et la dernière photographie connue de la collection du profil. Charger les règles de modèles dans `.agents/rules/_shared_models/` et les compétences métier dans `.agents/skills/_shared_domain/` quand ce contexte les référence.
- Dans le modèle de référence, chaque compétence commune a son fichier `.agents/skills/<groupe>/<nom>/SKILL.md`, avec les groupes `general` et `meta`. Des workspaces générés par les versions actuelles peuvent encore contenir des fichiers de compétences plats. Pour les outils disponibles, privilégier la liste du serveur MCP connecté. `.agents/mcp-catalog.md` est une photographie locale.

### Vérifications à effectuer par l’agent

1. Confirmer le profil dans l’application ou via le champ `active_profile_name` de `audit_workspace_drift(workspace_path="…")` lorsque le client connaît le dossier. Fournir le chemin explicitement. Les noms de paquets et le pointeur local servent de repères. Si l’identité du profil reste incertaine, demander confirmation avant de préparer une mutation.
2. Appeler `get_collection_panorama_360()` pour l’inventaire courant, `list_decks()` pour vérifier le paquet visé et `list_note_types()` pour vérifier les types disponibles. Distinguer une note de ses cartes. Privilégier les données retournées par le serveur si les métriques du contexte Markdown diffèrent.
3. Signaler les écarts de structure avec leur chemin. L’audit du workspace est en lecture seule. Les anciennes versions peuvent signaler une compétence imbriquée comme manquante ou laisser `detected_profile_name` vide malgré un pointeur lisible par l’agent.
4. Pour une consultation ou un audit, laisser les fichiers locaux intacts. L’amorçage ajoute les chemins absents et préserve les fichiers déjà présents. La resynchronisation met à jour un fichier distribué uniquement si son empreinte correspond à une base fiable du manifeste ; les fichiers personnalisés ou issus d’un manifeste hérité sans provenance fiable restent intacts. Le pointeur de profil suit la même règle et `align_active_profile=False` le laisse intact. Appeler `init_agent_workspace` sans `workspace_path` pour obtenir le guide en lecture seule ; avec une destination, l’outil renvoie un rapport JSON d’amorçage.
5. Pour une modification de la collection, vérifier le périmètre et les identifiants, puis utiliser les outils de proposition adaptés et présenter les changements à l’utilisateur dans le Garde-Fou.

### Parcourir le workspace et compléter les références

Dans **Guides & Workspaces**, ouvrez un document depuis l’arborescence ou la matrice d’audit. Les documents Markdown utilisateur peuvent être modifiés et enregistrés dans le volet de droite. Si le fichier a changé sur disque, l’éditeur vous propose de le recharger ou de garder votre brouillon.

Ouvrez **Références des types** pour voir les fiches liées au profil actif. Vous pouvez prévisualiser les références à compléter, choisir une fiche existante ou créer un squelette avec les champs et gabarits du type. Un dossier externe doit être sélectionné avant la recherche. Choisir une fiche externe la copie dans le workspace en conservant l’original.

### Consulter la documentation via MCP

| Besoin | Appel MCP |
| --- | --- |
| Explorer le sommaire | `list_app_doc_topics()`, avec `category` pour filtrer |
| Trouver une règle ou une procédure | `search_app_documentation(query="types de notes", limit=5)` |
| Lire la source | `read_app_doc_page(doc_path="ai-setup/consultant_mcp.md")`, avec `section_anchor` pour cibler un titre |
| Obtenir un premier repère | `get_feature_quick_help(feature_name="mcp")`, puis lire la page indiquée |

Utiliser la portée `user` par défaut pour les guides utilisateur et `scope="dev"` pour les décisions d’architecture et les détails de développement. Avec un client qui expose les ressources MCP, `docs://topics` ouvre le sommaire et `docs://page/{doc_path}` donne accès à une page. Les clients qui exposent les prompts peuvent aussi demander `explain_ankiforge_feature` pour cadrer une explication ou `audit_architecture_compliance` pour une question d’architecture.

Avant d’appeler un outil trouvé dans un guide, vérifier sa présence et ses paramètres dans les outils déclarés par le serveur connecté. Pour documenter un type de note, appeler `list_note_types()`, puis `get_note_type_details(note_type_name="…")` avec son nom exact. Relever les champs et gabarits dans la définition. L’exemple de note renvoyé appartient à la collection et reste hors d’un squelette partagé. Rechercher les conventions pédagogiques dans les fiches du profil.

## 3. Le Garde-Fou : validation humaine en deux temps

Ni un agent externe connecté via MCP ni aucun outil ne peut modifier ou supprimer vos cartes sans votre accord :
1. L'assistant prépare ses modifications dans des patchs intermédiaires ou un **Staged Bundle** (lot séquentiel).
2. Dans **Serveur MCP & Agents** › **Garde-Fou & Validation**, vous inspectez le comparatif Avant / Après de chaque carte ajoutée, modifiée, scindée ou supprimée.
3. Cliquez sur **Appliquer** ou **Rejeter la proposition** : vous gardez un contrôle absolu sur votre collection.

## 4. Parcours pratiques étape par étape

- **[Parcours Zéro Clé API : Piloter AnkiDraft avec Claude ou Cursor](/fr/workflows/zero-cle-api-agent-mcp/)** : configuration rapide et exemples de demandes avec Claude, Cursor ou Antigravity.
- **[Parcours Sauvetage Anki : Doublons, Sangsues et Hygiène MCP](/fr/workflows/sauvetage-et-hygiene-anki-mcp/)** : nettoyer un paquet `.apkg` ou une collection `.colpkg` existante sans perdre votre historique.
