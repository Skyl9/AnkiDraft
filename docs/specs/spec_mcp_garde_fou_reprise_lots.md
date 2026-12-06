# Spécification — MCP : clarifier les retours du Garde-Fou et la reprise de lots

**Ticket source :** [[MCP - Clarifier les retours du Garde-Fou et la reprise de lots]]
**Statut :** proposition prête pour revue
**Priorité :** 🟡 P1

## Problématique (Problem Statement)

Les outils MCP de proposition n'emploient pas un contrat de succès cohérent : `create_note` répond `status=staged`, tandis que `propose_card_refactor` répond `status=staged_diff`. Un client qui ne reconnaît pas cette dernière valeur peut traiter une proposition déjà enregistrée comme un échec et la soumettre une seconde fois.

Les informations nécessaires pour reconnaître une écriture et reprendre le travail ne sont pas systématiquement retournées. En particulier, les réponses n'exposent pas toujours le `patch_id`, le `bundle_id`, l'ordre de l'étape et l'état du bundle. Le registre sait pourtant distinguer les bundles `building` des bundles `pending`, et `get_staged_pending_operations(bundle_id)` peut consulter les étapes d'un bundle donné.

Enfin, `create_deck` a deux comportements : il crée directement un paquet hors bundle, mais ajoute une proposition au bundle actif pour un nouveau paquet. La description de l'outil ne rend pas cette différence assez visible et le client ne peut pas demander explicitement le passage par le Garde-Fou.

## Solution proposée

Uniformiser les métadonnées des résultats d'écriture MCP tout en préservant les champs et statuts historiques pendant une période de transition. Chaque résultat de proposition réussie expose une indication canonique de réussite (`outcome=staged`), l'identifiant du patch, l'identifiant du bundle ou `null`, l'ordre de l'étape lorsqu'il existe, et l'état du bundle (`building`, `pending` ou terminal).

Pour `create_deck`, ajouter une option explicite `require_staging` (valeur par défaut conservant le comportement actuel). Si elle vaut `true`, un nouveau paquet est enregistré comme patch lorsqu'aucun bundle n'est ouvert; s'il existe un bundle ouvert, l'étape lui est rattachée. Un paquet déjà existant reste une opération idempotente sans mutation et le résultat l'indique clairement.

Pour reprendre après une interruption côté client, le client consulte le bundle connu avec `get_staged_pending_operations(bundle_id)`, rapproche les `patch_id` déjà présents des étapes demandées et ne réémet que les étapes absentes. Les réponses uniformisées rendent ce rapprochement possible sans interpréter le statut historique comme un échec.

## User Stories (Extensives)

1. En tant qu'intégrateur MCP, je veux reconnaître sans ambiguïté qu'une proposition a été enregistrée, afin de ne pas la soumettre une seconde fois après une réponse `staged_diff`.
2. En tant qu'intégrateur MCP, je veux recevoir le `patch_id`, le `bundle_id` et le numéro d'étape, afin de retrouver précisément l'écriture qui vient d'être faite.
3. En tant qu'intégrateur MCP, je veux distinguer une étape encore dans un bundle `building` d'une proposition soumise au Garde-Fou dans un bundle `pending`, afin de savoir si une validation humaine peut commencer.
4. En tant qu'intégrateur MCP, je veux consulter l'état d'un bundle par identifiant après acceptation, refus ou annulation, afin d'expliquer son issue sans le confondre avec un bundle encore en construction.
5. En tant qu'intégrateur MCP, je veux pouvoir exiger le staging de la création d'un paquet, afin qu'aucune écriture de ce flux ne contourne le Garde-Fou.
6. En tant qu'agent interrompu après une étape enregistrée, je veux relire les étapes du même bundle et reprendre à la première étape absente, afin d'éviter les doublons.

## Décisions d'Implémentation

### Contrat commun des propositions

Appliquer le contrat aux résultats de `create_deck`, `create_note` et `propose_card_refactor` lorsqu'une proposition est enregistrée. Conserver les champs propres à chaque outil (`deck_name`, `fields`, `modified`, etc.). Le noyau commun proposé est :

```json
{
  "outcome": "staged",
  "patch_id": "patch_…",
  "bundle_id": "bundle_…",
  "step_order": 1,
  "bundle_status": "building",
  "status": "staged_diff"
}
```

- `outcome` décrit le résultat métier canonique. Pour une proposition persistée, sa valeur est `staged`, quel que soit le statut historique exposé par l'outil.
- `status` et les champs historiques restent présents et conservent leur valeur actuelle pendant la transition. Les clients doivent migrer vers `outcome`; aucune suppression ou réinterprétation silencieuse de `status` n'est incluse.
- `patch_id` est toujours présent après création d'un patch.
- `bundle_id` vaut l'identifiant du bundle auquel le patch est rattaché, ou `null` pour un patch autonome.
- `step_order` vaut le numéro d'étape pour un patch de bundle, ou `null` pour un patch autonome.
- `bundle_status` décrit le cycle de vie du bundle (`building`, `pending`, ou son état terminal); il vaut `null` pour un patch autonome. Ce champ ne doit pas être déduit du statut `pending` du patch, qui peut être dans un bundle `building`.
- Une réponse d'erreur ne doit jamais annoncer `outcome=staged` ni présenter un identifiant de patch inexistant.

### Création de paquet et exigence de staging

Étendre `create_deck(deck_name, description="", require_staging=False)`.

| Situation | `require_staging=false` | `require_staging=true` |
|---|---|---|
| Paquet nouveau, bundle `building` actif | Ajouter une étape au bundle (comportement existant) | Ajouter une étape au bundle |
| Paquet nouveau, aucun bundle actif | Créer directement (comportement historique) | Créer un patch autonome en attente du Garde-Fou |
| Paquet déjà existant | Retourner le paquet existant sans mutation; signaler `outcome=already_exists` | Même résultat idempotent, sans patch |

Le résultat de staging autonome garde `bundle_id=null` et `step_order=null`; son état de revue est `pending`. La description d'outil doit expliquer le comportement selon le bundle actif et l'option.

### Consultation et reprise d'un lot

- `get_staged_pending_operations(bundle_id)` reste le point de lecture canonique pour les étapes d'un bundle identifié. Il doit retourner les métadonnées de cycle de vie et tous les `patch_id`/`step_order` nécessaires, y compris pour un bundle terminal déjà connu.
- La reprise après interruption de client commence par cette lecture, puis compare les étapes persistées avec le plan du client. Une étape dont le `patch_id` apparaît déjà n'est pas réémise.
- Pour un bundle `building`, le client poursuit le même bundle; il ne le scelle (`commit_staged_bundle`) qu'une fois toutes les étapes prévues présentes. Pour `pending` ou terminal, aucune nouvelle étape n'est ajoutée.
- Cette spécification couvre l'interruption du client alors que le serveur MCP reste disponible. La reconstruction de l'overlay après redémarrage du serveur n'est pas garantie par le code actuellement observé; elle est hors périmètre et doit faire l'objet d'un cadrage séparé si le besoin inclut un redémarrage du démon.
- Aucun nouveau mécanisme de reprise automatique ni clé d'idempotence de payload n'est ajouté : le client relit l'état par `bundle_id` et évite de répéter les `patch_id` déjà enregistrés.

### Modules et couture

- `src/ankidraft/services/ai/mcp_server.py` : résultat de `create_deck`, outil de consultation des bundles et documentation MCP.
- `src/ankidraft/services/ai/mcp_tool_registry.py` : résultat de `propose_card_refactor`.
- `src/ankidraft/services/ai/staged_patch_registry.py` : fournir ou agréger de manière cohérente les métadonnées patch/bundle nécessaires; ne pas confondre `StagedPatchModel.status` et `StagedBundleModel.status`.
- Couture de bout en bout : appel des outils via `mcp.call_tool`, inspection du JSON renvoyé, puis relecture via `get_staged_pending_operations(bundle_id)`.
- Aucun changement de schéma SQLite n'est requis à ce stade : les identifiants, ordres et états existent déjà dans les modèles observés.

## Décisions de Test

Ajouter ou compléter des tests ciblés dans `tests/services/ai/test_staged_patch_registry.py` et les tests MCP de création de notes/paquets.

1. `propose_card_refactor` retourne un patch enregistré avec le noyau commun, son `patch_id`, le `bundle_id` actif et son `step_order`; le statut historique `staged_diff` reste présent.
2. `create_note` conserve `status=staged` et expose les mêmes champs communs, avec `bundle_id` et `step_order` renseignés quand un bundle est actif et nuls pour un patch autonome.
3. `create_deck` sans bundle et sans exigence de staging conserve la création directe; dans un bundle, il retourne une étape avec les métadonnées communes.
4. `create_deck(require_staging=true)` sans bundle crée un patch autonome et ne crée pas le paquet physique avant validation; un paquet déjà existant ne crée aucun patch.
5. Après staging de la première étape, simuler une interruption du client, relire le même bundle, vérifier que le `patch_id` et l'étape sont retrouvés, reprendre avec une seconde étape, et vérifier qu'une seule copie de la première existe avant scellement.
6. Consulter par identifiant un bundle `building`, puis `pending`, puis terminal (`applied`, `partial` ou `aborted` selon le chemin exercé) et vérifier que l'état du bundle reste distinct de l'état de chaque patch.
7. Vérifier qu'une réponse d'échec ne contient pas de métadonnées de succès trompeuses.

Les tests ne doivent pas nécessiter de fournisseur LLM ni d'accès réseau; les appels passent par le serveur MCP in-process et la base SQLite de test existante.

## Revue contradictoire de spécification (Doubt-Driven Development)

| Pilier | Critique | Décision |
|---|---|---|
| Réalité relationnelle BDD | L'état `pending` d'un patch ne prouve pas que le bundle a été soumis au Garde-Fou : le bundle peut encore être `building`. | Accepté : exposer explicitement `bundle_status`, issu du bundle, distinct du statut de patch. |
| Échelle & complexité | La reprise ne doit pas rescanner toute la collection ni comparer les contenus des cartes. | Accepté : lecture des étapes d'un bundle seulement, indexée par son identifiant et ordonnée par `step_order`. |
| Sémantique & bilinguisme | Un client interprète des valeurs de `status` différentes comme réussite ou échec. Ajouter `outcome` sans enlever les anciennes valeurs permet la migration, mais les clients anciens ne bénéficient pas automatiquement de l'amélioration. | Compromis : compatibilité des réponses conservée; mise à jour des clients nécessaire pour lire `outcome`. |
| Sécurité filesystem & formats | Les identifiants et états doivent être sérialisés sans exposer de payload supplémentaire ni journaliser le contenu des cartes. | Accepté : réponse limitée aux métadonnées déjà disponibles; aucun nouveau journal de payload. |
| Overlays transactionnels | L'overlay est en mémoire; les sources consultées ne montrent pas sa reconstruction après redémarrage du démon. | Hors périmètre explicite : reprise après interruption du client seulement. Un redémarrage du serveur nécessite une décision et une conception dédiées. |

**Verdict : Accepter avec réserves.** Le contrat métier est spécifiable à partir des modèles et outils présents. La réserve porte sur la frontière de reprise : la spécification garantit une interruption côté client, pas la restauration d'un bundle `building` après redémarrage du serveur.

## Hors Périmètre (Out of Scope)

- Refonte générale des réponses de tous les outils MCP.
- Renommage ou suppression immédiate des statuts historiques.
- Idempotence globale par clé de requête ou déduplication heuristique des contenus.
- Restauration de l'overlay et du bundle actif après redémarrage du processus MCP.
- Modification des politiques générales de mutation ou des règles d'acceptation/rejet du Garde-Fou.
- Modification de schéma ou migration de base de données.

## Références

- Ticket source : [[MCP - Clarifier les retours du Garde-Fou et la reprise de lots]]
- [ADR 0029 — Garde-Fou MCP et comparateur sémantique](../adr/0029-garde-fou-mcp-et-comparateur-semantique-de-cartes.md)
- [ADR 0043 — Staged Bundles, atomicité séquentielle et overlay MCP](../adr/0043-regime-staged-bundles-atomicite-sequentielle-et-overlay-mcp.md)
- [ADR 0046 — Refactorisation par lot MCP](../adr/0046-refactorisation-par-lot-mcp-et-staged-bundles-multi-etapes.md)
- [ADR 0048 — Plafonds volumétriques des lots MCP](../adr/0048-troncature-des-arguments-tool-call-et-plafonds-volumetriques-des-lots-mcp.md)
- Glossaire : [CONTEXT.md](../../CONTEXT.md)
