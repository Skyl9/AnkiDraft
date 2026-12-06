# Spécification — Désambiguïsation des titres répétés et correction d’ancrage

**Référence ticket parent :** `ankiforge_obsidian/Tickets/Archives/RAG - Desambiguiser les titres repetes et corriger un ancrage.md`

**Priorité :** P1

**Décisions applicables :** ADR 0009, ADR 0029, ADR 0043, ADR 0057

## Problématique (Problem Statement)

Une section répétée dans un document peut désigner plusieurs fragments. Aujourd’hui, la résolution par section choisit un candidat selon la profondeur du titre et la taille du contenu avant d’essayer la page. Une note issue de la page 50 peut ainsi être rattachée à un passage homonyme page 117, puis recevoir le tag canonique `page:117`. Le lien est techniquement résolu, mais pointe vers le mauvais contenu.

Les utilisateurs et agents MCP doivent pouvoir distinguer ces candidats, vérifier l’extrait source retenu et corriger une liaison erronée sous validation humaine. La correction doit survivre à une réindexation qui recrée les fragments et invalide leurs identifiants numériques.

## Solution proposée

Rendre la résolution des sections sensible à la page : quand plusieurs fragments correspondent à une même section, une page fournie qui identifie un de ces candidats le départage avant le critère de volume. Un identifiant de fragment exact n’est accepté que s’il appartient au document attendu. Toute ambiguïté restante est exposée dans le diagnostic avec les candidats et le palier atteint ; elle ne doit pas être présentée comme une résolution certaine.

Ajouter au flux MCP/Garde-Fou une proposition dédiée de correction d’ancrage. Elle présente la note, le document cible, les informations de page et de section ainsi que les extraits avant/après. La proposition reste en attente jusqu’à acceptation. À l’application, la cible est résolue de nouveau dans le document courant à partir de son adresse durable et de ses éléments descriptifs ; un identifiant de fragment conservé dans le patch n’est jamais considéré comme suffisant après réindexation. Une cible absente ou encore ambiguë fait échouer l’application sans modifier le lien, les tags ou les champs de la note.

L’application acceptée met à jour la liaison `NoteChunkLinkModel`, ses tags de provenance canoniques et le statut du patch dans une seule transaction. Le refus ne touche qu’au statut du patch et conserve l’état documentaire et les champs de la note.

## User Stories (Extensives)

1. En tant qu’utilisateur qui consulte une carte sourcée, je veux que la page déclarée départage les fragments portant un même titre, afin que le lien mène au passage réellement utilisé.
2. En tant qu’utilisateur, je veux voir les candidats et le niveau de preuve lorsque le titre et la page ne suffisent pas, afin de ne pas confondre une ambiguïté avec une résolution certaine.
3. En tant qu’agent MCP, je veux proposer une correction d’ancrage sans mutation directe, afin que l’utilisateur puisse l’inspecter dans le Garde-Fou.
4. En tant qu’utilisateur, je veux comparer le document, la page et un extrait avant/après, afin de prendre une décision informée.
5. En tant qu’utilisateur, je veux que l’acceptation mette à jour ensemble la liaison et ses tags, afin que couverture et provenance restent cohérentes.
6. En tant qu’utilisateur, je veux que le refus laisse la liaison et les champs de la note intacts.
7. En tant qu’utilisateur, je veux qu’une réindexation entre la proposition et sa validation ne provoque pas un rattachement arbitraire, afin de préserver l’intégrité de la provenance.

## Décisions d’Implémentation

### Résolution et diagnostic

- Garder `CoverageAlignmentService.resolve_attachment()` comme point de décision commun aux créations, synchronisations et corrections (ADR 0009).
- Pour un `source_chunk_id`, vérifier l’appartenance au `doc_id` demandé. Un identifiant absent ou d’un autre document ne doit pas court-circuiter les autres paliers.
- Pour la résolution par section, produire l’ensemble des candidats correspondant à la clé de section, en ignorant les blocs de table des matières déjà exclus par les règles existantes. Si plusieurs candidats correspondent, une page connue qui désigne l’un d’eux tranche la collision et le palier enregistré est `page`. Si la page ne tranche pas, ne pas choisir silencieusement le fragment le plus long.
- Conserver le contrat permissif et l’ordre des paliers d’ADR 0009 : après une collision de section non départagée, le résolveur peut essayer `page`, puis `lexical`. Le diagnostic additif doit toutefois exposer la collision de section et les candidats, même si un palier inférieur fournit ensuite un rattachement ; le palier persistant indique alors honnêtement cette preuve inférieure. En l’absence de tout rattachement, retourner le statut ambigu plutôt que d’inventer une résolution.
- Le palier persisté doit refléter la preuve qui a départagé le candidat : `page` quand la page tranche une collision de section, `section` quand la section seule est univoque, `exact` pour une identité de fragment vérifiée. Une collision non départagée ne crée pas de nouveau lien.
- Ajouter une voie de diagnostic qui expose au minimum le statut (résolu/ambigu/non résolu), le palier retenu ou essayé et les candidats pertinents (document, page, fil d’Ariane, extrait et identifiant courant). Préserver le contrat tuple actuel de `resolve_attachment()` pour ses appelants existants, par adaptateur ou fonction de diagnostic additive.
- Les tags canoniques demeurent ceux de `CoverageAlignmentService._canonicalize_note_provenance()` : `source:`, `section:` et `page:` selon les faits du fragment ; retirer les anciennes clés éphémères `chunk:` et `doc:` à l’écriture.

### Proposition et application sous Garde-Fou

- Introduire un type de patch spécialisé d’ancrage, pris en charge par `StagedPatchRegistry` et le registre des `PatchApplierStrategy`. Le stockage générique `StagedPatchModel` suffit ; aucune migration de schéma n’est prévue.
- Exposer une opération MCP de proposition d’ancrage qui crée uniquement un patch `pending`. Elle reçoit l’identité de la note, le document attendu et l’adresse source proposée, puis retourne l’identifiant du patch et un aperçu lisible.
- Le payload conserve les données nécessaires à la revalidation après réindexation : identité durable du document (`source_slug` ou identité existante équivalente), page, fil d’Ariane/clé de section et éléments d’extrait permettant de retrouver la cible. La revalidation doit obtenir un seul document correspondant à cette identité ; zéro ou plusieurs correspondances produisent un conflit fermé. L’ID de fragment est un indice d’aperçu seulement, pas une identité durable.
- L’aperçu contient l’ancienne cible liée et la nouvelle cible proposée, chacune avec le nom du document, la page connue, le fil d’Ariane et un extrait borné. Les champs de note sont affichés comme inchangés et ne sont pas inclus dans la mutation.
- À `preview_and_apply_patch`, revalider la note, le document et la cible contre l’état courant. Si la note ou le document a disparu, si la cible n’existe plus, ou si elle demeure ambiguë, retourner un conflit/une erreur explicite et ne rien modifier.
- Sur succès, dans le même `db.atomic()` : remplacer les liens de cette note vers l’ancien fragment du document cible par le lien cible, préserver les liens vers d’autres documents et préserver `is_hallucinating` du lien remplacé ; réécrire les tags de provenance documentaires canoniques ; marquer le patch appliqué. Après validation de la transaction, émettre `CoverageSyncedEvent` et notifier le domaine de mutation MCP approprié (`docs` et/ou `cards`) afin que les vues abonnées se rafraîchissent.
- Une correction réémise après réindexation doit être idempotente : si la note est déjà liée à la cible résolue et que ses tags sont canoniques, aucune liaison en double ne doit apparaître ; le résultat indique l’état déjà appliqué ou le patch est rejeté comme redondant sans dégâts.
- Le refus suit le rejet standard du patch staged : aucun changement aux `NoteChunkLinkModel`, aux tags ou aux versions/contenus de note.
- Ne pas réutiliser le patch `card`/`note_update` : son applier crée une nouvelle version de note et n’exprime pas l’invariant d’une correction de provenance sans modification de contenu.

### Modules concernés

- `src/ankidraft/services/audit/coverage_alignment_service.py`
- `src/ankidraft/services/ai/mcp_server.py`
- `src/ankidraft/services/ai/mcp_tool_registry.py`
- `src/ankidraft/services/ai/staged_patch_registry.py`
- `src/ankidraft/services/ai/patch_appliers/` (stratégie dédiée et enregistrement)
- `tests/services/audit/test_coverage_alignment_service.py`
- Tests MCP/staged patch et tests de stratégie d’application à créer ou compléter.

Pas de changement d’interface dédié requis : le Garde-Fou existant présente et valide les patchs staged. Si le rendu actuel ne peut pas afficher les informations d’ancrage du payload, le lot d’implémentation devra étendre le rendu de détail sans ajouter un flux de validation parallèle.

## Décisions de Test

- **Résolution :** deux fragments homonymes pages 50 et 117 ; avec page 50, la page 50 gagne même si l’autre fragment est plus long. Vérifier également l’absence de page, une page qui ne correspond à aucun candidat, une section unique et une ambiguïté persistante.
- **Identité exacte :** fragment exact du bon document accepté ; identifiant inconnu ou appartenant à un autre document ignoré comme preuve exacte, avec repli déterministe/diagnostic adéquat.
- **Régression historique :** une section unique déjà valide reste résoluble ; les blocs de table des matières ne redeviennent pas candidats.
- **Proposition MCP :** création d’un patch en attente, aperçu avant/après et absence de mutation immédiate ; refus sans changement de lien, tags ni champs/version.
- **Application atomique :** acceptation met à jour lien et tags canoniques ensemble. Injecter une erreur au milieu de l’application et vérifier le rollback intégral, y compris le statut du patch.
- **Réindexation :** proposer, recréer les chunks avec de nouveaux IDs puis accepter ; la cible est retrouvée via l’adresse durable. Si elle n’est plus univoque, l’application échoue sans mutation. Répéter une correction déjà appliquée ne crée pas de doublon.
- **Contrôle optimiste :** vérifier qu’une cible devenue différente ou ambiguë entre aperçu et acceptation est refusée sans écraser un changement concurrent.
- Réutiliser les fixtures SQLite et la base d’intégration de `tests/services/audit/test_coverage_alignment_service.py`, ainsi que les fixtures staged patch/MCP du dépôt. Les tests restent locaux et déterministes, sans appel réseau ou LLM.

## Passe contradictoire de spécification (Doubt-Driven Development)

| Pilier | Point critiqué | Risque | Correction retenue | Statut |
|---|---|---|---|---|
| Réalité relationnelle BDD | Une note peut conserver plusieurs liens et un document peut être réindexé. | Supprimer tous les liens d’une note ou appliquer un ancien `chunk_id` casserait les associations étrangères au document ou créerait un ancrage fantôme. | Limiter le remplacement aux liens de la note vers le document visé ; revalider par adresse durable dans l’état courant ; transaction unique. | Accepté |
| Échelle & complexité | Chercher les candidats de section/page dans tous les chunks à chaque affichage peut coûter cher. | N+1 ou scans répétés sur de gros documents. | Réutiliser les chunks déjà chargés par le point de résolution ; ne pas ajouter de requête par candidat ; limiter les extraits retournés. | Accepté |
| Sémantique & bilinguisme | Un même titre normalisé peut apparaître dans plusieurs chapitres, et un numéro imprimé peut ne pas être une page physique. | Confondre homonymie de titre et identité de section, ou traiter une page inconnue comme preuve ; interrompre tout repli contredirait toutefois l’ADR 0009 permissif. | La page départage d’abord les candidats homonymes ; en cas d’échec, aucun choix par volume n’est fait et le diagnostic conserve l’ambiguïté pendant que les paliers existants peuvent s’exécuter explicitement. | Compromis |
| Sécurité filesystem & formats | Le payload MCP peut contenir des extraits ou identifiants obsolètes/malformés. | Exposition excessive de contenu ou mutation d’une note/cible non prévue. | Borner et échapper l’extrait d’aperçu ; valider types, note, document et cible à l’application ; échouer sans mutation si la validation échoue. | Accepté |
| Overlays transactionnels | Une correction mise en bundle peut être suivie d’autres mutations avant validation. | L’aperçu peut diverger de l’état réellement appliqué ; un bundle pourrait masquer un conflit d’ancrage. | L’aperçu ne vaut pas autorisation implicite ; revalider à l’application. Toute erreur suit le traitement staged/bundle existant et ne laisse pas de demi-correction. | Accepté |

**Verdict : Accepter avec compromis documenté.** La résolution des collisions et la correction MCP sont spécifiées sans casser la politique de repli permissive d’ADR 0009. Le diagnostic garde visible une ambiguïté rencontrée en amont. Le risque structurant de réindexation est traité par revalidation d’une adresse durable et échec fermé ; les extraits et IDs de fragments restent des données de diagnostic, pas des clés de mutation faisant autorité.

## Hors Périmètre (Out of Scope)

- Réécriture globale de l’algorithme de couverture ou des quatre paliers de résolution.
- Réindexation automatique du document lors d’une proposition ou d’une acceptation.
- Modification du contenu des cartes, de leurs versions, champs, tags non liés à la provenance ou de leur ordonnancement Anki.
- Validation automatique par LLM, nouvelle recherche vectorielle ou sélection probabiliste du « meilleur » candidat en cas d’ambiguïté.
- Migration de base de données ou ajout d’un identifiant global durable aux fragments.
- Refonte générale de l’interface Garde-Fou.
