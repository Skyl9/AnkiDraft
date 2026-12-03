# Audits MCP récursifs sur les paquets hiérarchiques

Spécification P0 validée pour le découpage en trois tickets. Elle applique la convention de portée de l’[ADR 0050](../adr/0050-parametre-recursive-unifie-requetes-paquet-mcp.md) et les règles de qualification de l’[ADR 0061](../adr/0061-portee-des-audits-et-qualification-des-doublons.md).

## Problématique

Un audit du paquet parent peut annoncer zéro carte alors que ses descendants contiennent l’essentiel de la matière. L’agent doit découvrir les sous-paquets et enchaîner des appels individuels. Cette méthode laisse échapper les paires de notes réparties entre deux branches et oblige l’agent à recalculer les agrégats. Dans une recherche de doublons, un résultat vide ne renseigne pas sur la part du paquet effectivement examinée.

## Solution proposée

Appliquer la même règle de portée aux cinq outils d’audit. Un appel inclut le paquet demandé et tous ses descendants par défaut. Le mode strict limite l’analyse au paquet nommé. Les métriques sont calculées sur le périmètre entier. La recherche de doublons parcourt toutes les notes distinctes et regroupe les rectos équivalents pour qualifier les paires. Elle indique combien de notes ont pu être examinées.

## User stories

1. En tant qu’utilisateur, je veux obtenir les statistiques d’un paquet parent en un appel, même si ses cartes se trouvent toutes dans ses descendants.
2. En tant qu’utilisateur, je veux isoler le paquet exact pour vérifier ses cartes directes.
3. En tant qu’agent d’audit, je veux détecter les interférences et les doublons potentiels entre branches sans répéter l’analyse d’une note multicartes.
4. En tant que relecteur, je veux connaître la part des notes examinées et distinguer une paire à fusionner d’une question à préciser.
5. En tant qu’agent d’audit, je veux adapter le nombre de cartes les plus oubliées affichées au niveau de détail demandé par l’utilisateur.

## Décisions d’implémentation

### Contrat des outils

| Outil | Signature publique cible | Résultat |
| --- | --- | --- |
| `get_deck_stats` | `(deck_name: str, recursive: bool = True) -> str` | Total des cartes physiques, moyenne des révisions par carte, somme des oublis, cartes ayant au moins quatre oublis. |
| `inspect_deck_deep_scan` | `(deck_name: str, recursive: bool = True, leech_limit: int = 5) -> str` | Distribution des intervalles et pourcentages calculés sur toutes les cartes du périmètre. Liste d’au plus `leech_limit` cartes parmi les plus oubliées. |
| `diagnose_deck_weaknesses` | `(deck_name: str, recursive: bool = True) -> str` | Métriques SRS et sangsues par carte physique. Anomalies de contenu et rapports persistés par note distincte. Un score global selon les règles existantes. |
| `audit_deck_wozniak` | `(deck_name: str, recursive: bool = True) -> str` | Un passage du moteur sur l’union des notes distinctes. Les catégories, les interférences entre branches et le score sont calculés sur cette union. |
| `find_duplicate_cards` | `(deck_name: str = "", threshold: float = 0.75, recursive: bool = True) -> str` | Recherche entre notes distinctes, avec décompte de couverture et qualification des paires. |

Synchroniser les signatures des fonctions décorées dans `mcp_server.py`, les méthodes de `MCPToolRegistry` et les cinq entrées de `DEFAULT_CONSULTANT_TOOLS` dans `mcp_tool_registry.py`. Chaque schéma expose `recursive` comme booléen facultatif de valeur par défaut `true`. `threshold` reste le deuxième argument positionnel de la recherche de doublons. Les cinq outils renvoient du texte et restent en lecture seule sur le profil actif.

Pour `inspect_deck_deep_scan`, les deux schémas exposent `leech_limit` comme entier facultatif de valeur par défaut `5` et de minimum `0`. L’appelant peut demander davantage de détails ou passer `0` pour omettre la liste. Une valeur négative est rejetée. Sélectionner les cartes ayant au moins un oubli, par nombre d’oublis décroissant puis par identifiant de carte croissant en cas d’égalité. Si la limite dépasse le nombre de cartes admissibles, toutes les cartes admissibles sont affichées. Les statistiques d’intervalle portent toujours sur l’ensemble du périmètre.

### Résolution commune du périmètre

- Nettoyer les espaces extérieurs du nom comme dans les audits actuels. Utiliser une règle partagée qui résout les identifiants de paquets sur l’égalité exacte et, en mode récursif, le préfixe littéral `<nom>::` à toute profondeur. S’appuyer sur le nom canonique, y compris lorsque `parent_deck` est absent. Le séparateur, la casse du chemin et les caractères comme `%` et `_` doivent être pris littéralement, sans élargissement par le moteur SQL.
- En mode récursif, un chemin sans ligne de paquet propre peut correspondre à des descendants, comme dans la consultation récursive existante. Lorsque la résolution ne trouve aucun paquet, renvoyer une erreur de paquet introuvable. Un paquet existant sans carte dans le périmètre reçoit la réponse de périmètre vide de l’outil. Pour Wozniak, le rapport reste à score 100 et zéro anomalie et indique qu’aucune note n’a été examinée.
- Pour `find_duplicate_cards`, seul un nom omis, vide ou composé d’espaces demande le profil entier, quelle que soit la valeur de `recursive`. Un nom absent de tous les paquets de la portée demandée donne une erreur. Les quatre autres outils exigent un nom de paquet non vide.
- Restreindre les cartes via `CardModel.deck_id`. L’analyse de contenu sélectionne une note via ses cartes dans le périmètre et déduplique par `NoteModel.id` avant tout comptage. Ainsi, deux cartes d’une note comptent chacune dans les statistiques SRS, tandis que le contenu de cette note compte une fois dans l’audit. La moyenne de révisions porte sur les cartes de toute la branche. Les pourcentages du scan utilisent le total de cartes de la branche comme dénominateur.
- Préférer un filtre Peewee partagé utilisable en sous-requête SQL pour éviter une requête par descendant ou une liste de paramètres dont la taille dépend du nombre de paquets. Adapter la sélection du moteur Wozniak pour accepter plusieurs paquets tout en préservant ses appels existants par `deck_id` et son option `enable_cloze_audit`. Une sélection explicite vide produit zéro note. Une erreur de sélection remonte à l’outil comme un échec, y compris après un début de lecture.

### Recherche de doublons

1. Parcourir toutes les notes distinctes du périmètre ayant au moins une carte, avec leur version active, sans plafond de notes et sans requête par note. Compter comme examinées les notes dont les deux faces sont exploitables pour la qualification. Les notes sans contenu actif ou à face manquante restent dans le total disponible.
2. Regrouper les notes par recto normalisé, puis par verso normalisé dans chaque groupe. L’équivalence repose sur la normalisation Unicode NFC et le retrait des espaces extérieurs, avec préservation des indices, des signes et des négations. Deux faces équivalentes donnent une suggestion de fusion. Un recto équivalent avec deux réponses différentes donne « ambiguïté à reformuler ». Les rectos équivalents après normalisation ont un score de 1. Le paramètre public `threshold` est conservé et les valeurs de 0 à 1 admettent ces rectos. Abaisser le seuil n’élargit pas la qualification aux paraphrases.
3. Conserver l’exclusion des paires issues d’un même groupe d’occlusions d’image. Réutiliser la résolution des champs métier et ignorer les champs visuels techniques dans la comparaison des occlusions. Compter une note d’occlusion comme examinée si sa question et sa réponse peuvent être établies séparément.
4. Indiquer `N notes examinées sur M` dans chaque résultat abouti, y compris avec moins de deux notes comparables, sans paire ou avec des ambiguïtés seulement. Par exemple, « Aucun doublon détecté parmi les 3 180 notes examinées sur 3 200 ». Calculer les décomptes de paires à partir des tailles de groupes, après déduction des paires d’un même groupe d’occlusions. Extraire au plus huit exemples dans un ordre déterministe sans matérialiser toutes les paires, même si des milliers de notes ont le même recto.

## Décisions de test

Utiliser la base SQLite de test et le précédent `mcp.call_tool(...)` de `tests/services/ai/test_mcp_tool_registry.py`. Tester le calcul via le vrai registre et le vrai moteur Wozniak pour les cas de portée. Vérifier également l’annonce du booléen facultatif et de son défaut dans le schéma FastMCP et le catalogue du Consultant, puis son transfert lors des appels MCP. Regrouper les cas de portée dans `test_mcp_recursive_audits.py` et compléter la régression sur les occlusions d’image.

| Cas | Résultat attendu |
| --- | --- |
| Parent sans carte directe, un enfant et un petit-enfant peuplés | Les cinq outils voient les descendants par défaut et avec `recursive=True`. En mode strict, chacun donne le résultat d’un périmètre vide. |
| Parent peuplé, deux branches de tailles différentes et paquet voisin `Parents::X` | Le mode récursif inclut aussi les cartes directes et exclut le voisin. Avec une carte à 10 révisions et trois cartes à 2, la moyenne globale vaut 4,0. Vérifier les totaux d’oublis et de sangsues, les pourcentages d’intervalles et le score du diagnostic sur cette même portée. |
| Nombre de cartes oubliées demandé au scan | Vérifier les schémas FastMCP et Consultant, puis les appels MCP avec la limite omise, `0`, une valeur supérieure à `5`, une valeur supérieure au nombre de cartes admissibles et une valeur négative. Vérifier l’ordre des cartes à égalité et les mêmes effectifs et pourcentages d’intervalles pour toutes les limites valides. |
| Chemin sans ligne propre, caractères littéraux et nom inconnu | Un descendant valide sans ligne de parent est inclus en mode récursif seulement. Des noms contenant `_` ou `%`, ou différant uniquement par la casse, n’élargissent pas la portée. Un nom inconnu ne déclenche jamais une recherche sur tout le profil. Le nom vide dans la recherche de doublons conserve cette recherche globale. |
| Note multicartes répartie entre deux branches | Chaque carte compte côté SRS. La note compte une fois côté contenu, dans l’audit Wozniak et dans le dénominateur des doublons. Deux notes distinctes réparties entre les branches forment une paire si leurs faces concordent, et le moteur Wozniak peut relever une interférence entre ces mêmes branches. |
| Plusieurs milliers de notes distinctes | Une paire dont les deux identifiants sont au-delà de l’ancienne borne de 80 est détectée. Toutes les notes du périmètre comptent dans le total, seules celles dont les deux faces sont exploitables comptent comme examinées. Vérifier aussi les sorties sans paire et avec moins de deux notes comparables. |
| Groupe volumineux de rectos équivalents | Vérifier les décomptes exacts de doublons et d’ambiguïtés, l’exclusion des paires d’un même groupe d’occlusions et le maximum de huit exemples reproductibles. |
| Questions et réponses différentes | Deux faces concordantes donnent une suggestion de fusion. Une question identique avec Paris et Rome donne une ambiguïté. Les normes 1 et 2 restent distinctes malgré un score de proximité élevé. Tester aussi la réponse absente et les occlusions d’un même groupe. |
| Erreur de lecture et données en attente de validation | Une erreur du moteur d’audit donne un échec explicite. Une proposition de modification en attente reste invisible aux cinq audits. |

La commande ciblée est `uv run pytest tests/services/ai/test_mcp_recursive_audits.py tests/services/ai/test_consultant_360_tools.py`.

## Hors périmètre

- Migrations SQLite, modifications Qt, changement d’ordonnancement Anki et opérations de fusion ou de mutation.
- Changement des autres outils MCP de consultation ou de contrôle, dont `check_card_exists`.
- Recherche floue exhaustive de paraphrases et nouvel algorithme d’interférences Wozniak.

## Revue contradictoire

| Pilier | Risque vérifié | Conclusion |
| --- | --- | --- |
| Réalité relationnelle | Le paquet appartient à la carte physique. Une jointure peut répéter une note présente dans plusieurs branches. | Utiliser le pivot `CardModel` et dédupliquer les notes avant de grouper leurs rectos. |
| Échelle et complexité | L’interférence Wozniak compare déjà les rectos deux à deux. La recherche de doublons pourrait reproduire ce coût sur la branche entière. | Mesurer le coût Wozniak pendant l’implémentation. Pour les doublons, grouper les textes normalisés et compter les paires par cardinalité. Borner les exemples affichés. |
| Sémantique et bilinguisme | Le score textuel confond des questions aux indices proches, et les champs varient selon le type de note. | Exiger la concordance des deux faces et tester les noms de champs français et anglais ainsi que les distinctions mathématiques. |
| Système de fichiers et formats | Une interprétation du nom comme motif élargit la sélection. Un contenu historique illisible peut produire un verdict trop affirmatif. | Comparer un préfixe littéral sur un champ de base de données. Lire la version active et limiter la qualification aux champs exploitables. |
| Overlays transactionnels | Une sélection permissive pourrait inclure des propositions en attente ou un rapport partiel pourrait ressembler à un succès. | Analyser la collection persistée du profil actif. Vérifier l’invisibilité des propositions et l’échec explicite en cas d’erreur de lecture. |

**Verdict** — Spécification acceptable avec une réserve de performance sur les interférences Wozniak interbranches, à mesurer pendant l’implémentation.
