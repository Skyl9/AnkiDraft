# Spécification — Audit MCP des cartes vides et des doublons recto-verso

## Problématique (Problem Statement)

`MCPToolRegistry.diagnose_deck_weaknesses` mesure aujourd'hui la verbosité directement sur les valeurs JSON des champs actifs. Les balises HTML, entités et commandes LaTeX/MJ sont donc comptées comme du texte, ce qui pénalise à tort des cartes scientifiques. L'outil travaille sur les notes du périmètre, mais n'inspecte pas les gabarits des cartes physiques existantes : une carte issue d'un gabarit conditionnel peut rester dans la base alors que son recto n'est plus généré avec les valeurs actuelles.

La recherche de doublons a également besoin d'un contrat bi-face stable. L'implémentation actuelle de `find_duplicate_cards` regroupe les rectos égaux après normalisation Unicode et compare l'égalité des versos ; le paramètre `threshold` ne commande pas réellement une similarité. Elle manque donc des variantes de notation mathématique pourtant équivalentes. L'ADR 0061 exige en parallèle de préserver les distinctions qui changent le sens d'une question, et de qualifier comme ambiguïté une question équivalente associée à des réponses différentes.

## Solution proposée

Faire évoluer les deux audits MCP existants sans changer leurs signatures publiques ni ajouter de modèle de données :

1. Mesurer la verbosité à partir du texte visible après rendu du gabarit de chaque carte physique du périmètre, puis nettoyer les éléments de présentation. Le balisage HTML, les noms de fichiers média et la syntaxe de présentation mathématique ne gonflent pas les seuils existants.
2. Dans `diagnose_deck_weaknesses`, signaler les lignes `CardModel` dont le type de note ne contient aucun gabarit Cloze et dont le gabarit actuel contient une condition, lorsque le recto ne satisfait plus la règle commune `should_generate_card`. L'audit identifie la carte physique et reste en lecture seule.
3. Qualifier les doublons en comparant les deux faces : la similarité du recto détermine si les questions sont candidates ; les discriminants mathématiques restent protégés ; l'égalité du verso normalisé distingue une paire à fusionner d'une ambiguïté à reformuler.

Les outils continuent d'analyser les versions actives et les cartes physiques réellement présentes dans le périmètre exact ou récursif demandé. Aucun appel LLM, écriture en base ou lecture des patches staged n'est ajouté.

## User Stories (Extensives)

1. En tant qu'agent MCP qui audite un paquet scientifique, je veux mesurer la verbosité sur le texte lisible de chaque face, afin que le HTML et les macros de présentation LaTeX ne produisent pas de faux positifs.
2. En tant qu'agent MCP, je veux repérer une carte physique dont le recto conditionnel est vide avec les champs actifs, afin d'identifier une carte fantôme existante après import ou modification de modèle.
3. En tant qu'agent MCP qui cherche des doublons, je veux comparer le recto et le verso, afin de séparer les paires fusionnables des questions identiques aux réponses divergentes.
4. En tant qu'utilisateur de cartes mathématiques, je veux que les indices et symboles qui changent la notion restent distincts, afin que deux questions sur les normes 1 et 2 ne soient pas confondues.
5. En tant qu'utilisateur d'un grand paquet, je veux connaître le nombre de notes réellement examinées et le volume du périmètre, afin d'interpréter correctement un rapport partiel ou complet.

## Décisions d'Implémentation

### Portée et couture

- Conserver les signatures MCP : `diagnose_deck_weaknesses(deck_name: str, recursive: bool = True)` et `find_duplicate_cards(deck_name: str = "", threshold: float = 0.75, recursive: bool = True)`.
- Garder `_audit_deck_scope` comme définition de la portée. Les notes sont dédoublonnées par `NoteModel.id` ; les alertes de cartes conditionnelles sont, elles, comptées par `CardModel.id`.
- Conserver les versions actives de `NoteVersionModel`, le format de rapport actuel, les exemples bornés à huit paires et l'indication de couverture `notes examinées sur notes du périmètre`.
- Les audits restent passifs : aucun `StagedPatch`, aucune mutation MCP, aucun effet de bord dans l'overlay de bundles.

### Texte visible et verbosité

- Réutiliser la couture de rendu textuel de `anki_renderer.render_card_text(template, fields, template_index, is_recto, front_raw_html)` afin d'évaluer ce qui est présenté par le gabarit, y compris les conditionnels, clozes, filtres de champs et `FrontSide`.
- Ajouter une projection pure dédiée à l'audit plutôt que réutiliser `strip_html_for_sort` sans adaptation : ce dernier conserve notamment les noms de fichiers des images et sons, qui ne sont pas le texte de la carte.
- La projection décode les entités, supprime les balises et attributs HTML sans exécuter script ou style, normalise les espaces et remplace chaque bloc mathématique pris en charge par les parseurs existants (`_preprocess_math_blocks` et `_process_latex_blocks`) par un marqueur atomique unique. Chaque média est également remplacé par un marqueur atomique, jamais par son chemin ou son nom.
- Conserver les seuils existants : anomalie si la projection dépasse **200 caractères ou 30 mots**. Ces seuils sont appliqués à chaque face réellement affichée. Pour le score global, une note n'est pénalisée qu'une fois pour la verbosité, même si plusieurs gabarits ou faces dépassent le seuil ; le rapport donne les faces concernées.
- Une face est examinée pour une carte physique existante et son `template_index`. Les notes sans version active ou sans gabarit exploitable ne sont pas comptées comme contenu vide.

### Cartes physiques conditionnelles au recto vide

- Pour chaque `CardModel` du périmètre, résoudre son `NoteModel`, sa version active et le gabarit correspondant à `template_index`.
- Ne signaler que les cartes d’un type de note dont aucun gabarit (recto ou verso) n’utilise `{{cloze:...}}`, lorsque le gabarit recto associé à `template_index` contient au moins un marqueur `{{#Champ}}` ou `{{^Champ}}` et que `should_generate_card(qfmt, fields)` retourne `False`. Cette fonction est la règle canonique déjà utilisée pour créer les cartes standard.
- Ne pas créer, supprimer, déplacer ou réparer de `CardModel`. Le rapport identifie `card_id`, `note_id`, `deck`, `template_index` et le nom du gabarit ; une carte physique égale à zéro contenu conditionnel compte une fois, même si sa note apparaît plusieurs fois dans les liens du périmètre.
- Les types de note Cloze restent hors de ce nouveau détecteur : `NoteManager` suit le chemin spécial Cloze dès qu’un gabarit de ce type contient `{{cloze:...}}`; ce chemin n’emploie pas `should_generate_card`.
- Ajouter une section distincte au rapport et une action de correction suggérée. Le score de santé et ses pondérations existants ne changent pas dans cette évolution ; le nombre de cartes conditionnelles vides reste visible dans une métrique distincte.

### Doublons bi-face et invariants mathématiques

- Normaliser séparément chaque face candidate : texte affiché sans balisage, Unicode NFC, espaces compacts, casse neutralisée et syntaxe mathématique de présentation canonisée. La normalisation ne retire jamais un chiffre, un opérateur, une lettre grecque, un indice ou un exposant qui distingue deux questions.
- Utiliser `threshold` comme seuil inclusif (`similarité_recto >= threshold`) après normalisation, avec `similarité = 1 - distance_Levenshtein / max(longueurs)` ; conserver sa valeur par défaut `0.75` et retourner un message d’erreur textuel explicite pour les valeurs non finies ou hors de `[0.1, 1.0]`.
- Une paire de notes distinctes est candidate si ses rectos normalisés sont non vides, dépassent le seuil et si leurs discriminants mathématiques ne sont pas contradictoires. Les paires appartenant au même groupe Image Occlusion continuent d'être exclues selon le comportement existant.
- Classer une paire candidate comme **paire à fusionner** uniquement si les deux versos normalisés sont non vides et concordent ; sinon la classer comme **ambiguïté à reformuler**, y compris si l’un des versos est vide. Cette règle applique l'ADR 0061.
- Garder une génération déterministe des candidats sans comparer toutes les paires du paquet : indexer les rectos avec un BK-tree sur la distance de Levenshtein et n’évaluer que les candidats à distance compatible avec le seuil. Le rapport conserve le décompte des notes examinées et du total du périmètre ; aucune limite historique de 80 notes n'est réintroduite.
- Le petit jeu de référence comprend au minimum :
  - « norme 1 » et « norme 2 » avec fort préfixe commun : aucune paire ;
  - `\tilde{\|A\|}_{\infty}` et `|||A|||_{\infty}` dans le même contexte de question : paire candidate après canonicalisation ;
  - même recto et même verso : paire à fusionner ;
  - même recto et versos « Paris » / « Rome » : ambiguïté à reformuler.

### Modules concernés

- `src/ankidraft/services/ai/mcp_tool_registry.py` : construction du diagnostic, détection par carte physique, qualification recto-verso et validation de `threshold`.
- `src/ankidraft/utils/anki_renderer.py` : couture ou helper pur réutilisé pour produire la projection de texte d'audit et la règle de recto conditionnel.
- `src/ankidraft/services/ai/mcp_server.py` et `src/ankidraft/services/ai/mcp_tool_registry.py` : conserver les wrappers et schémas publics ; mettre à jour les descriptions si nécessaire sans changer leurs signatures.
- Aucun changement de modèle Peewee, migration, vue Qt ou flux de staging.

## Décisions de Test

- Tests unitaires de projection : HTML imbriqué, entités, `<script>/<style>`, média avec nom long, chaque forme de délimiteur mathématique supportée, espaces et caractères accentués.
- Tests de rendu d'audit : une carte scientifique dont le source brut dépasse 200 caractères uniquement à cause du HTML/LaTeX ne déclenche pas l'anomalie ; un texte visible dépassant 200 caractères ou 30 mots la déclenche.
- Test de non-régression sur un paquet récursif : une note attachée à plusieurs cartes physiques est dédoublonnée pour le contenu ; une carte conditionnelle vide est, elle, identifiée par son `card_id` exact.
- Tests de génération conditionnelle : positif et négatif imbriqués, champ absent, champ vide, champ média seul, carte non conditionnelle, type de note exclu si un de ses gabarits recto/verso est Cloze, et template hors indice.
- Tests doublons à seuil par défaut : les quatre cas mathématiques et recto-verso listés ci-dessus, Unicode/HTML équivalents, réponses divergentes qualifiées comme ambiguïtés et validation des seuils `NaN`, infini, `<0.1`, `>1.0`.
- Tests de portée : paquet exact/récursif, notes multi-cartes, groupe Image Occlusion, versions actives et comptage `examined/available` ; vérifier que les rapports restent identiques avant/après un patch staged non appliqué.
- Couture existante : `tests/services/ai/test_mcp_recursive_audits.py`, `tests/services/ai/test_consultant_surgical_tools.py`, `tests/unit/test_anki_renderer_conditionals.py` et `tests/utils/test_anki_renderer.py`. Ajouter des tests ciblés au module qui porte la normalisation pure.
- Aucun accès réseau ni appel LLM ; fixtures SQLite déterministes.

## Hors Périmètre (Out of Scope)

- Refonte de tout le linter `WozniakLinterEngine` ou modification des autres audits MCP.
- Rendu Qt/WebEngine ou comparaison pixel à pixel. L'audit utilise le rendu textuel déterministe existant.
- Détection de doublons par embeddings, modèle IA, appel réseau ou fusion automatique.
- Mutation des notes/cartes, synchronisation Anki, suppression des cartes signalées ou inspection des propositions staged non appliquées.
- Changement des règles de génération de cartes ou réparation automatique de la base.

## Revue contradictoire de spécification — Doubt-Driven Development

| # | Point critiqué | Risque / inconvénient | Correction retenue | Statut |
|---|---|---|---|---|
| 1 | Le ticket décrit encore des faux positifs de préfixe, mais le code actuel groupe les rectos égaux et ne fait pas de fuzzy matching. | Réintroduire une comparaison recto seule récréerait des faux positifs et ignorerait l'ADR 0061. | Traiter le comportement actuel comme référence ; introduire le seuil sur la question normalisée uniquement avec un garde des discriminants mathématiques et une qualification par réponse. | Accepté |
| 2 | Comparer chaque note à toutes les autres dans un paquet de 4 051 notes ferait environ 8,2 millions de comparaisons. | Les calculs de distance répétés peuvent ralentir fortement l'audit. | Utiliser un BK-tree sur la distance de Levenshtein pour indexer les candidats ; garder le décompte de couverture de l'ADR 0061 sans plafond opaque de notes. | Accepté |
| 3 | Supprimer indistinctement les commandes LaTeX peut effacer les chiffres ou opérateurs qui distinguent deux questions. | Les normes 1 et 2 ou les signes opposés deviendraient de faux doublons. | Canoniser uniquement la présentation et préserver explicitement chiffres, opérateurs, variables, indices et exposants ; verrouiller avec les exemples mathématiques du ticket. | Accepté |
| 4 | Réutiliser le texte JSON ou `strip_html_for_sort` confondrait texte affiché, attributs, noms de médias et source mathématique. | Les métriques de verbosité resteraient biaisées ou seraient artificiellement abaissées. | Rendre via `render_card_text`, puis appliquer une projection d'audit dédiée qui écarte attributs et noms de médias et compte chaque formule comme unité atomique. | Accepté |
| 5 | Les statistiques sont par note alors que les cartes conditionnelles sont des lignes physiques et une note peut produire plusieurs cartes. | Le rapport pourrait surcompter le contenu ou masquer deux cartes distinctes. | Garder les alertes de contenu dédoublonnées par `note_id`, et compter les anomalies conditionnelles par `card_id` dans la portée `CardModel` existante. | Accepté |
| 6 | Des outils MCP pourraient inclure des propositions staged ou modifier l'état pendant l'audit. | Le diagnostic ne serait ni reproductible ni conforme au régime lecture seule d'ADR 0043. | Auditer seulement les versions persistées actives et vérifier l'invariance du résultat avant/après un patch en attente non appliqué. | Accepté |
| 7 | Attribuer une pénalité de score aux cartes vides sans arbitrage produit ajouterait une pondération arbitraire. | Le score de santé changerait sans seuil métier validé. | Rapporter ce défaut structurel séparément, sans modifier la formule actuelle du score. | Accepté |

**Verdict : accepter avec réserves.** Les coutures, les invariants de portée, de génération et de classification sont établis par le code et les ADR 0037, 0043 et 0061. La calibration du seuil et de la canonicalisation doit être validée sur le jeu de référence ci-dessus avant de déclarer les critères satisfaits ; aucun seuil additionnel ou modèle sémantique n'est présumé.
