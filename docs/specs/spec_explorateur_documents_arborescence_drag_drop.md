# Spécification — Persistance d'arborescence et glisser-déposer avec défilement vertical dans l'explorateur de documents

**ADR de référence :** [ADR 0065](../adr/0065-persistance-arborescence-et-drag-drop-explorateur-documents.md)  
**Glossaire :** [CONTEXT.md](../../CONTEXT.md) (*État d'expansion de l'explorateur*, *Zone de dépôt racine*, *Défilement automatique au survol*)

---

## Problématique (Problem Statement)

Dans l'explorateur de documents de `DocumentsView` (`src/ankidraft/ui/views/documents_view/view.py`), deux défauts dégradent fortement l'organisation d'une bibliothèque comportant de nombreux dossiers et documents :

1. **Réinitialisation systématique de l'affichage :**
   - `DocumentsView.refresh_data()` vide l'arbre (`self.tree_explorer.clear()`), reconstruit tous les nœuds depuis `FolderModel` et `DocumentModel`, puis exécute systématiquement `self.tree_explorer.expandAll()`.
   - Chaque création, renommage, suppression, déplacement, import unitaire ou par lot, modification d'album ou mutation MCP rouvre de force tous les dossiers que l'utilisateur avait repliés, remet le défilement vertical à zéro (hors `apply_mcp_mutation()`) et perd fréquemment la sélection courante (notamment après `_on_item_moved()`).
   - Lors d'une recherche dans `doc_search_input`, `DocumentTreeWidget.filter_text()` déplie les branches correspondantes sans restaurer l'état plié/déplié antérieur lorsque le champ de recherche est vidé.

2. **Glisser-déposer inutilisable dans une longue arborescence :**
   - `DocumentTreeWidget` (`src/ankidraft/ui/views/documents_view/widgets/tree_widget.py`) utilise `DragDropMode.InternalMove` avec les paramètres natifs de `QAbstractItemView` (`ScrollPerItem`, `autoScrollMargin = 16 px`).
   - Durant une session de glisser-déposer (`QDrag.exec()`, particulièrement sous macOS), le défilement à la molette ou au trackpad est neutralisé et la zone d'auto-scroll native (étroite et affectée par le padding QSS) ne déclenche pas de défilement vertical continu exploitable pour atteindre un dossier hors écran.
   - De plus, lorsque l'arbre remplit toute la hauteur visible, `self.itemAt(event.position().toPoint())` retourne toujours un item : aucun emplacement n'est accessible pour replacer un sous-dossier ou un document à la racine, et aucune action alternative « Déplacer vers… » n'est proposée au menu contextuel.

---

## Solution proposée

Refondre la gestion d'état et les interactions de glisser-déposer de `DocumentsView` / `DocumentTreeWidget` sans modifier le modèle relationnel (`FolderModel` / `DocumentModel`) ni la modale `DocumentSelectWindow` :

1. **Persister l'état d'expansion par profil** via `SettingRepository` sous la forme d'un ensemble d'identifiants de dossiers explicitement repliés (`documents/collapsed_folder_ids`), avec convention **déplié par défaut** pour préserver l'ergonomie des profils existants et afficher immédiatement tout nouveau dossier.
2. **Rendre `refresh_data()` non destructif pour l'expérience utilisateur** : restaurer l'état plié/déplié de chaque dossier, la position de défilement vertical (`verticalScrollBar().value()`) et la sélection active, tout en dépliant automatiquement la chaîne parente lors de la création ou du déplacement d'un élément.
3. **Préserver l'état d'avant-recherche dans `DocumentTreeWidget.filter_text()`**, sur le modèle éprouvé de `DeckSelectWindow._pre_search_expanded_ids`.
4. **Activer un défilement vertical actif et fluide pendant le glisser-déposer** : mode `ScrollPerPixel`, zones de détection haut/bas élargies et `QTimer` à vitesse progressive, complétés par un auto-déploiement au survol (~600 ms) sur dossier replié.
5. **Garantir le déplacement vers la racine et l'accessibilité** : bandeau **Zone de dépôt racine** affiché contextuellement pendant un glisser-déposer interne, marge tampon en bas de liste, et action **« Déplacer vers… »** dans le menu contextuel des dossiers et documents.

---

## User Stories (Extensives)

1. **En tant qu'utilisateur**, je veux que les dossiers que j'ai repliés restent repliés après avoir déplacé un document, créé un sous-dossier, importé un cours, reçu une mutation MCP ou redémarré l'application sur ce profil, afin de garder mon espace de travail structuré.
2. **En tant qu'utilisateur**, je veux que la position de défilement vertical et l'élément sélectionné ne sautent pas en haut de la liste quand je déplace ou renomme un dossier ou un document, afin de rester concentré sur la zone où je travaille.
3. **En tant qu'utilisateur**, lorsque je tape une recherche dans l'explorateur puis que j'efface le champ, je veux retrouver exactement les dossiers qui étaient pliés ou dépliés avant ma recherche, afin de ne pas tout devoir replier manuellement.
4. **En tant qu'utilisateur**, lorsque je crée un sous-dossier ou que je déplace un document/dossier dans un dossier replié, je veux que ses dossiers parents s'ouvrent automatiquement pour rendre la cible visible et sélectionnée.
5. **En tant qu'utilisateur**, lorsque je maintiens un dossier ou un document en glisser-déposer près du bord supérieur ou inférieur de l'explorateur, je veux que la liste défile verticalement à une vitesse confortable, afin de pouvoir le déposer dans n'importe quel dossier éloigné.
6. **En tant qu'utilisateur**, lorsque je survole brièvement (~600 ms) un dossier replié avec un élément maintenu, je veux qu'il se déplie automatiquement, afin d'accéder à ses sous-dossiers sans relâcher la souris.
7. **En tant qu'utilisateur**, même lorsque ma liste de dossiers dépasse la hauteur de la fenêtre, je veux pouvoir déposer un élément directement à la racine via une zone dédiée ou via le menu clic droit « Déplacer vers… », afin de ne jamais être bloqué dans une sous-arborescence.

---

## Décisions d'Implémentation

### 1. Persistance par profil (`SettingRepository`)

- **Clé et format de stockage :**
  - Clé : `"documents/collapsed_folder_ids"`, catégorie : `"documents"`.
  - Valeur : liste JSON triée d'entiers (`list[int]`) représentant les `FolderModel.id` **explicitement repliés**.
  - Choix exclusif de `SettingRepository` (accès direct à `SettingModel` sur la base SQLite du profil actif, sans repli `QSettings` global) afin de garantir l'isolation stricte multi-profils et l'absence de fuite entre tests `pytest` en mémoire.
- **Convention « déplié par défaut » :**
  - Tout dossier dont l'ID est absent de `collapsed_folder_ids` (profil existant sans réglage préalable ou nouveau dossier créé) est affiché **déplié** (`item.setExpanded(True)`).
  - Un dossier dont l'ID est présent dans `collapsed_folder_ids` est affiché **replié** (`item.setExpanded(False)`).
- **Purge et maintien :**
  - Lors de `refresh_data()`, les IDs de `collapsed_folder_ids` qui ne correspondent plus à aucun `FolderModel.id` existant sont purgés (et l'ensemble nettoyé est persisté uniquement s'il a changé).
  - Lors du renommage de dossier (`rename_folder`), vérifier que `FolderModel.id` est conservé (simple `save()` sur `FolderModel` existant — aucun changement d'ID). Lors d'un déplacement de dossier, l'ID est également conservé (`f.save()` dans `_on_item_moved`).
  - Lors de la création ou du déplacement d'un élément dans un dossier cible `target_folder_id`, toute la chaîne d'ancêtres (parents + cible) est retirée de `collapsed_folder_ids` et dépliée.
- **Protection contre la réentrance :**
  - Maintenir un drapeau `_is_restoring_tree_state: bool = False` sur `DocumentsView` / `DocumentTreeWidget`.
  - Pendant `refresh_data()`, `filter_text()`, l'auto-déploiement temporaire au survol et la restauration post-recherche, les signaux `itemExpanded` / `itemCollapsed` ne doivent **jamais** modifier la préférence persistée `collapsed_folder_ids`.
  - Seuls les replis/déplis interactifs de l'utilisateur (hors filtrage actif) mettent à jour `collapsed_folder_ids` et appellent `SettingRepository.set_setting(...)`.

### 2. Préservation complète sur `refresh_data()` et recherche

- **`DocumentsView.refresh_data(preserve_state: bool = True)` :**
  1. Avant `clear()`, capturer :
     - la position de défilement `scroll_value = self.tree_explorer.verticalScrollBar().value()` ;
     - l'identité de l'élément sélectionné (`selected_item_data = {"type": ..., "id": ...}` si un item est sélectionné, avec repli sur `self._current_doc_id` le cas échéant) ;
     - la requête de recherche courante `search_query = self.doc_search_input.text()`.
  2. Reconstruire l'arbre (`FolderModel` puis `DocumentModel`) en positionnant `item.setExpanded(folder.id not in collapsed_ids)` pour chaque dossier (suppression totale de `self.tree_explorer.expandAll()`).
  3. Purger de `collapsed_ids` les IDs de dossiers disparus.
  4. Si `search_query.strip()` est non vide, réappliquer `self.tree_explorer.filter_text(search_query)` sans écraser `_pre_search_collapsed_ids`.
  5. Restaurer la sélection dans l'arbre (`_select_folder_id_in_tree` / `_select_doc_id_in_tree`) sans déclencher de rechargement inutile de l'éditeur si le document courant n'a pas changé, puis restaurer `verticalScrollBar().setValue(scroll_value)` dans la plage valide `[0, maximum()]`.
- **Simplification de `apply_mcp_mutation()` :**
  - `apply_mcp_mutation()` continue de gérer la disparition éventuelle de `_current_doc_id` (vidage éditeur/plan et `_dirty`), tout en s'appuyant sur `refresh_data()` qui préserve désormais déjà l'expansion des dossiers, le scroll et la sélection.
- **Filtrage `DocumentTreeWidget.filter_text(query)` :**
  - Avant le premier filtrage non vide (`_pre_search_collapsed_ids is None`), capturer l'ensemble des `folder_id` actuellement repliés dans l'arbre.
  - Pendant le filtrage, déplier les dossiers ancêtres contenant des correspondances sans toucher à la persistance en base.
  - Lorsque `query.strip() == ""` et que `_pre_search_collapsed_ids is not None`, restaurer l'état exact plié/déplié de chaque dossier à partir de `_pre_search_collapsed_ids`, puis réinitialiser `_pre_search_collapsed_ids = None`.

### 3. Défilement vertical et ergonomie de glisser-déposer (`DocumentTreeWidget` & `DocumentsView`)

- **Configuration de base de `DocumentTreeWidget` :**
  - `self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)` (remplace `ScrollPerItem` pour un défilement continu doux).
  - Désactiver ou dépasser les limites du comportement par défaut via gestion explicite dans `dragMoveEvent`.
- **Auto-scroll actif par zones haut/bas (`QTimer`) :**
  - Constantes configurables sur `DocumentTreeWidget` :
    - `AUTO_SCROLL_MARGIN_PX = 40` (zone active en haut et en bas du `viewport()`) ;
    - `AUTO_SCROLL_INTERVAL_MS = 30` (~33 Hz) ;
    - `AUTO_SCROLL_MIN_STEP_PX = 4`, `AUTO_SCROLL_MAX_STEP_PX = 18` (vitesse progressive proportionnelle à la pénétration du curseur dans la zone de bord).
  - Dans `dragMoveEvent(event)` (pour les drags internes et externes sur l'arbre) :
    - Calculer `y = event.position().toPoint().y()` relativement au `viewport().height()`.
    - Si `0 <= y < AUTO_SCROLL_MARGIN_PX` et `verticalScrollBar().value() > verticalScrollBar().minimum()`, calculer un pas négatif proportionnel à `(AUTO_SCROLL_MARGIN_PX - y) / AUTO_SCROLL_MARGIN_PX` et démarrer `_auto_scroll_timer`.
    - Si `viewport_h - AUTO_SCROLL_MARGIN_PX < y <= viewport_h` et `verticalScrollBar().value() < verticalScrollBar().maximum()`, calculer un pas positif proportionnel et démarrer `_auto_scroll_timer`.
    - Sinon, arrêter `_auto_scroll_timer`.
  - Chaque tick du timer applique `bar.setValue(bar.value() + step)` ; si la borne est atteinte, le timer s'arrête.
  - Arrêt systématique de `_auto_scroll_timer` dans `dragLeaveEvent`, `dropEvent`, `hideEvent` et lors de la destruction (`stop_drag_timers()`).
- **Auto-déploiement au survol d'un dossier replié :**
  - Constante `HOVER_EXPAND_DELAY_MS = 600`.
  - Dans `dragMoveEvent(event)` pour un drag interne :
    - Identifier `hovered_item = self.itemAt(event.position().toPoint())`.
    - Si `hovered_item` est un dossier (`data.get("type") == "folder"`), qu'il est replié (`not hovered_item.isExpanded()`) et qu'il a des enfants (`hovered_item.childCount() > 0`), armer `_hover_expand_timer` (single-shot, 600 ms) sur cet item (réarmé uniquement si `hovered_item` change).
    - Au déclenchement du timer : vérifier `isValid` / présence toujours sous survol, déplier `hovered_item` sans modifier `collapsed_folder_ids` persisté (expansion temporaire de navigation ; si le drop a finalement lieu dedans, la chaîne parente de la destination est ensuite dépliée et persistée).
    - Annuler `_hover_expand_timer` dans `dragLeaveEvent`, `dropEvent` et `hideEvent`.
- **Dépôt à la racine garanti (même si la liste est pleine) :**
  1. **Zone de dépôt racine dédiée :** widget bandeau `RootDropZone` (ex. dans `explorer_layout` juste au-dessus ou au-dessous de `tree_explorer`), caché par défaut (`setVisible(False)`), affiché uniquement lorsqu'un glisser-déposer interne démarre dans `DocumentTreeWidget` (via signaux `internalDragStarted` / `internalDragEnded` ou méthode `startDrag` surchargée) et masqué à la fin du drag (`dropEvent` / retour de `startDrag`). Déposer sur ce bandeau émet `itemMoved(source_data, None)` (déplacement à la racine).
  2. **Marge tampon en bas de l'arbre :** ajout d'un espace vide minimal en bas de la zone de défilement (ou item sentinelle / `viewportMargins` ou gestion du dépôt sous le dernier item) garantissant qu'un `dropEvent` en dessous de tous les items retourne `target_data = None` (racine).
  3. **Respect du QSS Design System :** la zone de dépôt racine utilise exclusivement les jetons `DesignTokens` (`BG_INPUT`, `ACCENT_PRIMARY`, `BORDER_COLOR`, `TEXT_PRIMARY`, `RADIUS_SM`), sans couleur codée en dur, avec libellés via `self.tr(...)` et mise à jour dans `refresh_theme(profile)`.
- **Menu contextuel « Déplacer vers… » :**
  - Ajouter l'action `Déplacer vers...` (icône `ph.folder-simple-arrow` ou `ph.arrows-out-cardinal` / `ph.folder-open`) dans `_on_tree_context_menu()` pour les dossiers (`folder_id is not None`) et les documents (`doc`).
  - Ouvrir un sélecteur simple (dialogue `MoveToFolderDialog` ou liste arborescente hiérarchique) proposant :
    - `Racine (aucun dossier)` (`target_id = None`) ;
    - tous les `FolderModel` éligibles triés hiérarchiquement, en **excluant** le dossier déplacé lui-même et tous ses descendants (`descends_from`) lorsqu'on déplace un dossier.
  - Valider en appelant la même logique de déplacement unifiée que `_on_item_moved(source_data, target_data)` (aucune duplication de logique métier).
- **Préservation stricte de `FileDropMixin` :**
  - Les événements avec `event.mimeData().hasUrls()` restent routés vers `filesDropped` / import par lot sans déclencher le bandeau de dépôt racine interne ni `_on_item_moved`.

### 4. Coutures et nettoyage (`view.py` / `tree_widget.py`)

- Refactoriser le déplacement d'un item (`_on_item_moved`) et le rafraîchissement d'état de l'arbre via des helpers cohésifs et faiblement imbriqués pour maîtriser le score CRAP (cible $\le 25$, `mypy --strict` 100 % conforme, zéro `print()`).
- Toutes les chaînes UI utilisent `self.tr("...")` ou `tr("...", ...)` (ADR 0013).
- S'assurer dans `DocumentsView.shutdown()` / `closeEvent()` que les timers de `DocumentTreeWidget` sont arrêtés.

---

## Décisions de Test

Tests headless `pytest-qt` (`QT_QPA_PLATFORM=offscreen`) utilisant la base SQLite en mémoire partagée isolée par worker et la fixture `cleanup_qt_widgets` :

1. **Persistance & Préservation (`DocumentsView` + `SettingRepository`) :**
   - Replier un dossier, appeler `refresh_data()` (et simuler création, renommage, déplacement, `apply_mcp_mutation`) : vérifier que le dossier reste replié, que le dossier nouvellement créé/cible a sa chaîne parente dépliée, et que `SettingRepository.get_setting("documents/collapsed_folder_ids")` reflète l'état attendu.
   - Recréer une nouvelle instance de `DocumentsView` sur la même base SQLite : vérifier que l'état plié/déplié est restauré au démarrage, tandis qu'un nouveau dossier ajouté en base sans entrée reste déplié par défaut.
   - Vérifier la purge automatique d'un ID de dossier supprimé dans `collapsed_folder_ids`.
   - Vérifier la restauration du défilement vertical (`verticalScrollBar().setValue(...)` avant `refresh_data()`) et de la sélection active.
   - Vérifier que `filter_text("terme")` déplie les branches correspondantes sans corrompre la préférence persistée, et que `filter_text("")` restaure l'état plié/déplié exact d'avant-recherche.
2. **Drag & Drop, Auto-Scroll & Dépôt Racine (`DocumentTreeWidget` + `DocumentsView`) :**
   - Remplir l'arbre suffisamment pour avoir `verticalScrollBar().maximum() > 0` ; simuler des `QDragMoveEvent` internes dans les zones haute et basse et déclencher les ticks du timer : vérifier que `verticalScrollBar().value()` progresse dans le bon sens et que le timer s'arrête sur `dragLeaveEvent` et `dropEvent`.
   - Simuler le survol d'un dossier replié contenant un enfant et déclencher `_hover_expand_timer` : vérifier qu'il se déplie pour la navigation sans altérer définitivement la préférence persistée tant qu'il n'y a pas d'action explicite ou de drop dedans.
   - Vérifier l'affichage de la zone de dépôt racine au démarrage d'un drag interne, son masquage en fin de drag, et le déplacement effectif vers la racine (`folder_id=None` / suppression du préfixe hiérarchique) lors d'un drop dessus.
   - Vérifier l'action « Déplacer vers… » pour un document et pour un dossier (y compris exclusion des descendants / anti-cycle et déplacement vers la racine).
   - Vérifier la non-régression de `tests/ui/test_documents_view_batch_import.py` (dépôt de fichiers externes `hasUrls()` vs `InternalMove`).
3. **Contrôle ciblé :**
   - `uv run pytest tests/ui/test_documents_view_batch_import.py tests/ui/views/test_documents_view_crap_coverage.py` (+ nouveau fichier de test dédié `tests/ui/views/test_documents_view_tree_state_and_dnd.py`).
   - Porte statique locale : `uv run ruff check ...`, `uv run mypy src/ankidraft/ui/views/documents_view/`.

---

## Hors Périmètre (Out of Scope)

- Modification de la modale ponctuelle `DocumentSelectWindow` (`src/ankidraft/ui/components/document_select_window.py`) ou des arbres de paquets (`DeckSelectWindow`).
- Sélection multiple simultanée (`ExtendedSelection`) ou réordonnancement manuel intra-dossier (l'ordre reste alphabétique/canonique).
- Modification du schéma SQLite (`FolderModel` / `DocumentModel`) ou ajout de migration Peewee : `SettingModel` existant suffit.
- Glisser-déposer d'un dossier système (OS) directement dans `FolderModel` (le dépôt externe de fichiers continue d'être traité par l'import par lot existant).

---

## Revue contradictoire de spécification

| Pilier / Point critiqué | Risque identifié | Garde-fou intégré à la spec |
|---|---|---|
| **Persistance & Isolation tests (`QSettings` vs `SettingModel`)** | `SettingsService` synchronise par défaut avec `QSettings` global de l'OS, ce qui polluerait d'autres profils ou ferait fuir l'état entre tests `pytest`. | Utiliser `SettingRepository` directement sur `SettingModel` (SQLite isolée par profil et par worker de test). |
| **Réentrance `itemExpanded` / `itemCollapsed`** | `refresh_data()`, `filter_text()` et le hover-expand déclenchent des changements d'expansion programmatiques qui écraseraient les préférences utilisateur en base. | Garde booléenne `_is_restoring_tree_state` + neutralisation des écritures tant qu'un filtre texte est actif. |
| **Conflit `InternalMove` vs Drop Racine & Qt6** | Sous `InternalMove`, `QTreeWidget` peut déplacer visuellement un `QTreeWidgetItem` nativement ou ignorer le drop hors item, entrant en conflit avec `refresh_data()` / `_on_item_moved()`. | Conserver la validation explicite dans `handle_internal_drop()` (qui émet `itemMoved` et laisse `refresh_data()` reconstruire depuis la BDD) + bandeau `RootDropZone` dédié pendant le drag interne. |
| **Fuites de `QTimer` et crash `shiboken6` en headless** | Un timer d'auto-scroll ou de hover-expand actif après `closeEvent` / destruction du widget ferait échouer `cleanup_qt_widgets` ou provoquerait `RuntimeError: Internal C++ object already deleted`. | Arrêt systématique des timers dans `dragLeaveEvent`, `dropEvent`, `hideEvent`, `shutdown()` et garde `isValid` avant manipulation d'item dans les slots de timer. |
| **Cycles hiérarchiques et collisions de noms** | Déplacer un dossier `A` dans `A::B` ou vers un parent possédant déjà un dossier homonyme provoquerait boucle ou erreur SQL. | Conservation des gardes `descends_from` et transaction `atomic()` dans `_on_item_moved()`, et filtrage préventif des cibles invalides dans le dialogue « Déplacer vers… ». |

**Verdict : Spécification validée.** Toutes les coutures, invariants de persistance, garde-fous de réentrance/cycles et tests headless sont définis ; prête pour implémentation TDD (`/implement`).
