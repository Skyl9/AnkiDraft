# Amorçage MCP et Qt du workspace agentique

Spécification P1 pour le ticket Obsidian « MCP : aligner l’amorçage sur le workspace de référence et préserver les fichiers existants ». Elle formalise la décision du 30 novembre 2026. [ADR 0059](../adr/0059-verificateur-drift-et-synchronisation-workspace-agentique.md) · [ADR 0024](../adr/0024-amorcage-agent-mcp-init-workspace.md)

## Problématique

Le bouton « Amorcer le workspace » passe par `WorkspaceSyncService.initialize_workspace`. Ce service peut réécrire un `AGENTS.md` personnalisé si `AGENT.md` suffit à reconnaître le dossier. Avec une destination explicite, l’outil MCP `init_agent_workspace` suit un autre chemin et écrit un guide plat adapté au client.

L’audit compare les chemins aux gabarits embarqués. Les compétences distribuées sont actuellement des fichiers plats et leur inventaire diffère de celui de `~/ankiforge_agentique/`. Le modèle de référence organise chaque compétence dans un dossier contenant un `SKILL.md`. L’audit signale donc des absences sur une structure pourtant conforme au modèle.

### Constats dans le dossier de référence

- Cinq contextes de profil cohabitent avec les règles de modèles mutualisées et une compétence de domaine partagée. Ces fichiers décrivent les conventions et l’état relevé lors d’une session antérieure. La collection courante reste accessible via le serveur MCP connecté.
- Le pointeur de profil déclare son nom sous la forme Markdown `- **Nom du profil actif** : …`. L’audit actuel ne reconnaît que la forme `Profil actif : …`. En outre, `AGENTS.md` répète un profil en dur et le skill de synchronisation déduit l’identité du profil des noms de paquets. Une collection vide, importée ou renommée invalide cette déduction.
- `AGENT.md` annonce un `README.md` absent. Le catalogue local contient 84 noms parmi les 94 outils déclarés dans `mcp_server.py`. Il omet entre autres `audit_workspace_drift`.
- Plusieurs consignes et contextes utilisent des liens `file://` absolus qui fonctionnent sur la machine source. Les contenus embarqués doivent utiliser des chemins relatifs. Le registre local `.agents/skills.json` et les répertoires propres à un profil sont des entrées préexistantes à préserver.
- Les fiches détaillées de `.agents/rules/_shared_models/` reprennent trois éléments récurrents : identité du type de note, champs ordonnés et gabarits de cartes. Certaines ajoutent le rôle pédagogique, des règles de rendu et des exemples. Des fiches transversales comme `japonais-modeles.md` coexistent avec les fiches propres à un type.

## Solution proposée

Faire de `WorkspaceSyncService` la couture commune de l’amorçage Qt et MCP. L’amorçage et l’audit dérivent leurs chemins d’un même inventaire embarqué. Dans un dossier neuf, les deux entrées installent le même socle commun et créent l’espace du seul profil actif. Dans un dossier existant, l’amorçage ajoute les éléments manquants et signale les collisions en préservant les entrées présentes.

## User Stories

1. En tant qu’utilisateur de « Guides & Workspaces », je veux amorcer un dossier neuf avec le même socle que via MCP afin de choisir librement mon point d’entrée.
2. En tant qu’utilisateur d’un workspace personnalisé, je veux relancer l’amorçage afin de compléter le socle tout en conservant mes instructions et mes compétences.
3. En tant qu’utilisateur multi-profils, je veux un espace initial vide pour le profil actif afin de commencer sans importer le contexte d’une autre collection.
4. En tant qu’utilisateur ou agent connecté, je veux que l’audit reconnaisse les compétences installées au format `SKILL.md` et m’indique les vraies absences afin de savoir quels chemins compléter.
5. En tant que client MCP, je veux toujours pouvoir demander le guide adapté à mon client sans destination afin de le consulter sans écrire sur disque.
6. En tant qu’utilisateur, je veux retrouver une fiche de référence pour chaque type de note du profil actif afin de réutiliser mes règles de rédaction existantes et de compléter celles qui manquent.
7. En tant qu’agent MCP, je veux un skill qui explique le parcours documentaire complet afin de retrouver les règles et les contrats de la version du serveur connecté.
8. En tant qu’utilisateur, je veux parcourir et éditer les fichiers de mon workspace dans « Guides & Workspaces » afin de travailler depuis AnkiForge.

## Décisions d’implémentation

### Socle embarqué et profil

- Conserver sous `src/ankidraft/services/ai/templates/workspace/` les gabarits du socle. Le modèle local sert de référence pour versionner les chemins et le contenu générique. L’exécution fonctionne hors ligne avec les seules ressources du paquet, y compris dans la distribution autonome.
- Le socle contient `AGENT.md`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `README.md`, `.gitignore`, puis sous `.agents/` le pointeur `active-profile.md`, le catalogue MCP, le glossaire et les conventions. Les shims et le guide maître référencent les chemins livrés. Le catalogue est construit à partir des outils enregistrés dans le serveur.
- Chaque compétence commune possède un gabarit produisant `.agents/skills/<groupe>/<nom>/SKILL.md`. Lors de la transcription, généraliser les valeurs propres au workspace source et vérifier les références internes nécessaires au fonctionnement des compétences.

| Groupe | Compétences communes du modèle |
| --- | --- |
| `general` | `amelioration-deck`, `audit-couverture-rag`, `audit-pertinence-modele`, `audit-qualite`, `chasse-sangsues`, `deduplication-consolidation`, `exploration-collection`, `generation-cours-markdown`, `hygiene-taxonomie-tags`, `ingestion-albums-visuels`, `refacto-modeles`, `refactorisation-cartes`, `synchronisation-ankiforge` |
| `meta` | `evolution-skills`, `feedback-dev-ankiforge` |

- Capturer le profil actif de la session une seule fois par opération. Sur un workspace neuf, créer `.agents/profiles/<profil_actif>/profile-context.md` avec un contenu d’amorçage neutre, vide de données métier. Le pointeur `.agents/active-profile.md` désigne ce même profil. Le fichier de contexte appartient à l’utilisateur dès sa création. Les données, métriques, modèles et compétences propres aux profils du workspace de référence restent sur place.

### Préservation à l’amorçage et à la resynchronisation

| État de la destination | Résultat de l’amorçage |
| --- | --- |
| Dossier valide absent ou vide, hors métadonnées OS déjà ignorées | Créer le socle, le contexte neutre et le manifeste. Initialiser Git localement en l’absence de dépôt, avec avertissement si Git est indisponible ou échoue. |
| Workspace reconnu | Compléter les chemins manquants et conserver le contenu de tous les chemins présents, y compris les anciens gabarits plats, les shims et `.gitignore`. |
| Dossier non vide sans signature | Refuser sans écrire. Une confirmation explicite autorise seulement la création des éléments manquants. |
| Chemin attendu occupé par une entrée incompatible, un lien symbolique ou un ancêtre symbolique | Préserver l’entrée et signaler le chemin concerné. Le rapport indique les éléments requis restés indisponibles. |

- Appliquer le confinement au répertoire personnel dans les deux points d’entrée. Valider le nom de profil comme composant de chemin. Traiter les liens à la racine, sur les cibles et sur leurs ancêtres selon la même politique de protection, manifeste compris.
- Créer les fichiers avec une garantie d’absence d’écrasement au moment de publier chaque cible. Une course avec l’autre point d’entrée ou une création locale doit produire une collision préservée. Après une erreur partielle, signaler les éléments concernés et permettre la reprise. Un amorçage répété sans élément manquant ni changement de provenance laisse les fichiers et leurs empreintes intacts.
- Réutiliser le manifeste existant `.agents/.ankidraft-sync.json`. Enregistrer une empreinte de base pour les fichiers système effectivement générés et conserver les bases déjà établies. Un fichier local divergent sans base fiable reste personnalisé et protégé contre la resynchronisation automatique. Un fichier dont le contenu coïncide avec le gabarit courant est conforme. Le contexte de profil, les modèles partagés et les compétences personnalisées sont hors propriété du manifeste.
- Vérifier la préservation sur toute voie de réécriture automatique. `sync_workspace` ne peut remplacer automatiquement un fichier géré divergent que si son empreinte locale correspond encore à une base fiable. `sync_active_profile_pointer`, également appelé lors d’une bascule de profil, doit respecter cette règle. L’option `align_active_profile=False` exclut toute écriture du pointeur. Le rapprochement des empreintes utilise SHA-256 avec normalisation CRLF vers LF. En cas d’incertitude sur un manifeste hérité, conserver le fichier et signaler la personnalisation.

### Audit et contrats d’entrée

- `WorkspaceSyncService.audit_workspace` inspecte les cibles de l’inventaire embarqué et peut constater la présence des zones protégées sans lire leur contenu. Un `SKILL.md` attendu et présent n’est jamais signalé comme manquant au seul motif qu’un ancien chemin plat est absent. Une compétence commune réellement manquante produit un écart sur son chemin imbriqué. Les compétences supplémentaires, y compris dans les groupes communs, restent hors de l’inventaire géré. Les contenus locaux différents restent distingués des absences.
- Interpréter le pointeur local dans les deux formats observés. Comparer son identité au profil fourni par la session AnkiDraft. Un pointeur absent, mal formé ou contradictoire doit être diagnostiqué sans déduction à partir des noms de paquets. Les shims générés renvoient au pointeur sans inscrire un profil en dur.
- Conserver le format de `WorkspaceDriftReport` partagé par Qt et MCP. Les éléments du rapport distinguent au minimum absence, personnalisation, protection et conformité. Les indicateurs d’audit décrivent l’état final et les collisions constatées, indépendamment du fait que les fichiers maîtres suffisent à reconnaître le workspace.
- Dans `mcp_server.py`, conserver le retour texte du guide historique pour `init_agent_workspace` quand `workspace_path` est vide ou blanc. `agent_type` et `include_catalogue` continuent de piloter ce guide. Avec une destination explicite, ces arguments restent acceptés et le service installe le socle complet, identique à Qt. Le retour `str` contient alors le rapport JSON, comme `audit_workspace_drift` et `sync_agent_workspace`. Documenter la différence de format pour les clients qui passaient une destination. Exposer `force=False` en argument facultatif pour la confirmation explicite sur un dossier non reconnu.
- Pour la destination explicite, représenter un refus ou un échec attendu dans le rapport, avec un motif exploitable par Qt et MCP. Un appelant doit pouvoir distinguer un refus avant écriture d’un amorçage partiel, même si les fichiers maîtres sont déjà présents.
- Conserver `workspace://agent-guide` et le contrôle de hash pour les appels `check_guide_version` visant un guide historique. Pour un appel par workspace reconnu comme issu du nouveau socle, la vérification s’appuie sur l’audit tout en préservant la forme de réponse historique.
- Dans `MCPWorkspaceGuideWidget`, conserver `mcp/last_agent_workspace_path`, le clic d’amorçage et le dialogue de confirmation. Déclencher le dialogue sur un motif de refus identifiable indépendamment du texte traduit. Afficher l’état réel après l’opération et les chemins préservés en cas de collision. Les libellés passent par l’i18n Qt.
- Maintenir le protocole destiné aux agents dans la page accessible par `read_app_doc_page(doc_path="ai-setup/consultant_mcp.md")`. Lors de la livraison de l’amorçage commun, y actualiser la limite des versions actuelles et le résultat de l’amorçage avec destination.
- La persistance concerne le dossier de destination et son manifeste. Le profil actif provient du mécanisme de profil existant. Ce chantier ne nécessite aucune migration SQLite ni mutation de la collection.

### Références des types de notes

- L’unité de référence est le **type de note**. Sa fiche couvre chacun de ses gabarits de cartes. Une fiche transversale peut servir de complément ou de référence lorsqu’elle identifie explicitement le type couvert et sa section.
- Inventorier automatiquement les types de notes du profil actif, même sans carte créée. Présenter l’état des références à l’ouverture du volet. L’action « Compléter les références » enregistre les associations fiables et crée les squelettes manquants après prévisualisation. Un workspace neuf conserve son espace de profil vide de données métier jusqu’à cette action.
- Respecter les associations déjà établies. Chercher ensuite dans les dossiers de règles du workspace, notamment `.agents/rules/_shared_models/`, ainsi que dans les dossiers de référence désignés par l’utilisateur. Réutiliser une fiche unique dont l’identité est corroborée, par exemple par un identifiant Anki concordant et un schéma compatible. Le nom seul, un identifiant SQLite d’un autre profil ou plusieurs correspondances plausibles déclenchent un choix. Une fiche privée d’un autre profil requiert une action explicite pour être partagée.
- Enregistrer les associations par profil dans `.agents/profiles/<profil>/note-type-references.md`, avec des chemins relatifs pour les fiches internes au workspace. Utiliser l’identité du type dans le profil pour conserver le lien lors d’un renommage. Pour une fiche confirmée dans un dossier externe, laisser l’utilisateur choisir une copie dans le workspace, puis référencer cette copie. L’analyse peut signaler un lien cassé et proposer une résolution sans remplacer silencieusement l’association.
- En l’absence de fiche, créer un Markdown local marqué « À compléter ». Remplir uniquement les données lues sur le type de note : nom, identifiants disponibles, champs dans l’ordre et nom de chaque gabarit. Prévoir des sections à compléter pour le rôle pédagogique, les règles de remplissage et de rendu, et les exemples. Aucun appel IA à la création. Une relance préserve les fiches et les ajouts manuels.

### Skill d’utilisation de la documentation MCP

- Ajouter `.agents/skills/general/consulter-documentation-mcp/SKILL.md` au socle et le référencer depuis `AGENT.md` et le guide MCP. Ce skill s’ajoute aux quinze compétences relevées dans le modèle local.
- Décrire le parcours complet sur le serveur connecté : obtenir le sommaire, faire une recherche ciblée, lire la page ou une section, vérifier la disponibilité et les paramètres des outils, puis revenir à la page source si l’aide rapide est insuffisante. Couvrir `scope="user"` et `scope="dev"`, les ressources et les prompts documentaires lorsque le client les prend en charge, ainsi que l’équivalent par outils. Utiliser des exemples de lecture et renvoyer aux schémas en direct pour les signatures.

### Affichage et contrôleur du workspace

- Étendre « Guides & Workspaces » avec une arborescence du dossier sélectionné et un volet de consultation. Sélectionner une entrée depuis l’audit ou la liste des références ouvre la même fiche. Afficher l’état de l’association et proposer un aperçu Markdown et une édition texte avec enregistrement explicite.
- Le contrôleur valide les chemins et distingue les documents utilisateur éditables des fichiers techniques en lecture seule. La lecture et l’écriture restent confinées au workspace sélectionné. Les liens symboliques sont signalés et préservés. L’analyse d’un dossier de référence externe se fait en lecture seule à la demande.
- L’enregistrement contrôle que le fichier sur disque correspond encore à celui ouvert. Si un autre éditeur l’a modifié, proposer de recharger le fichier ou de conserver le brouillon pour comparaison. Une bascule de profil ou de workspace demande quoi faire du brouillon avant de changer de contexte.

## Décisions de test

La couture d’acceptation est le parcours utilisateur complet, du clic Qt ou de l’appel à l’outil enregistré jusqu’au contenu du dossier. Réutiliser `mcp.call_tool` dans `test_mcp_workspace_drift_tools.py`, le bouton et `qtbot` dans `test_mcp_workspace_guide_widget.py`, puis `test_workspace_sync_service.py` pour les cas filesystem ciblés. Utiliser des dossiers isolés et des fixtures à contenu synthétique.

| Cas | Critère d’acceptation |
| --- | --- |
| Deux destinations neuves, même session | Cliquer sur « Amorcer le workspace » et appeler `init_agent_workspace` via FastMCP. Comparer les chemins et contenus distribués, dont les quinze compétences du modèle et le skill documentaire ajouté. Exclure les métadonnées Git et les champs intrinsèques à la destination ou à l’heure. Les deux audits sont conformes. |
| Modèle de référence synthétique | Préparer indépendamment les groupes et chemins `SKILL.md` de la liste de référence. L’audit ne signale aucun manque parmi les compétences présentes. Retirer un `SKILL.md` attendu produit un écart à ce seul chemin dans la catégorie compétences. |
| Formats du pointeur | Les formes Markdown du modèle local et du gabarit donnent le même `detected_profile_name`. Une valeur différente de la session est diagnostiquée même sans aucun paquet. Un pointeur mal formé produit un diagnostic sans faire échouer le reste de l’audit. |
| Profil actif et profils préexistants | Une destination neuve contient uniquement le dossier du profil actif sous `.agents/profiles/` et son contexte neutre. Des valeurs sentinelles d’autres profils ou de compétences métier restent absentes. Une relance en présence d’un contexte enrichi conserve ses octets. |
| Workspace personnalisé ou ancien | Faire deux amorçages via les deux entrées avec des versions locales de `AGENT.md`, `AGENTS.md`, `.gitignore`, d’un `SKILL.md` commun, d’un ancien fichier plat et d’une compétence supplémentaire. Vérifier les octets, les nouvelles cibles ajoutées au premier passage et l’absence de nouveaux changements au second. Une resynchronisation ultérieure ne reprend pas les personnalisations comme bases de distribution. |
| Évolution d’un gabarit | Faire évoluer un gabarit après l’installation. La resynchronisation adopte la nouvelle distribution si la cible correspond encore à sa base fiable. Une cible retouchée localement ou connue seulement par un manifeste hérité incertain est conservée. |
| Confirmation | Un refus sur dossier non reconnu ne crée ni Git, ni manifeste, ni gabarit. La confirmation Qt ou `force=True` via MCP complète le socle et préserve chaque contenu déjà présent. |
| Confinement, échec et reprise | Couvrir un lien sur la destination, un lien sur un parent d’un fichier géré, un lien sur le manifeste, un type incompatible et une cible créée entre contrôle et écriture. Vérifier les fichiers sentinelles avant et après. Simuler une écriture interrompue et vérifier qu’une relance complète les éléments manquants. |
| Compatibilité | Sans destination, vérifier le retour du guide adapté au client et l’absence totale d’écriture locale. Vérifier le contrôle de version d’un guide plat historique, la désactivation de l’alignement du profil et l’amorçage malgré l’indisponibilité de Git. |
| Références des types de notes | Réutiliser une fiche commune depuis un autre dossier, signaler un homonyme ambigu, produire un squelette fidèle pour un type inédit et conserver l’association lors d’un renommage. La relance conserve le Markdown édité. |
| Documentation MCP | Les deux modes d’amorçage livrent le skill documentaire. Vérifier son routage depuis le guide et exécuter ses exemples de sommaire, de recherche et de lecture via FastMCP. |
| Vue du workspace | Depuis Qt, ouvrir une fiche à partir de l’arborescence et de la liste des références, modifier puis enregistrer. Vérifier le refus d’une cible symbolique et la protection du brouillon lors d’une modification externe ou d’une bascule de profil. |

Exécuter les tests Qt en mode headless avec `QT_QPA_PLATFORM=offscreen`, `QTWEBENGINE_DISABLE_SANDBOX=1` et `ANKIFORGE_MOCK_WEBENGINE=1`. Vérifier en complément la présence des gabarits imbriqués dans l’artefact distribué.

## Hors périmètre

- Refonte générale du tableau de bord, éditeur de fusion, renommage ou suppression de fichiers depuis la vue.
- Déplacement et suppression automatiques des guides ou compétences plats déjà installés.
- Import de données de profil, migration de collection, gestion de dépôts Git distants.

## Revue contradictoire

| Pilier | Objection et décision |
| --- | --- |
| Données relationnelles | Un contexte initial rempli peut faire fuiter les données d’une autre collection. L’amorçage capture l’identité du profil et produit un fichier neutre. Les types de notes sont identifiés dans ce profil et le squelette exclut le contenu des notes. |
| Échelle | Une recherche récursive dans le workspace peut coûter autant que son contenu utilisateur. L’audit parcourt l’inventaire fini et la fixture indépendante vérifie les chemins attendus. |
| Sémantique et bilinguisme | Un dialogue indexé sur `force=True` dans un message traduit est fragile. Le motif reste stable et les messages Qt sont traduisibles. |
| Fichiers et formats | Vérifier le seul fichier final ne couvre ni un parent symbolique ni une création concurrente. Le contrat impose le confinement sur toute la chaîne et une création sans écrasement. L’éditeur détecte aussi les modifications externes avant enregistrement. |
| État et transactions | Le manifeste peut confondre une personnalisation avec une version distribuée après une reprise. La provenance reste conservée par fichier et une base incertaine interdit sa mise à jour automatique. Le changement de profil préserve les brouillons et invalide l’inventaire précédent. |

Verdict de la revue de spécification **Accepter pour découpage**. Les critères ci-dessus vérifient les deux points d’entrée et les collisions de fichiers.
